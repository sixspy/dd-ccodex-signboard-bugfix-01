"""审计与辅助查询。

BUGFIX-01：审计与变更历史须支持「同事务」写入，供分区创建把
分区类型×风险联检与跨表账实（zones / change_history / audit_log）
放在同一事务里提交；拒绝与争用等「取舍/争用」痕则单独落库。
"""
from __future__ import annotations

import json
import time
from fastapi import APIRouter, Header

from auth import current_user
from db import connect, rows_to_list

router = APIRouter(prefix="/api/audit", tags=["audit"])


def write_audit(actor: str, action: str, payload: dict, conn=None) -> None:
    """写审计。传入 conn 时参与调用方事务（由调用方 commit/rollback）。"""
    data = json.dumps(payload, ensure_ascii=False)
    if conn is not None:
        conn.execute(
            "INSERT INTO audit_log(actor,action,payload,created_at) VALUES(?,?,?,?)",
            (actor, action, data, time.time()),
        )
        return
    with connect() as own:
        own.execute(
            "INSERT INTO audit_log(actor,action,payload,created_at) VALUES(?,?,?,?)",
            (actor, action, data, time.time()),
        )
        own.commit()


def write_history(
    entity_kind: str, entity_id: int, action: str, detail: str, actor: str, conn=None
) -> None:
    """写变更历史。传入 conn 时参与调用方事务（由调用方 commit/rollback）。"""
    ts = time.time()
    if conn is not None:
        conn.execute(
            "INSERT INTO change_history(entity_kind,entity_id,action,detail,actor,created_at) VALUES(?,?,?,?,?,?)",
            (entity_kind, entity_id, action, detail, actor, ts),
        )
        return
    with connect() as own:
        own.execute(
            "INSERT INTO change_history(entity_kind,entity_id,action,detail,actor,created_at) VALUES(?,?,?,?,?,?)",
            (entity_kind, entity_id, action, detail, actor, ts),
        )
        own.commit()


@router.get("/recent")
def recent(limit: int = 50, authorization: str | None = Header(default=None)):
    current_user(authorization)
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?",
            (max(1, min(limit, 200)),),
        ).fetchall()
    return {"items": rows_to_list(rows)}
