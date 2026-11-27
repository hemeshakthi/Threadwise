import pytest
from pathlib import Path
from src.backend.parsers.document import DocumentParser

def test_markdown_parser(tmp_path):
    md_file = tmp_path / "spec.md"
    md_file.write_text(
        "# Project Overview\n\nCampusCart is a marketplace.\n\n## Tech Stack\n\nDjango and React.\n",
        encoding="utf-8"
    )

    parser = DocumentParser()
    result = parser.parse(md_file)

    assert result.source_type == "markdown"
    assert len(result.blocks) == 2
    assert result.blocks[0].heading == "Project Overview"
    assert "CampusCart is a marketplace" in result.blocks[0].content
    assert result.blocks[1].heading == "Tech Stack"
    assert "Django and React" in result.blocks[1].content

def test_csv_parser(tmp_path):
    csv_file = tmp_path / "tasks.csv"
    csv_file.write_text(
        "Task,Owner,Status\n"
        "Auth,Kabir,Done\n"
        "Payments,Kabir,In Progress\n",
        encoding="utf-8"
    )

    parser = DocumentParser()
    result = parser.parse(csv_file)

    assert result.source_type == "csv"
    assert len(result.blocks) == 2
    assert "Task: Auth" in result.blocks[0].content
    assert "Owner: Kabir" in result.blocks[0].content
    assert result.blocks[0].cell_range == "Row 2"

def test_xlsx_parser(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tasks"
    ws.append(["Feature", "Assignee", "Status"])
    ws.append(["Search", "None", "Open"])
    xlsx_path = tmp_path / "project.xlsx"
    wb.save(xlsx_path)

    parser = DocumentParser()
    result = parser.parse(xlsx_path)

    assert result.source_type == "xlsx"
    assert len(result.blocks) == 1
    assert result.blocks[0].sheet_name == "Tasks"
    assert "Feature: Search" in result.blocks[0].content
    assert "Assignee: None" in result.blocks[0].content

def test_docx_parser(tmp_path):
    import docx
    doc = docx.Document()
    doc.add_heading("Architecture Notes", level=1)
    doc.add_paragraph("We are deploying on Render instead of AWS.")
    docx_path = tmp_path / "notes.docx"
    doc.save(docx_path)

    parser = DocumentParser()
    result = parser.parse(docx_path)

    assert result.source_type == "docx"
    assert len(result.blocks) == 2
    assert result.blocks[0].heading == "Architecture Notes"
    assert "deploying on Render" in result.blocks[1].content

def test_pptx_parser(tmp_path):
    from pptx import Presentation
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    title = slide.shapes.title
    title.text = "CampusCart Final Presentation"
    pptx_path = tmp_path / "presentation.pptx"
    prs.save(pptx_path)

    parser = DocumentParser()
    result = parser.parse(pptx_path)

    assert result.source_type == "pptx"
    assert len(result.blocks) == 1
    assert result.blocks[0].slide_number == 1
    assert "CampusCart Final Presentation" in result.blocks[0].content
