import csv
import json
from pathlib import Path
from src.backend.parsers.base import BaseParser
from src.backend.parsers.media_providers import (
    extract_image_with_real_provider,
    transcribe_media_with_real_provider,
)
from src.backend.models.message import DocumentBlock, ParserResult

AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".ogg"}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


class DocumentParser(BaseParser):
    """
    Universal document parser supporting PDF, DOCX, PPTX, XLSX, CSV,
    Markdown, Plain Text, JSON, Images (real OCR/vision when configured), and Audio/Video
    (real transcription when configured) with exact coordinate provenance.
    """

    def parse(self, file_path: Path, **kwargs) -> ParserResult:
        if file_path.exists() and file_path.stat().st_size == 0:
            raise ValueError(f"File '{file_path.name}' is empty (0 bytes).")

        suffix = file_path.suffix.lower()

        if suffix == ".pdf":
            return self._parse_pdf(file_path)
        elif suffix == ".docx":
            return self._parse_docx(file_path)
        elif suffix == ".pptx":
            return self._parse_pptx(file_path)
        elif suffix in [".xlsx", ".xls"]:
            return self._parse_xlsx(file_path)
        elif suffix == ".csv":
            return self._parse_csv(file_path)
        elif suffix in [".md", ".markdown"]:
            return self._parse_markdown(file_path)
        elif suffix == ".txt":
            return self._parse_text(file_path)
        elif suffix == ".json":
            return self._parse_json(file_path)
        elif suffix in IMAGE_EXTENSIONS:
            return self._parse_image(file_path)
        elif suffix in AUDIO_EXTENSIONS or suffix in VIDEO_EXTENSIONS:
            return self._parse_audio_video(file_path, suffix)
        else:
            raise ValueError(f"Unsupported file format: {suffix}")

    def _parse_pdf(self, file_path: Path) -> ParserResult:
        import pypdf
        blocks: list[DocumentBlock] = []
        warnings: list[str] = []

        try:
            reader = pypdf.PdfReader(str(file_path))
            total_pages = len(reader.pages)
        except Exception as exc:
            raise ValueError(f"Malformed or unreadable PDF file '{file_path.name}': {exc}") from exc

        if total_pages == 0:
            raise ValueError(f"PDF file '{file_path.name}' has 0 pages.")
        from src.backend.config import settings
        if total_pages > settings.MAX_PDF_PAGES:
            raise ValueError(
                f"PDF '{file_path.name}' has {total_pages} pages, exceeding security/complexity cap of {settings.MAX_PDF_PAGES} pages."
            )

        for page_idx, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
                for p_idx, para in enumerate(paragraphs, start=1):
                    blocks.append(DocumentBlock(
                        block_type="paragraph",
                        page_number=page_idx,
                        heading=f"Page {page_idx}, Paragraph {p_idx}",
                        content=para,
                        metadata={"total_pages": total_pages}
                    ))
            else:
                warnings.append(f"Page {page_idx} contains no extractable text (may be a scanned image).")

        return ParserResult(
            source_type="pdf",
            blocks=blocks,
            total_lines=len(blocks),
            warnings=warnings
        )

    def _parse_docx(self, file_path: Path) -> ParserResult:
        import docx
        try:
            doc = docx.Document(str(file_path))
        except Exception as exc:
            raise ValueError(f"Malformed or unreadable DOCX file '{file_path.name}': {exc}") from exc

        blocks: list[DocumentBlock] = []
        current_heading = "General"

        for p_idx, p in enumerate(doc.paragraphs, start=1):
            text = p.text.strip()
            if not text:
                continue

            if p.style and p.style.name and p.style.name.startswith("Heading"):
                current_heading = text
                blocks.append(DocumentBlock(
                    block_type="heading",
                    heading=current_heading,
                    content=text,
                    metadata={"paragraph_index": p_idx}
                ))
            else:
                blocks.append(DocumentBlock(
                    block_type="paragraph",
                    heading=current_heading,
                    content=text,
                    metadata={"paragraph_index": p_idx}
                ))

        for t_idx, table in enumerate(doc.tables, start=1):
            headers = [c.text.strip() for c in table.rows[0].cells] if table.rows else []
            for r_idx, row in enumerate(table.rows[1:] if len(table.rows) > 1 else table.rows, start=1):
                vals = [c.text.strip() for c in row.cells]
                if any(vals):
                    repr_text = (
                        ", ".join(f"{h}: {v}" for h, v in zip(headers, vals) if v)
                        if headers and len(table.rows) > 1
                        else " | ".join(v for v in vals if v)
                    )
                    blocks.append(DocumentBlock(
                        block_type="table_cell",
                        heading=f"{current_heading} (Table {t_idx})",
                        cell_range=f"Table {t_idx}, Row {r_idx}",
                        content=repr_text,
                        metadata={"table_index": t_idx, "row_index": r_idx}
                    ))

        return ParserResult(
            source_type="docx",
            blocks=blocks,
            total_lines=len(blocks)
        )

    def _parse_pptx(self, file_path: Path) -> ParserResult:
        from pptx import Presentation
        try:
            prs = Presentation(str(file_path))
        except Exception as exc:
            raise ValueError(f"Malformed or unreadable PPTX file '{file_path.name}': {exc}") from exc

        blocks: list[DocumentBlock] = []

        for slide_idx, slide in enumerate(prs.slides, start=1):
            slide_texts: list[str] = []
            title = f"Slide {slide_idx}"

            for shape in slide.shapes:
                if shape.has_text_frame:
                    for para in shape.text_frame.paragraphs:
                        txt = para.text.strip()
                        if txt:
                            slide_texts.append(txt)

            if slide_texts:
                blocks.append(DocumentBlock(
                    block_type="slide",
                    slide_number=slide_idx,
                    heading=title,
                    content="\n".join(slide_texts),
                    metadata={"shape_count": len(slide.shapes)}
                ))

            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_txt = slide.notes_slide.notes_text_frame.text.strip()
                if notes_txt:
                    blocks.append(DocumentBlock(
                        block_type="slide_notes",
                        slide_number=slide_idx,
                        heading=f"Slide {slide_idx} Speaker Notes",
                        content=notes_txt,
                        metadata={"notes": True}
                    ))

        return ParserResult(
            source_type="pptx",
            blocks=blocks,
            total_lines=len(blocks)
        )

    def _parse_xlsx(self, file_path: Path) -> ParserResult:
        import openpyxl
        from openpyxl.utils import get_column_letter
        try:
            wb = openpyxl.load_workbook(str(file_path), data_only=True)
        except Exception as exc:
            raise ValueError(f"Malformed or unreadable XLSX file '{file_path.name}': {exc}") from exc

        from src.backend.config import settings
        blocks: list[DocumentBlock] = []
        total_rows = 0

        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            rows = list(sheet.iter_rows(values_only=True))
            if not rows:
                continue
            total_rows += len(rows)
            if total_rows > settings.MAX_XLSX_ROWS:
                raise ValueError(
                    f"Spreadsheet '{file_path.name}' exceeds maximum row cap ({settings.MAX_XLSX_ROWS} rows)."
                )

            headers = [str(c or "") for c in rows[0]]
            end_col = get_column_letter(max(1, len(headers)))
            for row_idx, row in enumerate(rows[1:], start=2):
                row_vals = [str(c or "") for c in row]
                if any(v.strip() for v in row_vals):
                    row_repr = ", ".join(f"{h}: {v}" for h, v in zip(headers, row_vals) if v.strip())
                    blocks.append(DocumentBlock(
                        block_type="sheet_row",
                        sheet_name=sheet_name,
                        cell_range=f"A{row_idx}:{end_col}{row_idx}",
                        content=row_repr,
                        metadata={"row_index": row_idx}
                    ))

        return ParserResult(
            source_type="xlsx",
            blocks=blocks,
            total_lines=len(blocks)
        )

    def _parse_csv(self, file_path: Path) -> ParserResult:
        blocks: list[DocumentBlock] = []
        with open(file_path, "r", encoding="utf-8-sig", errors="replace") as f:
            reader = csv.reader(f)
            rows = list(reader)

        if rows:
            headers = rows[0]
            for row_idx, row in enumerate(rows[1:], start=2):
                if any(c.strip() for c in row):
                    row_repr = ", ".join(f"{h}: {v}" for h, v in zip(headers, row) if v.strip())
                    blocks.append(DocumentBlock(
                        block_type="table_cell",
                        cell_range=f"Row {row_idx}",
                        content=row_repr,
                        metadata={"row_index": row_idx}
                    ))

        return ParserResult(
            source_type="csv",
            blocks=blocks,
            total_lines=len(blocks)
        )

    def _parse_markdown(self, file_path: Path) -> ParserResult:
        with open(file_path, "r", encoding="utf-8-sig", errors="replace") as f:
            lines = f.readlines()

        blocks: list[DocumentBlock] = []
        current_heading = "Top"
        current_body: list[str] = []

        def flush_section():
            nonlocal current_body
            if current_body:
                text = "".join(current_body).strip()
                if text:
                    blocks.append(DocumentBlock(
                        block_type="markdown_section",
                        heading=current_heading,
                        content=text
                    ))
                current_body = []

        for line in lines:
            if line.startswith("#"):
                flush_section()
                current_heading = line.lstrip("#").strip()
            else:
                current_body.append(line)

        flush_section()

        return ParserResult(
            source_type="markdown",
            blocks=blocks,
            total_lines=len(lines)
        )

    def _parse_text(self, file_path: Path) -> ParserResult:
        with open(file_path, "r", encoding="utf-8-sig", errors="replace") as f:
            lines = f.readlines()

        blocks: list[DocumentBlock] = []
        for idx, line in enumerate(lines, start=1):
            if line.strip():
                blocks.append(DocumentBlock(
                    block_type="paragraph",
                    heading=f"Line {idx}",
                    content=line.strip()
                ))

        return ParserResult(
            source_type="text",
            blocks=blocks,
            total_lines=len(lines)
        )

    def _parse_json(self, file_path: Path) -> ParserResult:
        try:
            raw_text = file_path.read_text(encoding="utf-8-sig")
            data = json.loads(raw_text)
        except Exception as exc:
            raise ValueError(f"Malformed or invalid JSON file '{file_path.name}': {exc}") from exc

        blocks: list[DocumentBlock] = []

        def _walk(node, path: str):
            if isinstance(node, dict):
                scalar_parts = []
                for k, v in node.items():
                    child_path = f"{path}.{k}"
                    if isinstance(v, (dict, list)):
                        _walk(v, child_path)
                    else:
                        scalar_parts.append(f"{k}: {v}")
                if scalar_parts:
                    blocks.append(DocumentBlock(
                        block_type="json_entry",
                        heading=path,
                        cell_range=path,
                        content=", ".join(scalar_parts),
                        metadata={"json_path": path}
                    ))
            elif isinstance(node, list):
                for idx, item in enumerate(node):
                    _walk(item, f"{path}[{idx}]")
            else:
                blocks.append(DocumentBlock(
                    block_type="json_entry",
                    heading=path,
                    cell_range=path,
                    content=str(node),
                    metadata={"json_path": path}
                ))

        _walk(data, "$")
        return ParserResult(
            source_type="json",
            blocks=blocks,
            total_lines=len(raw_text.splitlines())
        )

    def _parse_image(self, file_path: Path) -> ParserResult:
        blocks, warnings, interp_status = extract_image_with_real_provider(file_path)
        return ParserResult(
            source_type="image",
            blocks=blocks,
            warnings=warnings,
            interpretation_status=interp_status,
        )

    def _parse_audio_video(self, file_path: Path, suffix: str) -> ParserResult:
        blocks, warnings, interp_status = transcribe_media_with_real_provider(file_path, suffix)
        src_kind = "audio" if suffix in AUDIO_EXTENSIONS else "video"
        return ParserResult(
            source_type=src_kind,
            blocks=blocks,
            warnings=warnings,
            interpretation_status=interp_status,
        )
