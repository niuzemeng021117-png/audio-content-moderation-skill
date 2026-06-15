#!/usr/bin/env python3
"""下载音频并基于文件大小反推出总时长。

用法：
    python3 scripts/download_and_estimate.py <url> <output_path> [--bitrate-kbps 128]

功能：
- 使用 curl 从 URL 下载音频到本地（遵循需求强制使用 curl）；
- 打印下载路径与文件大小（字节数）；
- 按 `duration_sec = file_size_bytes * 8 / (bitrate_kbps * 1000)` 估算总时长；
- 将估算时长打印到 stdout，供后续步骤使用。

注意：
- 默认假设音频为 128 kbps CBR，可通过 --bitrate-kbps 覆盖；
- 本脚本只负责下载与时长估算，不做格式校验；
- 任何错误会以非 0 退出码返回，并在 stderr 中说明原因。
"""

import argparse
import os
import subprocess
import sys
from typing import Optional


def estimate_duration(file_path: str, bitrate_kbps: float) -> float:
    """根据文件大小和码率估算音频时长（秒）。"""
    if bitrate_kbps <= 0:
        raise ValueError("bitrate_kbps must be positive")

    if not os.path.exists(file_path):
        raise FileNotFoundError(f"下载后的文件不存在：{file_path}")

    size_bytes = os.path.getsize(file_path)
    if size_bytes <= 0:
        raise ValueError(f"文件大小异常（<=0）：{file_path}")

    duration_sec = size_bytes * 8.0 / (bitrate_kbps * 1000.0)
    return duration_sec


def download_with_curl(url: str, output_path: str) -> None:
    """使用 curl 下载文件。若失败，则抛出异常。"""
    cmd = [
        "curl",
        "-L",  # 跟随重定向
        url,
        "-o",
        output_path,
        "--fail",  # 非 2xx/3xx 视为失败
        "--silent",
        "--show-error",
    ]
    try:
        subprocess.run(cmd, check=True)
    except FileNotFoundError as exc:
        raise RuntimeError("未找到 curl 命令，请在运行环境中安装 curl 后重试") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"curl 下载失败，返回码 {exc.returncode}") from exc


def run(url: str, output_path: str, bitrate_kbps: float) -> float:
    """执行下载 + 时长估算，返回估算时长（秒）。"""
    abs_output = os.path.abspath(output_path)
    os.makedirs(os.path.dirname(abs_output) or ".", exist_ok=True)

    download_with_curl(url, abs_output)

    size_bytes = os.path.getsize(abs_output)
    print(f"[download_and_estimate] 已下载到: {abs_output}")
    print(f"[download_and_estimate] 文件大小: {size_bytes} bytes")

    duration_sec = estimate_duration(abs_output, bitrate_kbps)
    print(
        f"[download_and_estimate] 估算总时长: {duration_sec:.2f} 秒 "
        f"(假设码率 {bitrate_kbps:.1f} kbps)")
    return duration_sec


def parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="下载音频并估算时长")
    parser.add_argument("url", help="音频文件的 HTTP/HTTPS URL")
    parser.add_argument("output_path", help="下载到本地的输出路径（建议以 .mp3 结尾）")
    parser.add_argument(
        "--bitrate-kbps",
        type=float,
        default=128.0,
        help="估算用的音频码率（kbps），默认 128",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list] = None) -> None:
    args = parse_args(argv)
    try:
        run(args.url, args.output_path, args.bitrate_kbps)
    except Exception as exc:  # noqa: BLE001
        print(f"[download_and_estimate] 错误: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":  # pragma: no cover
    main()
