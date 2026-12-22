"""
Copyright (C) 2024-2026 Faustino Lopez Ramos

This file is part of ducta_server.

Licensed under the Apache License, Version 2.0 (the "License"); you may not
use this file except in compliance with the License. You may obtain a copy
of the License at

    https://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
License for the specific language governing permissions and limitations
under the License.

SPDX-License-Identifier: Apache-2.0

Quotas: how much one person may spend in a day, so
a shared server stays fair and its model bill bounded. Every limit is off (0) unless set:

* ``DUCTA_QUOTA_GOALS_PER_DAY`` — goals a person starts;
* ``DUCTA_QUOTA_MODEL_TOKENS_PER_DAY`` — model tokens their goals' agents use;
* ``DUCTA_QUOTA_QUESTIONS_PER_DAY`` — questions they ask the analyst.

A request over a limit is refused with 429 and says which limit, how much was used and
when it frees up (a rolling 24 hours).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

from fastapi import HTTPException
from sqlalchemy import func, select

from ducta_server.server.models.auth import is_admin

WINDOW = timedelta(hours=24)
LIMITS = {
    "goals": "DUCTA_QUOTA_GOALS_PER_DAY",
    "model_tokens": "DUCTA_QUOTA_MODEL_TOKENS_PER_DAY",
    "questions": "DUCTA_QUOTA_QUESTIONS_PER_DAY",
}


def limit(name: str) -> int:
    try:
        return max(0, int(os.environ.get(LIMITS[name], "0") or 0))
    except ValueError:
        return 0


async def usage(user_id: str) -> Dict[str, int]:
    """What *user_id* used in the last 24 hours."""
    import json

    from ducta_server.server.db.models import AgentGoalRow, AnalystAuditRow
    from ducta_server.server.db.session import get_session_factory

    factory = get_session_factory()
    if factory is None:
        return {"goals": 0, "model_tokens": 0, "questions": 0}
    since = datetime.now(timezone.utc) - WINDOW
    async with factory() as session:
        goals = (await session.execute(
            select(AgentGoalRow.data).where(AgentGoalRow.user_id == user_id, AgentGoalRow.created_at >= since)
        )).scalars().all()  # fmt: skip
        questions = (await session.execute(
            select(func.count()).select_from(AnalystAuditRow)
            .where(AnalystAuditRow.user_id == user_id, AnalystAuditRow.created_at >= since)
        )).scalar_one()  # fmt: skip
    tokens = sum(int((json.loads(d).get("usage") or {}).get("tokens", 0)) for d in goals)
    return {"goals": len(goals), "model_tokens": tokens, "questions": int(questions)}


async def report(user: Any) -> Dict[str, Any]:
    used = await usage(user.id)
    return {name: {"used": used[name], "limit": limit(name) or None} for name in LIMITS}


async def check(user: Any, *names: str) -> None:
    """Refuse (429) when *user* is at a limit among *names*; admins are not limited."""
    if is_admin(user):
        return
    active = [n for n in names if limit(n)]
    if not active:
        return
    used = await usage(user.id)
    for name in active:
        if used[name] >= limit(name):
            words = {"goals": "goals started", "model_tokens": "model tokens used by your goals",
                     "questions": "questions asked"}[name]  # fmt: skip
            raise HTTPException(
                status_code=429,
                detail=f"Daily quota reached: {used[name]:,} {words} of {limit(name):,} in the last 24 hours.",
                headers={"Retry-After": str(int(WINDOW.total_seconds()))},
            )
