#!/usr/bin/env python3
"""探测音频真实时长与基础音频信息（优先使用 mutagen，失败时回退到 size×bitrate 估算）。

用法：
    python3 scripts/probe_duration.py <audio_path> [--bitrate-kbps 128]

功能：
- 尝试通过 mutagen 解析音频帧头，获取**真实时长**、平均码率、声道数和采样率；
- 若运行环境未安装 mutagen，或者解析失败，则回退到 `file_size_bytes * 8 / (bitrate_kbps * 1000)` 的传统时长估算；
- 将结果以 JSON 形式打印到 stdout，例如：

    {"duration_sec": 110.92, "bitrate_kbps": 128.0, "channels": 2, "sample_rate": 44100, "source": "mutagen"}

或：

    {"duration_sec": 110.95, "bitrate_kbps": 128.0, "channels": null, "sample_rate": null, "source": "size_bitrate_estimate"}

注意：
- mutagen 不是硬依赖：若导入失败或解析异常，会自动降级为老的 size×bitrate 估算逻辑；
- bitrate_kbps 仅在无法从 mutagen 读取真实码率时作为估算参数使用。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, Optional

# 尝试导入 mutagen，失败时自动降级
try:  # pragma: no cover - 环境可能不存在 mutagen
    import mutagen
    from mutagen.mp3 import MP3  # type: ignore

    HAS_MUTAGEN = True
except Exception:  # noqa: BLE001
    mutagen = None  # type: ignore[assignment]
    MP3 = None  # type: ignore[assignment]
    HAS_MUTAGEN = False


def _estimate_duration_by_size(file_path: str, bitrate_kbps: float) -> float:
    """根据文件大小与码率估算时长（秒）。

    公式：duration_sec = file_size_bytes * 8 / (bitrate_kbps * 1000)
    """

    if bitrate_kbps <= 0:
        raise ValueError("bitrate_kbps must be positive")

    if not os.path.exists(file_path):
        raise FileNotFoundError(f"文件不存在：{file_path}")

    size_bytes = os.path.getsize(file_path)
    if size_bytes <= 0:
        raise ValueError(f"文件大小异常（<=0）：{file_path}")

    return size_bytes * 8.0 / (bitrate_kbps * 1000.0)


def _probe_with_mutagen(file_path: str, fallback_bitrate_kbps: float) -> Optional[Dict[str, Any]]:
    """使用 mutagen 尝试解析音频信息。

    返回包含 duration_sec / bitrate_kbps / channels / sample_rate 的字典，
    若解析失败则返回 None。
    """

    if not HAS_MUTAGEN:
        return None

    if not os.path.exists(file_path):
        raise FileNotFoundError(f"文件不存在：{file_path}")

    size_bytes = os.path.getsize(file_path)
    if size_bytes <= 0:
        raise ValueError(f"文件大小异常（<=0）：{file_path}")

    try:
        audio = None
        # 对 .mp3 单独优先使用 MP3 类，兼容 CBR/VBR
        lower = file_path.lower()
        if lower.endswith(".mp3") and MP3 is not None:
            audio = MP3(file_path)  # type: ignore[misc]
        elif mutagen is not None:
            audio = mutagen.File(file_path)  # type: ignore[call-arg]

        if audio is None or not getattr(audio, "info", None):
            return None

        info = audio.info  # type: ignore[assignment]
        duration = float(getattr(info, "length", 0.0) or 0.0)
        bitrate_bps = float(getattr(info, "bitrate", 0.0) or 0.0)
        channels = getattr(info, "channels", None)
        sample_rate = getattr(info, "sample_rate", None)

        # 若缺少 length，尝试用文件大小和真实码率估算
        if duration <= 0 and bitrate_bps > 0:
            duration = size_bytes * 8.0 / bitrate_bps

        if duration <= 0:
            return None

        if bitrate_bps > 0:
            bitrate_kbps = bitrate_bps / 1000.0
        else:
            bitrate_kbps = float(fallback_bitrate_kbps)

        return {
            "duration_sec": float(duration),
            "bitrate_kbps": float(bitrate_kbps),
            "channels": int(channels) if isinstance(channels, int) else None,
            "sample_rate": int(sample_rate) if isinstance(sample_rate, int) else None,
            "source": "mutagen",
        }
    except Exception:  # noqa: BLE001
        # 任意解析异常都降级为 size×bitrate 估算
        return None


def probe_duration(audio_path: str, bitrate_kbps: float = 128.0) -> Dict[str, Any]:
    """探测音频时长与基础信息。

    优先使用 mutagen，失败时回退到 size×bitrate 估算。
    """

    if not os.path.exists(audio_path):
        raise FileNotFoundError(f"文件不存在：{audio_path}")

    # 优先 mutagen
    info = _probe_with_mutagen(audio_path, bitrate_kbps)
    if info is not None:
        return info

    # 回退到 size×bitrate 估算
    duration_sec = _estimate_duration_by_size(audio_path, bitrate_kbps)
    return {
        "duration_sec": float(duration_sec),
        "bitrate_kbps": float(bitrate_kbps),
        "channels": None,
        "sample_rate": None,
        "source": "size_bitrate_estimate",
    }


def _parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="探测音频真实时长（mutagen 优先，失败回退 size×bitrate）")
    parser.add_argument("audio_path", help="音频文件路径（本地路径）")
    parser.add_argument(
        "--bitrate-kbps",
        type=float,
        default=128.0,
        help="在无法读取真实码率时用于 size×bitrate 估算的码率（kbps），默认 128",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> None:
    args = _parse_args(argv)
    try:
        result = probe_duration(args.audio_path, args.bitrate_kbps)
        # 仅向 stdout 输出 JSON，便于其他脚本消费
        print(json.dumps(result, ensure_ascii=False))
    except Exception as exc:  # noqa: BLE001
        print(f"[probe_duration] 错误: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":  # pragma: no cover
    main()
