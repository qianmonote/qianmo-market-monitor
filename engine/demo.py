"""A1 演示数据。全部为虚构，不对应任何真实行情、持仓或账户。

字段形状与行情页、事件页、估值页实际读取的字段一致。日期相对「今天」生成，
这样日历事件不会过期；价格序列按代码做确定性伪随机，同一代码每次结果相同。
"""
from __future__ import annotations

import random
from datetime import date, timedelta

DEMO_NOTE = "演示数据（虚构），不对应真实行情"

# 持仓为虚构占位，成本与份额无真实含义
HOLDINGS = [
    {"symbol": "demo-a", "name": "演示指数基金 A", "cost": 1.0000, "shares": 1000},
    {"symbol": "demo-b", "name": "演示指数基金 B", "cost": 2.0000, "shares": 500},
]
WATCH = [
    {"symbol": "demo-a", "name": "演示指数基金 A", "type": "lof"},
    {"symbol": "demo-b", "name": "演示指数基金 B", "type": "lof"},
    {"symbol": "demo-c", "name": "演示指数 C", "type": "index"},
    {"symbol": "demo-d", "name": "演示指数 D", "type": "index"},
    {"symbol": "demo-e", "name": "演示指数 E", "type": "index"},
]
BASE = {"demo-a": 1.05, "demo-b": 1.9, "demo-c": 3200.0, "demo-d": 5400.0, "demo-e": 12000.0}


def _today() -> date:
    return date.today()


def config() -> dict:
    t = _today()
    return {
        "demo": True,
        "note": DEMO_NOTE,
        "watchlist": WATCH,
        "holdings": HOLDINGS,
        "holdings_note": "演示持仓为虚构占位",
        "events": [
            {"name": "演示事件 1", "date": (t + timedelta(days=2)).isoformat(), "note": "演示日历事件"},
            {"name": "演示事件 2", "date": (t + timedelta(days=9)).isoformat(), "note": "演示日历事件"},
        ],
    }


def quote(symbol: str) -> dict | None:
    if symbol not in BASE:
        return None
    rnd = random.Random(symbol)
    px = BASE[symbol]
    pts = []
    d = _today() - timedelta(days=90)
    while len(pts) < 60:
        d += timedelta(days=1)
        if d.weekday() >= 5:
            continue
        px *= 1 + rnd.uniform(-0.012, 0.012)
        pts.append({"date": d.isoformat(), "value": round(px, 4)})
    vals = [p["value"] for p in pts]
    cur = vals[-1]
    lo, hi = min(vals), max(vals)
    meta = next(w for w in WATCH if w["symbol"] == symbol)
    return {
        "symbol": symbol, "type": meta["type"], "name": meta["name"], "demo": True,
        "current": cur,
        "realtime": {"current": cur, "prev_close": vals[-2], "change": round(cur - vals[-2], 4),
                     "change_pct": round((cur / vals[-2] - 1) * 100, 2), "time": ""},
        "stats": {"low": lo, "high": hi,
                  "percentile": round((cur - lo) / (hi - lo) * 100, 1) if hi > lo else 50.0,
                  "drawdown_from_high": round((cur / hi - 1) * 100, 1),
                  "off_low": round((cur / lo - 1) * 100, 1)},
        "series": pts,
    }


def _ev(days_ago: int, hhmm: str, symbol: str, name: str, tf: str, kind: str, event: str, **kw) -> dict:
    day = (_today() - timedelta(days=days_ago)).isoformat()
    cn_kind = "顶部" if kind == "top" else "底部"
    cn_ev = {"form": "成立", "fail": "失效", "reconfirm": "再确认", "takeover": "接替"}[event]
    e = {"symbol": symbol, "name": name, "tf": tf, "kind": kind, "event": event, "date": day,
         "ts": f"{day}T{hhmm}:00", "provisional": False, "secondary": False,
         "text": f"演示：{cn_kind}结构{cn_ev}", "note": DEMO_NOTE}
    e.update(kw)
    return e


