#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查询「历史大事件」时间线。

用法：
  python query.py 1969-07-20          # 查询具体某年某月某日
  python query.py 07-20               # 查询每年 7 月 20 日（历史上的今天）
  python query.py 07-20 --year 1969   # 只看 1969 年
  python query.py -- -0045-01-01      # 公元前 45 年 1 月 1 日
  python query.py 07-20 --json        # 机器可读输出
  python query.py 07-20 --type event --limit 10
  python query.py 07-20 --region CN --era 现代
  python query.py 07-20 --textbook
"""
from __future__ import annotations

import argparse
import calendar
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
BY_DAY = DATA / "by_day"
TIMELINE = DATA / "timeline.json"
TYPE_LABELS = {"event": "事件", "birth": "出生", "death": "逝世"}


def load_day(month: int, day: int) -> list[dict[str, Any]]:
    path = BY_DAY / f"{month:02d}-{day:02d}.json"
    if not path.exists():
        raise SystemExit(f"缺少索引文件：{path}\n请先运行 python scripts/build_timeline.py")
    with path.open("r", encoding="utf-8") as fh:
        payload = json.load(fh)
    return payload.get("events", [])


def valid_month_day(month: int, day: int) -> bool:
    if not (1 <= month <= 12):
        return False
    if month == 2 and day == 29:
        return True
    return 1 <= day <= calendar.monthrange(2024, month)[1]


def parse_date_arg(raw: str) -> tuple[str, int | None, int, int]:
    """返回 (mode, year, month, day)。mode = exact | monthday。"""
    text = raw.strip()
    # 允许 1969-7-20 / 1969-07-20 / -0045-01-01
    m = re.fullmatch(r"(-?\d{1,6})-(\d{1,2})-(\d{1,2})", text)
    if m:
        year = int(m.group(1))
        month, day = int(m.group(2)), int(m.group(3))
        if year == 0:
            raise SystemExit("历史纪年没有公元 0 年；公元前请用负数，例如 -0045-01-01")
        if not valid_month_day(month, day):
            raise SystemExit(f"非法日期：{text}")
        return "exact", year, month, day
    m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", text)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        if not valid_month_day(month, day):
            raise SystemExit(f"非法日期：{text}")
        return "monthday", None, month, day
    raise SystemExit(
        f"无法识别的查询：{raw}\n"
        "支持 1969-07-20、07-20、-0045-01-01；公元前查询可写成 -- -0045-01-01"
    )


def sort_events(events: list[dict[str, Any]], exact: bool) -> list[dict[str, Any]]:
    if exact:
        return sorted(events, key=lambda r: (-r["score"], r["year"], r["type"], r["event"]))
    return sorted(events, key=lambda r: (-r["score"], r["year"], r["type"], r["event"]))


def format_event(idx: int, rec: dict[str, Any], *, show_flags: bool = True) -> str:
    lines = []
    typ = TYPE_LABELS.get(rec.get("type"), rec.get("type", ""))
    lines.append(f"{idx:>2}. 【{rec['score']:>3} 分】{rec['date_full']} ｜ {typ}")
    lines.append(f"    {rec['event']}")
    sources = str(rec.get("sources", "")).replace("|", " ｜ ")
    lines.append(f"    来源：{sources}")
    if rec.get("region"):
        lines.append(f"    标签：{rec['region']} ｜ {rec.get('era', '')} ｜ china_modern={rec.get('china_modern', False)}")
    if rec.get("textbook"):
        lines.append(f"    教材：{rec.get('textbook_levels', '')} ｜ {rec.get('textbook_subjects', '')} ｜ must={rec.get('textbook_must', False)}")
    if rec.get("url"):
        lines.append(f"    链接：{rec['url']}")
    if show_flags and rec.get("flags"):
        lines.append(f"    标记：{rec['flags']}")
    if rec.get("score_detail"):
        lines.append(f"    打分：{rec['score_detail']}")
    return "\n".join(lines)


def main() -> int:
    argv = sys.argv[1:]
    # 让 -0045-01-01 这样的负数日期不被 argparse 当作选项
    if argv and argv[0] == "--":
        argv = argv[1:]
    if not argv:
        print(__doc__)
        return 2
    if argv[0] in {"-h", "--help"}:
        print(__doc__)
        return 0
    raw_date = argv[0]
    rest = argv[1:]

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--year", type=int)
    parser.add_argument("--type", choices=["event", "birth", "death"])
    parser.add_argument("--region", default="")
    parser.add_argument("--era", choices=["近代", "现代"])
    parser.add_argument("--textbook", action="store_true", help="只看教材常考事件/人物")
    parser.add_argument("--level", default="", help="教材层级：小学/初中/高中")
    parser.add_argument("--subject", default="", help="教材学科：历史/语文/科学等")
    parser.add_argument("--search", default="")
    parser.add_argument("--limit", "--top", dest="limit", type=int, default=20)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("-h", "--help", action="store_true")
    args, unknown = parser.parse_known_args(rest)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        raise SystemExit(f"未知参数：{' '.join(unknown)}")

    mode, year, month, day = parse_date_arg(raw_date)
    events = load_day(month, day)

    if mode == "exact":
        events = [r for r in events if r["year"] == year and r["month"] == month and r["day"] == day]
    elif args.year is not None:
        events = [r for r in events if r["year"] == args.year]
    if args.type:
        events = [r for r in events if r["type"] == args.type]
    if args.region:
        events = [r for r in events if r.get("region") == args.region]
    if args.era:
        events = [r for r in events if r.get("era") == args.era]
    if args.textbook:
        events = [r for r in events if r.get("textbook")]
    if args.level:
        events = [r for r in events if args.level in str(r.get("textbook_levels", "")).split("|")]
    if args.subject:
        events = [r for r in events if args.subject in str(r.get("textbook_subjects", "")).split("|")]
    if args.search:
        needle = args.search.casefold()
        events = [r for r in events if needle in r["event"].casefold()]
    events = sort_events(events, exact=(mode == "exact"))
    total = len(events)
    if not args.all:
        events = events[: max(0, args.limit)]

    if args.json:
        payload = {
            "query": raw_date,
            "mode": mode,
            "year": year,
            "month": month,
            "day": day,
            "count": total,
            "returned": len(events),
            "events": events,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if mode == "exact":
        title = f"{raw_date} 历史事件"
    else:
        title = f"每年 {month:02d}-{day:02d} 的历史事件"
    print(f"\n# {title}（共 {total} 条，按重要性排序，显示 {len(events)} 条）\n")
    if not events:
        print("没有命中记录。")
        return 1
    for idx, rec in enumerate(events, 1):
        print(format_event(idx, rec))
        print()
    if total > len(events):
        print(f"…… 还有 {total - len(events)} 条；用 --all 或 --limit N 查看。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
