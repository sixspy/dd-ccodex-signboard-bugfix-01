"""BUGFIX-01 测试辅助查询（不参与业务运行时）。"""
from __future__ import annotations

from fastapi.testclient import TestClient


def login(client: TestClient, username: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def zone_codes(client: TestClient, headers: dict) -> list[str]:
    r = client.get("/api/zones", headers=headers)
    assert r.status_code == 200, r.text
    return [z["code"] for z in r.json()["items"]]


def zones(client: TestClient, headers: dict) -> list[dict]:
    r = client.get("/api/zones", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["items"]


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


def shadow_ids(client: TestClient, headers: dict) -> list[int]:
    r = client.get("/api/publish/shadows", headers=headers)
    assert r.status_code == 200, r.text
    return [s["id"] for s in r.json()["items"]]


def audit_items(client: TestClient, headers: dict, limit: int = 200) -> list[dict]:
    r = client.get(f"/api/audit/recent?limit={limit}", headers=headers)
    assert r.status_code == 200, r.text
    return sorted(r.json()["items"], key=lambda x: x["id"])


def history_items(client: TestClient, headers: dict, limit: int = 300) -> list[dict]:
    r = client.get(f"/api/history?limit={limit}", headers=headers)
    assert r.status_code == 200, r.text
    return sorted(r.json()["items"], key=lambda x: x["id"])


def max_id(items: list[dict]) -> int:
    return max((int(x["id"]) for x in items), default=0)
