"""BUGFIX-01 争用失败测：双会话抢「分区创建风险互斥」无锁双成。

要求：
- 双会话并发对同一分区编码/同一室外风险判定发起创建，争用位 key = ZONE_RISK_MUTEX。
- 胜方正常落库；败方只留争用痕（audit 记 zone.create_contended），不得伪造成功。
- 正式分区册最终只增一行；不得出现两份“创建成功”审计。
"""
from __future__ import annotations

import threading

import db

from support import audit_items, zone_codes

ZONE_RISK_MUTEX = "分区创建风险互斥"
CONTESTED_ACTION = "zone.create_contended"


def _zone_rows(code: str) -> list[dict]:
    with db.connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM zones WHERE code=?", (code,)).fetchall()]


def _create(client, headers, code, zone_type="outdoor", risk_level=3):
    return client.post(
        "/api/zones",
        headers=headers,
        json={"code": code, "title": "争用分区", "zone_type": zone_type, "risk_level": risk_level},
    )


def _race_once(client, h1, h2, code):
    barrier = threading.Barrier(2)
    out: dict[str, object] = {}

    def go(name, headers):
        barrier.wait()
        try:
            out[name] = _create(client, headers, code)
        except Exception as exc:  # pragma: no cover - 表面化线程内异常
            out[name] = exc

    t1 = threading.Thread(target=go, args=("a", h1))
    t2 = threading.Thread(target=go, args=("b", h2))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    return out["a"], out["b"]


def test_double_session_outdoor_zone_create_is_mutually_exclusive(client, admin_headers, writer_headers):
    """多轮并发抢建同一室外分区编码：每轮至多一方成功，正式册每轮至多 +1。"""
    rounds = 25
    double_success = 0
    missing_contention_trace = 0

    for i in range(rounds):
        code = f"race_outdoor_{i}"
        ra, rb = _race_once(client, admin_headers, writer_headers, code)
        for r in (ra, rb):
            assert not isinstance(r, Exception), r
        statuses = sorted([ra.status_code, rb.status_code])
        rows = _zone_rows(code)

        # 至多一方成功；且正式册该编码至多一行
        assert len(rows) <= 1, f"第 {i} 轮出现重复正式分区: {rows}"
        if statuses == [200, 200]:
            double_success += 1
        # 成功者与正式册行数须一致
        assert len(rows) == statuses.count(200), (
            f"第 {i} 轮状态 {statuses} 与正式册 {len(rows)} 行不对账"
        )
        # 有一方败下时，须留下争用痕，不得伪造成功
        if 200 in statuses and any(s in (409, 423) for s in statuses):
            audits = audit_items(client, admin_headers)
            if not any(a["action"] == CONTESTED_ACTION for a in audits):
                missing_contention_trace += 1

    assert double_success == 0, "争用位失守：出现双会话双成 %d 轮" % double_success
    assert missing_contention_trace == 0, "败方未留争用痕 %d 轮" % missing_contention_trace


def test_loser_writes_only_contention_trace_not_success_audit(client, admin_headers, writer_headers):
    """显式占据互斥位后，第二会话必须败下，且只留争用痕。"""
    code = "race_explicit_hold"
    held = client.post(
        "/api/locks/acquire",
        headers=admin_headers,
        json={"lock_key": ZONE_RISK_MUTEX, "ttl_sec": 60},
    )
    assert held.status_code == 200, held.text
    try:
        r = _create(client, writer_headers, code)
        assert r.status_code in (409, 423), r.text
        assert _zone_rows(code) == [], "败方不得写正式分区"
        audits = audit_items(client, admin_headers)
        assert any(a["action"] == CONTESTED_ACTION for a in audits), "败方须留争用痕"
        assert not any(
            a["action"] == "zone.create" and code in a["payload"] for a in audits
        ), "败方不得伪造创建成功审计"
        assert code not in zone_codes(client, writer_headers)
    finally:
        client.post("/api/locks/release", headers=admin_headers, json={"lock_key": ZONE_RISK_MUTEX})


def test_mutex_released_after_success_allows_next_create(client, writer_headers):
    """胜方完成后须释放互斥位，后续合规创建不受阻。"""
    r1 = _create(client, writer_headers, "race_seq_1")
    assert r1.status_code == 200, r1.text
    r2 = _create(client, writer_headers, "race_seq_2")
    assert r2.status_code == 200, r2.text


def test_mutex_released_after_rejection_allows_retry(client, writer_headers):
    """拒写路径同样须释放互斥位；否则一次低风险尝试会长期锁死创建口。"""
    bad = _create(client, writer_headers, "race_bad", risk_level=2)
    assert bad.status_code == 400, bad.text
    good = _create(client, writer_headers, "race_good", risk_level=3)
    assert good.status_code == 200, good.text
