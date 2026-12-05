"""Reports & downloads page: builds a report, previews it and offers CSV, Excel and PDF."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import cast

import pandas as pd
import streamlit as st

import bess
import ppc
import reports
import solar_data as sd
from solar_ui import section

REPORT_TYPES = ["Daily operations", "Monthly performance", "Executive summary", "Maintenance & assets", "PPC & BESS"]


def _bess_rows(scope: list[str], day: date) -> pd.DataFrame:
    rows = []
    for name in scope:
        a = bess.analytics(name, day)
        rows.append({
            "Plant": name,
            "Usable (MWh)": a["usable_mwh"],
            "Charged (MWh)": a["energy_charged_mwh"],
            "Discharged (MWh)": a["energy_discharged_mwh"],
            "Equivalent cycles": a["equivalent_cycles"],
            "Peak shaved (MW)": a["peak_shaved_mw"],
            "Arbitrage (PHP)": a["arbitrage_php"],
            "RTE (%)": a["rte_pct"],
        })
    return pd.DataFrame(rows)


def _ppc_rows(scope: list[str], day: date) -> pd.DataFrame:
    rows = []
    for name in scope:
        df = ppc.intraday(name, day)
        rows.append({
            "Plant": name,
            "Deadband compliance (%)": round(float(ppc.deadband_compliance(df, name)), 1),
            "Peak output (MW)": round(float(df["Actual (MW)"].max()), 2),
            "Energy (MWh)": round(float(df["Actual (MW)"].sum() * ppc.STEP_MIN / 60), 1),
        })
    return pd.DataFrame(rows)


def _alarms(scope: list[str], now: datetime) -> pd.DataFrame:
    base = sd.alarms_snapshot(now)
    extra = pd.DataFrame([a for name in scope for a in bess.bess_alarms(name, now)], columns=base.columns)
    combined = pd.concat([base, extra], ignore_index=True)
    return combined[combined["Site"].isin(scope)].reset_index(drop=True)


def _daily(scope, all_hist, snapshot, now, day) -> dict:
    snap = snapshot[snapshot["Site"].isin(scope)]
    hist = all_hist[all_hist["Site"].isin(scope)]
    return reports.daily_operations(snap, hist, _bess_rows(scope, day), _ppc_rows(scope, day),
                                    _alarms(scope, now), day)


def _monthly(scope, all_hist, month: str) -> dict:
    sub = all_hist[(all_hist["Site"].isin(scope)) & (all_hist["Date"].dt.to_period("M").astype(str) == month)]
    return reports.period_report(sub, f"Plant performance · {month}")


def _executive(scope, all_hist, today: date) -> dict:
    sub = all_hist[(all_hist["Site"].isin(scope)) & (all_hist["Date"].dt.date >= today - timedelta(days=29))]
    sections = reports.period_report(sub, "Plant performance · last 30 days")
    fin = sd.financials(scope, sub)
    sections["Financials (annualised)"] = pd.DataFrame([{
        k: (round(v, 2) if isinstance(v, float) else v) for k, v in fin.items()
    }])
    return sections


def _maintenance(scope, now: datetime, today: date) -> dict:
    sched = sd.maintenance_schedule(today)
    health = sd.asset_health()
    return {
        "Maintenance schedule": sched[sched["Site"].isin(scope)],
        "Asset health": health[health["Site"].isin(scope)],
        "Active alarms": _alarms(scope, now),
    }


def _ppc_bess(scope, day: date) -> dict:
    return {"PPC tracking": _ppc_rows(scope, day), "BESS analytics": _bess_rows(scope, day)}


def render(scope: list[str], all_hist: pd.DataFrame, snapshot: pd.DataFrame, now: datetime, today: date) -> None:
    st.markdown(
        "<div class='eyebrow'>Reporting</div>"
        "<div class='hero'>Reports & downloads</div>"
        "<div class='muted'>Build a report for the selected plants, preview it, then download as CSV, "
        "Excel or PDF. Scheduled delivery is not built in; run the export from a scheduler if needed.</div>",
        unsafe_allow_html=True,
    )
    st.write("")

    section("Report builder")
    c1, c2 = st.columns([1.4, 1])
    report_type = c1.selectbox("Report", REPORT_TYPES, key="rpt_type")
    day = today - timedelta(days=1)
    month = None
    if report_type in ("Daily operations", "PPC & BESS"):
        picked = c2.date_input("Report date", value=day, min_value=today - timedelta(days=364),
                               max_value=today, key="rpt_day")
        day = picked if isinstance(picked, date) else day
    elif report_type == "Monthly performance":
        months = sorted(all_hist["Date"].dt.to_period("M").astype(str).unique(), reverse=True)
        month = c2.selectbox("Month", months, key="rpt_month")
    else:
        c2.markdown("<div class='muted'>Covers the last 30 days for the selected plants.</div>",
                    unsafe_allow_html=True)

    if report_type == "Daily operations":
        title = f"Daily operations report · {day:%d %b %Y}"
        sections = _daily(scope, all_hist, snapshot, now, day)
    elif report_type == "Monthly performance":
        title = f"Monthly performance report · {month}"
        sections = _monthly(scope, all_hist, month or "")
    elif report_type == "Executive summary":
        title = f"Executive summary · {today - timedelta(days=29):%d %b} – {today:%d %b %Y}"
        sections = _executive(scope, all_hist, today)
    elif report_type == "Maintenance & assets":
        title = f"Maintenance & asset report · {today:%d %b %Y}"
        sections = _maintenance(scope, now, today)
    else:
        title = f"PPC & BESS report · {day:%d %b %Y}"
        sections = _ppc_bess(scope, day)

    subtitle = f"Generated {now:%d %b %Y %H:%M} PHT · plants: {', '.join(scope)} · simulated data"
    st.markdown(f"**{title}**")
    for name, df in sections.items():
        st.markdown(f"<div class='sec'>{name}</div>", unsafe_allow_html=True)
        if df is None or df.empty:
            st.caption("No data for this section.")
        else:
            st.dataframe(df, width="stretch", hide_index=True)

    section("Downloads")
    stem = re.sub(r"[^a-z0-9]+", "_", report_type.lower()).strip("_") + f"_{reports.stamp()}"
    d1, d2, d3 = st.columns(3)
    with d1:
        pick = cast(str, st.selectbox("CSV table", list(sections), key="rpt_csv_pick"))
        slug = re.sub(r"[^a-z0-9]+", "_", pick.lower()).strip("_")
        st.download_button("Download CSV", data=reports.to_csv_bytes(sections[pick]),
                           file_name=f"{stem}_{slug}.csv", mime="text/csv", key="dl_csv")
    with d2:
        st.write("")
        st.download_button("Download Excel (.xlsx)", data=reports.to_excel_bytes(sections),
                           file_name=f"{stem}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           key="dl_xlsx")
    with d3:
        st.write("")
        st.download_button("Download PDF", data=reports.to_pdf_bytes(title, subtitle, sections),
                           file_name=f"{stem}.pdf", mime="application/pdf", key="dl_pdf")
