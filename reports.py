"""Report assembly and export (CSV, Excel, PDF).

Each report is a dict of named DataFrames (sheets / sections), so the same content
feeds the on-screen preview and all three download formats.
"""

from __future__ import annotations

from datetime import date, datetime
from io import BytesIO

import pandas as pd


def daily_operations(snapshot: pd.DataFrame, hist: pd.DataFrame, bess_rows: pd.DataFrame,
                     ppc_rows: pd.DataFrame, alarms: pd.DataFrame, day: date) -> dict:
    gen = hist[hist["Date"].dt.date == day]
    gen_view = gen[["Site", "Yield (MWh)", "Target (MWh)", "PR (%)", "Availability (%)",
                    "Specific yield (kWh/kWp)", "CO₂ avoided (t)"]].copy()
    gen_view["Vs target (%)"] = (gen_view["Yield (MWh)"] / gen_view["Target (MWh)"] * 100).round(1)
    summary = snapshot[["Site", "Status", "Output (MW)", "Availability (%)", "Weather", "Temp (°C)"]].copy()
    return {
        "Summary": summary,
        "Generation": gen_view,
        "BESS": bess_rows,
        "PPC": ppc_rows,
        "Alarms": alarms if not alarms.empty else pd.DataFrame(columns=["Site", "Severity", "Category", "Message"]),
    }


def period_report(hist: pd.DataFrame, title: str) -> dict:
    by_site = hist.groupby("Site").agg(
        yield_mwh=("Yield (MWh)", "sum"), target=("Target (MWh)", "sum"), pr=("PR (%)", "mean"),
        avail=("Availability (%)", "mean"), co2=("CO₂ avoided (t)", "sum"),
    ).reset_index()
    by_site["Vs target (%)"] = (by_site["yield_mwh"] / by_site["target"] * 100).round(1)
    by_site = by_site.rename(columns={
        "yield_mwh": "Generated (MWh)", "target": "Target (MWh)", "pr": "PR (%)",
        "avail": "Availability (%)", "co2": "CO₂ avoided (t)",
    }).round(2)
    monthly = hist.assign(Month=hist["Date"].dt.to_period("M").astype(str)).groupby(
        ["Month", "Site"], as_index=False)["Yield (MWh)"].sum().round(1)
    return {title: by_site, "Monthly production": monthly}


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8-sig")


def to_excel_bytes(sheets: dict[str, pd.DataFrame]) -> bytes:
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for name, df in sheets.items():
            safe = str(name)[:31]
            df.to_excel(writer, sheet_name=safe, index=False)
            ws = writer.sheets[safe]
            for col_idx, col in enumerate(df.columns, start=1):
                width = min(45, max(12, len(str(col)) + 2))
                ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = width
    return buf.getvalue()


def to_pdf_bytes(title: str, subtitle: str, sections: dict[str, pd.DataFrame], max_rows: int = 40) -> bytes:
    # Imported here so the app still starts when reportlab is not installed.
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    story = [Paragraph(title, styles["Title"]), Paragraph(subtitle, styles["Normal"]), Spacer(1, 12)]
    for name, df in sections.items():
        story.append(Paragraph(name, styles["Heading2"]))
        if df is None or df.empty:
            story.append(Paragraph("No data for this section.", styles["Normal"]))
            story.append(Spacer(1, 8))
            continue
        view = df.head(max_rows)
        data = [[str(c) for c in view.columns]] + [
            [("" if pd.isna(v) else (f"{v:,.2f}" if isinstance(v, float) else str(v))) for v in row]
            for row in view.itertuples(index=False)
        ]
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#14532d")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#94a3b8")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")]),
        ]))
        story.append(table)
        if len(df) > max_rows:
            story.append(Paragraph(f"Showing first {max_rows} of {len(df)} rows.", styles["Italic"]))
        story.append(Spacer(1, 10))
    story.append(Paragraph("Simulated telemetry and assumptions. Not for regulatory filing.", styles["Italic"]))
    doc.build(story)
    return buf.getvalue()


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M")
