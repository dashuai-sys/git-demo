#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
merge_day2.py

目标：
- 读取 camp-data/raw/d2/ 下的所有数据文件（json / jsonl）
- 合并为一份 merged.jsonl
- 做“内容层面”的去重（同一条记录即使来自同一文件多次出现，也只保留一条）

用法：
  python merge_day2.py
  python merge_day2.py --input camp-data/raw/d2 --output camp-data/raw/d2/merged.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple


def _compact_whitespace(s: str) -> str:
    """把字符串两端空白去掉，并把连续空白压成单个空格（便于去重）。"""
    return " ".join(s.strip().split())


def _normalize_value(v: Any) -> Any:
    """对值做轻量标准化，避免仅因空格差异导致无法去重。"""
    if isinstance(v, str):
        return _compact_whitespace(v)
    if isinstance(v, list):
        return [_normalize_value(x) for x in v]
    if isinstance(v, dict):
        return {k: _normalize_value(vv) for k, vv in v.items()}
    return v


def _canonical_key(record: Any) -> str:
    """
    生成“稳定的去重键”：
    - 先做轻量标准化（字符串去多余空白）
    - 再用 JSON（排序 key）序列化
    """
    normalized = _normalize_value(record)
    return json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _extract_records(obj: Any) -> List[Any]:
    """
    尽量把各种 JSON 结构“摊平”为记录列表：
    - 如果本来就是 list：直接返回
    - 如果是 dict 且含 results/data/items 等列表字段：优先取那个列表
    - 否则把整个 dict 当成一条记录
    """
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for k in ("results", "data", "items", "rows"):
            v = obj.get(k)
            if isinstance(v, list):
                return v
        return [obj]
    # 其它类型（字符串/数字等）也当作一条“记录”
    return [obj]


def _read_json_file(path: Path) -> List[Any]:
    with path.open("r", encoding="utf-8") as f:
        obj = json.load(f)
    return _extract_records(obj)


def _read_jsonl_file(path: Path) -> List[Any]:
    records: List[Any] = []
    with path.open("r", encoding="utf-8") as f:
        for idx, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise ValueError(f"{path} 第 {idx} 行不是合法 JSON：{e}") from e
    return records


def _iter_input_files(input_dir: Path) -> Iterable[Path]:
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        # 避免把输出文件再次读进去
        if p.name.lower() == "merged.jsonl":
            continue
        if p.suffix.lower() in (".json", ".jsonl"):
            yield p


def merge_and_dedup(input_dir: Path) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """
    返回：
    - merged_records：每条记录都会附带 source_file 字段，方便追溯来源
    - stats：一些统计信息
    """
    seen: set[str] = set()
    merged: List[Dict[str, Any]] = []

    total_read = 0
    total_written = 0
    total_skipped_dup = 0

    for file_path in _iter_input_files(input_dir):
        if file_path.suffix.lower() == ".jsonl":
            records = _read_jsonl_file(file_path)
        else:
            records = _read_json_file(file_path)

        for rec in records:
            total_read += 1
            key = _canonical_key(rec)
            if key in seen:
                total_skipped_dup += 1
                continue
            seen.add(key)

            # 确保输出是“对象”；如果原记录不是 dict，就包一层
            if isinstance(rec, dict):
                out: Dict[str, Any] = dict(rec)
            else:
                out = {"value": rec}

            out["source_file"] = os.path.relpath(file_path, start=input_dir)
            merged.append(out)
            total_written += 1

    stats = {
        "files": sum(1 for _ in _iter_input_files(input_dir)),
        "read": total_read,
        "written": total_written,
        "skipped_dup": total_skipped_dup,
    }
    return merged, stats


def write_jsonl(records: List[Dict[str, Any]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="\n") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False))
            f.write("\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="camp-data/raw/d2", help="输入目录（默认：camp-data/raw/d2）")
    parser.add_argument(
        "--output",
        default="camp-data/raw/d2/merged.jsonl",
        help="输出文件（默认：camp-data/raw/d2/merged.jsonl）",
    )
    args = parser.parse_args()

    input_dir = Path(args.input)
    output_path = Path(args.output)

    if not input_dir.exists():
        raise SystemExit(f"输入目录不存在：{input_dir.resolve()}")

    merged, stats = merge_and_dedup(input_dir)
    write_jsonl(merged, output_path)

    print(f"输入目录: {input_dir}")
    print(f"输出文件: {output_path}")
    print(f"读取记录: {stats['read']}  | 写入(去重后): {stats['written']}  | 去重跳过: {stats['skipped_dup']}")

    # 题目要求：行数 ≥ 8
    if stats["written"] < 8:
        print("警告：去重后行数不足 8 行，请确认输入目录里是否还有其它数据文件。")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
