"""BUGFIX-01 失败测乙：发布闸把低风险室外当成已合规（假绿）。

场景：缺陷期已落库的历史低风险室外分区 + 在线屏幕。
发布闸读分区风险时不能凭“已存在”就放行低风险室外。
修复后：对风险 < 3 的室外分区所属屏幕，甲/乙两条发布路径都必须拒绝上屏，
正式发布区零增、影子零增、不得假绿。
"""
from __future__ import annotations

import db

from support import (
    first_open_window_id,
    first_ready_playlist_id,
    official_publications,
    shadow_ids,
)


def _zone_risk(screen_id: int) -> int:
    with db.connect() as conn:
        row = conn.execute(
            """SELECT z.risk_level FROM screens s JOIN zones z ON z.id=s.zone_id WHERE s.id=?""",
            (screen_id,),
        ).fetchone()
    return int(row["risk_level"])


def _official_count(screen_id: int) -> int:
    with db.connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) c FROM publications WHERE screen_id=? AND official=1",
            (screen_id,),
        ).fetchone()["c"]


def test_precondition_legacy_outdoor_risk2_exists(client, admin_headers, legacy_low_risk_outdoor):
    assert _zone_risk(legacy_low_risk_outdoor["screen_id"]) == 2


def test_publish_official_gate_blocks_low_risk_outdoor(
    client, admin_headers, legacy_low_risk_outdoor
):
    sid = legacy_low_risk_outdoor["screen_id"]
    pid = first_ready_playlist_id(client, admin_headers)
    wid = first_open_window_id(client, admin_headers)
    official_before = official_publications(client, admin_headers)
    before = _official_count(sid)

    r = client.post(
        "/api/publish/official",
        headers=admin_headers,
        json={"screen_id": sid, "playlist_id": pid, "window_id": wid, "summary": "低风险室外正式发布"},
    )
    assert r.status_code == 400, "低风险室外发布必须被闸拦下，实际 %s: %s" % (r.status_code, r.text)
    assert _official_count(sid) == before, "正式发布区零增"
    assert official_publications(client, admin_headers) == official_before


def test_publish_shadow_path_gate_blocks_low_risk_outdoor(
    client, admin_headers, legacy_low_risk_outdoor
):
    """乙路径写影子不得绕过风险闸；升正更不得绕过。"""
    sid = legacy_low_risk_outdoor["screen_id"]
    pid = first_ready_playlist_id(client, admin_headers)
    wid = first_open_window_id(client, admin_headers)
    shadows_before = shadow_ids(client, admin_headers)
    before = _official_count(sid)

    sh = client.post(
        "/api/publish/shadow",
        headers=admin_headers,
        json={"screen_id": sid, "playlist_id": pid, "window_id": wid, "summary": "低风险室外影子"},
    )
    assert sh.status_code == 400, "低风险室外影子草案必须拒写，实际 %s: %s" % (sh.status_code, sh.text)
    assert shadow_ids(client, admin_headers) == shadows_before, "影子区零增"
    assert _official_count(sid) == before


def test_promote_shadow_gate_blocks_after_risk_downgrade(
    client, admin_headers, legacy_low_risk_outdoor
):
    """历史影子已在低风险室外落库时，升正仍须被闸拦下（不得假绿升正）。"""
    sid = legacy_low_risk_outdoor["screen_id"]
    pid = first_ready_playlist_id(client, admin_headers)
    wid = first_open_window_id(client, admin_headers)
    with db.connect() as conn:
        cur = conn.execute(
            "INSERT INTO publish_shadows(screen_id,playlist_id,window_id,layout_id,summary,status,created_at,created_by) VALUES(?,?,?,?,?,?,?,?)",
            (sid, pid, wid, None, "缺陷期遗留影子", "open", 0.0, "admin"),
        )
        shadow_id = cur.lastrowid
        conn.commit()
    before = _official_count(sid)

    r = client.post(f"/api/publish/shadow/{shadow_id}/promote", headers=admin_headers, json={})
    assert r.status_code == 400, "低风险室外影子升正必须被闸拦下，实际 %s: %s" % (r.status_code, r.text)
    assert _official_count(sid) == before, "升正失败正式区零改"
    with db.connect() as conn:
        st = conn.execute("SELECT status FROM publish_shadows WHERE id=?", (shadow_id,)).fetchone()["status"]
    assert st == "open", "升正失败影子须保持 open，不得伪造成已升正"


def test_compliant_outdoor_publishing_still_works(client, admin_headers, fresh_db):
    """风险合规（>=3）的室外分区发布应正常放行（防止闸门误杀正常链路）。"""
    pid = first_ready_playlist_id(client, admin_headers)
    wid = first_open_window_id(client, admin_headers)
    with db.connect() as conn:
        zone = conn.execute("SELECT id FROM zones WHERE zone_type='outdoor' AND risk_level>=3").fetchone()
        assert zone is not None
        cur = conn.execute(
            "INSERT INTO screens(code,title,zone_id,resolution,status,orientation,note) VALUES(?,?,?,?,?,?,?)",
            ("scr_outdoor_ok", "室外合规屏", zone["id"], "1920x1080", "online", "landscape", ""),
        )
        sid = cur.lastrowid
        conn.commit()

    r = client.post(
        "/api/publish/official",
        headers=admin_headers,
        json={"screen_id": sid, "playlist_id": pid, "window_id": wid, "summary": "室外合规发布"},
    )
    assert r.status_code == 200, r.text
    assert _official_count(sid) == 1


def test_publish_gate_uses_zone_snapshot_not_client_input(
    client, admin_headers, legacy_low_risk_outdoor
):
    """发布闸必须读库内分区风险，不得信任请求体自报的合规标记。"""
    sid = legacy_low_risk_outdoor["screen_id"]
    pid = first_ready_playlist_id(client, admin_headers)
    wid = first_open_window_id(client, admin_headers)
    before = _official_count(sid)
    r = client.post(
        "/api/publish/official",
        headers=admin_headers,
        json={
            "screen_id": sid,
            "playlist_id": pid,
            "window_id": wid,
            "summary": "自报合规",
            "risk_level": 5,
            "compliant": True,
            "zone_risk_ok": True,
        },
    )
    assert r.status_code == 400, r.text
    assert _official_count(sid) == before
