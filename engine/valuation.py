"""估值数据：蛋卷指数估值（PE/PB/分位/评级）+ 本地序列积累。

蛋卷公开接口 https://danjuanfunds.com/djapi/index_eva/dj 返回 63 个指数：
  pe / pb / pe_percentile / pb_percentile / roe / eva_type（high/low/mid）
注意：其 pe_percentile 是**全历史口径**（begin_at≈2016-08，约 10 年），
非近 3 年。本地每日落库积累，序列满 3 年后可另算「近 3 年分位」。
"""
from __future__ import annotations

import json
import re
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from engine import store

URL = "https://danjuanfunds.com/djapi/index_eva/dj"
UA = {"User-Agent": "Mozilla/5.0"}

# 关注的指数（与截图对照）
FOCUS = ["SH000016", "SZ399006", "SH000688", "SH000300", "SH000905",
         "SZ399997", "NDX", "SP500"]

EVA_CN = {"high": "偏高", "low": "偏低", "mid": "适中"}


def fetch_all() -> dict:
    raw = urllib.request.urlopen(
        urllib.request.Request(URL, headers=UA), timeout=30).read()
    d = json.loads(raw)
    if d.get("result_code") not in (0, None, "0"):
        raise RuntimeError(f"蛋卷接口异常: {d.get('message')}")
    return d


def focus_rows(d: dict) -> list[dict]:
    out = []
    for it in d["data"]["items"]:
        code = it["index_code"]
        if code not in FOCUS:
            continue
        out.append({
            "index_code": code,
            "name": it["name"],
            "pe": it.get("pe"),
            "pe_percentile": round(it["pe_percentile"] * 100, 1) if it.get("pe_percentile") is not None else None,
            "eva_type": it.get("eva_type"),
            "eva_cn": EVA_CN.get(it.get("eva_type"), it.get("eva_type")),
            "pb": it.get("pb"),
            "pb_percentile": round(it["pb_percentile"] * 100, 1) if it.get("pb_percentile") is not None else None,
            "date": it.get("date"),
            "window": "全历史（约10年，蛋卷口径）",
        })
    # 按 FOCUS 顺序
    order = {c: i for i, c in enumerate(FOCUS)}
    out.sort(key=lambda x: order.get(x["index_code"], 99))
    return out


def all_rows(d: dict) -> list[dict]:
    """全部指数（「更多」页用）。蛋卷用 0 表示没有这项数据，统一转成 None。"""
    def pct(x):
        return round(x * 100, 1) if x not in (None, 0) else None

    out = []
    for it in d["data"]["items"]:
        out.append({
            "index_code": it["index_code"],
            "name": it["name"],
            "pe": it.get("pe") or None,
            "pe_percentile": pct(it.get("pe_percentile")),
            "pb": it.get("pb") or None,
            "pb_percentile": pct(it.get("pb_percentile")),
            "roe": pct(it.get("roe")),
            "dividend_yield": pct(it.get("yeild")),
            "peg": it.get("peg") or None,
            "eva_type": it.get("eva_type"),
            "eva_cn": EVA_CN.get(it.get("eva_type"), it.get("eva_type")),
            "date": it.get("date"),
            "focus": it["index_code"] in FOCUS,
        })
    return out


def _norm_date(raw: str, today: date) -> str:
    """蛋卷源日期实测是 'MM-DD'（无年份）；补全为 YYYY-MM-DD，已是完整格式则原样返回。

    日期落在「今天」之后时视为去年（如 1 月初抓到 12-31）；按上海时区的今天判断，
    与蛋卷的 A 股口径一致。无法识别的格式直接报错，不猜。
    """
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return raw
    m = re.fullmatch(r"(\d{2})-(\d{2})", raw)
    if not m:
        raise ValueError(f"无法识别的源日期格式：{raw!r}")
    month, day = int(m[1]), int(m[2])
    year = today.year if (month, day) <= (today.month, today.day) else today.year - 1
    return f"{year}-{month:02d}-{day:02d}"


def record_daily(root: Path, d: dict, today: date | None = None) -> Path:
    """每日历史落库（D2）：按**源日期**写 <数据目录>/valuation/YYYY-MM-DD.json。

    只存代码、日期、PE、PB（方案第 8 节 D2 口径）；蛋卷用 0 表示无数据，统一转 None，
    避免污染将来的分位序列。同源日期重跑覆盖（幂等，timer 补跑不产生重复档案）。
    档案名取响应内出现最多的源日期；一次响应内日期不同时各条目如实记录自己的 date。
    响应没有任何源日期时拒绝落库——宁缺勿假，不按机器日期冒充当天。
    """
    if today is None:
        today = date.today()  # 服务器与本机均已实测 Asia/Shanghai
    items = d.get("data", {}).get("items") or []
    dates = Counter(_norm_date(it["date"], today) for it in items if it.get("date"))
    if not dates:
        raise ValueError("蛋卷响应没有源日期，拒绝落库")
    day = dates.most_common(1)[0][0]
    slim = [{"index_code": x["index_code"], "date": _norm_date(x["date"], today) if x.get("date") else None,
             "pe": x.get("pe") or None, "pb": x.get("pb") or None} for x in items]
    payload = {"schema": 1, "source_date": day, "fetched_at": store.now_iso(),
               "count": len(slim), "items": slim}
    p = root / "valuation" / f"{day}.json"
    store.atomic_write(p, payload)
    return p


def local_3y_percentile(root: Path, index_code: str, current_pe: float) -> float | None:
    """用本地积累的历史算近 3 年 PE 分位。数据不足 3 年时返回 None 并注明。root 为数据目录。"""
    import datetime as dt
    vd = root / "valuation"
    if not vd.is_dir():
        return None
    cutoff = dt.date.today() - dt.timedelta(days=1095)
    series = []
    for f in vd.glob("*.json"):
        try:
            day = f.stem
            if dt.date.fromisoformat(day) < cutoff:
                continue
            d = json.loads(f.read_text(encoding="utf-8"))
            for it in d.get("items", []):
                if it["index_code"] == index_code and it.get("pe"):
                    series.append(it["pe"])
        except (json.JSONDecodeError, OSError, ValueError):
            continue
    if len(series) < 100:   # 样本不足，不硬算
        return None
    below = sum(1 for v in series if v <= current_pe)
    return round(below / len(series) * 100, 1)
