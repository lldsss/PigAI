import csv
import json
import re
from functools import lru_cache
from io import BytesIO, StringIO
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from pydantic import BaseModel, ConfigDict
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from xlsxwriter import Workbook
from xlsxwriter.worksheet import Worksheet

FORMATS = ("txt", "md", "json", "csv", "xlsx", "docx", "pdf")
TABLE_FORMATS = {"csv", "xlsx"}
DEFAULT_FONTS = (
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    Path("C:/Windows/Fonts/arial.ttf"),
)
INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


class ArtifactError(ValueError):
    """An artifact could not be created. The message is safe to show in chat."""


class TextFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str
    content: str


Cell = str | int | float | bool | None


class TableFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str
    headers: list[str]
    rows: list[list[Cell]]


def artifact_name(name: str, extension: str) -> str:
    stem = name.strip().replace("\\", "/").rsplit("/", 1)[-1]
    stem = re.sub(r"\.[A-Za-z0-9]{1,8}$", "", stem)
    stem = re.sub(r"[^\w -]", "_", stem).strip("_ -")[:64]
    return f"{stem or 'pigai'}.{extension}"


def resolve_pdf_font(configured: Path | None) -> Path:
    candidates = (configured,) if configured is not None else DEFAULT_FONTS
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise ArtifactError("Для PDF администратору нужно указать путь к TTF-шрифту в PDF_FONT_PATH.")


@lru_cache(maxsize=1)
def register_pdf_font(font: Path) -> str:
    name = "PigAI Unicode"
    pdfmetrics.registerFont(TTFont(name, str(font)))
    return name


def csv_cell(value: Cell) -> Cell:
    if isinstance(value, str) and (
        value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n"))
    ):
        return "'" + value
    return value


def render_table(table: TableFile, extension: str) -> bytes:
    if not table.headers or any(len(row) != len(table.headers) for row in table.rows):
        raise ArtifactError("Не удалось собрать таблицу. Попробуйте уточнить столбцы в запросе.")
    rows = [table.headers, *table.rows]
    if extension == "csv":
        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerows([csv_cell(cell) for cell in row] for row in rows)
        return output.getvalue().encode("utf-8-sig")

    output = BytesIO()
    with Workbook(output, {"in_memory": True}) as book:
        sheet = book.add_worksheet("Данные")
        sheet.add_write_handler(str, Worksheet.write_string)
        heading = book.add_format({"bold": True})
        for index, row in enumerate(rows):
            sheet.write_row(index, 0, row, heading if index == 0 else None)
        sheet.freeze_panes(1, 0)
    return output.getvalue()


def render_text(content: str, extension: str, pdf_font: Path | None) -> bytes:
    if extension == "json":
        try:
            parsed = json.loads(content)
            content = json.dumps(parsed, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        except ValueError:
            raise ArtifactError("Модель вернула некорректный JSON. Попробуйте уточнить структуру.") from None
    if extension in {"txt", "md", "json"}:
        return content.encode("utf-8")

    lines = INVALID_XML.sub("", content).splitlines()
    output = BytesIO()
    if extension == "docx":
        document = Document()
        for line in lines:
            document.add_paragraph(line)
        document.save(output)
    else:
        font_name = register_pdf_font(resolve_pdf_font(pdf_font))
        body = ParagraphStyle("Body", fontName=font_name, fontSize=11, leading=16)
        story = [Paragraph(escape(line), body) if line.strip() else Spacer(1, 8) for line in lines]
        SimpleDocTemplate(output, pagesize=A4).build(story)
    return output.getvalue()
