#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通过 Cloudflare Worker 反代抓取 Wikimedia OnThisDay selected feed（366 天）。

环境变量：
  WIKIMEDIA_PROXY_BASE  默认 https://wikimedia.268268268.xyz
  WIKIMEDIA_USE_BATCH   1=按月批量；0=逐日抓取（GitHub Actions 用）
  WIKIMEDIA_MONTH       只抓某个月（1-12），供 Actions 矩阵并行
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
RAW = ROOT / "data" / "raw" / "wikimedia-selected"
BASE = os.environ.get("WIKIMEDIA_PROXY_BASE", "https://wikimedia.268268268.xyz").rstrip("/")
USE_BATCH = os.environ.get("WIKIMEDIA_USE_BATCH", "1") != "0"
MONTH_ENV = os.environ.get("WIKIMEDIA_MONTH", "").strip()
UA = "history-timeline-builder/1.0 (personal research)"


def fetch(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": UA, "Accept": "application/json"},
    )
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if getattr(resp, "status", 200) != 200:
                    raise RuntimeError(f"HTTP {resp.status}")
                return resp.read()
        except Exception as exc:
            last = exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    wait = max(5, int(retry_after or 5))
                except Exception:
                    wait = 5
                time.sleep(wait)
            else:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"failed {url}: {last}")


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    ok = skipped = failed = 0
    months = [int(MONTH_ENV)] if MONTH_ENV else list(range(1, 13))
    for m in months:
        days = calendar.monthrange(2024, m)[1]
        if USE_BATCH:
            batch_url = f"{BASE}/batch-selected/{m}"
            try:
                body = fetch(batch_url, timeout=90)
                payload = json.loads(body.decode("utf-8"))
                if not isinstance(payload, dict) or "days" not in payload:
                    raise ValueError("unexpected batch payload")
                for item in payload["days"]:
                    d = int(item["day"])
                    data = item.get("body")
                    if not isinstance(data, dict) or "selected" not in data:
                        failed += 1
                        print(f"[wikimedia-selected] {m:02d}-{d:02d} batch item invalid", file=sys.stderr)
                        continue
                    path = RAW / f"{m:02d}-{d:02d}.json"
                    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
                    ok += 1
                print(f"[wikimedia-selected] month {m:02d} batch days={len(payload['days'])}", flush=True)
                continue
            except Exception as exc:
                print(f"[wikimedia-selected] month {m:02d} batch failed: {exc}; fallback per-day", file=sys.stderr)
        for d in range(1, days + 1):
            path = RAW / f"{m:02d}-{d:02d}.json"
            if path.exists():
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(data, dict) and "selected" in data:
                        skipped += 1
                        continue
                except Exception:
                    pass
            url = f"{BASE}/feed/v1/wikipedia/zh/onthisday/selected/{m}/{d}"
            try:
                body = fetch(url)
                data = json.loads(body.decode("utf-8"))
                if not isinstance(data, dict) or "selected" not in data:
                    raise ValueError("unexpected selected payload")
                path.write_bytes(body)
                ok += 1
                if ok % 25 == 0:
                    print(f"[wikimedia-selected] {ok} fetched; {m:02d}-{d:02d}", flush=True)
            except Exception as exc:
                failed += 1
                print(f"[wikimedia-selected] {m:02d}-{d:02d} FAILED: {exc}", file=sys.stderr)
            time.sleep(1.0)
    print(f"[wikimedia-selected] done ok={ok} skipped={skipped} failed={failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
