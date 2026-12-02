from datetime import timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from config.constants import ROLE_ADMIN
from services import analytics_service as an
from utils import session, ui
from utils.helpers import fmt_duration, utcnow

PERIODS = {"All time": None, "Last 30 days": 30, "Last 90 days": 90, "Last 365 days": 365}


def _chart(fig, key: str, height: int = 340) -> None:
    st.plotly_chart(ui.plotly_layout(fig, height), width="stretch", key=key)


def render() -> None:
    session.require_role(ROLE_ADMIN)
    ui.page_header("Administration dashboard", "System-wide complaint monitoring and analytics")

    period = st.selectbox("Period", list(PERIODS), label_visibility="collapsed")
    df = ui.load(lambda s: an.complaints_frame(s), None)
    if df is None:
        return
    if PERIODS[period]:
        df = df[df["created_at"] >= pd.Timestamp(utcnow() - timedelta(days=PERIODS[period]))]

    k = an.kpis(df)
    ui.kpi_row([("Total complaints", k["total"]), ("Pending", k["pending"], "Not yet in progress", "warn"),
                ("In progress", k["in_progress"]), ("Resolved", k["resolved"], "Resolved or closed", "ok"),
                ("Critical", k["critical"], f"{k['critical_open']} still open", "bad" if k["critical_open"] else "")])
    sla = k["sla_compliance_pct"]
    ui.kpi_row([("Overdue (SLA)", k["overdue"], "Open and past deadline", "bad" if k["overdue"] else "ok"),
                ("SLA compliance", f"{sla:.0f}%" if sla is not None else "-", "Resolved within deadline"),
                ("Avg. resolution time", fmt_duration(k["avg_resolution_hours"]), "Resolved complaints"),
                ("Rejected", k["rejected"])])

    if df.empty:
        ui.empty_state("No complaints in this period yet. Charts appear as soon as complaints are submitted.")
        return

    c1, c2 = st.columns(2)
    with c1:
        fig = px.bar(an.count_by(df, "category"), x="category", y="count", text="count", title="Complaints by category")
        fig.update_layout(xaxis_title=None, yaxis_title=None)
        _chart(fig, "ch_cat")
    with c2:
        fig = px.bar(an.count_by(df, "department"), x="count", y="department", orientation="h", text="count", title="Complaints by department")
        fig.update_layout(yaxis=dict(categoryorder="total ascending", title=None), xaxis_title=None)
        _chart(fig, "ch_dept")
    c3, c4 = st.columns(2)
    with c3:
        sc = an.status_counts(df)
        fig = px.pie(sc[sc["count"] > 0], names="status", values="count", hole=0.5, title="Complaints by status")
        _chart(fig, "ch_status")
    with c4:
        trend = an.monthly_trend(df)
        fig = px.line(trend, x="month", y=["Submitted", "Resolved"], markers=True, title="Monthly complaint trend")
        fig.update_layout(xaxis_title=None, yaxis_title=None, legend_title=None)
        _chart(fig, "ch_trend")
    c5, c6 = st.columns(2)
    with c5:
        fig = px.bar(an.priority_counts(df), x="priority", y="count", text="count", title="Priority distribution")
        fig.update_layout(xaxis_title=None, yaxis_title=None)
        _chart(fig, "ch_prio")
    with c6:
        res = an.avg_resolution_by(df, "category")
        if res.empty:
            st.info("Average resolution time appears once complaints are resolved.")
        else:
            res["days"] = (res["avg_hours"] / 24).round(2)
            fig = px.bar(res, x="category", y="days", text="days", title="Average resolution time (days)")
            fig.update_layout(xaxis_title=None, yaxis_title=None)
            _chart(fig, "ch_res")


render()
