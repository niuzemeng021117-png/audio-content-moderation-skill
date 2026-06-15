#!/usr/bin/env python3
"""音频内容合规审核一键流水线：下载 → 时长探测 → 审核报告 → 发布飞书。

用法：
    python3 scripts/pipeline.py <url_or_path> [--title TITLE] [--bitrate-kbps 128] [--no-asr] [--asr-model small]

示例：
    # 直接从 URL 下载并审核
    python3 scripts/pipeline.py "https://example.com/audio.mp3"

    # 使用本地文件并自定义标题
    python3 scripts/pipeline.py audio4.mp3 --title "音频审核报告 - 存在 Slurs"

    # 使用 Whisper ASR（tiny 模型）提升时间戳精度
    python3 scripts/pipeline.py audio4.mp3 --asr-model tiny

说明：
- 若 `url_or_path` 以 http:// 或 https:// 开头，则调用 download_and_estimate.py 使用 curl 下载；
- 无论 URL 还是本地文件，都会调用 probe_duration.py：优先使用 mutagen 解析真实时长，失败时回退到 size×bitrate 估算；
- 默认尝试通过 faster-whisper（asr_transcribe.py）获取分段转写与词级时间戳，并在审核 Prompt 中注入；依赖缺失时自动降级；
- 然后调用 moderate_audio.py 生成 `.lark.md` 审核报告；
- 最后调用 publish_to_lark.py 发布为飞书文档，密级固定为 L2；
- 推荐在 AIME 环境中通过 bash 调用本脚本，并设置 include_secrets=true，
  以便底层多模态模型与飞书文档工具都能拿到 JWT 凭证。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from typing import Any, Dict, Optional, Tuple

from download_and_estimate import estimate_duration, run as download_run
from probe_duration import probe_duration
from moderate_audio import run_moderation
from publish_to_lark import publish_to_lark


def is_url(path: str) -> bool:
    return path.startswith("http://") or path.startswith("https://")


def build_title(analysis: dict, base_name: str) -> str:
    """根据审核结果构造飞书文档标题短摘要。"""
    is_violation = bool(analysis.get("is_violation"))
    recommended_action = str(analysis.get("recommended_action") or "").upper()
    violations = analysis.get("violations") or []

    main_labels: set[str] = set()
    for v in violations:
        label = str(v.get("label") or "")
        if label:
            main_labels.add(label)
    label_part = " / ".join(sorted(main_labels)) if main_labels else "未命中高危标签"

    if not is_violation or recommended_action == "OK":
        summary = "未发现明显违规"
    elif recommended_action == "REMOVE":
        summary = f"存在违规（Remove）· {label_part}"
    elif recommended_action == "RESTRICT":
        summary = f"存在违规（Restrict）· {label_part}"
    elif recommended_action == "HUMAN REVIEW":
        summary = f"需人工复核 · {label_part}"
    else:
        summary = f"存在违规 · {label_part}"

    # 避免标题过长
    if len(summary) > 40:
        summary = summary[:37] + "..."

    return f"音频审核报告 - {summary}"


def _run_probe_duration(audio_path: str, bitrate_kbps: float) -> Tuple[float, str, Dict[str, Any]]:
    """调用 probe_duration 探测真实时长，失败时回退到 size×bitrate 估算。

    返回 (duration_sec, duration_source, raw_info)。
    """

    try:
        info = probe_duration(audio_path, bitrate_kbps)
        duration_sec = float(info.get("duration_sec", 0.0))
        duration_source = str(info.get("source", "size_bitrate_estimate"))
        bitrate = float(info.get("bitrate_kbps", bitrate_kbps))
        channels = info.get("channels")
        sample_rate = info.get("sample_rate")

        print(
            "[pipeline] probe_duration 结果: "
            f"duration_sec={duration_sec:.2f} 秒, bitrate_kbps={bitrate:.1f}, "
            f"source={duration_source}, channels={channels}, sample_rate={sample_rate}",
        )
        if duration_sec <= 0:
            raise ValueError("duration_sec <= 0")
        return duration_sec, duration_source, info
    except Exception as exc:  # noqa: BLE001
        # 任意异常都回退到老的 size×bitrate 估算逻辑
        print(
            f"[pipeline] probe_duration 失败，将回退到按文件大小估算时长。原因: {exc}",
            file=sys.stderr,
        )
        duration_sec = estimate_duration(audio_path, bitrate_kbps)
        print(
            f"[pipeline] 按码率 {bitrate_kbps:.1f} kbps 估算总时长: "
            f"{duration_sec:.2f} 秒",
        )
        info = {
            "duration_sec": duration_sec,
            "bitrate_kbps": bitrate_kbps,
            "channels": None,
            "sample_rate": None,
            "source": "size_bitrate_estimate",
        }
        return duration_sec, "size_bitrate_estimate", info


def _maybe_run_asr(
    audio_path: str,
    use_asr: bool,
    asr_model: str,
    duration_source: str,
) -> Optional[str]:
    """根据配置尝试运行 ASR，返回 segments JSON 路径或 None。

    - 仅当 use_asr=True 且 duration_source 为 mutagen 时才真正运行 ASR；
    - faster-whisper 未安装或脚本异常时，打印 warning 并返回 None，不中断主流程。
    """

    if not use_asr:
        return None

    if duration_source != "mutagen":
        print(
            f"[pipeline] 已指定 --use-asr，但 probe_duration 的 source={duration_source}，"
            "当前总时长仅为 size×bitrate 估算，为避免在不可靠时长上对齐 ASR，"
            "本次运行将禁用 ASR，改用模型自估时间戳。",
            file=sys.stderr,
        )
        return None

    script_dir = os.path.dirname(os.path.abspath(__file__))
    asr_script = os.path.join(script_dir, "asr_transcribe.py")

    if not os.path.exists(asr_script):
        print(
            f"[pipeline] ASR 脚本不存在：{asr_script}，将跳过 ASR。",
            file=sys.stderr,
        )
        return None

    print(f"[pipeline] 尝试使用 faster-whisper ASR（model={asr_model}）获取分段转写……")

    cmd = [
        "python3",
        asr_script,
        audio_path,
        "--model",
        asr_model,
    ]

    try:
        result = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[pipeline] 调用 asr_transcribe 失败：{exc}，将跳过 ASR。", file=sys.stderr)
        return None

    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        print(
            "[pipeline] ASR 转写失败（asr_transcribe.py 返回非 0），将自动降级为无 ASR 路径。"\
            f" 详情: returncode={result.returncode}, stderr={stderr}",
            file=sys.stderr,
        )
        return None

    stdout = (result.stdout or "").strip()
    if not stdout:
        print("[pipeline] ASR 转写未返回任何内容，将跳过 ASR。", file=sys.stderr)
        return None

    try:
        asr_data = json.loads(stdout)
    except Exception as exc:  # noqa: BLE001
        print(
            f"[pipeline] 无法解析 ASR JSON 输出：{exc}，原始输出前 200 字符: {stdout[:200]!r}",
            file=sys.stderr,
        )
        return None

    segments = asr_data.get("segments") or []
    language = asr_data.get("language") or "unknown"
    print(
        f"[pipeline] ASR 转写成功：language={language}, segments={len(segments)} 条",
    )

    base_name = os.path.splitext(os.path.basename(audio_path))[0] or "audio"
    asr_json_path = os.path.abspath(f"{base_name}_asr_segments.json")
    try:
        with open(asr_json_path, "w", encoding="utf-8") as f:
            json.dump(asr_data, f, ensure_ascii=False, indent=2)
        print(f"[pipeline] 已将 ASR 结果写入: {asr_json_path}")
        return asr_json_path
    except Exception as exc:  # noqa: BLE001
        print(
            f"[pipeline] 写入 ASR JSON 文件失败：{exc}，将忽略 ASR 结果。",
            file=sys.stderr,
        )
        return None


def run_pipeline(
    url_or_path: str,
    title: Optional[str],
    bitrate_kbps: float,
    use_asr: bool = True,
    asr_model: str = "small",
) -> None:
    if is_url(url_or_path):
        # URL 模式：先下载再审核
        name_from_url = os.path.basename(url_or_path.split("?")[0].split("#")[0]) or "audio"
        if not any(name_from_url.lower().endswith(ext) for ext in (".mp3", ".wav", ".m4a", ".aac")):
            name_from_url += ".mp3"
        audio_path = os.path.abspath(name_from_url)
        print(f"[pipeline] 从 URL 下载音频：{url_or_path} -> {audio_path}")
        # 下载脚本内部会打印文件大小与基于码率的粗略估算
        download_run(url_or_path, audio_path, bitrate_kbps)
    else:
        # 本地文件模式
        audio_path = os.path.abspath(url_or_path)
        if not os.path.exists(audio_path):
            raise FileNotFoundError(f"本地音频文件不存在：{audio_path}")
        print(f"[pipeline] 使用本地音频文件：{audio_path}")

    # 使用 probe_duration 获取更精确的总时长与来源信息
    duration_sec, duration_source, _info = _run_probe_duration(audio_path, bitrate_kbps)

    # 如用户请求，尝试运行 ASR（仅在 duration_source=mutagen 时生效）
    asr_segments_json_path = _maybe_run_asr(audio_path, use_asr, asr_model, duration_source)

    base_name = os.path.splitext(os.path.basename(audio_path))[0] or "audio"
    md_path = os.path.abspath(f"{base_name}_moderation_report.lark.md")
    print(f"[pipeline] 开始调用 moderate_audio 生成报告: {md_path}")
    analysis = run_moderation(
        audio_path,
        duration_sec,
        md_path,
        duration_source=duration_source,
        asr_segments_json_path=asr_segments_json_path,
    )

    if title:
        final_title = title
    else:
        final_title = build_title(analysis, base_name)
    print(f"[pipeline] 使用标题发布飞书文档：{final_title}")

    publish_to_lark(md_path, final_title)


def parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="音频内容合规审核一键流水线")
    parser.add_argument("url_or_path", help="音频 URL 或本地文件路径")
    parser.add_argument(
        "--title",
        help="可选，自定义飞书文档标题；若不指定，则根据审核结论自动生成",
    )
    parser.add_argument(
        "--bitrate-kbps",
        type=float,
        default=128.0,
        help="在回退到 size×bitrate 估算时使用的码率（kbps），默认 128",
    )
    parser.add_argument(
        "--use-asr",
        dest="use_asr",
        action="store_true",
        default=True,
        help="启用 faster-whisper ASR 分段/词级时间戳以提升时间戳精度（默认启用，保留该参数用于兼容旧调用）",
    )
    parser.add_argument(
        "--no-asr",
        dest="use_asr",
        action="store_false",
        help="关闭 faster-whisper ASR，退回多模态模型自估时间戳",
    )
    parser.add_argument(
        "--asr-model",
        default="small",
        help="ASR 使用的 Whisper 模型尺寸：tiny/base/small/medium 等，仅在 --use-asr 时生效，默认 small",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list] = None) -> None:
    args = parse_args(argv)
    try:
        run_pipeline(args.url_or_path, args.title, args.bitrate_kbps, args.use_asr, args.asr_model)
    except Exception as exc:  # noqa: BLE001
        print(f"[pipeline] 错误: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":  # pragma: no cover
    main()
