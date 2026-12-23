"""定时刷新公开行情与估值快照。

    python -m engine.refresh [quotes|valuation|all]

约定：
- 只读公开接口，不读任何持仓或私有数据；标的来自 config/public_symbols.json。
- 每个标的单独校验、单独失败。失败时保留上次成功的数据，只记录失败，不写空数据，
  也不把失败当成「没有结构」。
- 429 按 Retry-After 有限退避；403/401 不重试。一次任务内同一来源连续两次被拒绝则熔断，
  跳过其余标的，等下次定时再试。
- 同类任务互斥（按任务类型分文件锁）；重叠时后到的不执行，并记为失败（退出码 1），不冒充成功。
- 退出码：全部成功 0，有任何失败 1（systemd 会把单元标红，便于发现）。
"""
from __future__ import annotations

import argparse
import fcntl
import json
import math
import sys
import time
import urllib.error
from datetime import datetime
from pathlib import Path

from engine import market, store, valuation

CONFIG = Path(__file__).resolve().parent.parent / "config" / "public_symbols.json"
MIN_BARS = 30
RETRIES = 3
BACKOFF = (2, 5)          # 第 1、2 次失败后的等待秒数
RETRY_AFTER_CAP = 30      # 单次最多等 30 秒，再长就放弃本次


class Rejected(Exception):
    """来源明确拒绝（401/403/429 用尽重试），用于熔断。"""


def _retry(fn, *args):
    last: Exception | None = None
    for i in range(RETRIES):
        try:
            return fn(*args)
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (401, 403):
                raise Rejected(f"HTTP {e.code}") from e
            if e.code == 429:
                try:
                    wait = min(float(e.headers.get("Retry-After", "")), RETRY_AFTER_CAP)
                except ValueError:
                    wait = BACKOFF[min(i, len(BACKOFF) - 1)]
                if i == RETRIES - 1:
                    raise Rejected("HTTP 429") from e
                time.sleep(wait)
                continue
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError) as e:
            last = e
        if i < RETRIES - 1:
            time.sleep(BACKOFF[min(i, len(BACKOFF) - 1)])
    raise RuntimeError(f"{type(last).__name__}: {str(last)[:100]}")


def validate_daily(rows: list[dict]) -> None:
    """日线合法性：根数、数值、OHLC 关系、日期严格递增。不通过则抛 ValueError。"""
    if len(rows) < MIN_BARS:
        raise ValueError(f"日线只有 {len(rows)} 根，少于 {MIN_BARS}")
    prev = ""
    for r in rows:
        o, c, h, lo = r["open"], r["close"], r["high"], r["low"]
        if not all(math.isfinite(x) and x > 0 for x in (o, c, h, lo)):
            raise ValueError(f"{r['date']} 价格非正数或非数值")
        if h < max(o, c, lo) - 1e-9 or lo > min(o, c, h) + 1e-9:
            raise ValueError(f"{r['date']} OHLC 关系不合法")
        if r["date"] <= prev:
            raise ValueError(f"日期未递增或重复：{prev} → {r['date']}")
        prev = r["date"]


def _fmt_source_time(raw: str) -> str:
    try:
        return datetime.strptime(raw, "%Y%m%d%H%M%S").strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return ""


def fetch_quote(item: dict) -> tuple[dict, str]:
    """返回 (payload, source_time)。source_time 是行情源自己的时间，不是请求时间。"""
    sym, typ = item["symbol"], item["type"]
    if typ == "spot":
        spot = _retry(market.spot_metal, sym)
        price = spot.get("price_usd")
        if not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
            raise ValueError("现货价格无效")
        return ({"symbol": sym, "type": typ, "name": item["name"], "current": price, "spot": spot},
                str(spot.get("updated_at") or ""))
    rows = _retry(market.market_daily, sym, 60)
    validate_daily(rows)
    rt = _retry(market.realtime_quote, sym)       # 取不到时回落最后一根日线，并如实标注
    series = [r["close"] for r in rows]
    cur = rt["current"] if rt else series[-1]
    src = _fmt_source_time(rt["time"]) if rt else rows[-1]["date"]
    return ({"symbol": sym, "type": typ, "name": item["name"], "current": cur, "realtime": rt,
             "stats": market.percentile_stats(series, cur),
             "series": [{"date": r["date"], "value": r["close"]} for r in rows[-60:]]}, src)


