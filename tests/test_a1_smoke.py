"""A1 冒烟测试：子进程起服务（随机端口、演示数据、不联网），只用标准库请求。

运行：venv/bin/python -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class A1Smoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.port = _free_port()
        env = {k: v for k, v in os.environ.items() if k not in ("GOLD_DESK_MODE", "GOLD_DESK_DATA_DIR")}
        env["GOLD_DESK_PORT"] = str(cls.port)
        cls.proc = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                cls.get("/market")
                return
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        cls.proc.kill()
        raise RuntimeError("服务未能启动")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        cls.proc.wait(timeout=10)

    @classmethod
    def get(cls, path: str, method: str = "GET"):
        req = urllib.request.Request(f"http://127.0.0.1:{cls.port}{path}", method=method)
        with urllib.request.urlopen(req, timeout=5) as r:
            raw = r.read()
            return r.status, raw.decode("utf-8", errors="replace")

    def j(self, path: str) -> dict:
        status, body = self.get(path)
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_pages(self) -> None:
        for p in ("/market", "/market/events", "/market/valuation"):
            status, body = self.get(p)
            self.assertEqual(status, 200)
            self.assertIn("行情监控 · GOLD DESK", body)

    def test_pages_have_no_out_of_scope_entries(self) -> None:
        for p in ("/market", "/market/events", "/market/valuation"):
            body = self.get(p)[1]
            for bad in ("/app", "/history", "销售 Copilot", "market-classic", "projSwitch"):
                self.assertFalse(bad in body, f"{p} 含 {bad}")
        home = self.get("/market")[1]
        for bad in ("watchlist/add", "watchlist/remove", "addbtn"):
            self.assertFalse(bad in home, f"首页含 {bad}")

    def test_static_assets_exist(self) -> None:
        for p in ("/static/market-pages.css", "/static/favicon.ico", "/static/icons/icon-32.png"):
            self.assertEqual(self.get(p)[0], 200, p)

    def test_watchlist_demo_only(self) -> None:
        d = self.j("/api/market/watchlist")
        self.assertTrue(d["demo"])
        self.assertTrue(all(w["symbol"].startswith("demo-") for w in d["watchlist"]))
        self.assertTrue(all(h["name"].startswith("演示") for h in d["holdings"]))

    def test_events_shape_matches_page(self) -> None:
        d = self.j("/api/market/events")
        s = d["summary"]
        self.assertEqual(s, {"active": 3, "checked": 5, "total": 5})
        self.assertEqual(self.j("/api/market/structure/demo-a")["ruling"]["tf"], "day")
        evs = d["events"]
        self.assertEqual({e["event"] for e in evs}, {"form", "fail", "reconfirm", "takeover"})
        self.assertEqual({e["tf"] for e in evs} - {"day", "m120", "m60"}, set())
        self.assertEqual({e["kind"] for e in evs}, {"top", "bottom"})
        self.assertTrue(any(e["secondary"] for e in evs))
        self.assertEqual([e["ts"] for e in evs], sorted((e["ts"] for e in evs), reverse=True))

    def test_structure(self) -> None:
        r = self.j("/api/market/structure/demo-d")
        self.assertEqual(r["ruling"]["tf"], "m120")
        self.assertEqual(r["ruling"]["kind"], "top")
        self.assertIsNone(self.j("/api/market/structure/demo-e")["ruling"])
        self.assertEqual(set(r["tf"]), {"day", "m120", "m60"})

    def test_quote_deterministic_and_shaped(self) -> None:
        a, b = self.j("/api/market/quote/demo-a"), self.j("/api/market/quote/demo-a")
        self.assertEqual(a["series"], b["series"])
        self.assertEqual(len(a["series"]), 60)
        self.assertIn("percentile", a["stats"])
        self.assertIn("change_pct", a["realtime"])

    def test_quote_unknown_does_not_touch_network(self) -> None:
        self.assertIn("error", self.j("/api/market/quote/sh000300"))

    def test_invalid_symbol_rejected(self) -> None:
        self.assertIn("error", self.j("/api/market/quote/a%20b"))

    def test_valuation(self) -> None:
        d = self.j("/api/market/valuation/all")
        self.assertTrue(d["demo"])
        self.assertTrue(any(x["focus"] for x in d["items"]))
        self.assertEqual({x["eva_type"] for x in d["items"]}, {"low", "mid", "high"})
        self.assertEqual(len(self.j("/api/market/valuation")["items"]), sum(x["focus"] for x in d["items"]))

    def test_read_only(self) -> None:
        for method, path in (("POST", "/api/market/watchlist"), ("POST", "/api/market/watchlist/add"),
                             ("POST", "/api/market/watchlist/remove/demo-a")):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self.get(path, method)
            self.assertIn(cm.exception.code, (404, 405), path)

    def test_docs_disabled(self) -> None:
        for p in ("/docs", "/redoc", "/openapi.json"):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self.get(p)
            self.assertEqual(cm.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
