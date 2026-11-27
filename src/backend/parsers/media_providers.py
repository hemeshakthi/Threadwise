import base64
import shutil
from pathlib import Path
from src.backend.config import settings
from src.backend.models.message import DocumentBlock


def extract_image_with_real_provider(file_path: Path) -> tuple[list[DocumentBlock], list[str], str]:
    """
    Validates an image via PIL and attempts OCR/vision extraction ONLY through a genuinely
    installed local engine (pytesseract + tesseract binary, or rapidocr_onnxruntime) or
    configured vision API key (Gemini/OpenAI).
    Never fabricates OCR text. Returns (blocks, warnings, interpretation_status).
    """
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(file_path) as img:
            img.verify()
        with Image.open(file_path) as img:
            width, height = img.size
            img_format = img.format or file_path.suffix.lstrip(".").upper()
    except (UnidentifiedImageError, OSError, Exception) as exc:
        raise ValueError(f"Malformed or unreadable image file '{file_path.name}': {exc}") from exc

    mode = (settings.OCR_ENGINE or "auto").lower()
    if mode == "none":
        return (
            [],
            [
                f"Image ({width}x{height} {img_format}) stored safely, marked 'not_yet_interpreted' "
                "(OCR disabled). Contents are not searchable."
            ],
            "not_yet_interpreted",
        )

    # 1. Local Tesseract (requires both pytesseract library and tesseract executable on PATH)
    if mode in ("auto", "tesseract") and shutil.which("tesseract"):
        try:
            import pytesseract
            from PIL import Image

            with Image.open(file_path) as img:
                data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
            lines_by_block: dict[tuple[int, int], dict] = {}
            for i, txt in enumerate(data.get("text", [])):
                clean = (txt or "").strip()
                if not clean:
                    continue
                conf_raw = data["conf"][i]
                try:
                    conf = max(0.0, float(conf_raw) / 100.0)
                except Exception:
                    conf = 0.0
                key = (int(data["block_num"][i]), int(data["line_num"][i]))
                x, y, w, h = int(data["left"][i]), int(data["top"][i]), int(data["width"][i]), int(data["height"][i])
                if key not in lines_by_block:
                    lines_by_block[key] = {
                        "words": [],
                        "confs": [],
                        "x1": x,
                        "y1": y,
                        "x2": x + w,
                        "y2": y + h,
                    }
                entry = lines_by_block[key]
                entry["words"].append(clean)
                entry["confs"].append(conf)
                entry["x1"] = min(entry["x1"], x)
                entry["y1"] = min(entry["y1"], y)
                entry["x2"] = max(entry["x2"], x + w)
                entry["y2"] = max(entry["y2"], y + h)

            blocks: list[DocumentBlock] = []
            for idx, (_, entry) in enumerate(sorted(lines_by_block.items()), start=1):
                avg_conf = round(sum(entry["confs"]) / len(entry["confs"]), 3) if entry["confs"] else 0.0
                bbox = [entry["x1"], entry["y1"], entry["x2"], entry["y2"]]
                blocks.append(
                    DocumentBlock(
                        block_type="ocr_region",
                        page_number=1,
                        cell_range=f"bbox({bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]})",
                        heading=f"OCR Region {idx}",
                        content=" ".join(entry["words"]),
                        metadata={
                            "engine": "tesseract",
                            "confidence": avg_conf,
                            "bbox": bbox,
                            "image_width": width,
                            "image_height": height,
                        },
                    )
                )
            if blocks:
                return blocks, [], "interpreted"
            return (
                [],
                [f"OCR engine (tesseract) ran on {width}x{height} {img_format} image but detected no text regions."],
                "interpreted",
            )
        except ImportError:
            pass
        except Exception as exc:
            if mode == "tesseract":
                raise ValueError(f"Tesseract OCR failed: {exc}") from exc

    # 2. Local RapidOCR (ONNX Runtime)
    if mode in ("auto", "rapidocr"):
        try:
            from rapidocr_onnxruntime import RapidOCR

            ocr = RapidOCR()
            result, _ = ocr(str(file_path))
            blocks = []
            for idx, item in enumerate(result or [], start=1):
                box, text, conf = item[0], (item[1] or "").strip(), float(item[2])
                if not text:
                    continue
                xs = [int(pt[0]) for pt in box]
                ys = [int(pt[1]) for pt in box]
                bbox = [min(xs), min(ys), max(xs), max(ys)]
                blocks.append(
                    DocumentBlock(
                        block_type="ocr_region",
                        page_number=1,
                        cell_range=f"bbox({bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]})",
                        heading=f"OCR Region {idx}",
                        content=text,
                        metadata={
                            "engine": "rapidocr",
                            "confidence": round(conf, 3),
                            "bbox": bbox,
                            "image_width": width,
                            "image_height": height,
                        },
                    )
                )
            if blocks:
                return blocks, [], "interpreted"
        except ImportError:
            pass
        except Exception as exc:
            if mode == "rapidocr":
                raise ValueError(f"RapidOCR failed: {exc}") from exc

    # 3. Configured Cloud Vision Provider (Gemini / OpenAI) — ONLY if API key is explicitly present
    if mode in ("auto", "gemini") and settings.GEMINI_API_KEY:
        try:
            import httpx
            from src.backend.security import redact_secrets
            from src.backend.telemetry import retry_transient, ResilientServiceError

            mime = f"image/{'jpeg' if img_format.lower() in ('jpg', 'jpeg') else img_format.lower()}"
            b64 = base64.b64encode(file_path.read_bytes()).decode("ascii")
            prompt = (
                "Extract all visible text and structural diagram labels verbatim from this image. "
                "Include bounding/region description (top/middle/bottom/left/right) and do not invent illegible words."
            )

            def _vision_call():
                resp = httpx.post(
                    "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
                    headers={"x-goog-api-key": settings.GEMINI_API_KEY},
                    json={
                        "contents": [{
                            "parts": [
                                {"text": prompt},
                                {"inline_data": {"mime_type": mime, "data": b64}},
                            ]
                        }]
                    },
                    timeout=settings.PROVIDER_TIMEOUT_SEC,
                )
                if resp.status_code in (429, 502, 503, 504):
                    raise ResilientServiceError("PROVIDER_TIMEOUT", f"HTTP {resp.status_code}", retryable=True)
                return resp

            resp = retry_transient(_vision_call, idempotency_key=f"ocr:{file_path.name}")
            if resp.status_code == 200:
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                if text:
                    return (
                        [
                            DocumentBlock(
                                block_type="vision_summary",
                                page_number=1,
                                cell_range=f"full_frame(0,0,{width},{height})",
                                heading="Vision Extraction (Full Image)",
                                content=text,
                                metadata={
                                    "engine": "gemini-vision",
                                    "confidence": 0.85,
                                    "bbox": [0, 0, width, height],
                                    "image_width": width,
                                    "image_height": height,
                                },
                            )
                        ],
                        [],
                        "interpreted",
                    )
        except Exception as exc:
            from src.backend.security import redact_secrets
            return (
                [],
                [
                    f"Image ({width}x{height} {img_format}) stored safely, marked 'not_yet_interpreted' "
                    f"(Gemini vision request failed: {redact_secrets(str(exc))}). Contents are not searchable."
                ],
                "not_yet_interpreted",
            )

    # 4. Honest Unavailable State — never fabricate OCR output
    return (
        [],
        [
            f"Image ({width}x{height} {img_format}) stored safely, marked 'not_yet_interpreted' "
            "(no local OCR engine or vision API key configured). Contents are not searchable."
        ],
        "not_yet_interpreted",
    )


