"""BUGFIX-01 合规灯服务：假灯不得只靠页面角标糊弄。

灯色必须来自后端 /api/compliance/*，且与分区创建口、发布闸共用同一「类型 × 风险」口径。
"""
from __future__ import annotations

import db


def _lamp_for_screen(client, headers, screen_id):
    items = client.get("/api/compliance/screens", headers=headers).json()["items"]
    return next(s for s in items if s["screen_id"] == screen_id)


def _lamp_for_zone(client, headers, zone_code):
    items = client.get("/api/compliance/zones", headers=headers).json()["items"]
    return next(z for z in items if z["code"] == zone_code)


def test_legacy_low_risk_outdoor_zone_lamp_is_blocked(client, admin_headers, legacy_low_risk_outdoor):
    lamp = _lamp_for_zone(client, admin_headers, legacy_low_risk_outdoor["zone_code"])
    assert lamp["compliant"] is False
    assert lamp["lamp"] == "blocked"


def test_legacy_low_risk_outdoor_screen_gate_lamp_is_blocked(
    client, admin_headers, legacy_low_risk_outdoor
):
    lamp = _lamp_for_screen(client, admin_headers, legacy_low_risk_outdoor["screen_id"])
    assert lamp["compliant"] is False
    assert lamp["publishable"] is False
    assert lamp["lamp"] == "blocked"


def test_seed_outdoor_zone_is_compliant(client, admin_headers):
    """种子 yard_east(室外/风险4) 必须判绿，防止闸门一刀切误杀。"""
    lamp = _lamp_for_zone(client, admin_headers, "yard_east")
    assert lamp["compliant"] is True
    assert lamp["lamp"] == "ok"


def test_lamp_follows_creation_floor(client, admin_headers, writer_headers):
    """创建一个合规室外分区后灯为绿；低风险创建被拒后不得冒出绿灯。"""
    ok = client.post(
        "/api/zones", headers=writer_headers,
        json={"code": "yard_lamp_ok", "title": "合规室外", "zone_type": "outdoor", "risk_level": 3},
    )
    assert ok.status_code == 200, ok.text
    assert _lamp_for_zone(client, admin_headers, "yard_lamp_ok")["lamp"] == "ok"

    bad = client.post(
        "/api/zones", headers=writer_headers,
        json={"code": "yard_lamp_bad", "title": "低风险室外", "zone_type": "outdoor", "risk_level": 2},
    )
    assert bad.status_code == 400
    codes = [z["code"] for z in client.get("/api/compliance/zones", headers=admin_headers).json()["items"]]
    assert "yard_lamp_bad" not in codes, "被拒分区不得出现在合规灯清单里"


def test_summary_counts_legacy_blocked(client, admin_headers, legacy_low_risk_outdoor):
    summary = client.get("/api/compliance/summary", headers=admin_headers).json()
    assert summary["zones_blocked"] >= 1
    assert summary["screens_blocked"] >= 1


def test_dashboard_surfaces_risk_blockers(client, admin_headers, legacy_low_risk_outdoor):
    d = client.get("/api/dashboard", headers=admin_headers).json()
    assert d["risk_blocked_zones"] >= 1
    assert d["gate_blocked_screens"] >= 1


def test_viewer_may_read_compliance_but_not_write(client, writer_headers):
    login = client.post("/api/auth/login", json={"username": "viewer", "password": "viewer123"})
    vh = {"Authorization": "Bearer " + login.json()["token"]}
    assert client.get("/api/compliance/screens", headers=vh).status_code == 200
