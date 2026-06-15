#!/usr/bin/env python3
"""使用 faster-whisper 对音频做分段转写，输出带时间戳的 ASR 结果。

用法：
    python3 scripts/asr_transcribe.py <audio_path> [--model small] [--language auto]

功能：
- 调用 faster-whisper 的 WhisperModel 在 CPU 上运行 ASR；
- 输出 JSON：{"segments": [{"start": 0.0, "end": 4.32, "text": "...", "words": [...]}], "language": "en"}；
- 仅做转写与时间戳对齐，不做任何 Policy 判定。

注意：
- faster-whisper 不是硬依赖：若未安装，将在 stderr 打印清晰提示并以非 0 退出码结束；
- 建议优先使用较小模型（如 tiny/base/small），避免大模型下载占用过多资源。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional


def _import_whisper() -> Any:
    """延迟导入 faster-whisper，未安装时给出清晰错误信息。

    返回 WhisperModel 类；若未安装则抛出 ImportError。
    """

    try:  # pragma: no cover - 环境可能不存在 faster-whisper
        from faster_whisper import WhisperModel  # type: ignore

        return WhisperModel
    except Exception as exc:  # noqa: BLE001
        raise ImportError(
            "未安装 faster-whisper，请先执行 `pip install faster-whisper` 以启用 ASR 能力"
        ) from exc


def transcribe_audio(
    audio_path: str,
    model_size: str = "small",
    language: str = "auto",
) -> Dict[str, Any]:
    """使用 faster-whisper 对音频做分段转写。

    返回结构：{"segments": [...], "language": "en"}
    """

    if not os.path.exists(audio_path):
        raise FileNotFoundError(f"音频文件不存在：{audio_path}")

    WhisperModel = _import_whisper()

    # CPU 环境下使用 int8 精度，兼顾速度与资源占用
    model = WhisperModel(model_size, device="cpu", compute_type="int8")

    if language.lower() == "auto":
        lang_arg: Optional[str] = None
    else:
        lang_arg = language

    segments_iter, info = model.transcribe(
        audio_path,
        language=lang_arg,
        beam_size=5,
        word_timestamps=True,
        condition_on_previous_text=False,
    )

    segments: List[Dict[str, Any]] = []
    for seg in segments_iter:
        words: List[Dict[str, Any]] = []
        for word in getattr(seg, "words", None) or []:
            words.append(
                {
                    "start": float(getattr(word, "start", 0.0)),
                    "end": float(getattr(word, "end", 0.0)),
                    "word": str(getattr(word, "word", "")).strip(),
                    "probability": float(getattr(word, "probability", 0.0) or 0.0),
                }
            )

        segments.append(
            {
                "start": float(getattr(seg, "start", 0.0)),
                "end": float(getattr(seg, "end", 0.0)),
                "text": str(getattr(seg, "text", "")).strip(),
                "words": words,
            }
        )

    detected_language = getattr(info, "language", None) or lang_arg or "unknown"

    return {
        "segments": segments,
        "language": detected_language,
    }


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="使用 faster-whisper 对音频做分段转写")
    parser.add_argument("audio_path", help="本地音频文件路径")
    parser.add_argument(
        "--model",
        default="small",
        help="Whisper 模型尺寸：tiny/base/small/medium 等，默认 small",
    )
    parser.add_argument(
        "--language",
        default="auto",
        help="语种代码（如 en/zh），默认 auto 自动检测",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> None:
    args = _parse_args(argv)
    try:
        result = transcribe_audio(args.audio_path, args.model, args.language)
        print(json.dumps(result, ensure_ascii=False))
    except ImportError as exc:
        # faster-whisper 未安装：清晰提示并退出非 0
        print(f"[asr_transcribe] 依赖缺失：{exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001
        print(f"[asr_transcribe] 错误: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":  # pragma: no cover
    main()
