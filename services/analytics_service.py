"""Dashboard analytics built from a single pandas DataFrame of complaints."""
from __future__ import annotations

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from config.constants import (
    OPEN_STATUSES, PENDING_STATUSES, PRIORITIES, RESOLVED_STATUSES, S_IN_PROGRESS, S_REJECTED, STATUSES,
)
from database.models import Complaint, ComplaintAssignment, Department
from utils.helpers import utcnow

COLUMNS = ["id", "code", "title", "category", "department", "priority", "status",
           "created_at", "resolved_at", "due_at"]


def complaints_frame(session: Session, *, user_id: int | None = None, staff_id: int | None = None) -> pd.DataFrame:
    Asg = aliased(ComplaintAssignment)
    q = (select(Complaint.id, Complaint.complaint_code, Complaint.title, Complaint.category,
                Department.name, Complaint.priority, Complaint.status, Complaint.created_at,
                Complaint.resolved_at, Complaint.due_at)
         .outerjoin(Department, Department.id == Complaint.department_id))
    if user_id is not None:
        q = q.where(Complaint.user_id == user_id)
    if staff_id is not None:
        q = q.join(Asg, (Asg.complaint_id == Complaint.id) & (Asg.is_active == True)).where(Asg.staff_id == staff_id)  # noqa: E712
    df = pd.DataFrame(session.execute(q).all(), columns=COLUMNS)
    df["department"] = df["department"].fillna("Unassigned")
    for col in ("created_at", "resolved_at", "due_at"):
        df[col] = pd.to_datetime(df[col])
    df["is_open"] = df["status"].isin(OPEN_STATUSES)
    df["is_overdue"] = df["is_open"] & (df["due_at"] < pd.Timestamp(utcnow()))
    df["resolution_hours"] = (df["resolved_at"] - df["created_at"]).dt.total_seconds() / 3600
    return df


def kpis(df: pd.DataFrame) -> dict:
    resolved = df[df["status"].isin(RESOLVED_STATUSES)]
    with_sla = resolved.dropna(subset=["resolved_at", "due_at"])
    sla_pct = float((with_sla["resolved_at"] <= with_sla["due_at"]).mean() * 100) if len(with_sla) else None
    avg = resolved["resolution_hours"].mean() if len(resolved) else None
    return {
        "total": int(len(df)),
        "pending": int(df["status"].isin(PENDING_STATUSES).sum()),
        "in_progress": int((df["status"] == S_IN_PROGRESS).sum()),
        "resolved": int(len(resolved)),
        "rejected": int((df["status"] == S_REJECTED).sum()),
        "critical": int((df["priority"] == "Critical").sum()),
        "critical_open": int(((df["priority"] == "Critical") & df["is_open"]).sum()),
        "overdue": int(df["is_overdue"].sum()),
        "avg_resolution_hours": None if avg is None or pd.isna(avg) else float(avg),
        "sla_compliance_pct": sla_pct,
    }


def count_by(df: pd.DataFrame, column: str, order: list[str] | None = None) -> pd.DataFrame:
    counts = df.groupby(column).size().rename("count").reset_index()
    if order:
        counts = counts.set_index(column).reindex(order, fill_value=0).reset_index()
    return counts.sort_values("count", ascending=False) if not order else counts


def status_counts(df): return count_by(df, "status", STATUSES)
def priority_counts(df): return count_by(df, "priority", PRIORITIES)


def monthly_trend(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["month", "Submitted", "Resolved"])
    sub = df.groupby(df["created_at"].dt.to_period("M")).size().rename("Submitted")
    res = df.dropna(subset=["resolved_at"]).groupby(df["resolved_at"].dt.to_period("M")).size().rename("Resolved")
    out = pd.concat([sub, res], axis=1).fillna(0).astype(int).sort_index()
    out.index = out.index.astype(str)
    return out.rename_axis("month").reset_index()


def avg_resolution_by(df: pd.DataFrame, column: str) -> pd.DataFrame:
    done = df[df["status"].isin(RESOLVED_STATUSES)].dropna(subset=["resolution_hours"])
    if done.empty:
        return pd.DataFrame(columns=[column, "avg_hours"])
    out = done.groupby(column)["resolution_hours"].mean().rename("avg_hours").reset_index()
    return out.sort_values("avg_hours", ascending=False)


def insights(df: pd.DataFrame) -> list[str]:
    """Simple rule-based observations (not machine learning)."""
    if df.empty:
        return ["No complaints recorded yet."]
    k, out = kpis(df), []
    top_cat = df["category"].value_counts()
    out.append(f"'{top_cat.index[0]}' is the most reported category ({int(top_cat.iloc[0])} of {k['total']} complaints).")
    open_df = df[df["is_open"]]
    if len(open_df):
        busiest = open_df["department"].value_counts()
        out.append(f"{busiest.index[0]} has the largest open workload ({int(busiest.iloc[0])} open complaints).")
    if k["overdue"]:
        out.append(f"{k['overdue']} open complaint(s) are past their SLA deadline and need attention.")
    else:
        out.append("No open complaints are currently overdue.")
    if k["critical_open"]:
        out.append(f"{k['critical_open']} critical complaint(s) are still open.")
    if k["sla_compliance_pct"] is not None:
        out.append(f"{k['sla_compliance_pct']:.0f}% of resolved complaints met their SLA deadline.")
    trend = monthly_trend(df)
    if len(trend) >= 2:
        last, prev = int(trend["Submitted"].iloc[-1]), int(trend["Submitted"].iloc[-2])
        if prev:
            out.append(f"Complaint volume {'rose' if last > prev else 'fell' if last < prev else 'was flat'} "
                       f"versus the previous month ({prev} -> {last}).")
    return out
