"""写入策略与风险闸。

BUGFIX-01（分区风险埋雷案）：
- 室外分区的风险等级下限为三级；低于三级的室外分区整笔拒写（甲路径）。
- 发布上屏闸必须按库内分区快照联检「分区类型 × 风险等级」，不得信任请求体自报字段。
"""
from __future__ import annotations

from fastapi import HTTPException

OUTDOOR_RISK_FLOOR = 3


def assert_zone_risk_for_outdoor(zone_type: str, risk_level: int) -> None:
    """分区类型与风险联检：室外且风险低于三级即拒。

    调用点必须与落库同事务（见 zones_svc），保证分区正式册零增。
    """
    if zone_type == "outdoor" and int(risk_level) < OUTDOOR_RISK_FLOOR:
        raise HTTPException(
            400,
            f"室外分区风险等级不得低于 {OUTDOOR_RISK_FLOOR}，当前 {risk_level}",
        )


def assert_playlist_ready(status: str) -> None:
    if status != "ready":
        raise HTTPException(409, "仅可播清单可发布上屏")


def assert_window_open(status: str) -> None:
    if status != "open":
        raise HTTPException(409, "时段窗未开放，禁止发布")


def assert_screen_online(status: str) -> None:
    if status == "maintenance":
        raise HTTPException(409, "维保中的屏幕禁止发布")


def assert_asset_ready(status: str) -> None:
    if status != "ready":
        raise HTTPException(409, "仅可播素材可进入清单")


def assert_resolution_compatible(screen_res: str, asset_res: str) -> None:
    if screen_res != asset_res and not asset_res.startswith(screen_res.split("x")[0]):
        # 允许同宽不同高的宽松匹配；完全无关则拒绝
        sw = screen_res.split("x")[0]
        aw = asset_res.split("x")[0]
        if sw != aw:
            raise HTTPException(409, "素材分辨率与屏幕不兼容")


def assert_override_payload(effect: str, playlist_id, asset_id) -> None:
    if effect == "force_playlist" and not playlist_id:
        raise HTTPException(400, "强制清单须指定清单")
    if effect == "force_asset" and not asset_id:
        raise HTTPException(400, "强制单素材须指定素材")
    if effect == "force_blank" and (playlist_id or asset_id):
        raise HTTPException(400, "强制空屏不得附带清单或素材")


POLICY_NOTES = [
    "客户可见区发布须有变更历史可追溯",
    "紧急撤屏后正式发布版本不得静默回写",
    "单屏覆盖激活时求值优先覆盖条目",
    "影子草案升正前正式区零改",
    "维保屏幕只允许查看不可发布",
    "室外分区风险不得低于三级，发布闸按库内分区快照联检",
]
