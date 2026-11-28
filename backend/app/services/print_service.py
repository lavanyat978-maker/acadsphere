"""Controlled printable PDF generation.

The PDF is produced entirely in memory and streamed to the HOD. No plaintext
file is written to disk or object storage.
"""
from __future__ import annotations

import io
from datetime import datetime
from html import escape
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

_REPLACEMENTS = {
    "\u2014": "-", "\u2013": "-", "\u2018": "'", "\u2019": "'",
    "\u201c": '"', "\u201d": '"', "\u2026": "...", "\u00a0": " ",
    "\u2192": "->", "\u2265": ">=", "\u2264": "<=", "\u00d7": "x",
}


def _safe(text: str) -> str:
    for source, target in _REPLACEMENTS.items():
        text = text.replace(source, target)
    return escape(text or "")


def _fmt_date(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.strftime("%d %B %Y, %H:%M UTC")
    except Exception:  # noqa: BLE001
        return value


def _question_table(rows: list[list[Any]], page_width: float) -> Table:
    return Table(
        rows,
        colWidths=[10 * mm, page_width - 10 * mm - 16 * mm, 16 * mm],
        style=TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        ),
    )


def render_paper_pdf(payload: dict[str, Any], label: str = "") -> bytes:
    buffer = io.BytesIO()
    exam = payload.get("exam", {})
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"{exam.get('subject', '')} - {exam.get('exam_type', '')}",
        author=payload.get("institution", "Praxis Institute of Technology"),
        subject="Confidential examination paper",
    )
    base = getSampleStyleSheet()
    styles = {
        "institution": ParagraphStyle(
            "institution", parent=base["Title"], fontSize=16, leading=20, alignment=TA_CENTER,
            textColor=colors.HexColor("#1b2a41"),
        ),
        "meta": ParagraphStyle(
            "meta", parent=base["Normal"], fontSize=9.5, leading=13, alignment=TA_CENTER,
            textColor=colors.HexColor("#4a5568"),
        ),
        "section": ParagraphStyle(
            "section", parent=base["Heading2"], fontSize=11.5, leading=15, spaceBefore=10,
            spaceAfter=3, textColor=colors.HexColor("#1b2a41"),
        ),
        "instruction": ParagraphStyle(
            "instruction", parent=base["Normal"], fontSize=8.8, leading=12, textColor=colors.HexColor("#5b6577"),
        ),
        "question": ParagraphStyle(
            "question", parent=base["Normal"], fontSize=10.2, leading=14.5, alignment=TA_JUSTIFY,
        ),
        "mark": ParagraphStyle(
            "mark", parent=base["Normal"], fontSize=9, leading=12, alignment=TA_RIGHT,
            textColor=colors.HexColor("#334155"),
        ),
        "small": ParagraphStyle("small", parent=base["Normal"], fontSize=8.4, leading=11),
    }

    black = colors.black
    styles["college"] = ParagraphStyle(
        "college", parent=base["Title"], fontName="Times-Bold", fontSize=17, leading=21,
        alignment=TA_CENTER, textColor=black, spaceAfter=0,
    )
    styles["dept"] = ParagraphStyle(
        "dept", parent=base["Normal"], fontName="Times-Bold", fontSize=12, leading=15,
        alignment=TA_CENTER, textColor=black,
    )
    styles["examline"] = ParagraphStyle(
        "examline", parent=base["Normal"], fontName="Times-Bold", fontSize=11.5, leading=15,
        alignment=TA_CENTER, textColor=black,
    )
    styles["cell"] = ParagraphStyle(
        "cell", parent=base["Normal"], fontName="Times-Roman", fontSize=10.5, leading=14, textColor=black,
    )
    styles["sec_title"] = ParagraphStyle(
        "sec_title", parent=base["Normal"], fontName="Times-Bold", fontSize=12, leading=16,
        alignment=TA_CENTER, textColor=black, spaceBefore=10,
    )
    styles["sec_sub"] = ParagraphStyle(
        "sec_sub", parent=base["Normal"], fontName="Times-Italic", fontSize=10.5, leading=14,
        alignment=TA_CENTER, textColor=black, spaceAfter=4,
    )
    styles["q"] = ParagraphStyle(
        "q", parent=base["Normal"], fontName="Times-Roman", fontSize=11.5, leading=16, alignment=TA_JUSTIFY,
        textColor=black,
    )
    styles["q_mark"] = ParagraphStyle(
        "q_mark", parent=base["Normal"], fontName="Times-Roman", fontSize=11, leading=16, alignment=TA_RIGHT,
        textColor=black,
    )
    styles["gen_instr"] = ParagraphStyle(
        "gen_instr", parent=base["Normal"], fontName="Times-Roman", fontSize=10.5, leading=14, textColor=black,
    )

    def _duration(minutes: Any) -> str:
        try:
            total = int(minutes)
        except (TypeError, ValueError):
            return str(minutes or "")
        hours, rest = divmod(total, 60)
        if rest == 0:
            return f"{hours} Hour{'s' if hours != 1 else ''}"
        if hours == 0:
            return f"{rest} Minutes"
        return f"{hours} Hour{'s' if hours != 1 else ''} {rest} Minutes"

    def _date_only(value: str) -> str:
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%d-%m-%Y")
        except Exception:  # noqa: BLE001
            return str(value or "")

    page_width = A4[0] - 38 * mm
    story: list[Any] = []

    # --- Letterhead -----------------------------------------------------
    story.append(Paragraph(_safe((payload.get("institution") or "").upper()), styles["college"]))
    department = exam.get("department") or ""
    if department:
        story.append(Paragraph(_safe(f"Department of {department}"), styles["dept"]))
    story.append(Spacer(1, 4))
    story.append(HRFlowable(width="100%", thickness=1.4, color=black, spaceAfter=1))
    story.append(HRFlowable(width="100%", thickness=0.5, color=black, spaceAfter=6))
    story.append(Paragraph(_safe((exam.get("exam_type") or "Examination").upper()), styles["examline"]))
    story.append(Spacer(1, 6))

    # --- Paper details box ---------------------------------------------
    def cell(label_text: str, value: str) -> Paragraph:
        return Paragraph(f"<b>{_safe(label_text)}</b> : {_safe(value)}", styles["cell"])

    subject_name = exam.get("subject", "")
    code = exam.get("subject_code", "")
    details = Table(
        [
            [cell("Course Code", code), cell("Date", _date_only(exam.get("exam_date", "")))],
            [cell("Course Title", subject_name), cell("Time", _duration(exam.get("duration_minutes", "")))],
            [cell("Register No.", "_______________________"), cell("Max. Marks", str(exam.get("total_marks", "")))],
        ],
        colWidths=[page_width * 0.58, page_width * 0.42],
    )
    details.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.9, black),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, black),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(details)
    story.append(Spacer(1, 8))

    # --- General instructions -------------------------------------------
    story.append(Paragraph("<b><u>Instructions to candidates:</u></b>", styles["gen_instr"]))
    instruction_lines = [
        line.strip().lstrip("-").strip()
        for line in (exam.get("instructions") or "").split("\n")
        if line.strip()
    ] or ["Answer all questions."]
    instruction_lines += [
        "Write your Register Number in the space provided and on the answer booklet.",
        "Figures to the right indicate full marks. Use of mobile phones is not permitted.",
    ]
    for number, line in enumerate(instruction_lines, start=1):
        story.append(Paragraph(_safe(f"{number}. {line}"), styles["gen_instr"]))
    story.append(Spacer(1, 4))

    # --- Sections and questions -----------------------------------------
    counter = 0
    for section in payload.get("sections", []):
        questions = section.get("questions", [])
        per = section.get("marks_per_question", 0)
        count = len(questions)
        title = str(section.get("label", "")).upper().replace("SECTION ", "SECTION - ")
        header: list[Any] = [
            HRFlowable(width="100%", thickness=0.6, color=black, spaceBefore=4, spaceAfter=0),
            Paragraph(_safe(title), styles["sec_title"]),
            Paragraph(
                _safe(f"Answer ALL the questions  ({count} x {per} = {count * int(per or 0)} Marks)"),
                styles["sec_sub"],
            ),
        ]
        rows = []
        for question in questions:
            counter += 1
            rows.append(
                [
                    Paragraph(_safe(f"{question.get('number', counter)}."), styles["q"]),
                    Paragraph(_safe(question.get("question_text", "")), styles["q"]),
                    Paragraph(_safe(f"[{question.get('marks', 0)}]"), styles["q_mark"]),
                ]
            )
        story.append(KeepTogether(header + ([_question_table(rows, page_width)] if len(rows) <= 2 else [])))
        if len(rows) > 2:
            story.append(_question_table(rows, page_width))
        story.append(Spacer(1, 6))

    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            _safe("*** END OF QUESTION PAPER ***"),
            ParagraphStyle("end", parent=styles["examline"], fontSize=10.5),
        )
    )

    story.append(PageBreak())
    story.append(Paragraph("Marking Scheme (Internal - HOD copy)", styles["section"]))
    story.append(
        Paragraph(
            "This appendix is a controlled marking reference. Collect and shred after evaluation.",
            styles["instruction"],
        )
    )
    story.append(Spacer(1, 6))
    for section in payload.get("sections", []):
        story.append(Paragraph(_safe(section.get("label", "")), styles["instruction"]))
        for question in section.get("questions", []):
            story.append(
                Paragraph(
                    _safe(
                        f"Q{question.get('number', '')} ({question.get('marks', 0)} marks): "
                        f"{question.get('expected_answer', 'Marking guidance unavailable.')}"
                    ),
                    styles["small"],
                )
            )
            story.append(Spacer(1, 3))

    def footer(canvas, doc_obj):  # pragma: no cover - rendering callback
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#94a3b8"))
        canvas.drawString(
            20 * mm, 10 * mm, f"Praxis - {label}" if label else "Praxis Secure Assessment Platform - controlled copy"
        )
        canvas.drawRightString(190 * mm, 10 * mm, f"Page {doc_obj.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    pdf = buffer.getvalue()
    buffer.close()
    return pdf


def stamp_uploaded_pdf(pdf_bytes: bytes, label: str) -> bytes:
    """Overlay a controlled-copy footer on every page of an uploaded paper.

    The stamp identifies which of the capped copies a printout is, so a leaked
    sheet can be traced back to one audited print.
    """
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas as pdf_canvas

    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    total = len(reader.pages)
    for index, page in enumerate(reader.pages, start=1):
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        overlay_buffer = io.BytesIO()
        overlay = pdf_canvas.Canvas(overlay_buffer, pagesize=(width, height))
        overlay.setFont("Helvetica", 7)
        overlay.setFillColor(colors.HexColor("#64748b"))
        overlay.drawString(12 * mm, 6 * mm, f"Praxis - {label}")
        overlay.drawRightString(width - 12 * mm, 6 * mm, f"Page {index} of {total}")
        overlay.save()
        overlay_page = PdfReader(io.BytesIO(overlay_buffer.getvalue())).pages[0]
        page.merge_page(overlay_page)
        writer.add_page(page)
    writer.add_metadata({"/Producer": "Praxis controlled print"})
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()
