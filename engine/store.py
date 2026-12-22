"""快照存储：原子写入、读取、过期判断。数据目录由 GOLD_DESK_DATA_DIR 指定，默认项目下 data/。"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 超过该小时数没有成功更新即视为过期。取 80 小时，覆盖「周五收盘后到周一开盘前」的正常空档，
# 不会在周末把正常数据误标成过期；任务失败会另外立即标记过期。
STALE_HOURS = 80


def data_dir() -> Path:
    return Path(os.environ.get("GOLD_DESK_DATA_DIR") or ROOT / "data")


def snap_dir() -> Path:
    return data_dir() / "snapshots"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def atomic_write(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def load(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def age_hours(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        t = datetime.fromisoformat(iso)
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - t).total_seconds() / 3600


def is_stale(entry: dict | None) -> bool:
    """没有成功过、最近一次尝试失败、或太久没成功，都算过期。"""
    if not entry or not entry.get("fetched_at"):
        return True
    if not entry.get("ok", False):
        return True
    age = age_hours(entry["fetched_at"])
    return age is None or age > STALE_HOURS


def append_job(job: str, ok: bool, detail: str, keep: int = 2000) -> None:
    """追加一条任务记录（JSON Lines），超过 keep 行时截尾。"""
    p = data_dir() / "job_runs.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"ts": now_iso(), "job": job, "ok": ok, "detail": detail[:300]}, ensure_ascii=False)
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    lines.append(line)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text("\n".join(lines[-keep:]) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def recent_jobs(n: int = 10) -> list[dict]:
    p = data_dir() / "job_runs.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines()[-n:]:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out
