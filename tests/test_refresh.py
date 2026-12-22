"""刷新任务测试：全部使用模拟数据源和临时数据目录，不联网，不碰真实数据。"""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from engine import refresh, store


def bars(n: int = 40) -> list[dict]:
    out, px = [], 100.0
    d = datetime(2026, 1, 1)
    for i in range(n):
        px += 0.5
        out.append({"date": (d + timedelta(days=i)).strftime("%Y-%m-%d"), "open": px - 0.2, "close": px,
                    "high": px + 0.4, "low": px - 0.5})
    return out


RT = {"current": 120.0, "prev_close": 119.0, "change": 1.0, "change_pct": 0.84, "time": "20261223150000"}
VAL = {"result_code": 0, "data": {"items": [
    {"index_code": f"X{i:02d}", "name": f"指数{i}", "pe": 10 + i, "pe_percentile": 0.5, "pb": 1.0,
     "pb_percentile": 0.4, "roe": 0.1, "yeild": 0.02, "peg": 1.0, "eva_type": "mid", "date": "2026-12-22"}
    for i in range(12)]}}


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"GOLD_DESK_DATA_DIR": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        sleep = mock.patch("engine.refresh.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def quotes(self) -> dict:
        return json.loads((Path(self.tmp.name) / "snapshots" / "quotes.json").read_text())["items"]


class TestValidate(unittest.TestCase):
    def test_good(self) -> None:
        refresh.validate_daily(bars())

    def test_too_short(self) -> None:
        with self.assertRaises(ValueError):
            refresh.validate_daily(bars(10))

    def test_bad_ohlc(self) -> None:
        b = bars()
        b[5]["high"] = b[5]["low"] - 1
        with self.assertRaises(ValueError):
            refresh.validate_daily(b)

    def test_non_positive_and_nan(self) -> None:
        for bad in (0, -1, float("nan")):
            b = bars()
            b[3]["close"] = bad
            with self.assertRaises(ValueError):
                refresh.validate_daily(b)

    def test_duplicate_or_unordered_dates(self) -> None:
        b = bars()
        b[7]["date"] = b[6]["date"]
        with self.assertRaises(ValueError):
            refresh.validate_daily(b)


class TestQuotes(Base):
    def patch_ok(self):
        return mock.patch.multiple("engine.refresh.market", market_daily=lambda s, d=60: bars(),
                                   realtime_quote=lambda s: RT,
                                   spot_metal=lambda s="XAU": {"name": "Gold", "price_usd": 4000.0,
                                                               "updated_at": "2026-12-23T07:00:00Z"})

    def test_success_writes_snapshot_with_source_time(self) -> None:
        with self.patch_ok():
            self.assertTrue(refresh.refresh_quotes())
        q = self.quotes()
        self.assertEqual(set(q), {"sh000300", "sh000905", "sz399006", "sz399997", "XAU"})
        e = q["sh000300"]
        self.assertTrue(e["ok"])
        self.assertEqual(e["source_time"], "2026-12-23 15:00:00")       # 行情源时间，不是请求时间
        self.assertEqual(len(e["payload"]["series"]), 40)
        self.assertEqual(q["XAU"]["source_time"], "2026-12-23T07:00:00Z")

    def test_failure_keeps_previous_data_and_marks_stale(self) -> None:
        with self.patch_ok():
            refresh.refresh_quotes()
        before = self.quotes()["sh000300"]
        err = urllib.error.URLError("断网")
        with mock.patch.multiple("engine.refresh.market", market_daily=mock.Mock(side_effect=err),
                                 realtime_quote=lambda s: RT, spot_metal=mock.Mock(side_effect=err)):
            self.assertFalse(refresh.refresh_quotes())
        after = self.quotes()["sh000300"]
        self.assertFalse(after["ok"])
        self.assertEqual(after["payload"], before["payload"])          # 旧数据保留
        self.assertEqual(after["fetched_at"], before["fetched_at"])    # 成功时间不被刷新
        self.assertTrue(store.is_stale(after))

    def test_invalid_data_rejected_not_written(self) -> None:
        with self.patch_ok():
            refresh.refresh_quotes()
        good = self.quotes()["sh000300"]["payload"]
        bad = bars()
        bad[10]["high"] = 1.0
        with self.patch_ok(), mock.patch("engine.refresh.market.market_daily", lambda s, d=60: bad):
            self.assertFalse(refresh.refresh_quotes())
        e = self.quotes()["sh000300"]
        self.assertFalse(e["ok"])
        self.assertEqual(e["payload"], good)
        self.assertIn("OHLC", e["error"])

    def test_one_symbol_failing_does_not_block_others(self) -> None:
        def daily(s, d=60):
            if s == "sh000905":
                raise ValueError("坏数据")
            return bars()
        with self.patch_ok(), mock.patch("engine.refresh.market.market_daily", daily):
            self.assertFalse(refresh.refresh_quotes())
        q = self.quotes()
        self.assertTrue(q["sh000300"]["ok"])
        self.assertFalse(q["sh000905"]["ok"])
        self.assertNotIn("payload", q["sh000905"])                      # 从未成功过就没有数据，不造空数据

    def test_circuit_breaker_after_two_rejections(self) -> None:
        calls = []

        def daily(s, d=60):
            calls.append(s)
            raise urllib.error.HTTPError("u", 403, "forbidden", {}, None)
        with self.patch_ok(), mock.patch("engine.refresh.market.market_daily", daily):
            refresh.refresh_quotes()
        self.assertEqual(len(calls), 2)                                 # 第 3 个起被熔断跳过
        self.assertIn("熔断", self.quotes()["sz399006"]["error"])

    def test_429_honors_retry_after_then_rejects(self) -> None:
        sleeps = []
        e429 = urllib.error.HTTPError("u", 429, "slow", {"Retry-After": "7"}, None)
        with mock.patch("engine.refresh.time.sleep", sleeps.append):
            with self.assertRaises(refresh.Rejected):
                refresh._retry(mock.Mock(side_effect=e429))
        self.assertEqual(sleeps, [7.0, 7.0])

    def test_retry_recovers_from_transient_error(self) -> None:
        f = mock.Mock(side_effect=[urllib.error.URLError("临时"), "ok"])
        self.assertEqual(refresh._retry(f), "ok")

    def test_realtime_missing_falls_back_to_last_bar_and_says_so(self) -> None:
        with self.patch_ok(), mock.patch("engine.refresh.market.realtime_quote", lambda s: None):
            refresh.refresh_quotes()
        e = self.quotes()["sh000300"]
        self.assertEqual(e["source_time"], bars()[-1]["date"])
        self.assertIsNone(e["payload"]["realtime"])


class TestValuation(Base):
    def snap(self) -> dict:
        return json.loads((Path(self.tmp.name) / "snapshots" / "valuation.json").read_text())

    def test_success_records_source_date_not_request_date(self) -> None:
        with mock.patch("engine.refresh.valuation.fetch_all", lambda: VAL):
            self.assertTrue(refresh.refresh_valuation())
        s = self.snap()
        self.assertEqual(s["source_date"], "2026-12-22")
        self.assertEqual(len(s["items_all"]), 12)

    def test_failure_keeps_old_and_marks_stale(self) -> None:
        with mock.patch("engine.refresh.valuation.fetch_all", lambda: VAL):
            refresh.refresh_valuation()
        old = self.snap()
        with mock.patch("engine.refresh.valuation.fetch_all", mock.Mock(side_effect=urllib.error.URLError("x"))):
            self.assertFalse(refresh.refresh_valuation())
        s = self.snap()
        self.assertEqual(s["items_all"], old["items_all"])
        self.assertEqual(s["fetched_at"], old["fetched_at"])
        self.assertTrue(store.is_stale(s))

    def test_suspiciously_small_payload_rejected(self) -> None:
        tiny = {"result_code": 0, "data": {"items": VAL["data"]["items"][:3]}}
        with mock.patch("engine.refresh.valuation.fetch_all", lambda: tiny):
            self.assertFalse(refresh.refresh_valuation())
        self.assertFalse((Path(self.tmp.name) / "snapshots" / "valuation.json").read_text() == "")
        self.assertNotIn("items_all", self.snap())


class TestStaleness(unittest.TestCase):
    def iso(self, hours: float) -> str:
        return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")

    def test_rules(self) -> None:
        self.assertTrue(store.is_stale(None))
        self.assertTrue(store.is_stale({"ok": True}))
        self.assertFalse(store.is_stale({"ok": True, "fetched_at": self.iso(1)}))
        self.assertFalse(store.is_stale({"ok": True, "fetched_at": self.iso(70)}))   # 周末空档不算过期
        self.assertTrue(store.is_stale({"ok": True, "fetched_at": self.iso(90)}))
        self.assertTrue(store.is_stale({"ok": False, "fetched_at": self.iso(1)}))    # 最近一次失败立即过期


class TestMain(Base):
    def hold(self, kind: str):
        f = open(Path(self.tmp.name) / f"refresh-{kind}.lock", "w")
        fcntl.flock(f, fcntl.LOCK_EX)
        self.addCleanup(f.close)

    def test_same_kind_overlap_is_not_executed_and_counts_as_failure(self) -> None:
        self.hold("quotes")
        with mock.patch("engine.refresh.refresh_quotes") as rq:
            self.assertEqual(refresh.main(["quotes"]), 1)
            rq.assert_not_called()
        last = store.recent_jobs(1)[0]
        self.assertFalse(last["ok"])
        self.assertIn("未执行", last["detail"])

    def test_different_kinds_do_not_block_each_other(self) -> None:
        self.hold("quotes")                         # 行情任务在跑时，估值任务照常执行
        with mock.patch("engine.refresh.refresh_valuation", return_value=True) as rv:
            self.assertEqual(refresh.main(["valuation"]), 0)
            rv.assert_called_once()

    def test_all_runs_the_free_kind_and_reports_failure_for_the_locked_one(self) -> None:
        self.hold("quotes")
        with mock.patch("engine.refresh.refresh_quotes") as rq, \
                mock.patch("engine.refresh.refresh_valuation", return_value=True) as rv:
            self.assertEqual(refresh.main(["all"]), 1)
            rq.assert_not_called()
            rv.assert_called_once()

    def test_exit_code_reflects_failure(self) -> None:
        with mock.patch("engine.refresh.refresh_quotes", return_value=False), \
                mock.patch("engine.refresh.refresh_valuation", return_value=True):
            self.assertEqual(refresh.main(["all"]), 1)
        with mock.patch("engine.refresh.refresh_quotes", return_value=True), \
                mock.patch("engine.refresh.refresh_valuation", return_value=True):
            self.assertEqual(refresh.main(["all"]), 0)

    def test_job_log_trims(self) -> None:
        for i in range(30):
            store.append_job("t", True, str(i), keep=10)
        self.assertEqual(len(store.recent_jobs(100)), 10)


if __name__ == "__main__":
    unittest.main()
