# -*- coding: utf-8 -*-
"""
统一脚本：PDF -> OCR JSON

使用方式（示例）：
1) 全量执行：
   python pdf_to_json.py
2) 指定省份执行：
   python pdf_to_json.py --province 天津 --province 河北_历史
3) 强制重跑（忽略已有 JSON）：
   python pdf_to_json.py --province 山西 --force
"""

import argparse
import json
import os
import time
from pathlib import Path
from typing import Dict, List

import requests

JOB_URL = "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs"
DEFAULT_MODEL = "PaddleOCR-VL-1.5"
DEFAULT_OPTIONAL_PAYLOAD = {
    "useDocOrientationClassify": False,
    "useDocUnwarping": False,
    "useChartRecognition": False,
}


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


def parse_jsonl_to_pages(jsonl_text: str, source_file: str) -> List[dict]:
    pages_data: List[dict] = []
    lines = [x for x in jsonl_text.splitlines() if clean(x)]
    for line_num, line in enumerate(lines, start=1):
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        result = payload.get("result", {})
        layouts = result.get("layoutParsingResults", [])
        for layout in layouts:
            page_data = {
                "page_number": line_num,
                "source_file": source_file,
                "markdown_text": layout.get("markdown", {}).get("text", ""),
                "images": layout.get("markdown", {}).get("images", []),
                "output_images": layout.get("outputImages", []),
            }
            pages_data.append(page_data)
    return pages_data


def submit_ocr_job(pdf_path: Path, token: str, model: str, optional_payload: Dict) -> str:
    headers = {"Authorization": f"bearer {token}"}
    data = {
        "model": model,
        "optionalPayload": json.dumps(optional_payload, ensure_ascii=False),
    }
    with pdf_path.open("rb") as f:
        resp = requests.post(JOB_URL, headers=headers, data=data, files={"file": f}, timeout=120)
    resp.raise_for_status()
    payload = resp.json()
    return payload["data"]["jobId"]


def poll_ocr_result(job_id: str, token: str, poll_interval_sec: int = 5, max_rounds: int = 720) -> str:
    headers = {"Authorization": f"bearer {token}"}
    url = f"{JOB_URL}/{job_id}"
    for _ in range(max_rounds):
        resp = requests.get(url, headers=headers, timeout=60)
        resp.raise_for_status()
        data = resp.json().get("data", {})
        state = data.get("state")
        if state == "done":
            result_url = data.get("resultUrl", {}).get("jsonUrl", "")
            if not result_url:
                raise RuntimeError(f"OCR done but missing jsonUrl, job_id={job_id}")
            return result_url
        if state == "failed":
            raise RuntimeError(f"OCR failed, job_id={job_id}, error={data.get('errorMsg', '')}")
        time.sleep(poll_interval_sec)
    raise TimeoutError(f"OCR polling timeout, job_id={job_id}")


def run_ocr(pdf_path: Path, token: str, model: str, optional_payload: Dict) -> str:
    job_id = submit_ocr_job(pdf_path, token, model, optional_payload)
    json_url = poll_ocr_result(job_id, token)
    resp = requests.get(json_url, timeout=120)
    resp.raise_for_status()
    return resp.text


def load_config_files(config_dir: Path, provinces: List[str]) -> List[dict]:
    items: List[dict] = []
    for p in sorted(config_dir.glob("*.json")):
        if p.name.upper() == "TEMPLATE.JSON":
            continue
        cfg = json.loads(p.read_text(encoding="utf-8"))
        if not cfg.get("enabled", True):
            continue
        prov = clean(cfg.get("province"))
        if provinces and prov not in provinces:
            continue
        if "pdf_to_json" not in cfg:
            continue
        items.append(cfg)
    return items


