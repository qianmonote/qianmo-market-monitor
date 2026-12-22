"""快照模式服务端测试：起子进程，数据目录指向临时目录，快照由本测试手写，不联网。"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _iso(hours_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat(timespec="seconds")


def _entry(sym: str, ok: bool = True, hours_ago: float = 1) -> dict:
    series = [{"date": f"2026-12-{d:02d}", "value": 100 + d} for d in range(1, 21)]
    return {"name": sym, "type": "index", "ok": ok, "error": None if ok else "URLError: 断网",
            "attempted_at": _iso(0), "fetched_at": _iso(hours_ago), "source_time": "2026-12-23 15:00:00",
            "payload": {"symbol": sym, "type": "index", "name": sym, "current": 120.5,
                        "realtime": {"change_pct": 0.5}, "stats": {"percentile": 70.0}, "series": series}}


class SnapshotMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        snap = Path(cls.tmp.name) / "snapshots"
        snap.mkdir()
        (snap / "quotes.json").write_text(json.dumps({"schema": 1, "items": {
            "sh000300": _entry("sh000300"),
            "sh000905": _entry("sh000905", ok=False),                 # 最近一次失败：保留旧数据但过期
        }}), encoding="utf-8")
        (snap / "valuation.json").write_text(json.dumps({
            "schema": 1, "ok": True, "error": None, "attempted_at": _iso(0), "fetched_at": _iso(1),
            "source_date": "2026-12-22",
            "items_all": [{"index_code": "X01", "name": "指数1", "focus": True, "eva_type": "mid"},
                          {"index_code": "X02", "name": "指数2", "focus": False, "eva_type": "low"}],
            "items_focus": [{"index_code": "X01", "name": "指数1", "eva_type": "mid"}]}), encoding="utf-8")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            cls.port = s.getsockname()[1]
        env = {**os.environ, "GOLD_DESK_MODE": "snapshot", "GOLD_DESK_DATA_DIR": cls.tmp.name,
               "GOLD_DESK_PORT": str(cls.port)}
        cls.proc = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                cls.j("/api/market/status")
                return
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        cls.proc.kill()
        raise RuntimeError("服务未能启动")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        cls.proc.wait(timeout=10)
        cls.tmp.cleanup()

    @classmethod
    def j(cls, path: str) -> dict:
        with urllib.request.urlopen(f"http://127.0.0.1:{cls.port}{path}", timeout=5) as r:
            return json.loads(r.read().decode("utf-8"))

    def test_watchlist_is_public_whitelist_without_holdings(self) -> None:
        d = self.j("/api/market/watchlist")
        self.assertEqual(d["holdings"], [])
        self.assertEqual([w["symbol"] for w in d["watchlist"]],
                         ["sh000300", "sh000905", "sz399006", "sz399997", "XAU"])
        self.assertFalse(d["demo"])

    def test_events_empty_and_honest(self) -> None:
        d = self.j("/api/market/events")
        self.assertEqual(d["events"], [])
        self.assertIn("尚未启用", d["note"])
        self.assertEqual(self.j("/api/market/structure/sh000300")["ruling"], None)

    def test_quote_fresh(self) -> None:
        q = self.j("/api/market/quote/sh000300")
        self.assertEqual(q["current"], 120.5)
        self.assertFalse(q["stale"])
        self.assertEqual(q["source_time"], "2026-12-23 15:00:00")

    def test_quote_after_failed_refresh_is_stale_but_still_served(self) -> None:
        q = self.j("/api/market/quote/sh000905")
        self.assertTrue(q["stale"])
        self.assertEqual(q["current"], 120.5)
        self.assertIn("断网", q["last_error"])

    def test_quote_never_fetched(self) -> None:
        self.assertIn("尚无快照", self.j("/api/market/quote/sz399006")["error"])

    def test_no_demo_data_leaks(self) -> None:
        self.assertIn("error", self.j("/api/market/quote/demo-a"))

    def test_valuation(self) -> None:
        a, f = self.j("/api/market/valuation/all"), self.j("/api/market/valuation")
        self.assertEqual(len(a["items"]), 2)
        self.assertEqual(len(f["items"]), 1)
        self.assertEqual(a["source_date"], "2026-12-22")
        self.assertFalse(a["stale"])

    def test_status_flags_stale_and_missing(self) -> None:
        s = self.j("/api/market/status")
        self.assertEqual(s["mode"], "snapshot")
        self.assertTrue(s["any_stale"])
        self.assertFalse(s["quotes"]["sh000300"]["stale"])
        self.assertTrue(s["quotes"]["sh000905"]["stale"])


if __name__ == "__main__":
    unittest.main()
