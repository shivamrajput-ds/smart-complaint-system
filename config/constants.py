"""Domain constants: roles, statuses, workflow rules, SLA and department mapping."""

ROLE_USER = "User"
ROLE_STAFF = "Staff"
ROLE_ADMIN = "Admin"
ROLES = [ROLE_USER, ROLE_STAFF, ROLE_ADMIN]

CATEGORIES = [
    "Electricity",
    "Water Supply",
    "Road and Infrastructure",
    "Sanitation",
    "Public Transport",
    "Other",
]

PRIORITIES = ["Low", "Medium", "High", "Critical"]
PRIORITY_RANK = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}

# --- Workflow -------------------------------------------------------------
S_SUBMITTED = "Submitted"
S_ACKNOWLEDGED = "Acknowledged"
S_ASSIGNED = "Assigned"
S_IN_PROGRESS = "In Progress"
S_RESOLVED = "Resolved"
S_CLOSED = "Closed"
S_REOPENED = "Reopened"
S_REJECTED = "Rejected"

STATUSES = [
    S_SUBMITTED, S_ACKNOWLEDGED, S_ASSIGNED, S_IN_PROGRESS,
    S_RESOLVED, S_CLOSED, S_REOPENED, S_REJECTED,
]

# Submitted -> Acknowledged -> Assigned -> In Progress -> Resolved -> Closed
# plus Reopened (from Resolved) and Rejected (needs a reason).
TRANSITIONS = {
    S_SUBMITTED: [S_ACKNOWLEDGED, S_REJECTED],
    S_ACKNOWLEDGED: [S_ASSIGNED, S_REJECTED],
    S_ASSIGNED: [S_IN_PROGRESS, S_REJECTED],
    S_IN_PROGRESS: [S_RESOLVED, S_REJECTED],
    S_RESOLVED: [S_CLOSED, S_REOPENED],
    S_REOPENED: [S_ASSIGNED, S_IN_PROGRESS, S_REJECTED],
    S_CLOSED: [],
    S_REJECTED: [],
}

# Status groups used for dashboards.
PENDING_STATUSES = (S_SUBMITTED, S_ACKNOWLEDGED, S_ASSIGNED, S_REOPENED)
OPEN_STATUSES = PENDING_STATUSES + (S_IN_PROGRESS,)
FINAL_STATUSES = (S_RESOLVED, S_CLOSED, S_REJECTED)
RESOLVED_STATUSES = (S_RESOLVED, S_CLOSED)

# Remarks are mandatory for these target statuses.
REMARKS_REQUIRED = (S_REJECTED, S_RESOLVED, S_REOPENED)

# --- SLA (hours allowed to resolve, by priority) ---------------------------
SLA_HOURS = {"Critical": 24, "High": 48, "Medium": 120, "Low": 240}

# --- Reopen policy ----------------------------------------------------------
REOPEN_WINDOW_DAYS = 7
MAX_REOPENS = 3

# --- Login lockout ----------------------------------------------------------
MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15

# --- Departments ------------------------------------------------------------
DEFAULT_DEPARTMENTS = [
    ("Electricity Department", "Power supply, street lights, transformers and billing issues."),
    ("Water Supply Department", "Drinking water supply, leakage, pipelines and water quality."),
    ("Public Works Department", "Roads, bridges, footpaths, drains and public infrastructure."),
    ("Sanitation Department", "Garbage collection, sewage, cleanliness and waste disposal."),
    ("Transport Department", "Buses, stops, routes, timings and public transport services."),
    ("General Administration", "Complaints that do not fit another department."),
]

# Rule-based department recommendation (category -> department name).
CATEGORY_DEPARTMENT = {
    "Electricity": "Electricity Department",
    "Water Supply": "Water Supply Department",
    "Road and Infrastructure": "Public Works Department",
    "Sanitation": "Sanitation Department",
    "Public Transport": "Transport Department",
    "Other": "General Administration",
}

# --- Duplicate detection ----------------------------------------------------
DUPLICATE_THRESHOLD = 0.50
DUPLICATE_LOOKBACK_DAYS = 30
