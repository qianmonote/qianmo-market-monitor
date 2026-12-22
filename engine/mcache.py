"""行情接口双层缓存（内存 + 磁盘），stale-while-revalidate。

目的：/market 页面打开不空白。请求先回缓存：
- 新鲜（TTL 内）→ 直接返回
- 过期但有旧值 → 先回旧值，后台线程刷新，下次请求拿到新值
- 无任何缓存 → 同步拉一次并落缓存（仅冷启动第一次）

磁盘层让 uvicorn 重启后首开也即时（读上次落盘的响应）。
error 响应不落缓存，出错时行为与无缓存版一致。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data" / "cache" / "market"

_MEM: dict[str, tuple[float, dict]] = {}
_INFLIGHT: set[str] = set()
_LOCK = threading.Lock()


def _load_disk(key: str) -> tuple[float, dict] | None:
    p = DIR / f"{key}.json"
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return float(d["ts"]), d["data"]
    except (json.JSONDecodeError, KeyError, TypeError, OSError):
        return None


def _save(key: str, ts: float, data: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIR / f"{key}.tmp"
    tmp.write_text(json.dumps({"ts": ts, "data": data}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(DIR / f"{key}.json")


def _refresh(key: str, fetch: Callable[[], dict]) -> None:
    try:
        data = fetch()
        if isinstance(data, dict) and "error" not in data:
            _save(key, time.time(), data)
            with _LOCK:
                _MEM[key] = (time.time(), data)
    except Exception:  # noqa: BLE001  刷新失败留着旧值，下次请求再试
        pass
    finally:
        with _LOCK:
            _INFLIGHT.discard(key)


def drop(key: str) -> None:
    """移除内存缓存条目（配合自选删除，避免重加时拿到旧值）。"""
    with _LOCK:
        _MEM.pop(key, None)


def cached(key: str, ttl: int, fetch: Callable[[], dict]) -> dict:
    now = time.time()
    with _LOCK:
        hit = _MEM.get(key)
    if hit is None:
        hit = _load_disk(key)
        if hit:
            with _LOCK:
                _MEM[key] = hit
    if hit:
        ts, data = hit
        if now - ts < ttl:
            return data
        # 过期：先回旧值，后台刷新；同 key 去重，防页面并发请求打爆上游
        with _LOCK:
            if key not in _INFLIGHT:
                _INFLIGHT.add(key)
                threading.Thread(target=_refresh, args=(key, fetch), daemon=True).start()
        return data
    data = fetch()
    if isinstance(data, dict) and "error" not in data:
        _save(key, time.time(), data)
        with _LOCK:
            _MEM[key] = (time.time(), data)
    return data
