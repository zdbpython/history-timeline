#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可复跑的「历史大事件」数据抓取脚本（仅依赖 Python 标准库）。

用法示例：
  python scripts/fetch_sources.py --source all
  python scripts/fetch_sources.py --source muffinlabs --workers 4
  python scripts/fetch_sources.py --source history-cn
  python scripts/fetch_sources.py --probe --proxy http://127.0.0.1:7899

设计要点：
  * 原始响应写入 data/raw/<source>/，不直接入库；
  * 已有且能解析的文件默认跳过，实现断点续跑；
  * 单源失败只记日志，不中断其它源；
  * 全局令牌桶限速，默认 3 请求/秒，Muffinlabs 礼貌抓取；
  * 网络受限时可通过 --proxy 指定本地代理；未配置代理也能跑中文源。
"""
from __future__ import annotations

import argparse
import calendar
import json
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
UA = "history-timeline-builder/1.0 (local research; polite crawler)"

BAIKE_MONTH_URL = "https://baike.baidu.com/cms/home/eventsOnHistory/{mm}.json"
MUFFIN_DAY_URL = "https://history.muffinlabs.com/date/{m}/{d}"
API_NINJAS_URL = "https://api.api-ninjas.com/v1/historicalevents"
WIKIMEDIA_SPOT_DATES = ((7, 20), (10, 1), (12, 17), (8, 15))
HISTORY_CN_FILES = ("merged.json", "wiki-zh-Hans.json")
HISTORY_CN_URLS = {
    "merged.json": [
        "https://gcore.jsdelivr.net/gh/coco23888/history-today-cn@main/data/merged.json",
        "https://gh-proxy.com/https://raw.githubusercontent.com/coco23888/history-today-cn/main/data/merged.json",
        "https://raw.githubusercontent.com/coco23888/history-today-cn/main/data/merged.json",
    ],
    "wiki-zh-Hans.json": [
        "https://gcore.jsdelivr.net/gh/coco23888/history-today-cn@main/data/wiki-zh-Hans.json",
        "https://gh-proxy.com/https://raw.githubusercontent.com/coco23888/history-today-cn/main/data/wiki-zh-Hans.json",
        "https://raw.githubusercontent.com/coco23888/history-today-cn/main/data/wiki-zh-Hans.json",
    ],
}


class RateLimiter:
    """简单全局限速器：保证相邻请求至少间隔 min_interval 秒。"""

    def __init__(self, min_interval: float) -> None:
        self.min_interval = max(0.0, min_interval)
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            if now < self._next:
                delay = self._next - now
                time.sleep(delay)
                now = time.monotonic()
            self._next = now + self.min_interval


_LIMITER = RateLimiter(0.34)


def _build_opener(proxy: str | None):
    handlers: list[Any] = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener(*handlers)


def http_get(
    url: str,
    *,
    proxy: str | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 40,
    retries: int = 3,
) -> tuple[bytes, int, str]:
    """返回 (body, status, final_url)，失败抛出最后一次异常。"""
    hdrs = {
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    if headers:
        hdrs.update(headers)
    opener = _build_opener(proxy)
    last_err: Exception | None = None
    for attempt in range(retries):
        _LIMITER.wait()
        req = urllib.request.Request(url, headers=hdrs, method="GET")
        try:
            with opener.open(req, timeout=timeout) as resp:
                body = resp.read()
                status = getattr(resp, "status", 200) or 200
                if status >= 400:
                    raise urllib.error.HTTPError(url, status, f"HTTP {status}", resp.headers, None)
                return body, status, resp.geturl()
        except urllib.error.HTTPError as exc:
            last_err = exc
            # 4xx 除 429/408 外不重试；429/5xx 退避
            if exc.code not in (408, 425, 429) and exc.code < 500:
                break
            time.sleep((2 ** attempt) + random.uniform(0.2, 0.7))
        except Exception as exc:  # URLError, timeout, ssl ...
            last_err = exc
            time.sleep((2 ** attempt) + random.uniform(0.2, 0.7))
    raise RuntimeError(f"GET failed: {url} :: {last_err}")


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _valid_json(path: Path) -> bool:
    try:
        if path.stat().st_size < 20:
            return False
        with path.open("r", encoding="utf-8") as fh:
            json.load(fh)
        return True
    except Exception:
        return False


def fetch_baike(*, proxy: str | None, force: bool) -> tuple[int, int]:
    out_dir = RAW / "baike"
    ok = skipped = 0
    for m in range(1, 13):
        mm = f"{m:02d}"
        path = out_dir / f"{mm}.json"
        if not force and _valid_json(path):
            skipped += 1
            continue
        url = BAIKE_MONTH_URL.format(mm=mm)
        try:
            body, status, final = http_get(
                url,
                proxy=proxy,
                headers={"Referer": "https://baike.baidu.com/calendar"},
            )
            data = json.loads(body.decode("utf-8"))
            if not isinstance(data, dict) or mm not in data:
                raise ValueError("unexpected Baidu payload")
            _atomic_write(path, body)
            ok += 1
            print(f"[baike] {mm} OK {len(body)} bytes -> {path.name}")
        except Exception as exc:
            print(f"[baike] {mm} FAILED: {exc}", file=sys.stderr)
    return ok, skipped


def fetch_muffinlabs(*, proxy: str | None, force: bool, workers: int) -> tuple[int, int]:
    out_dir = RAW / "muffinlabs"
    tasks: list[tuple[int, int, Path]] = []
    for m in range(1, 13):
        for d in range(1, calendar.monthrange(2024, m)[1] + 1):
            tasks.append((m, d, out_dir / f"{m:02d}-{d:02d}.json"))

    pending = [t for t in tasks if force or not _valid_json(t[2])]
    skipped = len(tasks) - len(pending)
    ok = 0
    lock = threading.Lock()

    def one(task: tuple[int, int, Path]) -> str:
        m, d, path = task
        url = MUFFIN_DAY_URL.format(m=m, d=d)
        try:
            body, status, final = http_get(url, proxy=proxy, timeout=30)
            data = json.loads(body.decode("utf-8"))
            if not isinstance(data, dict) or "data" not in data:
                raise ValueError("unexpected Muffinlabs payload")
            _atomic_write(path, body)
            with lock:
                nonlocal ok
                ok += 1
            return f"{m:02d}-{d:02d} OK {len(body)}"
        except Exception as exc:
            return f"{m:02d}-{d:02d} FAILED {exc}"

    if pending:
        with ThreadPoolExecutor(max_workers=max(1, min(workers, 6))) as pool:
            futures = [pool.submit(one, t) for t in pending]
            for idx, fut in enumerate(as_completed(futures), 1):
                msg = fut.result()
                if "FAILED" in msg:
                    print(f"[muffinlabs] {msg}", file=sys.stderr)
                elif idx % 30 == 0 or idx == len(futures):
                    print(f"[muffinlabs] progress {idx}/{len(futures)} :: {msg}")
    return ok, skipped


def fetch_history_cn(*, proxy: str | None, force: bool) -> tuple[int, int, int]:
    out_dir = RAW / "history-today-cn"
    ok = skipped = failed = 0
    for name in HISTORY_CN_FILES:
        path = out_dir / name
        if not force and _valid_json(path):
            skipped += 1
            continue
        last_err: Exception | None = None
        for url in HISTORY_CN_URLS[name]:
            try:
                body, status, final = http_get(url, proxy=proxy, timeout=180, retries=2)
                data = json.loads(body.decode("utf-8"))
                if name.startswith("merged") and not (
                    isinstance(data, dict) and "7-20" in data and "entries" in data["7-20"]
                ):
                    raise ValueError("merged.json schema mismatch")
                if name.startswith("wiki") and not (
                    isinstance(data, dict) and "7-20" in data and "events" in data["7-20"]
                ):
                    raise ValueError("wiki-zh-Hans.json schema mismatch")
                _atomic_write(path, body)
                ok += 1
                print(f"[history-cn] {name} OK {len(body)} bytes via {final}")
                last_err = None
                break
            except Exception as exc:
                last_err = exc
                print(f"[history-cn] {name} mirror failed: {url} :: {exc}", file=sys.stderr)
        if last_err is not None:
            failed += 1
    return ok, skipped, failed


def fetch_api_ninjas(*, proxy: str | None, force: bool) -> tuple[int, int]:
    """需密钥源的接口实现；未配置 API_NINJAS_KEY 时安全跳过，不阻塞其它源。"""
    key = os.environ.get("API_NINJAS_KEY", "").strip()
    if not key:
        print("[api-ninjas] skipped: 未配置 API_NINJAS_KEY（需注册 https://api-ninjas.com/ 后设置环境变量）")
        return 0, 0
    out_dir = RAW / "api-ninjas"
    tasks: list[tuple[int, int, Path]] = []
    for m in range(1, 13):
        for d in range(1, calendar.monthrange(2024, m)[1] + 1):
            tasks.append((m, d, out_dir / f"{m:02d}-{d:02d}.json"))
    pending = [t for t in tasks if force or not _valid_json(t[2])]
    skipped = len(tasks) - len(pending)
    ok = 0
    for m, d, path in pending:
        url = f"{API_NINJAS_URL}?month={m:02d}&day={d:02d}"
        try:
            body, status, final = http_get(url, proxy=proxy, headers={"X-Api-Key": key}, timeout=30)
            data = json.loads(body.decode("utf-8"))
            if not isinstance(data, list):
                raise ValueError("unexpected API Ninjas payload")
            _atomic_write(path, body)
            ok += 1
            print(f"[api-ninjas] {m:02d}-{d:02d} OK items={len(data)}")
        except Exception as exc:
            print(f"[api-ninjas] {m:02d}-{d:02d} FAILED: {exc}", file=sys.stderr)
    return ok, skipped


def fetch_wikimedia_spot(*, proxy: str | None, force: bool) -> tuple[int, int]:
    """官方 API 重点日期抽查；不批量入库，只保留 4 个验收日的原始响应。"""
    out_dir = RAW / "wikimedia"
    ok = skipped = 0
    for m, d in WIKIMEDIA_SPOT_DATES:
        path = out_dir / f"{m:02d}-{d:02d}.json"
        if not force and _valid_json(path):
            skipped += 1
            continue
        url = f"https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/events/{m}/{d}"
        try:
            body, status, final = http_get(url, proxy=proxy, timeout=45)
            data = json.loads(body.decode("utf-8"))
            if not isinstance(data, dict) or "events" not in data:
                raise ValueError("unexpected Wikimedia payload")
            _atomic_write(path, body)
            ok += 1
            print(f"[wikimedia-spot] {m:02d}-{d:02d} OK events={len(data['events'])} bytes={len(body)}")
        except Exception as exc:
            print(f"[wikimedia-spot] {m:02d}-{d:02d} FAILED: {exc}", file=sys.stderr)
    return ok, skipped


def _count_items(obj: dict, day: Any) -> int:
    if isinstance(day, dict):
        return len(day.get("entries") or day.get("events") or [])
    return len(day) if isinstance(day, list) else 0


def probe_sources(*, proxy: str | None) -> None:
    """实测候选源并写入 data/source_status.json。仅取小样本，不落大文件。"""
    tests = [
        {
            "name": "Wikimedia OnThisDay API",
            "url": "https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/events/7/20",
            "headers": {"Accept": "application/json"},
            "kind": "json",
            "year_field": True,
            "note": "官方 API，无 key；需外网/代理。",
        },
        {
            "name": "Muffinlabs History API",
            "url": "https://history.muffinlabs.com/date/7/20",
            "kind": "json",
            "year_field": True,
            "note": "免费；Wikipedia 衍生；按天请求。",
        },
        {
            "name": "Baidu Baike CMS",
            "url": BAIKE_MONTH_URL.format(mm="07"),
            "headers": {"Referer": "https://baike.baidu.com/calendar"},
            "kind": "json",
            "year_field": True,
            "note": "中文；官方 CMS 静态 JSON；按月份请求。",
        },
        {
            "name": "history-today-cn GitHub dataset",
            "url": HISTORY_CN_URLS["merged.json"][0],
            "kind": "json",
            "year_field": True,
            "note": "中文开源数据集；62,927 条；CC BY-SA 4.0；已作为主源。",
        },
        {
            "name": "Wikidata SPARQL",
            "url": "https://query.wikidata.org/sparql?format=json&query=SELECT%20%3Fitem%20WHERE%20%7B%3Fitem%20wdt%3AP31%20wd%3AQ5%7D%20LIMIT%201",
            "kind": "json",
            "year_field": True,
            "note": "结构化程度最高，但本机网络/代理均未能稳定连通；需放行 query.wikidata.org。",
        },
        {
            "name": "API Ninjas Historical Events",
            "url": "https://api.api-ninjas.com/v1/historicalevents?month=07&day=20",
            "kind": "json",
            "year_field": True,
            "note": "需 API Key，免费额度有限；未配置 key 时 400。",
        },
        {
            "name": "OnThisDay.com",
            "url": "https://www.onthisday.com/",
            "kind": "html",
            "year_field": True,
            "note": "可爬网页，但本机直连超时，未采用。",
        },
        {
            "name": "History.com This Day in History",
            "url": "https://www.history.com/this-day-in-history",
            "kind": "html",
            "year_field": True,
            "note": "可爬网页，返回 406/403，未采用。",
        },
    ]
    results = []
    for t in tests:
        started = time.time()
        status = 0
        size = 0
        sample = None
        error = ""
        final_url = t["url"]
        try:
            body, status, final_url = http_get(
                t["url"],
                proxy=proxy,
                headers=t.get("headers"),
                timeout=45,
                retries=1,
            )
            size = len(body)
            if t["kind"] == "json":
                obj = json.loads(body.decode("utf-8"))
                sample = obj
            results.append(
                {
                    "name": t["name"],
                    "url": t["url"],
                    "http_status": status,
                    "bytes": size,
                    "latency_ms": int((time.time() - started) * 1000),
                    "kind": t["kind"],
                    "has_year_field": t["year_field"],
                    "available": 200 <= status < 300 and size > 500,
                    "via_proxy": bool(proxy),
                    "note": t["note"],
                }
            )
        except Exception as exc:
            error = str(exc)
            results.append(
                {
                    "name": t["name"],
                    "url": t["url"],
                    "http_status": status or 0,
                    "bytes": size,
                    "latency_ms": int((time.time() - started) * 1000),
                    "kind": t["kind"],
                    "has_year_field": t["year_field"],
                    "available": False,
                    "via_proxy": bool(proxy),
                    "error": error,
                    "note": t["note"],
                }
            )
        print(f"[probe] {t['name']}: status={status or 0} bytes={size} err={error[:120]}")

    # 对可用 JSON 源做字段质量抽检，不允许只有“月-日”没有“年”的源进入主库。
    quality = {}
    for r in results:
        if not r.get("available") or r["kind"] != "json":
            continue
        name = r["name"]
        try:
            if name == "Muffinlabs History API":
                obj = json.loads(http_get(r["url"], proxy=proxy, retries=1)[0].decode("utf-8"))
                events = obj.get("data", {}).get("Events", [])
                quality[name] = {
                    "sample_items": len(events),
                    "year_present": sum(1 for e in events if str(e.get("year", "")).strip()),
                    "sample_year": events[0].get("year") if events else None,
                }
            elif name == "Baidu Baike CMS":
                obj = json.loads(http_get(r["url"], proxy=proxy, headers={"Referer": "https://baike.baidu.com/calendar"}, retries=1)[0].decode("utf-8"))
                month_obj = next(iter(obj.values()))
                days = list(month_obj.values())
                quality[name] = {
                    "sample_items": sum(len(x) for x in days),
                    "year_present": sum(1 for day in days for e in day if str(e.get("year", "")).strip()),
                    "sample_year": days[0][0].get("year") if days and days[0] else None,
                }
            elif name == "history-today-cn GitHub dataset":
                obj = json.loads(http_get(r["url"], proxy=proxy, timeout=180, retries=1)[0].decode("utf-8"))
                entries = obj["7-20"]["entries"]
                quality[name] = {
                    "sample_items": len(entries),
                    "year_present": sum(1 for e in entries if str(e.get("year", "")).strip()),
                    "sample_year": entries[0].get("year") if entries else None,
                }
            elif name == "Wikimedia OnThisDay API":
                obj = json.loads(http_get(r["url"], proxy=proxy, retries=1)[0].decode("utf-8"))
                events = obj.get("events", [])
                quality[name] = {
                    "sample_items": len(events),
                    "year_present": sum(1 for e in events if e.get("year") is not None),
                    "sample_year": events[0].get("year") if events else None,
                }
        except Exception as exc:
            quality[name] = {"error": str(exc)}

    payload = {
        "tested_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "via_proxy": bool(proxy),
        "sources": results,
        "quality": quality,
    }
    out = ROOT / "data" / "source_status.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[probe] wrote {out}")


def main() -> int:
    parser = argparse.ArgumentParser(description="历史大事件数据抓取（可断点续跑）")
    parser.add_argument(
        "--source",
        choices=["all", "baike", "muffinlabs", "history-cn", "api-ninjas", "wikimedia-spot"],
        default="all",
    )
    parser.add_argument("--workers", type=int, default=4, help="Muffinlabs 并发，建议 <=6")
    parser.add_argument("--proxy", default=os.environ.get("HISTORY_PROXY", ""), help="本地代理，如 http://127.0.0.1:7899")
    parser.add_argument("--force", action="store_true", help="忽略已有文件重新抓取")
    parser.add_argument("--probe", action="store_true", help="只实测候选源并写 source_status.json")
    args = parser.parse_args()
    proxy = args.proxy or None
    RAW.mkdir(parents=True, exist_ok=True)

    if args.probe:
        probe_sources(proxy=proxy)
        return 0

    if args.source in ("all", "baike"):
        ok, skipped = fetch_baike(proxy=proxy, force=args.force)
        print(f"[baike] done ok={ok} skipped={skipped}")
    if args.source in ("all", "history-cn"):
        ok, skipped, failed = fetch_history_cn(proxy=proxy, force=args.force)
        print(f"[history-cn] done ok={ok} skipped={skipped} failed={failed}")
    if args.source in ("all", "muffinlabs"):
        ok, skipped = fetch_muffinlabs(proxy=proxy, force=args.force, workers=args.workers)
        print(f"[muffinlabs] done ok={ok} skipped={skipped}")
    if args.source == "api-ninjas":
        ok, skipped = fetch_api_ninjas(proxy=proxy, force=args.force)
        print(f"[api-ninjas] done ok={ok} skipped={skipped}")
    if args.source == "wikimedia-spot":
        ok, skipped = fetch_wikimedia_spot(proxy=proxy, force=args.force)
        print(f"[wikimedia-spot] done ok={ok} skipped={skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
