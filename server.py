"""行情监控 GOLD DESK 服务端

两种模式（GOLD_DESK_MODE）：
- demo（默认）：全部使用虚构演示数据，不联网，不读任何真实数据。
- snapshot：只读 engine.refresh 定时任务写下的公开行情与估值快照（GOLD_DESK_DATA_DIR）。
  没有持仓，没有规则引擎，因此结构事件为空，页面如实显示「无事件」。

共同约束：只读，没有写接口；只绑定回环地址，默认端口 8022（GOLD_DESK_PORT 可改）；
请求处理中不访问外部网络，所有外部数据只由定时任务获取。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from engine import demo, store

ROOT = Path(__file__).resolve().parent
MODE = os.environ.get("GOLD_DESK_MODE", "demo")
SYMBOL_RE = re.compile(r"^[A-Za-z0-9._^-]{1,32}$")
CONFIG = ROOT / "config" / "public_symbols.json"

if MODE not in ("demo", "snapshot"):
    raise SystemExit(f"GOLD_DESK_MODE 只能是 demo 或 snapshot，收到 {MODE!r}")

app = FastAPI(title="qianmo-market-monitor", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")


def _page(name: str) -> FileResponse:
    return FileResponse(ROOT / "static" / name, headers={"Cache-Control": "no-store"})


def _whitelist() -> list[dict]:
    return json.loads(CONFIG.read_text(encoding="utf-8"))["quotes"]


@app.get("/market")
def market_page() -> FileResponse:
    return _page("market.html")


@app.get("/market/events")
def market_events_page() -> FileResponse:
    return _page("market-events.html")


@app.get("/market/valuation")
def market_valuation_page() -> FileResponse:
    return _page("market-valuation.html")


@app.get("/api/market/watchlist")
def api_watchlist() -> dict:
    if MODE == "demo":
        return demo.config()
    return {"demo": False, "mode": MODE, "watchlist": _whitelist(), "holdings": [], "events": [],
            "holdings_note": "云端不含持仓"}


@app.get("/api/market/events")
def api_events() -> dict:
    if MODE == "demo":
        return demo.events()
    return {"demo": False, "events": [], "summary": {"active": 0, "checked": 0, "total": 0},
            "note": "规则引擎尚未启用，暂无结构事件"}


@app.get("/api/market/structure/{symbol}")
def api_structure(symbol: str) -> dict:
    if not SYMBOL_RE.match(symbol):
        return {"error": "非法代码"}
    if MODE == "demo":
        return demo.structure(symbol)
    return {"symbol": symbol, "demo": False, "tf": {"day": None, "m120": None, "m60": None}, "ruling": None}


@app.get("/api/market/quote/{symbol}")
def api_quote(symbol: str) -> dict:
    if not SYMBOL_RE.match(symbol):
        return {"error": "非法代码"}
    if MODE == "demo":
        return demo.quote(symbol) or {"error": f"{symbol} 不在演示数据中"}
    snap = store.load(store.snap_dir() / "quotes.json") or {}
    e = (snap.get("items") or {}).get(symbol)
    if not e or not e.get("payload"):
        return {"error": f"{symbol} 尚无快照"}
    return {**e["payload"], "demo": False, "stale": store.is_stale(e), "fetched_at": e["fetched_at"],
            "source_time": e.get("source_time"), "last_error": None if e.get("ok") else e.get("error")}


@app.get("/api/market/valuation")
def api_valuation() -> dict:
    if MODE == "demo":
        return demo.valuation_focus()
    return _valuation_view("items_focus")


@app.get("/api/market/valuation/all")
def api_valuation_all() -> dict:
    if MODE == "demo":
        return demo.valuation_all()
    return _valuation_view("items_all")


def _valuation_view(key: str) -> dict:
    snap = store.load(store.snap_dir() / "valuation.json")
    if not snap or not snap.get("fetched_at"):
        return {"demo": False, "items": [], "error": "尚无估值快照", "stale": True}
    return {"demo": False, "items": snap.get(key, []), "stale": store.is_stale(snap),
            "source_date": snap.get("source_date"), "fetched_at": snap["fetched_at"],
            "updated": snap["fetched_at"][:10], "last_error": None if snap.get("ok") else snap.get("error")}


@app.get("/api/market/status")
def api_status() -> dict:
    """数据新鲜度：各来源最近成功时间、行情源自己的时间、是否过期。供页脚和排障使用。"""
    if MODE == "demo":
        return {"mode": "demo", "demo": True}
    q = (store.load(store.snap_dir() / "quotes.json") or {}).get("items") or {}
    v = store.load(store.snap_dir() / "valuation.json") or {}
    quotes = {s: {"ok": e.get("ok"), "stale": store.is_stale(e), "fetched_at": e.get("fetched_at"),
                  "source_time": e.get("source_time"), "error": e.get("error")} for s, e in q.items()}
    return {"mode": "snapshot", "demo": False, "quotes": quotes,
            "valuation": {"ok": v.get("ok"), "stale": store.is_stale(v), "fetched_at": v.get("fetched_at"),
                          "source_date": v.get("source_date"), "error": v.get("error")},
            "any_stale": any(x["stale"] for x in quotes.values()) or store.is_stale(v) or not quotes,
            "jobs": store.recent_jobs(10)}


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("GOLD_DESK_PORT", "8022"))
    print(f"行情监控 · GOLD DESK  http://127.0.0.1:{port}/market  [{MODE}]")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
