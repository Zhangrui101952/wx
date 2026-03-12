#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""研招网专业目录监控：按专业代码生成快照、比较新增并推送通知。"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd
import requests


BASE_URL = "https://yz.chsi.com.cn"
PUSHPLUS_URL = "https://www.pushplus.plus/send"
MAJOR_CODE_PATTERN = re.compile(r"^\d{6}$")
REQUIRED_COLUMNS = ("major_code", "major_name", "degree_type")


class MajorCodeMonitor:
    """研招网专业目录监控器。"""

    def __init__(self, snapshot_path: str = "snapshot.json", timeout: int = 30) -> None:
        self.snapshot_path = Path(snapshot_path)
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/122.0.0.0 Safari/537.36"
                ),
                "X-Requested-With": "XMLHttpRequest",
            }
        )

    @staticmethod
    def _now_text() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _is_valid_code(code: str) -> bool:
        return bool(MAJOR_CODE_PATTERN.fullmatch(code))

    @staticmethod
    def _new_snapshot_shell() -> Dict[str, Dict[str, str]]:
        return {"zy": {}, "xs": {}, "fetched_at": ""}

    @staticmethod
    def _normalize_text(value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()

    def _save_snapshot(self, snapshot: Dict[str, Dict[str, str]]) -> None:
        self.snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        with self.snapshot_path.open("w", encoding="utf-8") as fw:
            json.dump(snapshot, fw, ensure_ascii=False, indent=2, sort_keys=True)
            fw.write("\n")

    def _load_snapshot(self) -> Optional[Dict[str, Dict[str, str]]]:
        if not self.snapshot_path.exists():
            return None
        with self.snapshot_path.open("r", encoding="utf-8") as fr:
            return json.load(fr)

    def init_snapshot_from_csv(self, csv_path: str) -> Dict[str, Dict[str, str]]:
        """
        从历史全量 CSV 初始化 snapshot.json。
        - CSV 按 utf-8-sig 读取
        - 所有字段按字符串处理（dtype=str）
        - degree_type 含“专业”归入 zy，含“学术”归入 xs
        """
        csv_file = Path(csv_path)
        if not csv_file.exists():
            raise FileNotFoundError(f"CSV 文件不存在: {csv_file}")

        df = pd.read_csv(csv_file, dtype=str, encoding="utf-8-sig")
        missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"CSV 缺少必要列: {missing}")

        snapshot: Dict[str, Dict[str, str]] = self._new_snapshot_shell()
        subset = df.loc[:, list(REQUIRED_COLUMNS)].fillna("")
        for major_code, major_name, degree_type in subset.itertuples(index=False, name=None):
            code = self._normalize_text(major_code)
            name = self._normalize_text(major_name)
            dtype = self._normalize_text(degree_type)

            if not self._is_valid_code(code) or not name:
                continue

            if "专业" in dtype:
                snapshot["zy"][code] = name
            elif "学术" in dtype:
                snapshot["xs"][code] = name

        snapshot["zy"] = dict(sorted(snapshot["zy"].items()))
        snapshot["xs"] = dict(sorted(snapshot["xs"].items()))
        snapshot["fetched_at"] = self._now_text()
        self._save_snapshot(snapshot)
        logging.info(
            "CSV 初始化完成：zy=%s, xs=%s, snapshot=%s",
            len(snapshot["zy"]),
            len(snapshot["xs"]),
            self.snapshot_path,
        )
        return snapshot

    def _get_json(self, url: str) -> Dict:
        resp = self.session.get(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def _post_json(self, url: str, data: Dict[str, object]) -> Dict:
        resp = self.session.post(
            url,
            data=data,
            timeout=self.timeout,
            headers={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"},
        )
        resp.raise_for_status()
        return resp.json()

    def _collect_majors(
        self,
        *,
        xwlx: str,
        yjxkdm: str,
        mldm: str = "",
    ) -> Dict[str, str]:
        majors: Dict[str, str] = {}
        start = 0
        cur_page = 1
        visited_starts = set()

        while True:
            payload = {
                "xwlx": xwlx,
                "mldm": mldm,
                "yjxkdm": yjxkdm,
                "start": start,
                "curPage": cur_page,
                "pageSize": 20,
            }
            data = self._post_json(f"{BASE_URL}/zsml/rs/zys.do", payload)
            if not data.get("flag"):
                raise RuntimeError(f"zys.do 返回失败: {data}")

            msg = data.get("msg") or {}
            rows: List[Dict[str, object]] = list(msg.get("list") or [])
            for row in rows:
                code = self._normalize_text(row.get("zydm"))
                name = self._normalize_text(row.get("zymc"))
                if self._is_valid_code(code) and name:
                    majors[code] = name

            if not msg.get("nextPageAvailable"):
                break

            next_start = msg.get("startOfNextPage")
            if next_start is None:
                page_step = len(rows) or int(msg.get("size") or msg.get("pageCount") or 10)
                next_start = start + page_step

            try:
                next_start = int(next_start)
            except (TypeError, ValueError):
                break

            if next_start in visited_starts:
                break
            visited_starts.add(next_start)

            start = next_start
            cur_page += 1

        return majors

    def fetch_live_snapshot(self) -> Dict[str, Dict[str, str]]:
        """从研招网接口抓取最新专业目录快照。"""
        snapshot: Dict[str, Dict[str, str]] = self._new_snapshot_shell()

        # 专业学位（zy）
        zyly = self._get_json(f"{BASE_URL}/zsml/code/zyly.json")
        for item in zyly.get("dms", []):
            yjxkdm = self._normalize_text(item.get("dm"))
            if not yjxkdm:
                continue
            majors = self._collect_majors(xwlx="zyxw", yjxkdm=yjxkdm)
            snapshot["zy"].update(majors)

        # 学术学位（xs）
        ml = self._get_json(f"{BASE_URL}/zsml/code/ml.json")
        for ml_item in ml.get("dms", []):
            mldm = self._normalize_text(ml_item.get("dm"))
            if not mldm:
                continue
            yjxk = self._get_json(f"{BASE_URL}/zsml/code/yjxk/{mldm}.json")
            for xk_item in yjxk.get("dms", []):
                yjxkdm = self._normalize_text(xk_item.get("dm"))
                if not yjxkdm:
                    continue
                majors = self._collect_majors(xwlx="xs", mldm=mldm, yjxkdm=yjxkdm)
                snapshot["xs"].update(majors)

        snapshot["zy"] = dict(sorted(snapshot["zy"].items()))
        snapshot["xs"] = dict(sorted(snapshot["xs"].items()))
        snapshot["fetched_at"] = self._now_text()
        return snapshot

    @staticmethod
    def _diff_added(
        old: Dict[str, Dict[str, str]], new: Dict[str, Dict[str, str]]
    ) -> Dict[str, Dict[str, str]]:
        old_zy = old.get("zy", {}) if isinstance(old.get("zy"), dict) else {}
        old_xs = old.get("xs", {}) if isinstance(old.get("xs"), dict) else {}
        new_zy = new.get("zy", {}) if isinstance(new.get("zy"), dict) else {}
        new_xs = new.get("xs", {}) if isinstance(new.get("xs"), dict) else {}

        added_zy = {code: name for code, name in new_zy.items() if code not in old_zy}
        added_xs = {code: name for code, name in new_xs.items() if code not in old_xs}
        return {"zy": added_zy, "xs": added_xs}

    @staticmethod
    def _build_push_markdown(added: Dict[str, Dict[str, str]], fetched_at: str) -> Tuple[str, str]:
        total = len(added["zy"]) + len(added["xs"])
        title = f"研招网专业目录新增提醒（{total}）"
        lines: List[str] = [
            "### 研招网专业目录新增提醒",
            f"- 抓取时间：{fetched_at}",
            f"- 新增总数：{total}",
            "",
        ]
        if added["zy"]:
            lines.append("#### 专业型硕士（zy）")
            for code, name in sorted(added["zy"].items()):
                lines.append(f"- `{code}` {name}")
            lines.append("")
        if added["xs"]:
            lines.append("#### 学术型硕士（xs）")
            for code, name in sorted(added["xs"].items()):
                lines.append(f"- `{code}` {name}")
            lines.append("")
        return title, "\n".join(lines).strip()

    def pushplus_notify(self, added: Dict[str, Dict[str, str]], fetched_at: str) -> bool:
        total = len(added["zy"]) + len(added["xs"])
        if total == 0:
            return False

        token = os.getenv("PUSHPLUS_TOKEN", "").strip()
        if not token:
            logging.warning("未设置 PUSHPLUS_TOKEN，跳过推送。")
            return False

        title, content = self._build_push_markdown(added, fetched_at)
        payload = {
            "token": token,
            "title": title,
            "content": content,
            "template": "markdown",
        }
        resp = self.session.post(PUSHPLUS_URL, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        result = resp.json()
        if result.get("code") == 200:
            logging.info("PushPlus 推送成功。")
            return True

        logging.warning("PushPlus 推送失败: %s", result)
        return False

    def monitor_once(self, baseline_csv: Optional[str] = None) -> Dict[str, Dict[str, str]]:
        old_snapshot = self._load_snapshot()

        if old_snapshot is None:
            if baseline_csv:
                logging.info("snapshot 不存在，先用 CSV 初始化：%s", baseline_csv)
                old_snapshot = self.init_snapshot_from_csv(baseline_csv)
            else:
                logging.info("snapshot 不存在，先抓取线上数据作为首个快照，不推送新增。")
                first_snapshot = self.fetch_live_snapshot()
                self._save_snapshot(first_snapshot)
                return {"zy": {}, "xs": {}}

        new_snapshot = self.fetch_live_snapshot()
        added = self._diff_added(old_snapshot, new_snapshot)
        self._save_snapshot(new_snapshot)

        added_total = len(added["zy"]) + len(added["xs"])
        if added_total > 0:
            logging.info("检测到新增专业：%s 条", added_total)
            self.pushplus_notify(added, new_snapshot["fetched_at"])
        else:
            logging.info("本次未检测到新增专业。")

        return added


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="研招网专业目录监控脚本")
    parser.add_argument(
        "--snapshot",
        default="snapshot.json",
        help="快照文件路径，默认 snapshot.json",
    )
    parser.add_argument(
        "--init-csv",
        dest="init_csv",
        default="",
        help="仅执行 CSV 初始化快照并退出，例如 result_dedup_with_id_补充v1_packed_v2.csv",
    )
    parser.add_argument(
        "--baseline-csv",
        dest="baseline_csv",
        default="",
        help="监控模式下若 snapshot 不存在，则先用该 CSV 初始化后再对比",
    )
    parser.add_argument("--debug", action="store_true", help="输出调试日志")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    monitor = MajorCodeMonitor(snapshot_path=args.snapshot)
    try:
        if args.init_csv:
            snapshot = monitor.init_snapshot_from_csv(args.init_csv)
            print(
                json.dumps(
                    {
                        "snapshot": str(monitor.snapshot_path),
                        "zy_count": len(snapshot["zy"]),
                        "xs_count": len(snapshot["xs"]),
                        "fetched_at": snapshot["fetched_at"],
                    },
                    ensure_ascii=False,
                )
            )
            return 0

        added = monitor.monitor_once(baseline_csv=args.baseline_csv or None)
        print(
            json.dumps(
                {
                    "added_zy": len(added["zy"]),
                    "added_xs": len(added["xs"]),
                    "added_total": len(added["zy"]) + len(added["xs"]),
                },
                ensure_ascii=False,
            )
        )
        return 0
    except Exception as exc:
        logging.exception("执行失败: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
