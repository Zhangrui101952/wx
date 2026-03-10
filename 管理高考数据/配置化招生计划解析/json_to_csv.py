# -*- coding: utf-8 -*-
"""
统一脚本：JSON -> CSV（配置驱动）

说明：
- 所有省份都走这一个入口脚本。
- 每个省份一份配置文件（configs/provinces/*.json）。
- parser 按配置切换，当前支持：
  1) province_v1    -> 调用 province_pdf_to_csv.py 的解析器（北京/天津/河北/黑龙江）
  2) shanxi_zj_v1   -> 调用 shanxi_zj_pdf_to_csv.py 的解析器（山西征集志愿）
"""

import argparse
import csv
import importlib.util
import json
import sys
from pathlib import Path
from typing import Dict, List

DEFAULT_PROVINCE_MODULE = "D:/2025各省招生计划/code/province_pdf_to_csv.py"
DEFAULT_SHANXI_MODULE = "D:/2025各省招生计划/code/shanxi_zj_pdf_to_csv.py"


def clean(s) -> str:
    if s is None:
        return ""
    if not isinstance(s, str):
        s = str(s)
    return " ".join(s.replace("\u3000", " ").replace("\xa0", " ").split()).strip()


def ensure_path(path_like: str, base_dir: Path) -> Path:
    p = Path(path_like)
    if p.is_absolute():
        return p
    return (base_dir / p).resolve()


