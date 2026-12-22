"""行情数据拉取：LOF/ETF 场内日线、场外基金净值、贵金属现货。

全部公开数据接口，只读事实（价格/净值/分位统计），不做任何预测或建议。
"""
from __future__ import annotations

import json
import urllib.request
from datetime import date, timedelta

UA = {"User-Agent": "Mozilla/5.0"}


def _get(url: str, referer: str = "", timeout: int = 20) -> bytes:
    h = {"User-Agent": UA["User-Agent"]}
    if referer:
        h["Referer"] = referer
    req = urllib.request.Request(url, headers=h)
    return urllib.request.urlopen(req, timeout=timeout).read()


def realtime_quote(symbol: str) -> dict | None:
    """腾讯实时行情 qt.gtimg.cn/q=：现价/昨收/涨跌幅/时间。A 股、LOF、指数可用；
    美股腾讯实时不返（返回空）→ 调用方回落 K 线末根；现货走 spot_metal。"""
    full = symbol if symbol.startswith(("sh", "sz", "us")) else ("sh" if symbol.startswith(("5", "6")) else "sz") + symbol
    try:
        raw = _get(f"https://qt.gtimg.cn/q={full}", "https://gu.qq.com/", 8).decode("gbk", errors="ignore")
        f = raw.split('"')[1].split("~")
        cur = float(f[3])
        if cur <= 0:
            return None
        return {"current": cur, "prev_close": float(f[4]), "change": float(f[31]),
                "change_pct": float(f[32]), "time": f[30]}      # time: YYYYMMDDHHMMSS
    except Exception:  # noqa: BLE001
        return None


def market_daily(symbol: str, days: int = 60) -> list[dict]:
    """腾讯接口日线。返回 [{date, open, close, high, low}] 升序。

    三种形态：
    - us 开头 → 美股指数/股票（usfqkline）
    - 5/6 开头 → 沪市；其余 → 深市（fqkline 前复权）
    - hk 开头 → 港股（fqkline）
    """
    start = (date.today() - timedelta(days=max(days * 2, 90))).isoformat()
    if symbol.startswith("us"):
        url = (f"https://web.ifzq.gtimg.cn/appstock/app/usfqkline/get"
               f"?param={symbol},day,{start},{date.today().isoformat()},{days + 30},qfq")
        d = json.loads(_get(url, "https://gu.qq.com/"))
        node = d.get("data", {}).get(symbol, {})
        rows = node.get("qfqday") or node.get("day") or []
    else:
        if not symbol.startswith(("sh", "sz", "hk")):
            full = ("sh" if symbol.startswith(("5", "6")) else "sz") + symbol
        else:
            full = symbol
        url = (f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
               f"?param={full},day,,,{days + 30},qfq")    # 数量式：含今日盘中那根；区间式永远不含今日
        d = json.loads(_get(url, "https://gu.qq.com/"))
        node = d.get("data", {}).get(full, {})
        rows = node.get("qfqday") or node.get("day") or []
    out = []
    for r in rows:
        try:
            out.append({"date": r[0], "open": float(r[1]), "close": float(r[2]),
                        "high": float(r[3]), "low": float(r[4])})
        except (ValueError, IndexError):
            continue
    return out


def fund_nav(code: str, days: int = 90) -> list[dict]:
    """天天基金：场外基金净值。返回 [{date, nav}] 升序。"""
    page = 1
    seen: dict[str, float] = {}
    need = max(days, 10)
    while len(seen) < need and page <= 3:
        url = (f"https://api.fund.eastmoney.com/f10/lsjz?fundCode={code}"
               f"&pageIndex={page}&pageSize=49")
        raw = _get(url, "http://fundf10.eastmoney.com/jjjz_161725.html").decode("utf-8")
        d = json.loads(raw).get("Data") or {}
        rows = d.get("LSJZList") or []
        if not rows:
            break
        for r in rows:
            seen[r["FSRQ"]] = float(r["DWJZ"])
        page += 1
    return [{"date": k, "nav": v} for k, v in sorted(seen.items())]


def yahoo_index(symbol: str, days: int = 60) -> list[dict]:
    """雅虎财经：美股指数日线（^GSPC 标普500 / ^NDX 纳指100）。"""
    import datetime as dt
    start = int((dt.datetime.now() - dt.timedelta(days=max(days * 2, 90))).timestamp())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?period1={start}&period2={int(dt.datetime.now().timestamp())}&interval=1d")
    d = json.loads(_get(url, "https://finance.yahoo.com/").decode())
    r = d["chart"]["result"][0]
    ts = r.get("timestamp") or []
    closes = r["indicators"]["quote"][0].get("close") or []
    out = []
    for t, c in zip(ts, closes):
        if c is None:
            continue
        out.append({"date": dt.datetime.fromtimestamp(t).date().isoformat(),
                    "close": round(float(c), 2)})
    return out


def spot_metal(symbol: str = "XAU") -> dict:
    """贵金属现货现价（USD）。XAU=黄金，XAG=白银。"""
    d = json.loads(_get(f"https://api.gold-api.com/price/{symbol}").decode())
    return {"name": d.get("name", symbol), "price_usd": d.get("price"),
            "updated_at": d.get("updatedAt")}


def percentile_stats(series: list[float], current: float) -> dict:
    """区间统计：最低/最高/分位/回撤。"""
    if not series:
        return {}
    lo, hi = min(series), max(series)
    span = hi - lo
    return {
        "low": lo, "high": hi,
        "percentile": round((current - lo) / span * 100, 1) if span else 50.0,
        "drawdown_from_high": round((current / hi - 1) * 100, 1) if hi else None,
        "off_low": round((current / lo - 1) * 100, 1) if lo else None,
    }
