"""PDF (ReportLab) report generation service."""
from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


DISCLAIMER = (
    "Source: Real NASA IMS Bearing Dataset (NSF I/UCR Center for Intelligent Maintenance Systems / Rexnord Corp.). "
    "Fields unavailable in NASA IMS (temperature, dynamic load, tachometer RPM, continuous operating hours, "
    "exact failure onset timestamps, and historical maintenance logs) are recorded as NULL / N/A and never fabricated. "
    "Anomaly scores indicate unusual vibration behavior, not guaranteed failure probabilities. This system does not prevent 100% of failures."
)


def build_pdf_bytes(
    title: str,
    columns: list[tuple[str, str]],
    rows: list[dict[str, Any]],
    summary_lines: list[tuple[str, Any]] | None = None,
) -> io.BytesIO:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=0.45 * inch,
        rightMargin=0.45 * inch,
        topMargin=0.45 * inch,
        bottomMargin=0.45 * inch,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "Meta",
        parent=styles["Normal"],
        fontSize=7.8,
        textColor=colors.HexColor("#475569"),
        spaceAfter=8,
    )
    cell_style = ParagraphStyle(
        "Cell",
        parent=styles["Normal"],
        fontSize=7.2,
        leading=9.0,
        textColor=colors.HexColor("#0F172A"),
    )
    header_style = ParagraphStyle(
        "HeaderCell",
        parent=styles["Normal"],
        fontSize=7.6,
        leading=9.5,
        textColor=colors.white,
    )

    elements = [
        Paragraph(f"Workshop Machine Failure Forecaster (ML-10) — {title}", title_style),
        Paragraph(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}<br/>{DISCLAIMER}", meta_style),
    ]

    if summary_lines:
        sum_data = [[Paragraph(f"<b>{k}</b>", cell_style), Paragraph(str(v) if v is not None else "N/A", cell_style)] for k, v in summary_lines]
        st = Table(sum_data, colWidths=[2.3 * inch, 7.6 * inch])
        st.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EEF2FF")),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        elements.append(st)
        elements.append(Spacer(1, 10))

    table_data = [[Paragraph(f"<b>{hdr}</b>", header_style) for _, hdr in columns]]
    for r in rows[:250]:
        line = []
        for key, _ in columns:
            val = r.get(key)
            if val is None or val == "":
                txt = "N/A"
            elif isinstance(val, float):
                txt = f"{val:.4f}" if abs(val) < 1 else f"{val:.2f}"
            else:
                txt = str(val)[:95]
            line.append(Paragraph(txt.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), cell_style))
        table_data.append(line)

    if len(table_data) == 1:
        table_data.append([Paragraph("No records matched the selected filters.", cell_style)] + [""] * (len(columns) - 1))

    total_w = landscape(A4)[0] - 0.9 * inch
    col_w = total_w / max(len(columns), 1)
    tbl = Table(table_data, colWidths=[col_w] * len(columns), repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3B0764")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elements.append(tbl)
    doc.build(elements)
    buf.seek(0)
    return buf
