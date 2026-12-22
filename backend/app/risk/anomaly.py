"""Unusual-access detection. It can only raise risk, never lower it."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database.models import Assessment

MIN_HISTORY = 60


def _features(records: int, tokens: int, at: datetime, recent: int) -> list[float]:
    angle = at.hour / 24 * 2 * math.pi
    return [math.log10(records + 1), math.log10(tokens + 1), math.sin(angle), math.cos(angle), math.log2(recent + 1)]


def check(s: Session, tenant_id, user_id, records: int, tokens: int) -> str:
    """'' if normal (or too little history to say), otherwise a short reason."""
    now = datetime.now(timezone.utc)
    recent = s.scalar(select(func.count()).select_from(Assessment).where(
        Assessment.tenant_id == tenant_id, Assessment.created_by == user_id, Assessment.created_at > now - timedelta(hours=1)))
    if recent >= 60:
        return f"{recent} tasks from this account in the last hour"
    rows = s.execute(select(Assessment.created_by, Assessment.records, Assessment.tokens, Assessment.created_at).where(
        Assessment.tenant_id == tenant_id).order_by(Assessment.created_at.desc()).limit(500)).all()
    if len(rows) < MIN_HISTORY:
        return ""
    from sklearn.ensemble import IsolationForest
    times: dict = {}
    X = []
    for uid, rec, tok, at in reversed(rows):
        at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
        hist = [t for t in times.get(uid, []) if at - t < timedelta(hours=1)]
        X.append(_features(rec, len(tok or {}), at, len(hist)))
        times[uid] = hist + [at]
    model = IsolationForest(n_estimators=100, contamination=.01, random_state=0).fit(X)
    x = _features(records, tokens, now, recent)
    usual = sorted(r[1] for r in rows)[int(len(rows) * .95)]
    # An outlier must also be large: a tiny task is not a data-theft signal.
    if model.predict([x])[0] == -1 and records > max(100, 5 * usual):
        return f"{records:,} records, against a usual maximum of about {usual:,}"
    return ""
