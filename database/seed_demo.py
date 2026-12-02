"""OPTIONAL demo data for development. Never runs automatically.

    uv run python -m database.seed_demo            (refuses if complaints already exist)
    uv run python -m database.seed_demo --force

All records are created through the real service layer, so history, SLA and
notifications are consistent. Demo password for every account: Demo@12345
"""
from __future__ import annotations

import random
import sys
from datetime import timedelta

from sqlalchemy import func, select, update

from config.constants import CATEGORIES, PRIORITIES, ROLE_ADMIN, ROLE_STAFF, S_CLOSED, S_IN_PROGRESS, S_REJECTED, S_RESOLVED, SLA_HOURS
from database.connection import session_scope
from database.init_db import initialize_database
from database.models import Complaint, ComplaintHistory, Department, User
from services import assignment_service as asg, auth_service as auth, complaint_service as cs
from utils.helpers import utcnow
from utils.validators import AdminCreateUserInput, ComplaintInput, RegisterInput

PW = "Demo@12345"
ISSUES = {
    "Electricity": ["Street light not working", "Frequent power cuts in our block", "Transformer sparking near school"],
    "Water Supply": ["No water supply since morning", "Pipeline leakage on main road", "Dirty water in taps"],
    "Road and Infrastructure": ["Large pothole near the bus stop", "Broken footpath tiles", "Drain cover missing on road"],
    "Sanitation": ["Garbage not collected for a week", "Overflowing sewer near market", "Public toilet needs cleaning"],
    "Public Transport": ["Bus route 12 always late", "Bus stop shelter damaged", "Overcrowded morning buses"],
    "Other": ["Noise from construction at night", "Stray dogs menace in the colony"],
}


def _person(name: str, email: str, role: str, dept: int | None = None) -> dict:
    return dict(full_name=name, email=email, phone="98765%05d" % random.randint(0, 99999),
                password=PW, address="Demo Address, Dehradun", role=role, department_id=dept)


def seed(seed_value: int = 7) -> None:
    random.seed(seed_value)
    initialize_database()
    with session_scope() as s:
        if s.scalar(select(func.count(Complaint.id))) and "--force" not in sys.argv:
            print("Complaints already exist; use --force to add demo data anyway.")
            return
        admin_row = s.scalar(select(User).where(User.role == ROLE_ADMIN).limit(1))
        admin = auth.SessionUser(admin_row.id, admin_row.full_name, admin_row.email, ROLE_ADMIN)
        depts = {d.name: d.id for d in s.scalars(select(Department))}
        staff = []
        for name, email, dept in [("Rohit Sharma", "rohit.staff@demo-portal.in", "Electricity Department"),
                                  ("Meena Rawat", "meena.staff@demo-portal.in", "Water Supply Department"),
                                  ("Arjun Negi", "arjun.staff@demo-portal.in", "Public Works Department")]:
            if s.scalar(select(User.id).where(User.email == email)) is None:
                auth.admin_create_user(s, admin, AdminCreateUserInput(**_person(name, email, ROLE_STAFF, depts[dept])))
        staff = [auth.get_session_user(s, u.id) for u in s.scalars(select(User).where(User.role == ROLE_STAFF))]
        citizens = []
        for i, name in enumerate(["Asha Verma", "Ravi Kumar", "Neha Joshi", "Vikram Singh", "Pooja Bisht"]):
            email = f"citizen{i + 1}@demo-portal.in"
            u = s.scalar(select(User).where(User.email == email))
            if u:
                citizens.append(auth.get_session_user(s, u.id))
            else:
                info = {k: v for k, v in _person(name, email, "User").items() if k not in ("role", "department_id")}
                citizens.append(auth.register_user(s, RegisterInput(**info)))

    now = utcnow()
    for n in range(30):
        cat = random.choice(CATEGORIES)
        title = random.choice(ISSUES[cat])
        user = random.choice(citizens)
        prio = random.choices(PRIORITIES, weights=[2, 4, 3, 1])[0]
        age_days = random.randint(0, 150)
        outcome = random.choices(["new", "assigned", "progress", "resolved", "closed", "rejected"], weights=[2, 2, 2, 3, 2, 1])[0]
        with session_scope() as s:
            data = ComplaintInput(title=title, description=f"{title}. This has been affecting residents for several days and needs urgent attention. (demo #{n + 1})",
                                  category=cat, priority=prio, location=random.choice(["Rajpur Road", "Clock Tower", "Ballupur", "Prem Nagar", "ISBT Area"]))
            cid = cs.submit_complaint(s, user, data)["id"]
            if outcome != "new":
                member = random.choice(staff)
                if outcome == "rejected":
                    cs.change_status(s, admin, cid, S_REJECTED, "Not within the jurisdiction of this office.")
                else:
                    asg.assign_staff(s, admin, cid, member.id, "Please inspect and resolve.")
                    if outcome in ("progress", "resolved", "closed"):
                        cs.change_status(s, member, cid, S_IN_PROGRESS, "Team dispatched.")
                    if outcome in ("resolved", "closed"):
                        cs.change_status(s, member, cid, S_RESOLVED, "Issue fixed and verified on site.")
                    if outcome == "closed":
                        cs.change_status(s, user, cid, S_CLOSED, "Citizen confirmed the resolution.")
            # Backdate so trend charts are meaningful: shift complaint, SLA and history together.
            c = s.get(Complaint, cid)
            delta = timedelta(days=age_days, hours=random.randint(0, 20))
            c.created_at -= delta
            c.due_at = c.created_at + timedelta(hours=SLA_HOURS[prio])
            if c.resolved_at:
                took = timedelta(hours=random.choice([6, 20, 40, 70, 130, 300]))
                c.resolved_at = min(c.created_at + took, now)
            for h in s.scalars(select(ComplaintHistory).where(ComplaintHistory.complaint_id == cid)):
                h.created_at = h.created_at - delta
    print("Demo data created: 3 staff, 5 citizens, 30 complaints.")
    print(f"Logins (password {PW}): citizen1@demo-portal.in ... citizen5@demo-portal.in, rohit.staff@demo-portal.in, meena.staff@demo-portal.in, arjun.staff@demo-portal.in")


if __name__ == "__main__":
    seed()
