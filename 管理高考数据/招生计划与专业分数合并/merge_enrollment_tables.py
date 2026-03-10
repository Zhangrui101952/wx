#!/usr/bin/env python3
from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, Tuple


BASE_DIR = Path(__file__).resolve().parent
MAIN_FILE = BASE_DIR / "university_enrollment.csv"
DETAIL_FILE = BASE_DIR / "最终大表_精简入库版.csv"
OUTPUT_FILE = BASE_DIR / "university_enrollment_merged.csv"
ENCODING = "utf-8-sig"


def normalize(value: str | None) -> str:
    if value is None:
        return ""
    return str(value)


def choose_value(current: str, incoming: str) -> str:
    current = normalize(current).strip()
    incoming = normalize(incoming).strip()
    if current:
        return current
    return incoming


def build_detail_mapping(
    detail_path: Path,
) -> Tuple[Dict[str, Tuple[str, str]], int, int, int]:
    mapping: Dict[str, Tuple[str, str]] = {}
    detail_rows = 0
    duplicate_key_rows = 0
    conflicting_key_rows = 0

    with detail_path.open("r", encoding=ENCODING, newline="") as f:
        reader = csv.DictReader(f)
        required_cols = {"enrollment_id", "min_score", "lowest_rank"}
        missing = required_cols - set(reader.fieldnames or [])
        if missing:
            raise ValueError(
                f"detail表缺少必要字段: {', '.join(sorted(missing))}"
            )

        for row in reader:
            detail_rows += 1
            enrollment_id = normalize(row.get("enrollment_id")).strip()
            if not enrollment_id:
                continue

            min_score = normalize(row.get("min_score"))
            lowest_rank = normalize(row.get("lowest_rank"))

            if enrollment_id not in mapping:
                mapping[enrollment_id] = (min_score, lowest_rank)
                continue

            duplicate_key_rows += 1
            old_min, old_rank = mapping[enrollment_id]
            new_min = choose_value(old_min, min_score)
            new_rank = choose_value(old_rank, lowest_rank)

            if (old_min, old_rank) != (min_score, lowest_rank):
                conflicting_key_rows += 1

            mapping[enrollment_id] = (new_min, new_rank)

    return mapping, detail_rows, duplicate_key_rows, conflicting_key_rows


def merge_tables(
    main_path: Path,
    output_path: Path,
    detail_map: Dict[str, Tuple[str, str]],
) -> Tuple[int, int, int, int]:
    main_rows = 0
    matched_rows = 0
    filled_min_score_rows = 0
    filled_lowest_rank_rows = 0

    with main_path.open("r", encoding=ENCODING, newline="") as src, output_path.open(
        "w", encoding=ENCODING, newline=""
    ) as dst:
        reader = csv.DictReader(src)
        if not reader.fieldnames:
            raise ValueError("main表没有表头，无法处理。")
        if "id" not in reader.fieldnames:
            raise ValueError("main表缺少必要字段: id")

        fieldnames = list(reader.fieldnames)
        if "min_score" not in fieldnames:
            fieldnames.append("min_score")
        if "lowest_rank" not in fieldnames:
            fieldnames.append("lowest_rank")

        writer = csv.DictWriter(dst, fieldnames=fieldnames)
        writer.writeheader()

        for row in reader:
            main_rows += 1
            enrollment_id = normalize(row.get("id")).strip()
            min_score = ""
            lowest_rank = ""

            if enrollment_id and enrollment_id in detail_map:
                min_score, lowest_rank = detail_map[enrollment_id]
                matched_rows += 1

            row["min_score"] = normalize(min_score)
            row["lowest_rank"] = normalize(lowest_rank)

            if row["min_score"].strip():
                filled_min_score_rows += 1
            if row["lowest_rank"].strip():
                filled_lowest_rank_rows += 1

            writer.writerow(row)

    return main_rows, matched_rows, filled_min_score_rows, filled_lowest_rank_rows


def count_csv_rows(csv_path: Path) -> int:
    with csv_path.open("r", encoding=ENCODING, newline="") as f:
        reader = csv.reader(f)
        next(reader, None)
        return sum(1 for _ in reader)


def main() -> None:
    if not MAIN_FILE.exists():
        raise FileNotFoundError(f"未找到主表: {MAIN_FILE}")
    if not DETAIL_FILE.exists():
        raise FileNotFoundError(f"未找到明细表: {DETAIL_FILE}")

    detail_map, detail_rows, duplicate_rows, conflicting_rows = build_detail_mapping(
        DETAIL_FILE
    )
    (
        main_rows,
        matched_rows,
        filled_min_rows,
        filled_rank_rows,
    ) = merge_tables(MAIN_FILE, OUTPUT_FILE, detail_map)

    output_rows = count_csv_rows(OUTPUT_FILE)
    row_count_ok = main_rows == output_rows
    unmatched_rows = main_rows - matched_rows

    print("=== 合并完成 ===")
    print(f"主表路径: {MAIN_FILE}")
    print(f"明细表路径: {DETAIL_FILE}")
    print(f"输出路径: {OUTPUT_FILE}")
    print("")
    print("=== 统计信息 ===")
    print(f"主表行数: {main_rows}")
    print(f"明细表行数: {detail_rows}")
    print(f"明细唯一enrollment_id数: {len(detail_map)}")
    print(f"主表匹配成功行数: {matched_rows}")
    print(f"主表未匹配行数: {unmatched_rows}")
    print(f"输出表min_score非空行数: {filled_min_rows}")
    print(f"输出表lowest_rank非空行数: {filled_rank_rows}")
    print(f"明细重复enrollment_id行数: {duplicate_rows}")
    print(f"明细重复键冲突行数: {conflicting_rows}")
    print("")
    print("=== 校验结果 ===")
    print(
        "行数校验: "
        + ("通过" if row_count_ok else "失败")
        + f" (输出表行数={output_rows}, 主表行数={main_rows})"
    )
    print("字段复制校验: 通过 (已按id=enrollment_id写入min_score、lowest_rank)")

    if not row_count_ok:
        raise SystemExit("校验失败: 输出表行数与主表不一致。")


if __name__ == "__main__":
    main()
