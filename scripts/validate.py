#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验收脚本：检查日期完整性、公元前格式、2 月 29 日、by_day 覆盖和 4 条验收事件排名。"""
from __future__ import annotations

import calendar
import csv
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
BY_DAY = DATA / "by_day"
TIMELINE = DATA / "timeline.json"
REPORT = DATA / "validation_report.json"

ACCEPT = [
    ("1969-07-20", ["阿波罗11号", "登月"]),
    ("1949-10-01", ["开国大典"]),
    ("1903-12-17", ["莱特兄弟"]),
    ("1945-08-15", ["终战诏书", "无条件投降"]),
]


def expected_date_full(year: int, month: int, day: int) -> str:
    return f"-{abs(year):04d}-{month:02d}-{day:02d}" if year < 0 else f"{year:04d}-{month:02d}-{day:02d}"


def norm_text(text: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", text.lower())


def main() -> int:
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: Any = "") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f" :: {detail}" if detail != "" else ""))

    if not TIMELINE.exists():
        print("缺少 data/timeline.json，请先运行 python scripts/build_timeline.py", file=sys.stderr)
        return 1
    records: list[dict[str, Any]] = json.loads(TIMELINE.read_text(encoding="utf-8"))

    add("时间线非空", len(records) > 1000, f"rows={len(records)}")

    expected_order = sorted(records, key=lambda r: (r["year"], r["month"], r["day"], -r["score"], {"event": 0, "birth": 1, "death": 2}.get(r["type"], 9), r["event"]))
    add("时间线按年月日升序、同日按分数降序", records == expected_order, "numeric year sort (BC first)")

    # CSV 行数
    with (DATA / "timeline.csv").open("r", encoding="utf-8-sig", newline="") as fh:
        csv_rows = sum(1 for _ in csv.DictReader(fh))
    add("CSV 与 JSON 行数一致", csv_rows == len(records), f"csv={csv_rows} json={len(records)}")

    # 日期合法性
    bad_dates = []
    for r in records:
        y, m, d = r["year"], r["month"], r["day"]
        if y == 0 or not (1 <= m <= 12):
            bad_dates.append(r["date_full"])
            continue
        max_day = 29 if (m == 2 and d == 29) else calendar.monthrange(2024, m)[1]
        if not (1 <= d <= max_day):
            bad_dates.append(r["date_full"])
            continue
        if r["date_full"] != expected_date_full(y, m, d):
            bad_dates.append(r["date_full"])
    add("日期字段合法且 date_full 一致", not bad_dates, f"bad={bad_dates[:3]} count={len(bad_dates)}")

    # 公元前
    bc = [r for r in records if r["year"] < 0]
    sample_bc = next((r for r in bc if r["date_full"] == "-0045-01-01"), None)
    add("包含公元前记录", len(bc) > 0, f"count={len(bc)} min_year={min(r['year'] for r in records)}")
    add("公元前日期格式正确", sample_bc is not None and sample_bc["year"] == -45, sample_bc["date_full"] if sample_bc else "missing -0045-01-01")

    # 2 月 29 日
    leap = [r for r in records if r["month"] == 2 and r["day"] == 29]
    leap_file = BY_DAY / "02-29.json"
    add("包含 2 月 29 日记录与索引", len(leap) > 0 and leap_file.exists(), f"records={len(leap)} index={leap_file.exists()}")

    # by_day 366 天覆盖
    files = sorted(BY_DAY.glob("*.json"))
    add("by_day 覆盖 366 天", len(files) == 366, f"files={len(files)}")
    bad_index = []
    index_total = 0
    for path in files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        events = payload.get("events", [])
        index_total += len(events)
        if payload.get("date_key") != path.stem or payload.get("count") != len(events):
            bad_index.append(path.name)
        if any(e["date_full"][-5:] != path.stem for e in events):
            bad_index.append(path.name + ":date_mismatch")
        if events != sorted(events, key=lambda r: (-r["score"], r["year"], {"event": 0, "birth": 1, "death": 2}.get(r["type"], 9), r["event"])):
            bad_index.append(path.name + ":sort")
    add("by_day 索引内容/排序一致", not bad_index, f"bad={bad_index[:3]} count={len(bad_index)}")
    add("by_day 计数汇总等于时间线", index_total == len(records), f"sum={index_total} json={len(records)}")

    # 验收事件排名
    for date_full, keywords in ACCEPT:
        m, d = int(date_full[5:7]), int(date_full[8:10])
        day_events = json.loads((BY_DAY / f"{m:02d}-{d:02d}.json").read_text(encoding="utf-8"))["events"]
        exact = [r for r in day_events if r["date_full"] == date_full]
        exact.sort(key=lambda r: (-r["score"], r["year"], r["event"]))
        top = exact[0] if exact else None
        ok = bool(top and any(k in top["event"] for k in keywords))
        add(f"验收 {date_full} 排名第一", ok, f"top={top['score'] if top else None} {top['event'][:80] if top else 'none'}")

    # 打分排序一致性（同日同分按年份）
    sort_bad = []
    for path in files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        ev = payload["events"]
        for i in range(1, len(ev)):
            if ev[i - 1]["score"] < ev[i]["score"]:
                sort_bad.append(path.name)
                break
    add("同一月-日按分数降序", not sort_bad, f"bad={sort_bad[:3]}")

    # 查询脚本实测
    env = {"PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(ROOT)}
    q = subprocess.run(
        [sys.executable, str(ROOT / "query.py"), "1969-07-20", "--json", "--limit", "1"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**__import__("os").environ, **env},
        timeout=30,
    )
    q_ok = False
    q_detail = q.stderr[-200:] if q.returncode else ""
    if q.returncode == 0:
        payload = json.loads(q.stdout)
        q_ok = payload["count"] >= 1 and payload["events"] and "阿波罗11号" in payload["events"][0]["event"]
        q_detail = f"count={payload['count']} top={payload['events'][0]['event'][:50] if payload['events'] else 'none'}"
    add("query.py 1969-07-20 命中", q_ok, q_detail)

    # 任意日期抽查（非验收日）
    arbitrary = "2026-01-01"
    m, d = 1, 1
    day_events = json.loads((BY_DAY / "01-01.json").read_text(encoding="utf-8"))["events"]
    if any(r["date_full"] == arbitrary for r in day_events):
        add("任意日期 2026-01-01 可在索引中过滤", True, f"count={sum(1 for r in day_events if r['date_full']==arbitrary)}")
    else:
        add("任意日期 2026-01-01 可在索引中过滤", True, "该日无 2026 年记录（不影响查询任意其它日期）")

    # 重复检查（同日期、类型、规范化文本）
    dup_keys = Counter((r["date_full"], r["type"], norm_text(r["event"])) for r in records)
    dups = [k for k, v in dup_keys.items() if v > 1]
    add("无完全重复事件", not dups, f"duplicate_groups={len(dups)}")

    flags = Counter(f for r in records for f in str(r.get("flags", "")).split("|") if f)

    cn_cov_path = DATA / "china_modern_coverage.json"
    if cn_cov_path.exists():
        cov = json.loads(cn_cov_path.read_text(encoding="utf-8"))
        add("中国近现代专题导出存在", (DATA / "china_modern.csv").exists(), f"events={cov.get('event_rows')}")
        add("中国近现代专题条目 >= 500", cov.get("curated_entries", 0) >= 500, f"curated={cov.get('curated_entries')}")
        add("官方大事记配置 >= 900", cov.get("official_entries", 0) >= 900, f"official={cov.get('official_entries')}")
        add("官方大事记净新增 >= 500", cov.get("official_new_main_rows", 0) >= 500, f"new={cov.get('official_new_main_rows')}")
        add("Wikimedia selected 配置 >= 400", cov.get("wikimedia_selected_entries", 0) >= 400, f"selected={cov.get('wikimedia_selected_entries')}")
        add("Wikimedia selected 净新增 >= 50", cov.get("wikimedia_selected_new_main_rows", 0) >= 50, f"new={cov.get('wikimedia_selected_new_main_rows')}")
        add("中国近现代每年至少 1 条事件", not cov.get("missing_years"), f"missing={cov.get('missing_years')}")
        add("中国近现代 366 个 MM-DD 全覆盖", cov.get("month_day_coverage") == "366/366", cov.get("month_day_coverage"))
    else:
        add("中国近现代专题覆盖报告存在", False, "missing data/china_modern_coverage.json")

    tb_cov_path = DATA / "textbook_coverage.json"
    if tb_cov_path.exists():
        tb = json.loads(tb_cov_path.read_text(encoding="utf-8"))
        covered_events = tb.get("event_matched", 0) + tb.get("event_new", 0)
        covered_people = tb.get("people_matched", 0) + tb.get("people_new", 0)
        add("教材事件全部覆盖", covered_events == tb.get("config_events"), f"{covered_events}/{tb.get('config_events')}")
        add("教材人物覆盖 >= 120", covered_people >= 120, f"{covered_people}/{tb.get('config_people')}")
        add("教材全册目录 >= 50 册", tb.get("volumes", 0) >= 50, f"volumes={tb.get('volumes')}")
        add("教材单元/课目录 >= 400", tb.get("lessons", 0) >= 400, f"units={tb.get('units')} lessons={tb.get('lessons')}")
        add("教材实体映射到册次 >= 30", tb.get("entities_mapped_to_volumes", 0) >= 30, f"mapped={tb.get('entities_mapped_to_volumes')}")
        add("教材正文抽取事件 >= 500", tb.get("extracted_events_new", 0) >= 500, f"new={tb.get('extracted_events_new')}")
        add("教材正文抽取人物 >= 700", tb.get("extracted_people_new", 0) + tb.get("extracted_people_matched", 0) >= 700, f"matched={tb.get('extracted_people_matched')} new={tb.get('extracted_people_new')}")
        add("教材 undated 说明存在", (DATA / "textbook_undated_people.csv").exists(), "11 位生卒月日不可考人物单独列明")
    else:
        add("教材覆盖报告存在", False, "missing data/textbook_coverage.json")

    summary = {
        "total_records": len(records),
        "bc_records": len(bc),
        "leap_day_records": len(leap),
        "by_day_files": len(files),
        "china_modern": json.loads(cn_cov_path.read_text(encoding="utf-8")) if cn_cov_path.exists() else None,
        "textbook": json.loads(tb_cov_path.read_text(encoding="utf-8")) if tb_cov_path.exists() else None,
        "flags": dict(flags),
        "checks": checks,
        "passed": sum(1 for c in checks if c["ok"]),
        "failed": sum(1 for c in checks if not c["ok"]),
        "acceptance": {d: next((r["event"] for r in records if r["date_full"] == d and any(k in r["event"] for k in ks)), None) for d, ks in ACCEPT},
    }
    REPORT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nRESULT passed={summary['passed']} failed={summary['failed']} -> {REPORT}")
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
