"""楼宇分区。

BUGFIX-01（室外分区创建跳过风险下限）修复要点：
- 甲路径：室外且风险低于三级 → 整笔拒写，分区正式册零增（同事务回滚）。
- 分区类型 × 风险联检与 zones / change_history / audit_log 跨表账实同事务提交。
- 争用位「分区创建风险互斥」：抢不到的会话只留争用痕，不得伪造成功。
- 争用痕（zone.create_contended）与取舍痕（zone.create_rejected）分写。
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Header, HTTPException

from audit_svc import write_audit, write_history
from auth import current_user, require_writer
from db import connect, rows_to_list
from locks import release, try_acquire
from models import RISK_LEVELS, ZONE_TYPE_LABEL
from policies import assert_zone_risk_for_outdoor
from validators import require_code, require_positive_int, require_title, require_zone_type

router = APIRouter(prefix="/api/zones", tags=["zones"])

ZONE_RISK_MUTEX = "分区创建风险互斥"


def _holder(username: str) -> str:
    """互斥持有者按「单次创建请求」区分：同一账号、同一会话的并发请求也须真争用。"""
    return f"zone-create:{username}:{uuid.uuid4().hex}"


@router.get("")
def list_zones(authorization: str | None = Header(default=None)):
    current_user(authorization)
    with connect() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM zones ORDER BY id").fetchall())
    for r in rows:
        r["zone_type_label"] = ZONE_TYPE_LABEL.get(r["zone_type"], r["zone_type"])
        r["risk_label"] = RISK_LEVELS.get(r["risk_level"], str(r["risk_level"]))
    return {"items": rows}


@router.post("")
def create_zone(body: dict, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    require_writer(user)
    code = require_code(body.get("code"), "分区编码")
    title = require_title(body.get("title"), "分区标题")
    zone_type = require_zone_type(body.get("zone_type"))
    risk = require_positive_int(body.get("risk_level", 2), "风险等级", 1, 5)
    floor_label = (body.get("floor_label") or "").strip()

    holder = _holder(user["username"])
    if not try_acquire(ZONE_RISK_MUTEX, holder):
        # 争用失败：只留争用痕，不得伪造成功、不得写正式分区。
        write_audit(
            user["username"],
            "zone.create_contended",
            {"code": code, "zone_type": zone_type, "risk_level": risk, "lock_key": ZONE_RISK_MUTEX},
        )
        raise HTTPException(409, "分区创建风险互斥：另一会话正在创建分区，请稍后重试")

    try:
        try:
            with connect() as conn:
                # 类型 × 风险联检 + 三表落库同事务；任一失败整笔回滚（正式册零增）。
                assert_zone_risk_for_outdoor(zone_type, risk)
                cur = conn.execute(
                    "INSERT INTO zones(code,title,zone_type,risk_level,floor_label) VALUES(?,?,?,?,?)",
                    (code, title, zone_type, risk, floor_label),
                )
                zid = cur.lastrowid
                write_history(
                    "zone", zid, "create", f"创建分区 {code}（{zone_type}/风险{risk}）",
                    user["username"], conn=conn,
                )
                write_audit(
                    user["username"], "zone.create",
                    {"id": zid, "code": code, "zone_type": zone_type, "risk_level": risk},
                    conn=conn,
                )
                conn.commit()
        except HTTPException:
            # 取舍痕：风险下限拒写单独留痕（与争用痕分写），正式册零增。
            write_audit(
                user["username"],
                "zone.create_rejected",
                {"code": code, "zone_type": zone_type, "risk_level": risk, "reason": "outdoor_risk_floor"},
            )
            raise
        except Exception as exc:
            # 编码争用：并发会话抢到同一编码，败方只留争用痕，不得伪造成功。
            write_audit(
                user["username"],
                "zone.create_contended",
                {"code": code, "zone_type": zone_type, "risk_level": risk, "reason": "code_conflict"},
            )
            raise HTTPException(409, f"分区编码冲突: {exc}") from exc
    finally:
        release(ZONE_RISK_MUTEX, holder)

    return {"id": zid, "code": code}
