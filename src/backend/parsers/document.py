import csv
import io
from pathlib import Path
from src.backend.parsers.base import BaseParser
from src.backend.models.message import DocumentBlock, ParserResult

class DocumentParser(BaseParser):
    """
    Universal document parser supporting PDF, DOCX, PPTX, XLSX, CSV,
    Markdown, and Plain Text files with exact coordinate provenance
    (page numbers, slide numbers, sheet names, headings, cell coordinates).
    """

    def parse(self, file_path: Path, **kwargs) -> ParserResult:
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
        elif suffix in [".png", ".jpg", ".jpeg", ".webp"]:
            return self._parse_image(file_path)
        else:
            raise ValueError(f"Unsupported file format: {suffix}")

    def _parse_pdf(self, file_path: Path) -> ParserResult:
        import pypdf
        blocks: list[DocumentBlock] = []
        warnings: list[str] = []

        reader = pypdf.PdfReader(str(file_path))
        total_pages = len(reader.pages)

        for page_idx, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                # Split into paragraphs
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
        doc = docx.Document(str(file_path))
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

        return ParserResult(
            source_type="docx",
            blocks=blocks,
            total_lines=len(blocks)
        )

    def _parse_pptx(self, file_path: Path) -> ParserResult:
        from pptx import Presentation
        prs = Presentation(str(file_path))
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

        return ParserResult(
            source_type="pptx",
            blocks=blocks,
            total_lines=len(blocks)
        )

    def _parse_xlsx(self, file_path: Path) -> ParserResult:
        import openpyxl
        wb = openpyxl.load_workbook(str(file_path), data_only=True)
        blocks: list[DocumentBlock] = []

        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            rows = list(sheet.iter_rows(values_only=True))
            if not rows:
                continue

            headers = [str(c or "") for c in rows[0]]
            for row_idx, row in enumerate(rows[1:], start=2):
                row_vals = [str(c or "") for c in row]
                if any(v.strip() for v in row_vals):
                    row_repr = ", ".join(f"{h}: {v}" for h, v in zip(headers, row_vals) if v.strip())
                    blocks.append(DocumentBlock(
                        block_type="sheet_row",
                        sheet_name=sheet_name,
                        cell_range=f"Row {row_idx}",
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

    def _parse_image(self, file_path: Path) -> ParserResult:
        # If no OCR engine is configured, mark accurately per spec
        return ParserResult(
            source_type="image",
            blocks=[],
            warnings=["Image uploaded. OCR provider not configured; marked 'needs_vision_provider'."]
        )
