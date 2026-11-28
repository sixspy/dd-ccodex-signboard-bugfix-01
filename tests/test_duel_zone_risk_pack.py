"""锁压脚本 duel_zone_risk_pack 的 pytest 入口（临时库）。"""
from __future__ import annotations

from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[1]


def _load_pack():
    path = ROOT / "scripts" / "duel_zone_risk_pack.py"
    spec = importlib.util.spec_from_file_location("duel_zone_risk_pack", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_duel_zone_risk_pack_passes(tmp_path, monkeypatch):
    import db as dbmod

    dbfile = tmp_path / "app.db"
    monkeypatch.setattr("db.DB_PATH", dbfile)
    monkeypatch.setattr("db.DATA", tmp_path)
    dbmod.init_db()
    pack = _load_pack()
    stats = pack.run_pack(rounds=20, workers=3, verbose=False)
    assert stats["verdict"] == "PASS", stats