def load_module(module_path: Path, name_hint: str):
    spec = importlib.util.spec_from_file_location(name_hint, str(module_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load module: {module_path}")
    mod = importlib.util.module_from_spec(spec)
    module_dir = str(module_path.parent)
    inserted = False
    if module_dir not in sys.path:
        sys.path.insert(0, module_dir)
        inserted = True
    try:
        spec.loader.exec_module(mod)
    finally:
        if inserted and module_dir in sys.path:
            sys.path.remove(module_dir)
    return mod


def load_config_files(config_dir: Path, provinces: List[str]) -> List[dict]:
    out: List[dict] = []
    for p in sorted(config_dir.glob("*.json")):
        if p.name.upper() == "TEMPLATE.JSON":
            continue
        cfg = json.loads(p.read_text(encoding="utf-8"))
        if not cfg.get("enabled", True):
            continue
        if "json_to_csv" not in cfg:
            continue
        prov = clean(cfg.get("province"))
        if provinces and prov not in provinces:
            continue
        out.append(cfg)
    return out


def load_pages(json_dir: Path, json_glob: str, json_files: List[str], exclude_files: List[str]) -> List[dict]:
    pages: List[dict] = []
    paths: List[Path] = []
    if json_files:
        paths = [json_dir / x for x in json_files]
    else:
        paths = [p for p in sorted(json_dir.glob(json_glob)) if p.name not in set(exclude_files)]

    for p in paths:
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        source_default = clean(d.get("source_file") or p.stem)
        for page in d.get("pages", []):
            if not clean(page.get("source_file")):
                page["source_file"] = source_default
            pages.append(page)
    return pages


def write_summary(path: Path, rows: List[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["province", "dataset", "parser", "json_pages", "csv_rows", "csv_path"])
        w.writeheader()
        w.writerows(rows)


def run_province_v1(cfg: dict, repo_root: Path) -> Dict[str, str]:
    jcfg = cfg["json_to_csv"]
    module_path = ensure_path(clean(jcfg.get("module_path") or DEFAULT_PROVINCE_MODULE), repo_root)
    parser_mod = load_module(module_path, "province_parser")

    province = clean(cfg.get("province"))
    json_dir = ensure_path(clean(jcfg.get("json_dir")), repo_root)
    csv_path = ensure_path(clean(jcfg.get("csv_path")), repo_root)
    json_glob = clean(jcfg.get("json_glob") or "*.json")
    pages = load_pages(
        json_dir=json_dir,
        json_glob=json_glob,
        json_files=jcfg.get("json_files") or [],
        exclude_files=jcfg.get("exclude_json_files") or [],
    )

    data = {"province": province, "pages": pages}
    rows = parser_mod.dedupe(parser_mod.parse_by_prov(data))
    parser_mod.write_csv(rows, csv_path)

    return {
        "province": province,
        "dataset": clean(cfg.get("dataset") or ""),
        "parser": "province_v1",
        "json_pages": str(len(pages)),
        "csv_rows": str(len(rows)),
        "csv_path": str(csv_path),
    }


def run_shanxi_zj_v1(cfg: dict, repo_root: Path) -> Dict[str, str]:
    jcfg = cfg["json_to_csv"]
    module_path = ensure_path(clean(jcfg.get("module_path") or DEFAULT_SHANXI_MODULE), repo_root)
    parser_mod = load_module(module_path, "shanxi_parser")

    province = clean(cfg.get("province"))
    json_dir = ensure_path(clean(jcfg.get("json_dir")), repo_root)
    csv_path = ensure_path(clean(jcfg.get("csv_path")), repo_root)
    json_glob = clean(jcfg.get("json_glob") or "*.json")

    paths = [p for p in sorted(json_dir.glob(json_glob)) if p.name not in set(jcfg.get("exclude_json_files") or [])]
    all_rows = []
    total_pages = 0
    for p in paths:
        d = json.loads(p.read_text(encoding="utf-8"))
        pages = d.get("pages", [])
        total_pages += len(pages)
        source_file = clean(d.get("source_file") or p.stem)
        issue_no, category = parser_mod.parse_issue_and_category(source_file)
        rows = parser_mod.parse_pages_to_rows(pages, source_file, issue_no, category)
        all_rows.extend(parser_mod.dedupe(rows))

    final_rows = parser_mod.dedupe(all_rows)
    parser_mod.write_csv(csv_path, final_rows, parser_mod.ROW_FIELDS)

    return {
        "province": province,
        "dataset": clean(cfg.get("dataset") or ""),
        "parser": "shanxi_zj_v1",
        "json_pages": str(total_pages),
        "csv_rows": str(len(final_rows)),
        "csv_path": str(csv_path),
    }


def parse_args():
    parser = argparse.ArgumentParser(description="Config-driven JSON -> CSV")
    parser.add_argument(
        "--config-dir",
        default=str(Path(__file__).resolve().parent / "configs" / "provinces"),
        help="配置目录（每省一个json）",
    )
    parser.add_argument("--province", action="append", default=[], help="只处理指定省份（可多次传入）")
    parser.add_argument(
        "--summary-csv",
        default=str(Path(__file__).resolve().parent / "json_to_csv_summary.csv"),
        help="汇总输出路径",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    repo_root = Path(__file__).resolve().parent
    config_dir = Path(args.config_dir).resolve()
    provinces = [clean(x) for x in args.province if clean(x)]
    configs = load_config_files(config_dir, provinces)
    if not configs:
        raise SystemExit(f"No configs found in {config_dir}")

    summary_rows: List[Dict[str, str]] = []
    print(f"config_count={len(configs)} config_dir={config_dir}")

    for cfg in configs:
        parser_name = clean(cfg["json_to_csv"].get("parser"))
        if parser_name == "province_v1":
            info = run_province_v1(cfg, repo_root)
        elif parser_name == "shanxi_zj_v1":
            info = run_shanxi_zj_v1(cfg, repo_root)
        else:
            raise ValueError(f"unsupported parser: {parser_name}")
        summary_rows.append(info)
        print(f"[{info['province']}] parser={info['parser']} pages={info['json_pages']} rows={info['csv_rows']} -> {info['csv_path']}")

    summary_csv = Path(args.summary_csv).resolve()
    write_summary(summary_csv, summary_rows)
    print(f"summary -> {summary_csv}")


if __name__ == "__main__":
    main()
