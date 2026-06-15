#!/usr/bin/env python3
"""将 .lark.md 审核报告发布为飞书文档。

用法：
    python3 scripts/publish_to_lark.py <md_path> <title>

说明：
- 调用 `inner_skills/lark-doc/scripts/lark_doc_toolset/create_lark_doc.py`；
- 默认将文档密级设置为 L2（内部）；
- 打印底层脚本返回的输出（通常包含飞书文档链接）。

注意：
- 运行本脚本时，必须在 AIME 环境中通过 bash 工具设置 `include_secrets=true`，
  以便底层 create_lark_doc 能使用 `AIME_USER_CLOUD_JWT` 等凭证访问飞书。
"""

import argparse
import json
import os
import subprocess
import sys
from typing import Optional


def publish_to_lark(md_path: str, title: str) -> str:
    """调用 create_lark_doc 工具创建飞书文档，返回 stdout 文本。"""
    abs_md_path = os.path.abspath(md_path)
    if not os.path.exists(abs_md_path):
        raise FileNotFoundError(f"未找到 Markdown 文件：{abs_md_path}")

    payload = {
        "file_path": abs_md_path,
        "title": title,
        "secure_label": "L2",
    }

    cmd = [
        "python3",
        "inner_skills/lark-doc/scripts/lark_doc_toolset/create_lark_doc.py",
        json.dumps(payload, ensure_ascii=False),
    ]

    try:
        result = subprocess.run(
            cmd,
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:  # noqa: BLE001
        raise RuntimeError(
            f"调用 create_lark_doc 失败，返回码 {exc.returncode}，stderr={exc.stderr!r}"
        ) from exc

    stdout = (result.stdout or "").strip()
    if not stdout:
        print("[publish_to_lark] create_lark_doc 未返回任何内容", file=sys.stderr)
    else:
        print("[publish_to_lark] create_lark_doc 输出:")
        print(stdout)
    return stdout


def parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="将 .lark.md 审核报告发布为飞书文档")
    parser.add_argument("md_path", help=".lark.md 报告文件路径")
    parser.add_argument("title", help="飞书文档标题，如 '音频审核报告 - 存在 Slurs'")
    return parser.parse_args(argv)


def main(argv: Optional[list] = None) -> None:
    args = parse_args(argv)
    try:
        publish_to_lark(args.md_path, args.title)
    except Exception as exc:  # noqa: BLE001
        print(f"[publish_to_lark] 错误: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":  # pragma: no cover
    main()
