#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GitHub Actions 定时补抓 Wikimedia selected feed：每次只抓 30 天，断点续跑。

输出到 data/wikimedia_selected/MM-DD.json（会提交到仓库，作为长期进度）。
"""
from __future__ import annotations

import calendar
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "wikimedia_selected"
BASE = os.environ.get("WIKIMEDIA_PROXY_BASE", "https://api.wikimedia.org").rstrip("/")
LIMIT = int(os.environ.get("WIKIMEDIA_DAILY_LIMIT", "30"))
DELAY = float(os.environ.get("WIKIMEDIA_DELAY", "8"))
UA = "history-timeline-builder/1.0 (personal research; contact: zdbpython@users.noreply.github.com)"


def valid(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return isinstance(data, dict) and isinstance(data.get("selected"), list)
    except Exception:
        return False


def fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"HTTP {resp.status}")
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                retry = exc.headers.get("Retry-After") if exc.headers else None
                wait = max(20, int(retry or 30))
                print(f"429; sleep {wait}s", flush=True)
                time.sleep(wait)
            else:
                time.sleep(5 * (attempt + 1))
        except Exception:
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("retries exhausted")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    fetched = 0
    skipped = 0
    for m in range(1, 13):
        for d in range(1, calendar.monthrange(2024, m)[1] + 1):
            path = OUT / f"{m:02d}-{d:02d}.json"
            if valid(path):
                skipped += 1
                continue
            if fetched >= LIMIT:
                break
            url = f"{BASE}/feed/v1/wikipedia/zh/onthisday/selected/{m}/{d}"
            try:
                data = fetch(url)
                if "selected" not in data:
                    raise ValueError("unexpected payload")
                path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
                fetched += 1
                print(f"{m:02d}-{d:02d} selected={len(data['selected'])} ({fetched}/{LIMIT})", flush=True)
            except Exception as exc:
                print(f"{m:02d}-{d:02d} FAILED {exc}", file=sys.stderr)
            time.sleep(DELAY)
        if fetched >= LIMIT:
            break
    print(f"done fetched={fetched} skipped={skipped} total_files={len(list(OUT.glob('*.json')))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
