import csv
import hashlib
import io
import textwrap
from pathlib import Path
from typing import Any


def _pdf_safe_text(text: str) -> str:
    """Encodes text cleanly for PDF Type1 Latin-1 fonts and escapes PDF string literals."""
    latin = (text or "").encode("latin-1", "replace").decode("latin-1")
    return latin.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_pdf_bytes(title: str, metadata_lines: list[str], markdown_body: str) -> bytes:
    """
    Renders a clean, multi-page PDF 1.4 document with headings, wrapped paragraphs,
    and aligned table rows. Verified directly via pypdf.PdfReader.
    """
    page_width = 612
    page_height = 792
    left_margin = 48
    top_y = 744
    bottom_y = 54

    # Convert markdown + metadata into structured styled lines: (font_key, font_size, line_text, extra_gap)
    styled_lines: list[tuple[str, int, str, int]] = []
    for wline in textwrap.wrap(title, width=62) or ["Report"]:
        styled_lines.append(("F2", 16, wline, 4))
    styled_lines.append(("F1", 9, "-" * 92, 6))

    for meta in metadata_lines:
        for w in textwrap.wrap(meta, width=90) or [""]:
            styled_lines.append(("F1", 9, w, 2))
    styled_lines.append(("F1", 9, "-" * 92, 8))

    for raw in (markdown_body or "").splitlines():
        s = raw.rstrip()
        if not s:
            styled_lines.append(("F1", 10, "", 6))
        elif s.startswith("# "):
            continue  # Title already rendered at top
        elif s.startswith("## "):
            styled_lines.append(("F1", 8, "", 4))
            for w in textwrap.wrap(s[3:].strip(), width=72):
                styled_lines.append(("F2", 12, w, 3))
        elif s.startswith("### "):
            for w in textwrap.wrap(s[4:].strip(), width=78):
                styled_lines.append(("F2", 11, w, 2))
        elif s.startswith("|"):
            # Markdown table row -> Courier monospace
            clean_row = s.strip("|").replace("|", " | ")
            for w in textwrap.wrap(clean_row, width=84) or [""]:
                styled_lines.append(("F3", 8, w, 2))
        elif s.startswith("> "):
            for w in textwrap.wrap(s[2:].strip(), width=88):
                styled_lines.append(("F1", 9, f"Note: {w}" if w == textwrap.wrap(s[2:].strip(), width=88)[0] else f"      {w}", 2))
        else:
            clean = s.replace("**", "")
            for w in textwrap.wrap(clean, width=88) or [""]:
                styled_lines.append(("F1", 10, w, 2))

    # Paginate styled lines cleanly across PDF pages
    pages_ops: list[str] = []
    cur_ops: list[str] = []
    y = top_y
    for font_key, font_size, line_txt, gap in styled_lines:
        step = font_size + gap + 2
        if y - step < bottom_y:
            pages_ops.append("\n".join(cur_ops))
            cur_ops = []
            y = top_y
        if line_txt:
            safe = _pdf_safe_text(line_txt)
            cur_ops.append(f"BT /{font_key} {font_size} Tf {left_margin} {y} Td ({safe}) Tj ET")
        y -= step
    if cur_ops or not pages_ops:
        pages_ops.append("\n".join(cur_ops))

    # Build PDF objects (1: Catalog, 2: Pages, 3: Helvetica, 4: Helvetica-Bold, 5: Courier, then pairs of Content+Page)
    objects: list[bytes] = []
    num_pages = len(pages_ops)
    page_obj_nums = [6 + i * 2 + 1 for i in range(num_pages)]

    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    kids = " ".join(f"{n} 0 R" for n in page_obj_nums)
    objects.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {num_pages} >>\nendobj\n".encode("latin-1"))
    objects.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    objects.append(b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n")
    objects.append(b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>\nendobj\n")

    for i, ops_str in enumerate(pages_ops):
        content_num = 6 + i * 2
        page_num = content_num + 1
        stream_bytes = ops_str.encode("latin-1", "replace")
        objects.append(
            f"{content_num} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )
        objects.append(
            f"{page_num} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_width} {page_height}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> /Contents {content_num} 0 R >>\nendobj\n".encode("latin-1")
        )

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(out.tell())
        out.write(obj)
    xref_pos = out.tell()
    out.write(f"xref\n0 {len(offsets)}\n".encode("latin-1"))
    out.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.write(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.write(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return out.getvalue()


def render_csv_bytes(tables: list[dict[str, Any]], fallback_title: str) -> bytes:
    """Exports structured report tables as clean UTF-8 CSV bytes."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    if not tables:
        writer.writerow(["Report", "Note"])
        writer.writerow([fallback_title, "No tabular rows recorded in the selected scope."])
        return buf.getvalue().encode("utf-8")

    # Combine tables cleanly with TableName column
    first_cols = tables[0].get("columns", [])
    writer.writerow(["Table", *first_cols])
    for tbl in tables:
        t_name = tbl.get("name", "Items")
        cols = tbl.get("columns", [])
        if cols != first_cols and tbl is not tables[0]:
            writer.writerow([])
            writer.writerow(["Table", *cols])
        for row in tbl.get("rows", []):
            writer.writerow([t_name, *[row.get(c, "") for c in cols]])
    return buf.getvalue().encode("utf-8")


def save_export_file(
    workspace_dir: Path,
    report_id: str,
    version: int,
    fmt: str,
    content_bytes: bytes,
) -> dict[str, Any]:
    exports_dir = workspace_dir / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    ext = fmt.lower()
    fname = f"report_{report_id[:12]}_v{version}.{ext}"
    fpath = exports_dir / fname
    fpath.write_bytes(content_bytes)
    return {
        "filename": fname,
        "file_path": str(fpath),
        "file_size": len(content_bytes),
        "content_hash": hashlib.sha256(content_bytes).hexdigest(),
    }
