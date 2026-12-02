"""Duplicate-complaint detection.

This is a *classical text-similarity* approach (TF-IDF + cosine similarity, with a
small location-overlap bonus) implemented in plain Python. It is NOT machine learning.
The detector sits behind the `DuplicateDetector` protocol so an ML/embedding model can
be dropped in later without touching the rest of the system.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import timedelta
from typing import Protocol

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from config.constants import DUPLICATE_LOOKBACK_DAYS, DUPLICATE_THRESHOLD, FINAL_STATUSES, S_REJECTED
from database.models import Complaint
from utils.helpers import utcnow

_STOP = set("""a an the and or but if of to in on at by for with from is are was were be been being this that these
those it its i we you he she they them my our your their me us not no do does did has have had very so than then
there here also just please kindly sir madam""".split())
_TOKEN = re.compile(r"[a-z0-9\u0900-\u097f]+")


def _stem(tok: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if tok.endswith(suffix) and len(tok) - len(suffix) >= 3:
            return tok[: -len(suffix)]
    return tok


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in _TOKEN.findall(text.lower()) if len(t) > 2 and t not in _STOP]


class DuplicateDetector(Protocol):
    def similarities(self, query: str, corpus: list[str]) -> list[float]:
        """Return one score in [0, 1] per corpus document."""


class TfidfCosineDetector:
    def similarities(self, query: str, corpus: list[str]) -> list[float]:
        docs = [tokenize(d) for d in corpus]
        q = tokenize(query)
        if not q or not docs:
            return [0.0] * len(corpus)
        n = len(docs) + 1
        df = Counter(t for d in docs + [q] for t in set(d))
        idf = {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}

        def vec(tokens: list[str]) -> dict[str, float]:
            tf = Counter(tokens)
            return {t: c * idf[t] for t, c in tf.items()}

        def cos(a: dict[str, float], b: dict[str, float]) -> float:
            dot = sum(v * b.get(t, 0.0) for t, v in a.items())
            na = math.sqrt(sum(v * v for v in a.values()))
            nb = math.sqrt(sum(v * v for v in b.values()))
            return dot / (na * nb) if na and nb else 0.0

        qv = vec(q)
        return [cos(qv, vec(d)) if d else 0.0 for d in docs]


def _jaccard(a: str, b: str) -> float:
    sa, sb = set(tokenize(a)), set(tokenize(b))
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


def find_duplicates(
    session: Session, *, title: str, description: str, category: str, location: str, user_id: int | None = None,
    exclude_id: int | None = None, threshold: float = DUPLICATE_THRESHOLD, limit: int = 5,
    detector: DuplicateDetector | None = None,
) -> list[dict]:
    """Similar complaints in the same category that are open or recent."""
    detector = detector or TfidfCosineDetector()
    since = utcnow() - timedelta(days=DUPLICATE_LOOKBACK_DAYS)
    q = (
        select(Complaint)
        .where(Complaint.category == category, Complaint.status != S_REJECTED,
               or_(Complaint.created_at >= since, Complaint.status.notin_(FINAL_STATUSES)))
        .order_by(Complaint.created_at.desc()).limit(500)
    )
    if exclude_id is not None:
        q = q.where(Complaint.id != exclude_id)
    candidates = list(session.scalars(q))
    if not candidates:
        return []
    scores = detector.similarities(f"{title}. {description}", [f"{c.title}. {c.description}" for c in candidates])
    results = []
    for c, text_score in zip(candidates, scores):
        score = 0.8 * text_score + 0.2 * _jaccard(location, c.location)
        if score >= threshold:
            results.append({
                "id": c.id, "code": c.complaint_code, "status": c.status, "location": c.location,
                "category": c.category, "score": round(score, 2), "own": user_id is not None and c.user_id == user_id,
                # Titles of other people's complaints are not disclosed.
                "title": c.title if (user_id is not None and c.user_id == user_id) else None,
            })
    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:limit]