def refresh_quotes() -> bool:
    path = store.snap_dir() / "quotes.json"
    snap = store.load(path) or {"schema": 1, "items": {}}
    items = snap.setdefault("items", {})
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))["quotes"]
    all_ok, rejected = True, 0
    for it in cfg:
        sym = it["symbol"]
        old = items.get(sym, {})
        attempted = store.now_iso()
        if rejected >= 2:
            items[sym] = {**old, "ok": False, "attempted_at": attempted, "error": "熔断：来源连续拒绝，本次跳过"}
            all_ok = False
            continue
        try:
            payload, src = fetch_quote(it)
            items[sym] = {"name": it["name"], "type": it["type"], "ok": True, "error": None,
                          "attempted_at": attempted, "fetched_at": attempted, "source_time": src,
                          "payload": payload}
            rejected = 0
        except Rejected as e:
            rejected += 1
            all_ok = False
            items[sym] = {**old, "name": it["name"], "type": it["type"], "ok": False,
                          "attempted_at": attempted, "error": f"被来源拒绝：{e}"}
        except Exception as e:  # noqa: BLE001  单标的失败不影响其余，也不覆盖旧数据
            all_ok = False
            items[sym] = {**old, "name": it["name"], "type": it["type"], "ok": False,
                          "attempted_at": attempted, "error": f"{type(e).__name__}: {str(e)[:100]}"}
    live = {it["symbol"] for it in cfg}
    for gone in [k for k in items if k not in live]:      # 白名单移除的标的不再展示
        del items[gone]
    store.atomic_write(path, snap)
    bad = [s for s, v in items.items() if not v.get("ok")]
    store.append_job("quotes", all_ok, "全部成功" if all_ok else "失败：" + ",".join(bad))
    return all_ok


def refresh_valuation() -> bool:
    path = store.snap_dir() / "valuation.json"
    old = store.load(path) or {}
    attempted = store.now_iso()
    d, snap, ok, detail = None, None, False, ""
    try:
        d = _retry(valuation.fetch_all)
        raw = d.get("data", {}).get("items") or []
        if len(raw) < 10:
            raise ValueError(f"估值指数只有 {len(raw)} 个")
        snap = {"schema": 1, "ok": True, "error": None, "attempted_at": attempted, "fetched_at": attempted,
                "source_date": raw[0].get("date"), "items_all": valuation.all_rows(d),
                "items_focus": valuation.focus_rows(d)}
        ok, detail = True, f"{len(raw)} 个指数，源日期 {snap['source_date']}"
    except Exception as e:  # noqa: BLE001
        snap = {**old, "schema": 1, "ok": False, "attempted_at": attempted,
                "error": f"{type(e).__name__}: {str(e)[:100]}"}
        ok, detail = False, snap["error"]
    if ok:
        # D2 每日历史：少存一天就补不回来，落库失败要让任务标红；
        # 但新快照已抓到，仍写盘，不让展示回退。
        try:
            hist = valuation.record_daily(store.data_dir(), d)
            detail += f"，历史已记 {hist.name}"
        except Exception as e:  # noqa: BLE001
            ok = False
            detail += f"；历史落库失败：{type(e).__name__}: {str(e)[:80]}"
    store.atomic_write(path, snap)
    store.append_job("valuation", ok, detail)
    return ok


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("kind", nargs="?", default="all", choices=["quotes", "valuation", "all"])
    kind = ap.parse_args(argv).kind
    store.data_dir().mkdir(parents=True, exist_ok=True)
    # 按任务类型分锁：quotes 与 valuation 写不同文件，互不阻塞；只有同类任务重叠才跳过。
    # `all` 依次取两把锁，任何一把拿不到都按「被跳过」处理。
    kinds = ["quotes", "valuation"] if kind == "all" else [kind]
    locks, results = [], []
    try:
        for k in kinds:
            f = open(store.data_dir() / f"refresh-{k}.lock", "w")
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                f.close()
                # 跳过不算成功：数据没有更新，必须让失败可见
                store.append_job(k, False, "同类任务正在运行，本次未执行")
                print(f"{k}：同类刷新任务正在运行，本次未执行", file=sys.stderr)
                results.append(False)
                continue
            locks.append(f)
            results.append(refresh_quotes() if k == "quotes" else refresh_valuation())
    finally:
        for f in locks:
            f.close()
    ok = all(results)
    print("刷新完成：" + ("全部成功" if ok else "有失败，详见 job_runs.jsonl"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
