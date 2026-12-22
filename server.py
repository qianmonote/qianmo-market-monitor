"""行情监控 GOLD DESK 服务端（A1 本地隔离版）

- 默认全部使用虚构演示数据，启动和页面不需要网络，也不读取任何真实持仓、日志或凭据。
- 只读：没有任何写接口（自选增删在云端首版关闭）。
- 只绑定回环地址，默认端口 8022（避开现有销售 Copilot 的 8020），可用 GOLD_DESK_PORT 改。
- GOLD_DESK_LIVE=1 时，演示标的以外的代码和估值接口改走公开行情源（腾讯/蛋卷等），
  经 mcache 缓存；该路径 A1 不作为验收项。
"""
from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from engine import demo

ROOT = Path(__file__).resolve().parent
LIVE = os.environ.get("GOLD_DESK_LIVE") == "1"
SYMBOL_RE = re.compile(r"^[A-Za-z0-9._^-]{1,32}$")

app = FastAPI(title="qianmo-market-monitor", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")


def _page(name: str) -> FileResponse:
    return FileResponse(ROOT / "static" / name, headers={"Cache-Control": "no-store"})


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
    return demo.config()


@app.get("/api/market/events")
def api_events() -> dict:
    return demo.events()


@app.get("/api/market/structure/{symbol}")
def api_structure(symbol: str) -> dict:
    if not SYMBOL_RE.match(symbol):
        return {"error": "非法代码"}
    return demo.structure(symbol)


def _live_quote(symbol: str) -> dict:
    from engine import market, mcache

    def compute() -> dict:
        rows = market.market_daily(symbol)
        series = [r["close"] for r in rows]
        if not series:
            return {"error": f"{symbol} 没有取到行情数据"}
        rt = market.realtime_quote(symbol)
        cur = rt["current"] if rt and rt.get("current") else series[-1]
        return {"symbol": symbol, "name": symbol, "current": cur, "realtime": rt,
                "stats": market.percentile_stats(series, cur),
                "series": [{"date": r["date"], "value": r["close"]} for r in rows[-60:]]}

    try:
        return mcache.cached(f"quote-{symbol}", ttl=300, fetch=compute)
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {str(e)[:120]}"}


@app.get("/api/market/quote/{symbol}")
def api_quote(symbol: str) -> dict:
    if not SYMBOL_RE.match(symbol):
        return {"error": "非法代码"}
    q = demo.quote(symbol)
    if q:
        return q
    return _live_quote(symbol) if LIVE else {"error": f"{symbol} 不在演示数据中（未开启 GOLD_DESK_LIVE）"}


def _live_valuation(kind: str) -> dict:
    from engine import mcache, valuation

    def compute() -> dict:
        d = valuation.fetch_all()
        if kind == "all":
            items = d.get("data", {}).get("items") or [{}]
            return {"items": valuation.all_rows(d), "updated": date.today().isoformat(),
                    "source_date": items[0].get("date")}
        return {"items": valuation.focus_rows(d), "updated": date.today().isoformat()}

    try:
        return mcache.cached(f"valuation-{kind}", ttl=3600, fetch=compute)
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {str(e)[:120]}", "items": []}


@app.get("/api/market/valuation")
def api_valuation() -> dict:
    return _live_valuation("focus") if LIVE else demo.valuation_focus()


@app.get("/api/market/valuation/all")
def api_valuation_all() -> dict:
    return _live_valuation("all") if LIVE else demo.valuation_all()


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("GOLD_DESK_PORT", "8022"))
    print(f"行情监控 · GOLD DESK  http://127.0.0.1:{port}/market  "
          f"[{'LIVE 公开行情源' if LIVE else '演示数据'}]")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