def events() -> dict:
    """最新在前。覆盖四种事件类型、两个方向、三个周期和非为准记录。"""
    evs = [
        _ev(0, "15:00", "demo-a", "演示指数基金 A", "day", "bottom", "form"),
        _ev(1, "15:00", "demo-c", "演示指数 C", "day", "bottom", "form"),
        _ev(2, "11:30", "demo-d", "演示指数 D", "m60", "top", "reconfirm", secondary=True),
        _ev(3, "15:00", "demo-d", "演示指数 D", "m120", "top", "takeover"),
        _ev(4, "10:30", "demo-d", "演示指数 D", "m60", "top", "form"),
        _ev(5, "15:00", "demo-e", "演示指数 E", "day", "top", "fail"),
        _ev(9, "15:00", "demo-e", "演示指数 E", "day", "top", "form"),
        _ev(12, "14:00", "demo-c", "演示指数 C", "m60", "bottom", "fail", backfill=True, secondary=True),
    ]
    # 统计按自选标的与结构状态计算，不从事件行反推
    symbols = [w["symbol"] for w in WATCH]
    active = sum(1 for s in symbols if structure(s)["ruling"])
    return {"demo": True, "events": evs,
            "summary": {"active": active, "checked": len(symbols), "total": len(symbols)},
            "note": DEMO_NOTE}


def structure(symbol: str) -> dict:
    states = {
        "demo-a": ("day", "bottom", {"day": "bull", "m120": None, "m60": "bear"}),
        "demo-c": ("day", "bottom", {"day": "bull", "m120": "bull", "m60": None}),
        "demo-d": ("m120", "top", {"day": None, "m120": "bear", "m60": "bear"}),
        "demo-e": (None, None, {"day": "bull", "m120": None, "m60": None}),
    }
    tf, kind, st = states.get(symbol, (None, None, {"day": None, "m120": None, "m60": None}))
    out = {"symbol": symbol, "demo": True,
           "tf": {k: ({"state": v} if v else None) for k, v in st.items()},
           "ruling": None}
    if tf:
        since = (_today() - timedelta(days=3)).isoformat()
        out["ruling"] = {"tf": tf, "kind": kind, "note": DEMO_NOTE, "since": since, "fails": 0}
    return out


_VAL = [
    ("DEMO01", "演示估值指数 1", 11.2, 18.0, 1.3, 22.0, 12.0, 3.1, 0.9, "low"),
    ("DEMO02", "演示估值指数 2", 17.5, 55.0, 2.1, 48.0, 13.5, 2.0, 1.4, "mid"),
    ("DEMO03", "演示估值指数 3", 31.0, 91.0, 4.2, 88.0, 14.0, 0.8, 2.2, "high"),
    ("DEMO04", "演示估值指数 4", 25.4, 47.5, 3.0, 52.0, 11.8, 1.5, 1.8, "mid"),
    ("DEMO05", "演示估值指数 5", 9.8, 9.5, 0.9, 12.0, 9.6, 4.8, 0.7, "low"),
]
_EVA_CN = {"low": "偏低", "mid": "适中", "high": "偏高"}


def valuation_all() -> dict:
    day = _today().isoformat()
    items = [{"index_code": c, "name": n, "pe": pe, "pe_percentile": pep, "pb": pb, "pb_percentile": pbp,
              "roe": roe, "dividend_yield": dy, "peg": peg, "eva_type": ev, "eva_cn": _EVA_CN[ev],
              "date": day, "focus": i < 3} for i, (c, n, pe, pep, pb, pbp, roe, dy, peg, ev) in enumerate(_VAL)]
    return {"demo": True, "items": items, "updated": day, "source_date": day}


def valuation_focus() -> dict:
    d = valuation_all()
    return {"demo": True, "items": [x for x in d["items"] if x["focus"]], "updated": d["updated"]}
