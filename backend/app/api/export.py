"""CSV + PDF export of transactions and a summary report."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Transaction
from app.schemas import Month
from app.services.dashboard import build_summary
from app.services.ledger import TRANSFERS
from app.services.timeutil import month_key

router = APIRouter(prefix="/api/export", tags=["export"])

_COLUMNS = [
    "date", "merchant", "category", "direction",
    "amount", "currency", "amount_myr", "source", "counted", "confidence", "parser",
]


def _cell(text: str) -> str:
    """Merchant names come from emails. A leading = + - @ would run as a formula
    when the CSV is opened in Excel, so neutralize it."""
    return "'" + text if text[:1] in "=+-@\t\r" else text


def _all_transactions(db: Session) -> list[Transaction]:
    return list(
        db.execute(select(Transaction).order_by(Transaction.txn_date.desc().nullslast()))
        .scalars()
        .all()
    )


@router.get("/transactions.csv")
def export_csv(db: Session = Depends(get_db)):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(_COLUMNS)
    for t in _all_transactions(db):
        writer.writerow(
            [
                t.txn_date.date().isoformat() if t.txn_date else "",
                _cell(t.merchant or t.merchant_raw or ""),
                t.category or "",
                t.direction,
                f"{t.amount}",
                t.currency,
                f"{t.amount_base}" if t.amount_base is not None else "",
                t.source,
                "no" if t.duplicate_of_id or t.category == TRANSFERS else "yes",
                t.confidence,
                t.parser or "",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=expenses.csv"},
    )


@router.get("/summary.pdf")
def export_pdf(month: Month = None, db: Session = Depends(get_db)):
    # Imported lazily so the rest of the app doesn't need reportlab at import time.
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    summary = build_summary(db, month)
    accent = colors.HexColor("#16a34a")
    grey = colors.HexColor("#64748b")
    styles = getSampleStyleSheet()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title="Expenses Summary",
                            leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm)
    flow = []

    flow.append(Paragraph("Expenses — Summary", styles["Title"]))
    flow.append(
        Paragraph(
            f"Month {summary['month']} · base {summary['base_currency']} · "
            f"generated {datetime.now(timezone.utc).date().isoformat()}",
            styles["Normal"],
        )
    )
    flow.append(Spacer(1, 8 * mm))

    base = summary["base_currency"]
    spend = summary["spend_base"]
    income = summary["income_base"]
    net = f"{Decimal(income) - Decimal(spend):.2f}"
    kpi = Table(
        [["Spent this month", "Income this month", "Net"],
         [f"{base} {spend}", f"{base} {income}", f"{base} {net}"]],
        colWidths=[55 * mm] * 3,
    )
    kpi.setStyle(
        TableStyle(
            [
                ("TEXTCOLOR", (0, 0), (-1, 0), grey),
                ("FONTSIZE", (0, 0), (-1, 0), 9),
                ("FONTSIZE", (0, 1), (-1, 1), 13),
                ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 4),
            ]
        )
    )
    flow.append(kpi)
    flow.append(Spacer(1, 8 * mm))

    flow.append(Paragraph("Spend by category", styles["Heading3"]))
    cat_rows = [["Category", f"Amount ({base})"]] + [
        [c["category"], c["total"]] for c in summary["by_category"]
    ]
    if len(cat_rows) == 1:
        cat_rows.append(["—", "0"])
    cat_table = Table(cat_rows, colWidths=[90 * mm, 40 * mm])
    cat_table.setStyle(_table_style(accent))
    flow.append(cat_table)
    flow.append(Spacer(1, 8 * mm))

    flow.append(Paragraph("Transactions", styles["Heading3"]))
    txns = [
        t for t in _all_transactions(db)
        if t.txn_date and month_key(t.txn_date) == summary["month"] and not t.duplicate_of_id
    ]
    rows = [["Date", "Merchant", "Category", f"Amount", "Cur", f"≈{base}"]]
    for t in txns:
        rows.append(
            [
                t.txn_date.date().isoformat() if t.txn_date else "",
                (t.merchant or t.merchant_raw or "")[:28],
                t.category or "",
                f"{'-' if t.direction == 'debit' else '+'}{t.amount}",
                t.currency,
                f"{t.amount_base}" if t.amount_base is not None else "—",
            ]
        )
    txn_table = Table(rows, colWidths=[22 * mm, 48 * mm, 30 * mm, 26 * mm, 12 * mm, 24 * mm])
    txn_table.setStyle(_table_style(accent, small=True))
    flow.append(txn_table)

    doc.build(flow)
    buf.seek(0)
    return Response(
        content=buf.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=expenses-summary.pdf"},
    )


def _table_style(accent, small: bool = False):
    from reportlab.lib import colors
    from reportlab.platypus import TableStyle

    return TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), accent),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 7 if small else 9),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f6f8fa")]),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0")),
            ("ALIGN", (-1, 0), (-1, -1), "RIGHT"),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]
    )