def transcribe_media_with_real_provider(file_path: Path, suffix: str) -> tuple[list[DocumentBlock], list[str], str]:
    """
    Attempts speech-to-text transcription ONLY when a real local engine (faster_whisper / whisper)
    or configured cloud API provider (OPENAI_API_KEY / GEMINI_API_KEY) is present.
    Records timecodes and speaker labels only when provided by the real transcriber.
    Never fabricates a transcript.
    """
    if file_path.stat().st_size == 0:
        raise ValueError(f"Audio/video file '{file_path.name}' is empty (0 bytes).")

    mode = (settings.TRANSCRIPTION_PROVIDER or "auto").lower()
    if mode == "none":
        return (
            [],
            [
                f"Media file '{file_path.name}' stored with status 'transcription_unavailable' "
                "(transcription disabled). Contents are not searchable."
            ],
            "transcription_unavailable",
        )

    # 1. Local faster-whisper
    if mode in ("auto", "faster_whisper"):
        try:
            from faster_whisper import WhisperModel

            model = WhisperModel("tiny", device="cpu", compute_type="int8")
            segments, info = model.transcribe(str(file_path))
            blocks: list[DocumentBlock] = []
            for idx, seg in enumerate(segments, start=1):
                txt = (seg.text or "").strip()
                if not txt:
                    continue
                tc = f"{seg.start:.2f}s->{seg.end:.2f}s"
                blocks.append(
                    DocumentBlock(
                        block_type="transcript_segment",
                        cell_range=tc,
                        heading=f"Segment {idx} ({tc})",
                        content=txt,
                        metadata={
                            "engine": "faster_whisper",
                            "start_sec": round(float(seg.start), 3),
                            "end_sec": round(float(seg.end), 3),
                            "language": getattr(info, "language", None),
                        },
                    )
                )
            if blocks:
                return blocks, [], "interpreted"
        except ImportError:
            pass
        except Exception as exc:
            if mode == "faster_whisper":
                raise ValueError(f"faster-whisper transcription failed: {exc}") from exc

    # 2. Local openai-whisper
    if mode in ("auto", "whisper"):
        try:
            import whisper

            model = whisper.load_model("tiny")
            result = model.transcribe(str(file_path))
            blocks = []
            for idx, seg in enumerate(result.get("segments", []), start=1):
                txt = (seg.get("text") or "").strip()
                if not txt:
                    continue
                tc = f"{float(seg['start']):.2f}s->{float(seg['end']):.2f}s"
                blocks.append(
                    DocumentBlock(
                        block_type="transcript_segment",
                        cell_range=tc,
                        heading=f"Segment {idx} ({tc})",
                        content=txt,
                        metadata={
                            "engine": "whisper",
                            "start_sec": round(float(seg["start"]), 3),
                            "end_sec": round(float(seg["end"]), 3),
                        },
                    )
                )
            if blocks:
                return blocks, [], "interpreted"
        except ImportError:
            pass
        except Exception as exc:
            if mode == "whisper":
                raise ValueError(f"Whisper transcription failed: {exc}") from exc

    # 3. Configured OpenAI Audio Transcriptions API
    if mode in ("auto", "openai") and settings.OPENAI_API_KEY:
        try:
            import httpx

            with open(file_path, "rb") as f:
                resp = httpx.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                    files={"file": (file_path.name, f)},
                    data={"model": "whisper-1", "response_format": "verbose_json"},
                    timeout=30.0,
                )
            if resp.status_code == 200:
                payload = resp.json()
                segs = payload.get("segments") or []
                blocks = []
                for idx, seg in enumerate(segs, start=1):
                    txt = (seg.get("text") or "").strip()
                    if not txt:
                        continue
                    tc = f"{float(seg['start']):.2f}s->{float(seg['end']):.2f}s"
                    blocks.append(
                        DocumentBlock(
                            block_type="transcript_segment",
                            cell_range=tc,
                            heading=f"Segment {idx} ({tc})",
                            content=txt,
                            metadata={
                                "engine": "openai-whisper-1",
                                "start_sec": round(float(seg["start"]), 3),
                                "end_sec": round(float(seg["end"]), 3),
                            },
                        )
                    )
                if not blocks and payload.get("text"):
                    blocks.append(
                        DocumentBlock(
                            block_type="transcript_segment",
                            heading="Full Transcript",
                            content=payload["text"].strip(),
                            metadata={"engine": "openai-whisper-1"},
                        )
                    )
                if blocks:
                    return blocks, [], "interpreted"
        except Exception as exc:
            return (
                [],
                [
                    f"Media file '{file_path.name}' stored with status 'transcription_unavailable' "
                    f"(transcription provider request failed: {exc}). Contents are not searchable."
                ],
                "transcription_unavailable",
            )

    # 4. Explicit Unavailable State — never fabricate a transcript
    return (
        [],
        [
            f"Media file '{file_path.name}' ({suffix}) stored safely with status 'transcription_unavailable' "
            "(no speech-to-text provider or local whisper engine configured). Contents are not searchable."
        ],
        "transcription_unavailable",
    )