def merge_province_json(json_dir: Path, merge_name: str, province: str, json_glob: str):
    pages: List[dict] = []
    files: List[str] = []
    for jp in sorted(json_dir.glob(json_glob)):
        if jp.name == merge_name:
            continue
        d = json.loads(jp.read_text(encoding="utf-8"))
        src = clean(d.get("source_file") or jp.stem)
        pgs = d.get("pages", [])
        for page in pgs:
            if not clean(page.get("source_file")):
                page["source_file"] = src
            pages.append(page)
        files.append(src)

    merged = {
        "province": province,
        "files": files,
        "total_pages": len(pages),
        "pages": pages,
    }
    out = json_dir / merge_name
    out.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def process_one_province(cfg: dict, repo_root: Path, force: bool):
    province = clean(cfg.get("province"))
    pcfg = cfg["pdf_to_json"]

    pdf_dir = ensure_path(clean(pcfg.get("pdf_dir")), repo_root)
    json_dir = ensure_path(clean(pcfg.get("json_dir")), repo_root)
    json_dir.mkdir(parents=True, exist_ok=True)

    pdf_glob = clean(pcfg.get("pdf_glob") or "*.pdf")
    merge_name = clean(pcfg.get("merge_output") or "")

    token_env = clean(pcfg.get("token_env") or "PADDLE_OCR_TOKEN")
    token = clean(pcfg.get("ocr_token") or os.getenv(token_env))
    if not token:
        print(f"[{province}] skip: missing token (set env {token_env} or config pdf_to_json.ocr_token)")
        return

    model = clean(pcfg.get("model") or DEFAULT_MODEL)
    optional_payload = pcfg.get("optional_payload") or DEFAULT_OPTIONAL_PAYLOAD
    retry_times = int(pcfg.get("retry_times", 3))

    pdfs = sorted(pdf_dir.glob(pdf_glob))
    print(f"[{province}] pdf_count={len(pdfs)} dir={pdf_dir}")
    for i, pdf in enumerate(pdfs, start=1):
        out_json = json_dir / f"{pdf.stem}.json"
        if out_json.exists() and not force:
            d = json.loads(out_json.read_text(encoding="utf-8"))
            print(f"  [{i}/{len(pdfs)}] cache {pdf.name} pages={len(d.get('pages', []))}")
            continue

        last_err = ""
        jsonl_text = ""
        for t in range(1, retry_times + 1):
            try:
                jsonl_text = run_ocr(pdf, token, model, optional_payload)
                if jsonl_text:
                    break
                last_err = "empty ocr result"
            except Exception as e:
                last_err = str(e)
                print(f"  [{i}/{len(pdfs)}] retry {t}/{retry_times} {pdf.name} err={e}")
                time.sleep(2 * t)

        if not jsonl_text:
            print(f"  [{i}/{len(pdfs)}] failed {pdf.name} err={last_err}")
            continue

        pages = parse_jsonl_to_pages(jsonl_text, pdf.name)
        out_data = {
            "province": province,
            "source_file": pdf.name,
            "total_pages": len(pages),
            "pages": pages,
        }
        out_json.write_text(json.dumps(out_data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  [{i}/{len(pdfs)}] ok {pdf.name} pages={len(pages)} -> {out_json}")

    if merge_name:
        merged = merge_province_json(json_dir, merge_name, province, "*.json")
        print(f"[{province}] merged -> {merged}")


def parse_args():
    parser = argparse.ArgumentParser(description="Config-driven PDF -> OCR JSON")
    parser.add_argument(
        "--config-dir",
        default=str(Path(__file__).resolve().parent / "configs" / "provinces"),
        help="配置目录（每省一个json）",
    )
    parser.add_argument(
        "--province",
        action="append",
        default=[],
        help="只处理指定省份（可多次传入）",
    )
    parser.add_argument("--force", action="store_true", help="强制重跑OCR，覆盖已有json")
    return parser.parse_args()


def main():
    args = parse_args()
    config_dir = Path(args.config_dir).resolve()
    repo_root = Path(__file__).resolve().parent
    provinces = [clean(x) for x in args.province if clean(x)]
    cfgs = load_config_files(config_dir, provinces)
    if not cfgs:
        raise SystemExit(f"No configs found in {config_dir}")

    print(f"config_count={len(cfgs)} config_dir={config_dir}")
    for cfg in cfgs:
        process_one_province(cfg, repo_root, force=args.force)


if __name__ == "__main__":
    main()
