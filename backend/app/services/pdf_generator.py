from __future__ import annotations

from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def build_pdf(title: str, report_markdown: str) -> bytes:
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
    )

    styles = getSampleStyleSheet()
    title_style = styles["Heading1"]
    heading_style = styles["Heading2"]
    body_style = ParagraphStyle(
        "Body",
        parent=styles["BodyText"],
        leading=16,
        spaceAfter=8,
    )

    story = [Paragraph(title, title_style), Spacer(1, 14)]

    for raw_line in report_markdown.splitlines():
        line = raw_line.strip()
        if not line:
            story.append(Spacer(1, 6))
            continue

        text = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        if text.startswith("# "):
            story.append(Paragraph(text[2:], heading_style))
            continue
        if text.startswith("## "):
            story.append(Paragraph(text[3:], heading_style))
            continue
        if text.startswith("- "):
            story.append(Paragraph(f"• {text[2:]}", body_style))
            continue

        story.append(Paragraph(text, body_style))

    document.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
