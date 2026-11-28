"""锁压脚本：duel_zone_risk_pack。

并发双会话反复抢「分区创建风险互斥」，同时覆盖低风险室外拒写闸。
验收口径：
- 无锁双成（同一轮两方都落正式分区）必须为 0；
- 每轮成功方数量 = 正式分区册新增行数（账实一致）；
- 败方只留争用痕，不得伪造 zone.create 成功；
- 低风险室外在争用压测中始终被拒，正式册零增。

用法：
    PYTHONPATH=backend python3 scripts/duel_zone_risk_pack.py --rounds 200 --workers 4
或直接 pytest：
    python -m pytest tests/test_duel_zone_risk_pack.py
"""
from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

PACK_NAME = "duel_zone_risk_pack"
ZONE_RISK_MUTEX = "分区创建风险互斥"


def run_pack(rounds: int = 100, workers: int = 2, verbose: bool = True) -> dict:
    import db as dbmod

    from fastapi.testclient import TestClient

    from app import app

    dbmod.init_db()

    def zone_count(code: str) -> int:
        with dbmod.connect() as conn:
            return conn.execute("SELECT COUNT(*) c FROM zones WHERE code=?", (code,)).fetchone()["c"]

    def audit_actions(limit: int = 5000) -> list[str]:
        with dbmod.connect() as conn:
            return [r["action"] for r in conn.execute(
                "SELECT action FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()]

    def history_create_count(code: str) -> int:
        with dbmod.connect() as conn:
            return conn.execute(
                "SELECT COUNT(*) c FROM change_history WHERE entity_kind='zone' AND action='create' AND detail LIKE ?",
                (f"%{code}%",),
            ).fetchone()["c"]

    client = TestClient(app)
    tokens = []
    for username, password in (("admin", "admin123"), ("writer", "writer123"), ("admin", "admin123")):
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        assert r.status_code == 200, r.text
        tokens.append({"Authorization": f"Bearer {r.json()['token']}"})

    stats = {
        "pack": PACK_NAME,
        "rounds": rounds,
        "workers": workers,
        "double_success": 0,
        "ledger_mismatch": 0,
        "missing_contention_trace": 0,
        "low_risk_leaks": 0,
        "mismatched_ok": 0,
    }

    for i in range(rounds):
        code = f"pack_outdoor_{i}"
        barrier = threading.Barrier(workers)
        out: dict[int, object] = {}

        def go(idx: int):
            barrier.wait()
            out[idx] = client.post(
                "/api/zones",
                headers=tokens[idx % len(tokens)],
                json={"code": code, "title": "锁压分区", "zone_type": "outdoor", "risk_level": 3},
            )

        threads = [threading.Thread(target=go, args=(i,)) for i in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        codes = sorted(r.status_code for r in out.values())
        oks = codes.count(200)
        rows = zone_count(code)
        if oks > 1:
            stats["double_success"] += 1
        if rows != oks:
            stats["ledger_mismatch"] += 1
        if rows != 1:
            stats["mismatched_ok"] += 1
        if history_create_count(code) != oks:
            stats["ledger_mismatch"] += 1
        if oks != 1 and not any(a == "zone.create_contended" for a in audit_actions()):
            stats["missing_contention_trace"] += 1

        # 低风险室外穿插压测：必须被拒且正式册零增。
        bad_code = f"pack_low_{i}"
        bad = client.post(
            "/api/zones",
            headers=tokens[0],
            json={"code": bad_code, "title": "低风险室外", "zone_type": "outdoor", "risk_level": 2},
        )
        if bad.status_code != 400 or zone_count(bad_code) != 0:
            stats["low_risk_leaks"] += 1

    ok = all(
        stats[k] == 0
        for k in ("double_success", "ledger_mismatch", "missing_contention_trace", "low_risk_leaks", "mismatched_ok")
    )
    stats["verdict"] = "PASS" if ok else "FAIL"
    if verbose:
        for k, v in stats.items():
            print(f"{k}: {v}")
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(description=PACK_NAME)
    ap.add_argument("--rounds", type=int, default=100)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument(
        "--db",
        default="",
        help="隔离的临时库路径；留空则使用 /tmp 下的临时库，避免改动种子 data/app.db",
    )
    args = ap.parse_args()

    import tempfile

    import db as dbmod

    if args.db:
        dbfile = Path(args.db)
    else:
        dbfile = Path(tempfile.mkdtemp(prefix="duel_zone_risk_")) / "app.db"
    dbmod.DB_PATH = dbfile
    dbmod.DATA = dbfile.parent
    if dbfile.exists():
        dbfile.unlink()

    stats = run_pack(args.rounds, max(2, args.workers))
    return 0 if stats["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
