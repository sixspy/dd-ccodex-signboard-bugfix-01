"""BUGFIX-01 共用夹具：低风险室外分区的历史数据与可发布引用。"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    """每个用例独立临时库；app 启动时 init_db 亦落在此库。"""
    import db as dbmod

    dbfile = tmp_path / "app.db"
    monkeypatch.setattr("db.DB_PATH", dbfile)
    monkeypatch.setattr("db.DATA", tmp_path)
    if dbfile.exists():
        dbfile.unlink()
    dbmod.init_db()
    yield dbfile


@pytest.fixture()
def client(fresh_db):
    from app import app

    with TestClient(app) as c:
        yield c


def _login(client: TestClient, username: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def admin_headers(client):
    return _login(client, "admin", "admin123")


@pytest.fixture()
def writer_headers(client):
    return _login(client, "writer", "writer123")


@pytest.fixture()
def outdoor_risk2_payload() -> dict:
    """夹具「outdoor 风险二级」：修复前用它复现“仍创建成功”。"""
    return {
        "code": "yard_low_r2",
        "title": "室外低风险立柱屏",
        "zone_type": "outdoor",
        "risk_level": 2,
        "floor_label": "G",
    }


@pytest.fixture()
def legacy_low_risk_outdoor(fresh_db) -> dict:
    """历史遗留的低风险室外分区与在线屏幕（模拟缺陷期已落库的数据）。"""
    from db import connect

    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO zones(code,title,zone_type,risk_level,floor_label) VALUES(?,?,?,?,?)",
            ("legacy_yard_low", "历史遗留室外低风险", "outdoor", 2, "G"),
        )
        zone_id = cur.lastrowid
        cur = conn.execute(
            "INSERT INTO screens(code,title,zone_id,resolution,status,orientation,note) VALUES(?,?,?,?,?,?,?)",
            ("scr_legacy_low", "遗留室外低风险屏", zone_id, "1920x1080", "online", "landscape", ""),
        )
        screen_id = cur.lastrowid
        conn.commit()
    return {
        "zone_id": zone_id,
        "zone_code": "legacy_yard_low",
        "screen_id": screen_id,
        "screen_code": "scr_legacy_low",
    }


def zone_codes(client: TestClient, headers: dict) -> list[str]:
    r = client.get("/api/zones", headers=headers)
    assert r.status_code == 200, r.text
    return [z["code"] for z in r.json()["items"]]


def first_ready_playlist_id(client: TestClient, headers: dict) -> int:
    items = client.get("/api/playlists", headers=headers).json()["items"]
    return next(p["id"] for p in items if p["status"] == "ready")


def first_open_window_id(client: TestClient, headers: dict) -> int:
    items = client.get("/api/windows", headers=headers).json()["items"]
    return next(w["id"] for w in items if w["status"] == "open")


def official_publications(client: TestClient, headers: dict) -> list[dict]:
    r = client.get("/api/publish/official", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["items"]
