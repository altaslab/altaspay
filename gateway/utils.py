"""
AltaslabPay — QR Code Generator, Printable PDF Statement Builder & Safe Media Upload Helper
"""
import io
import os
import secrets
from pathlib import Path
from typing import Iterable, Tuple

import qrcode
from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_qr_png_bytes(payload: str) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0a1530", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def save_safe_upload(
    uploaded_file,
    subdir: str,
    allowed_exts: Iterable[str],
    max_bytes: int = 5 * 1024 * 1024,
) -> Tuple[bool, str, str]:
    """
    Validates extension & size, saves under settings.MEDIA_ROOT/<subdir>/<random>_<clean_name>.
    Returns (ok, relative_media_path_or_error, file_kind).
    """
    if not uploaded_file:
        return (False, "No file uploaded.", "")

    if uploaded_file.size > max_bytes:
        mb = max_bytes // (1024 * 1024)
        return (False, f"File exceeds maximum allowed size ({mb} MB).", "")

    orig_name = os.path.basename(uploaded_file.name or "file")
    _, ext = os.path.splitext(orig_name.lower())
    allowed = {e.lower() for e in allowed_exts}
    if ext not in allowed:
        return (False, f"Unsupported file format '{ext}'. Allowed: {', '.join(sorted(allowed))}", "")

    safe_stem = "".join(ch for ch in os.path.splitext(orig_name)[0] if ch.isalnum() or ch in ("-", "_"))[:40] or "upload"
    fname = f"{secrets.token_hex(6)}_{safe_stem}{ext}"
    target_dir = Path(settings.MEDIA_ROOT) / subdir
    target_dir.mkdir(parents=True, exist_ok=True)
    full_path = target_dir / fname

    with open(full_path, "wb") as f:
        for chunk in uploaded_file.chunks():
            f.write(chunk)

    kind = "image" if ext in (".jpg", ".jpeg", ".png", ".webp") else ("pdf" if ext == ".pdf" else "file")
    return (True, f"{subdir}/{fname}", kind)


def generate_invoices_pdf_bytes(site_name: str, merchant, invoices) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=26,
        rightMargin=26,
        topMargin=26,
        bottomMargin=26,
    )
    styles = getSampleStyleSheet()
    story = []

    title = Paragraph(
        f"<b>{site_name} — Merchant Reconciliation Statement</b>",
        styles["Title"],
    )
    sub = Paragraph(
        f"Merchant: <b>{merchant.business_name}</b> ({merchant.email}) &nbsp;|&nbsp; Total Rows: <b>{len(invoices)}</b>",
        styles["Normal"],
    )
    story.extend([title, Spacer(1, 6), sub, Spacer(1, 14)])

    rows = [
        [
            "Invoice ID",
            "Order / Link",
            "Brand",
            "Method",
            "Amount (BDT)",
            "TrxID / Proof",
            "Balance Check",
            "Status",
            "Date",
        ]
    ]
    total_paid = 0.0
    for inv in invoices:
        if inv.status == "PAID" and not inv.is_sandbox:
            total_paid += float(inv.amount_bdt)
        rows.append(
            [
                inv.invoice_id + (" [TEST]" if inv.is_sandbox else ""),
                (inv.order_id or inv.product_name or "")[:22],
                (inv.brand.name if inv.brand else "-")[:18],
                (inv.selected_method_code or "-").upper(),
                f"BDT {inv.amount_bdt:.2f}",
                (inv.submitted_proof or "-")[:18],
                (inv.balance_delta_status or "-")[:14],
                inv.status,
                inv.created_at.strftime("%Y-%m-%d %H:%M"),
            ]
        )

    rows.append(["", "", "", "TOTAL VERIFIED:", f"BDT {total_paid:,.2f}", "", "", "", ""])

    tbl = Table(rows, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b193d")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#f5f8ff")]),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#e2e8f0")),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(tbl)
    doc.build(story)
    return buf.getvalue()
