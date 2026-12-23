"""D2 估值每日历史落库测试：模拟蛋卷响应（真实 MM-DD 无年份格式）、临时数据目录，不联网。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from engine import refresh, valuation

TODAY = date(2026, 12, 23)


def resp(date_str: str = "12-22", n: int = 12) -> dict:
    return {"result_code": 0, "data": {"items": [
        {"index_code": f"X{i:02d}", "name": f"指数{i}", "pe": 10 + i, "pe_percentile": 0.5,
         "pb": 1.0 + i * 0.1, "pb_percentile": 0.4, "roe": 0.1, "yeild": 0.02, "peg": 1.0,
         "eva_type": "mid", "date": date_str}
        for i in range(n)]}}


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"GOLD_DESK_DATA_DIR": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def record(self, d: dict) -> Path:
        return valuation.record_daily(Path(self.tmp.name), d, today=TODAY)

    def hist(self, name: str) -> dict:
        return json.loads((Path(self.tmp.name) / "valuation" / name).read_text())


class TestNormDate(unittest.TestCase):
    def test_mmdd_current_year(self) -> None:
        self.assertEqual(valuation._norm_date("12-22", TODAY), "2026-12-22")

    def test_mmdd_future_is_last_year(self) -> None:
        self.assertEqual(valuation._norm_date("12-31", date(2027, 1, 5)), "2026-12-31")

    def test_full_format_passthrough(self) -> None:
        self.assertEqual(valuation._norm_date("2026-12-22", TODAY), "2026-12-22")

    def test_unknown_format_rejects(self) -> None:
        with self.assertRaises(ValueError):
            valuation._norm_date("2026/12/22", TODAY)


class TestRecordDaily(Base):
    def test_creates_file_by_source_date(self) -> None:
        p = self.record(resp())
        self.assertEqual(p, Path(self.tmp.name) / "valuation" / "2026-12-22.json")
        d = self.hist("2026-12-22.json")
        self.assertEqual(d["schema"], 1)
        self.assertEqual(d["source_date"], "2026-12-22")
        self.assertEqual(d["count"], 12)
        self.assertEqual(len(d["items"]), 12)
        # 精简口径：只存代码、日期、PE、PB；MM-DD 已补全年份
        self.assertEqual(set(d["items"][0]), {"index_code", "date", "pe", "pb"})
        self.assertEqual(d["items"][3]["pe"], 13)
        self.assertEqual(d["items"][3]["date"], "2026-12-22")

    def test_zero_becomes_none(self) -> None:
        d = resp()
        d["data"]["items"][0]["pe"] = 0        # 蛋卷用 0 表示没有这项数据
        d["data"]["items"][1]["pb"] = 0
        self.record(d)
        items = self.hist("2026-12-22.json")["items"]
        self.assertIsNone(items[0]["pe"])
        self.assertIsNone(items[1]["pb"])

    def test_same_day_overwrite(self) -> None:
        self.record(resp())
        d2 = resp()
        d2["data"]["items"][0]["pe"] = 99.0
        self.record(d2)
        files = list((Path(self.tmp.name) / "valuation").glob("*.json"))
        self.assertEqual(len(files), 1)
        self.assertEqual(self.hist("2026-12-22.json")["items"][0]["pe"], 99.0)

    def test_majority_date_names_file(self) -> None:
        d = resp()
        for it in d["data"]["items"][:2]:
            it["date"] = "12-19"               # 少数条目日期不同
        self.record(d)
        d2 = self.hist("2026-12-22.json")      # 档案名取众数日期
        self.assertEqual(d2["source_date"], "2026-12-22")
        self.assertEqual(d2["items"][0]["date"], "2026-12-19")   # 各条目如实记录

    def test_cross_year_file_name(self) -> None:
        p = valuation.record_daily(Path(self.tmp.name), resp("12-31"), today=date(2027, 1, 5))
        self.assertEqual(p.name, "2026-12-31.json")   # 12-31 相对 2027 年初是去年

    def test_missing_date_rejects(self) -> None:
        d = resp()
        for it in d["data"]["items"]:
            it["date"] = ""
        with self.assertRaises(ValueError):
            self.record(d)
        self.assertFalse((Path(self.tmp.name) / "valuation").exists())

    def test_empty_items_rejects(self) -> None:
        with self.assertRaises(ValueError):
            self.record({"result_code": 0, "data": {"items": []}})


class TestRefreshHistory(Base):
    def test_refresh_writes_history(self) -> None:
        with mock.patch.object(valuation, "fetch_all", return_value=resp()):
            self.assertTrue(refresh.refresh_valuation())
        self.assertTrue((Path(self.tmp.name) / "valuation" / "2026-12-22.json").exists())
        jobs = [json.loads(x) for x in
                (Path(self.tmp.name) / "job_runs.jsonl").read_text().splitlines()]
        self.assertTrue(jobs[-1]["ok"])
        self.assertIn("历史已记", jobs[-1]["detail"])

    def test_history_failure_marks_job_failed_but_keeps_snapshot(self) -> None:
        with mock.patch.object(valuation, "fetch_all", return_value=resp()), \
             mock.patch.object(valuation, "record_daily", side_effect=RuntimeError("磁盘满")):
            self.assertFalse(refresh.refresh_valuation())
        snap = json.loads((Path(self.tmp.name) / "snapshots" / "valuation.json").read_text())
        self.assertTrue(snap["ok"])                       # 快照抓到了新数据，仍写盘
        jobs = [json.loads(x) for x in
                (Path(self.tmp.name) / "job_runs.jsonl").read_text().splitlines()]
        self.assertFalse(jobs[-1]["ok"])
        self.assertIn("历史落库失败", jobs[-1]["detail"])

    def test_fetch_failure_writes_no_history(self) -> None:
        import urllib.error
        with mock.patch.object(valuation, "fetch_all",
                               side_effect=urllib.error.URLError("断网")):
            self.assertFalse(refresh.refresh_valuation())
        self.assertFalse((Path(self.tmp.name) / "valuation").exists())


if __name__ == "__main__":
    unittest.main()
