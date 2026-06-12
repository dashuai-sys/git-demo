#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
clean_basic.py

目标：
- 清洗 camp-data/raw/d3/chat_sessions_dirty.csv
- 输出一份结构一致、字段更规范、内容更干净的 CSV

清洗规则（尽量“基础但稳健”）：
1) 去掉字段两端空白；message 额外做“连续空白压缩”
2) 删除 message 中的 HTML 标签（如 <b>麒麟</b> -> 麒麟）
3) created_at 解析并统一为：YYYY-MM-DD HH:MM:SS（解析失败则置空并计数）
4) 丢弃 message 为空的行（只含空白也视为空）
5) user_id 为空则填 UNKNOWN
6) 11 位手机号做脱敏（13812345678 -> 138****5678）
7) 基于清洗后的 (session_id,user_id,role,message,created_at) 去重

用法：
  python clean_basic.py
  python clean_basic.py --in camp-data/raw/d3/chat_sessions_dirty.csv --out camp-data/raw/d3/chat_sessions_clean.csv
  python clean_basic.py --inplace
"""

from __future__ import annotations

import argparse
import csv
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


_RE_HTML_TAG = re.compile(r"<[^>]+>")
_RE_WS = re.compile(r"\s+")
_RE_PHONE_11 = re.compile(r"(?<!\d)(\d{11})(?!\d)")


def _compact_whitespace(s: str) -> str:
    """两端去空白 + 连续空白压缩为单个空格。"""
    return _RE_WS.sub(" ", s.strip())


def _strip_html(s: str) -> str:
    """删除 HTML 标签（不做 HTML entity 解码，保持“基础清洗”范畴）。"""
    return _RE_HTML_TAG.sub("", s)


def _mask_phone_11(s: str) -> str:
    """11 位手机号脱敏：13812345678 -> 138****5678"""

    def _repl(m: re.Match[str]) -> str:
        phone = m.group(1)
        return f"{phone[:3]}****{phone[-4:]}"

    return _RE_PHONE_11.sub(_repl, s)


def _parse_created_at(raw: str) -> Optional[datetime]:
    """
    解析多种 created_at 格式：
    - 2026/6/3 08:00
    - 2026/6/3 8:02
    - 2026-06-03 08:01:05
    - 2026-06-03T09:00:00
    - 2026年6月3日 11:00
    """
    s = _compact_whitespace(raw)
    if not s:
        return None

    s = s.replace("T", " ")
    s = s.replace("年", "-").replace("月", "-").replace("日", " ")
    s = _compact_whitespace(s)

    patterns = (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
    )
    for p in patterns:
        try:
            return datetime.strptime(s, p)
        except ValueError:
            continue
    return None


def _format_created_at(dt: Optional[datetime]) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else ""


def _iter_rows(path: Path) -> Iterable[Dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return
        for row in reader:
            yield {k: (v if v is not None else "") for k, v in row.items()}


def clean_rows(rows: Iterable[Dict[str, str]]) -> Tuple[List[Dict[str, str]], Dict[str, int]]:
    cleaned: List[Dict[str, str]] = []
    seen: set[Tuple[str, str, str, str, str]] = set()

    stats = {
        "read": 0,
        "written": 0,
        "dropped_empty_message": 0,
        "filled_unknown_user": 0,
        "date_parse_failed": 0,
        "dedup_skipped": 0,
    }

    for row in rows:
        stats["read"] += 1

        session_id = _compact_whitespace(row.get("session_id", ""))
        user_id = _compact_whitespace(row.get("user_id", ""))
        role = _compact_whitespace(row.get("role", "")).lower()
        message_raw = row.get("message", "")
        created_at_raw = row.get("created_at", "")

        if not user_id:
            user_id = "UNKNOWN"
            stats["filled_unknown_user"] += 1

        message = _compact_whitespace(_strip_html(message_raw))
        message = _mask_phone_11(message)

        if not message:
            stats["dropped_empty_message"] += 1
            continue

        dt = _parse_created_at(created_at_raw)
        if dt is None and _compact_whitespace(created_at_raw):
            stats["date_parse_failed"] += 1

        created_at = _format_created_at(dt)

        key = (session_id, user_id, role, message, created_at)
        if key in seen:
            stats["dedup_skipped"] += 1
            continue
        seen.add(key)

        cleaned.append(
            {
                "session_id": session_id,
                "user_id": user_id,
                "role": role,
                "message": message,
                "created_at": created_at,
            }
        )
        stats["written"] += 1

    return cleaned, stats


def write_csv(rows: List[Dict[str, str]], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["session_id", "user_id", "role", "message", "created_at"]
    with out_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _default_out_path(in_path: Path) -> Path:
    if in_path.name.lower().endswith("_dirty.csv"):
        # chat_sessions_dirty.csv -> chat_sessions_clean.csv
        return in_path.with_name(in_path.name[: -len("_dirty.csv")] + "_clean.csv")
    return in_path.with_name(in_path.stem + "_clean.csv")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--in", dest="in_path", default="camp-data/raw/d3/chat_sessions_dirty.csv", help="输入 CSV")
    parser.add_argument("--out", dest="out_path", default="", help="输出 CSV（默认：同目录 *_clean.csv）")
    parser.add_argument("--inplace", action="store_true", help="原地覆盖输入文件（谨慎使用）")
    args = parser.parse_args()

    in_path = Path(args.in_path)
    if not in_path.exists():
        raise SystemExit(f"输入文件不存在：{in_path}")

    out_path = in_path if args.inplace else (Path(args.out_path) if args.out_path else _default_out_path(in_path))

    cleaned, stats = clean_rows(_iter_rows(in_path))
    write_csv(cleaned, out_path)

    print(f"[clean_basic] 输入: {in_path}")
    print(f"输出: {out_path}")
    print(
        "读取: {read} | 写入: {written} | 去空消息丢弃: {dropped_empty_message} | 去重跳过: {dedup_skipped} | "
        "user_id补UNKNOWN: {filled_unknown_user} | 日期解析失败: {date_parse_failed}".format(**stats)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

