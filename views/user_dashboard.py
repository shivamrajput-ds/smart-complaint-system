import plotly.express as px
import streamlit as st

from config.constants import ROLE_USER
from services import analytics_service as an, complaint_service as cs
from utils import session, ui
from utils.components import complaints_table


def render() -> None:
    user = session.require_role(ROLE_USER)
    ui.page_header(f"Welcome, {user.full_name.split()[0]}", "Your complaint overview")

    df = ui.load(lambda s: an.complaints_frame(s, user_id=user.id), None)
    if df is None:
        return
    k = an.kpis(df)
    ui.kpi_row([("Total complaints", k["total"], "All submitted"), ("Pending", k["pending"], "Awaiting action", "warn"),
                ("In progress", k["in_progress"], "Being worked on"), ("Resolved", k["resolved"], "Resolved or closed", "ok")])

    if df.empty:
        ui.empty_state("You have not submitted any complaints yet. Use 'Submit Complaint' in the sidebar to get started.")
        return

    left, right = st.columns([1.7, 1])
    with left:
        st.subheader("Recent complaints")
        rows = ui.load(lambda s: cs.list_complaints(s, user, sort="newest", limit=6), [])
        complaints_table(rows, key="ud")
    with right:
        st.subheader("By status")
        counts = an.status_counts(df)
        counts = counts[counts["count"] > 0]
        fig = px.bar(counts, x="count", y="status", orientation="h", text="count")
        fig.update_layout(yaxis=dict(categoryorder="total ascending", title=None), xaxis_title=None, showlegend=False)
        st.plotly_chart(ui.plotly_layout(fig, 300), width="stretch")


render()
