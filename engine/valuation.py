"""估值数据：蛋卷指数估值（PE/PB/分位/评级）+ 本地序列积累。

蛋卷公开接口 https://danjuanfunds.com/djapi/index_eva/dj 返回 63 个指数：
  pe / pb / pe_percentile / pb_percentile / roe / eva_type（high/low/mid）
注意：其 pe_percentile 是**全历史口径**（begin_at≈2016-08，约 10 年），
非近 3 年。本地每日落库积累，序列满 3 年后可另算「近 3 年分位」。
"""
from __future__ import annotations

import json
import urllib.request
from datetime import date
from pathlib import Path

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


def save_snapshot(root: Path, d: dict) -> Path:
    """每日落库：data/valuation/YYYY-MM-DD.json——积累本地序列，未来算近3年分位。"""
    day = date.today().isoformat()
    p = root / "data" / "valuation" / f"{day}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        items = d["data"]["items"]
        slim = [{"index_code": x["index_code"], "name": x["name"], "pe": x.get("pe"),
                 "pe_percentile": x.get("pe_percentile"), "pb": x.get("pb"),
                 "eva_type": x.get("eva_type")} for x in items]
        p.write_text(json.dumps({"date": day, "items": slim}, ensure_ascii=False),
                     encoding="utf-8")
    return p


def local_3y_percentile(root: Path, index_code: str, current_pe: float) -> float | None:
    """用本地积累的快照算近 3 年 PE 分位。数据不足 3 年时返回 None 并注明。"""
    import datetime as dt
    vd = root / "data" / "valuation"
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
