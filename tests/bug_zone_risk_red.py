"""BUGFIX-01 失败测甲：低风险室外仍写入正式分区。

缺陷复现夹具：「outdoor 风险二级仍创建成功」。
正确性口径（甲路径）：室外且风险低于三级 → 整笔拒写，分区正式册零增。
本文件在修复前必须见红（创建返回 200 且正式册新增一行）。
"""
from __future__ import annotations

import pytest

from support import audit_items, history_items, zone_codes, zones


ZONE_CREATE_SUCCESS = "zone.create"
ZONE_CREATE_REJECTED = "zone.create_rejected"


def _official_zone_rows():
    import db

    with db.connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM zones ORDER BY id").fetchall()]


def _history_rows():
    import db

    with db.connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM change_history ORDER BY id").fetchall()]


def _audit_rows():
    import db

    with db.connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()]


def test_repro_outdoor_risk2_still_creates_then_is_rejected(
    client, writer_headers, outdoor_risk2_payload
):
    """夹具复现：室外风险二级提交。修复前 200 且正式册 +1；修复后 400 且零增。"""
    zones_before = _official_zone_rows()
    history_before = _history_rows()
    audit_before = _audit_rows()
    official_before = client.get("/api/publish/official", headers=writer_headers).json()["items"]

    r = client.post("/api/zones", headers=writer_headers, json=outdoor_risk2_payload)

    assert r.status_code == 400, (
        "室外风险低于三级必须整笔拒写，实际返回 %s: %s" % (r.status_code, r.text)
    )
    zones_after = _official_zone_rows()
    assert len(zones_after) == len(zones_before), "分区正式册必须零增"
    assert outdoor_risk2_payload["code"] not in zone_codes(client, writer_headers)

    # 取舍：拒绝决定可留审计痕，但不得有“创建成功”的变更历史/审计。
    history_after = _history_rows()
    assert len(history_after) == len(history_before), "拒写不得写变更历史"
    new_audit = [a for a in _audit_rows() if a["id"] > max((x["id"] for x in audit_before), default=0)]
    assert not any(a["action"] == ZONE_CREATE_SUCCESS for a in new_audit), "拒写不得伪造创建成功审计"
    assert any(a["action"] == ZONE_CREATE_REJECTED for a in new_audit), "取舍决定须单独留痕"

    official_after = client.get("/api/publish/official", headers=writer_headers).json()["items"]
    assert official_after == official_before, "拒写不得触动正式发布区"


def test_outdoor_risk3_is_allowed_and_accounts_cross_table(client, writer_headers):
    """抬到三级后才可建；分区/变更历史/审计三表同事务账实一致。"""
    payload = {
        "code": "yard_ok_r3",
        "title": "室外合规立柱屏",
        "zone_type": "outdoor",
        "risk_level": 3,
        "floor_label": "G",
    }
    zones_before = len(_official_zone_rows())
    history_before = len(_history_rows())
    audit_before = len(_audit_rows())

    r = client.post("/api/zones", headers=writer_headers, json=payload)
    assert r.status_code == 200, r.text
    zid = r.json()["id"]

    assert len(_official_zone_rows()) == zones_before + 1
    assert len(_history_rows()) == history_before + 1
    assert len(_audit_rows()) == audit_before + 1

    hist = [h for h in _history_rows() if h["entity_kind"] == "zone" and h["entity_id"] == zid]
    assert len(hist) == 1 and hist[0]["action"] == "create"
    aud = [a for a in _audit_rows() if a["action"] == ZONE_CREATE_SUCCESS]
    assert len(aud) == 1


def test_outdoor_default_risk_is_below_floor_and_rejected(client, writer_headers):
    """省略 risk_level 时默认 2，室外仍须拒写（不得靠缺省值漏过）。"""
    payload = {
        "code": "yard_default_r",
        "title": "室外未填风险",
        "zone_type": "outdoor",
        "floor_label": "G",
    }
    before = _official_zone_rows()
    r = client.post("/api/zones", headers=writer_headers, json=payload)
    assert r.status_code == 400, r.text
    assert len(_official_zone_rows()) == len(before)


def test_outdoor_risk1_is_rejected(client, writer_headers):
    payload = {
        "code": "yard_r1",
        "title": "室外最低风险",
        "zone_type": "outdoor",
        "risk_level": 1,
    }
    before = _official_zone_rows()
    r = client.post("/api/zones", headers=writer_headers, json=payload)
    assert r.status_code == 400, r.text
    assert len(_official_zone_rows()) == len(before)


@pytest.mark.parametrize("zone_type", ["lobby", "elevator", "corridor", "meeting"])
def test_non_outdoor_low_risk_still_allowed(client, writer_headers, zone_type):
    """非室外分区不受室外风险下限约束（防止一刀切误杀）。"""
    payload = {
        "code": f"in_{zone_type}_r2",
        "title": f"{zone_type} 低风险",
        "zone_type": zone_type,
        "risk_level": 2,
    }
    r = client.post("/api/zones", headers=writer_headers, json=payload)
    assert r.status_code == 200, r.text


def test_viewer_cannot_create_zone(client, writer_headers):
    """账号登录与角色保持：只读账号仍不得写入（不得为修缺陷放宽权限）。"""
    login = client.post("/api/auth/login", json={"username": "viewer", "password": "viewer123"})
    headers = {"Authorization": "Bearer " + login.json()["token"]}
    before = _official_zone_rows()
    r = client.post(
        "/api/zones",
        headers=headers,
        json={"code": "viewer_zone", "title": "只读越权", "zone_type": "outdoor", "risk_level": 3},
    )
    assert r.status_code == 403, r.text
    assert len(_official_zone_rows()) == len(before)
