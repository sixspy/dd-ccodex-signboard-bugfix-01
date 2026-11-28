"""分区风险合规灯（缺陷侧假灯另挂服务）。

BUGFIX-01 的“假灯”不挂在页角标动画上：分区页与发布上屏页共用本服务的同一份
「分区类型 × 风险」联检口径，灯色只认库内分区快照，不认请求体自报合规。

- 合规：非室外，或室外风险 ≥ 三级。
- 阻断：室外风险 < 三级（缺陷期落库的历史数据同样判红）。
"""
from __future__ import annotations

from fastapi import APIRouter, Header

from auth import current_user
from db import connect, rows_to_list
from policies import OUTDOOR_RISK_FLOOR

router = APIRouter(prefix="/api/compliance", tags=["compliance"])

LAMP_OK = "ok"
LAMP_BLOCKED = "blocked"


def zone_verdict(zone_type: str, risk_level: int) -> dict:
    """分区类型 × 风险联检的唯一判定口。"""
    risk = int(risk_level)
    if zone_type == "outdoor" and risk < OUTDOOR_RISK_FLOOR:
        return {
            "compliant": False,
            "lamp": LAMP_BLOCKED,
            "reason": f"室外风险 {risk} 低于下限 {OUTDOOR_RISK_FLOOR}",
        }
    return {
        "compliant": True,
        "lamp": LAMP_OK,
        "reason": f"风险 {risk} 满足下限",
    }


def screen_gate(screen_status: str, zone_type: str, risk_level: int) -> dict:
    """发布闸灯：分区合规 × 屏幕可发布状态。"""
    verdict = zone_verdict(zone_type, risk_level)
    if not verdict["compliant"]:
        return {**verdict, "publishable": False, "gate_reason": verdict["reason"]}
    if screen_status == "maintenance":
        return {
            "compliant": True,
            "lamp": LAMP_BLOCKED,
            "publishable": False,
            "reason": "屏幕维保中，禁止发布",
            "gate_reason": "屏幕维保中，禁止发布",
        }
    return {**verdict, "publishable": True, "gate_reason": "发布闸放行"}


@router.get("/zones")
def compliance_zones(authorization: str | None = Header(default=None)):
    current_user(authorization)
    with connect() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM zones ORDER BY id").fetchall())
    items = []
    for z in rows:
        items.append({"zone_id": z["id"], **z, **zone_verdict(z["zone_type"], z["risk_level"])})
    return {"items": items}


@router.get("/screens")
def compliance_screens(authorization: str | None = Header(default=None)):
    current_user(authorization)
    with connect() as conn:
        rows = rows_to_list(
            conn.execute(
                """
                SELECT s.id screen_id, s.code screen_code, s.title screen_title, s.status screen_status,
                       z.id zone_id, z.code zone_code, z.zone_type, z.risk_level
                FROM screens s JOIN zones z ON z.id=s.zone_id
                ORDER BY s.id
                """
            ).fetchall()
        )
    items = []
    for r in rows:
        items.append(
            {
                **r,
                **screen_gate(r["screen_status"], r["zone_type"], r["risk_level"]),
            }
        )
    return {"items": items}


@router.get("/summary")
def compliance_summary(authorization: str | None = Header(default=None)):
    current_user(authorization)
    zones = compliance_zones(authorization)["items"]
    screens = compliance_screens(authorization)["items"]
    return {
        "zones_total": len(zones),
        "zones_blocked": sum(1 for z in zones if not z["compliant"]),
        "screens_total": len(screens),
        "screens_blocked": sum(1 for s in screens if not s["publishable"]),
    }
