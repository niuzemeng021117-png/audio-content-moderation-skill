#!/usr/bin/env python3
"""调用多模态音频能力并生成飞书审核报告（.lark.md），支持 mutagen 时长探测与可选 Whisper ASR 时间戳对齐。

用法：
    python3 scripts/moderate_audio.py <audio_path> <duration_sec> <output_md_path>
        [--asr-segments-json PATH]
        [--duration-source {mutagen,size_bitrate_estimate}]

说明：
- `audio_path`：本地音频文件路径（mp3 等，需与 inner_skills/analyze_media 兼容）；
- `duration_sec`：音频总时长（秒），通常来自 `scripts/probe_duration.py` 的 `duration_sec` 字段；
- `duration_source`：总时长来源，`mutagen` 表示由 mutagen 解析真实时长，`size_bitrate_estimate` 表示按 file_size×8/bitrate 估算；
- `output_md_path`：输出的 `.lark.md` 审核报告路径；
- `--asr-segments-json`：可选，传入 `scripts/asr_transcribe.py` 生成的 ASR 结果 JSON（包含带 start/end 的 segments），用于提示模型严格复用 ASR 时间戳；
- 内部通过 `python3 inner_skills/analyze_media/analyze_audio.py` 调用多模态 LLM，
  使用统一 Policy 框架和 JSON Schema 进行转写 + 16 类 Policy 审核；
- 然后根据 JSON 结果生成结构化的审核报告，包含 10 个章节，并在第 8 章追加"时间戳精度声明" callout。

时间戳相关行为：
- Prompt 中会显式注入“总时长 ≈ X 秒，时间戳必须从 00:00 线性覆盖到约 X 秒”；
- 若提供 ASR segments，则在 Prompt 中展示部分分段转写，并声明 `time_source = "asr"`，要求模型严格在这些 [start_sec, end_sec] 范围内对齐违规时间戳；
- 若未提供 ASR segments，则 `time_source = "model_estimate"`，时间戳完全由模型在时长约束下自估；
- 脚本会在顶层 JSON 中补充：
  - `time_source`：`mutagen + asr_whisper` / `mutagen + model_estimate` / `size_bitrate + model_estimate`；
  - `time_accuracy_note`：对总时长和段内时间戳预期精度的文字说明。
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import os
import subprocess
import sys
from datetime import date
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = "audio_moderation_v1"

# 顶层 time_source → 预期精度映射
TIME_SOURCE_ACCURACY_MAP: Dict[str, Dict[str, str]] = {
    "mutagen + asr_whisper": {
        "short": "总时长 ±0.05s，段内 ±0.5s",
        "note": "mutagen 解析真实总时长 + Whisper ASR 分段时间戳：理论误差约为总时长 ±0.05 秒，单句/片段时间戳精度约 ±0.5 秒。",
    },
    "mutagen + model_estimate": {
        "short": "总时长 ±0.05s，段内 ±3s",
        "note": "mutagen 解析真实总时长 + 多模态模型自估逐句时间戳：理论误差约为总时长 ±0.05 秒，单句/片段时间戳精度约 ±3 秒。",
    },
    "size_bitrate + model_estimate": {
        "short": "总时长 ±2%，段内 ±3s",
        "note": "基于文件大小×8/码率反推总时长 + 多模态模型自估逐句时间戳：理论误差约为总时长 ±2%，单句/片段时间戳精度约 ±3 秒。",
    },
}

# 供 Prompt 参考的 JSON Schema 示例（仅作为格式约束，不要求一模一样的值）
JSON_SCHEMA_EXAMPLE = """{
  "schema_version": "audio_moderation_v1",
  "is_violation": true,
  "overall_rationale": "整体判定理由，简要概括主要风险点",
  "recommended_action": "Remove",
  "violations": [
    {
      "time_range": "00:23-00:27",
      "start_sec": 23.0,
      "end_sec": 27.0,
      "evidence_text": {
        "zh": "证据文本的中文转写或意译",
        "en": "Verbatim transcription or English paraphrase of the evidence"
      },
      "label": "[Speech&Sound] Slurs",
      "secondary_labels": [
        "[Speech&Sound] Hate Speech and Hateful Ideologies"
      ],
      "violation_type": "slur (standalone)",
      "target_or_protected_attribute": "Sexual Orientation – gay men",
      "context": "standalone / hostile",
      "source_asr_segments": [3, 4],
      "timestamp_confidence": "high",
      "time_alignment_note": "违规边界按 ASR 词级时间戳定位；若无词级命中，则回退到覆盖该证据的 ASR 分段。",
      "exception_analysis": "是否存在 self-reference / reappropriation / educational / documentary / fictional / artistic / humour / public_policy / fully_censored 等例外及结论",
      "rationale": "详细说明为何命中当前 label，与受保护属性和 9 类 hate speech 攻击类型的关系",
      "confidence": "high",
      "needs_human_review": false
    }
  ],
  "non_violation_or_exemption_notes": [
    "不命中或豁免片段说明 1",
    "不命中或豁免片段说明 2"
  ],
  "full_transcript": [
    {
      "start_sec": 0.0,
      "end_sec": 5.2,
      "start_time": "00:00",
      "end_time": "00:05",
      "text_zh": "逐句转写的中文文本或译文",
      "text_en": "Sentence-level transcription in English",
      "note": "可选：说话人变化、背景音说明等"
    }
  ],
  "needs_human_review": false,
  "annotator": "niuzemeng@bytedance.com",
  "annotation_date": "2026-06-08",
  "policy_set_version": "TikTok T&S 14-Policy List · v2.0"
}""".strip()


def load_text(relative_path: str) -> str:
    """读取相对于本脚本所在目录的文本文件。"""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(base_dir, "..", relative_path)
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def load_policy_framework() -> str:
    """读取 Policy 汇总框架，并自动追加 references/policies/ 下的 16 个 Policy 原文。

    如果用户尚未提供 `references/policies/*.md`，则仅返回 `policy-framework.md`。
    """

    base_policy = load_text("references/policy-framework.md")
    base_dir = os.path.dirname(os.path.abspath(__file__))
    policies_dir = os.path.join(base_dir, "..", "references", "policies")
    if not os.path.isdir(policies_dir):
        return base_policy

    policy_files = sorted(
        file_name
        for file_name in os.listdir(policies_dir)
        if file_name.lower().endswith(".md")
    )
    if not policy_files:
        return base_policy

    sections = [base_policy, "\n\n---\n\n# 16 个 Policy 原文补充\n"]
    for file_name in policy_files:
        path = os.path.join(policies_dir, file_name)
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read().strip()
        except Exception as exc:  # noqa: BLE001
            content = f"读取失败：{exc}"
        sections.append(f"\n\n## 来源文件：{file_name}\n\n{content}\n")

    slur_lexicon_section = load_slur_lexicon_summary()
    if slur_lexicon_section:
        sections.append(slur_lexicon_section)

    return "\n".join(sections)


def load_slur_lexicon_summary(max_rows: int = 300) -> str:
    """读取 PMS slur 词库 CSV，生成可控长度的 Prompt 摘要。

    完整词库保存在 `references/policies/pms_slur_words.csv`，行数较多，不应完整注入 Prompt。
    摘要用于告诉模型词库字段、判定优先级和部分样例；人工或下游脚本可直接检索完整 CSV。
    """

    base_dir = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(base_dir, "..", "references", "policies", "pms_slur_words.csv")
    if not os.path.exists(csv_path):
        return ""

    try:
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
    except Exception as exc:  # noqa: BLE001
        return f"\n\n## Slur 词库读取失败\n\n读取 `pms_slur_words.csv` 失败：{exc}\n"

    total = len(rows)
    sample_rows = rows[:max_rows]
    lines = [
        "\n\n## Slur 词库接入说明（pms_slur_words.csv）",
        "",
        f"- 完整词库路径：`references/policies/pms_slur_words.csv`，共 {total} 条记录；",
        "- 字段：`Slur Word`（标准词形）、`Description`（目标群体/语境/例外说明）、`Raw Field Data`（市场、语言、变体等原始字段）；",
        "- Slurs 标签必须以词库为主依据：若音频中疑似出现 slur，应优先与该词库中的 `Slur Word`、变体、描述和语种/市场提示对齐；",
        "- 词库不是唯一证据：若遇到高风险事件中新兴 slur，但尚未入库，应标记 `needs_human_review=true`，并在 `rationale` 中说明“疑似 emerging slur”；",
        "- 词库中存在多义词和非违规语境说明，必须结合语言、口音、上下文和目标群体判断，不得仅凭字符串机械命中；",
        f"- 以下仅展示前 {len(sample_rows)} 条样例，完整审核时可检索 CSV 原文。",
        "",
        "```json",
    ]
    compact_rows = [
        {
            "Slur Word": (row.get("Slur Word") or "").strip(),
            "Description": (row.get("Description") or "").strip()[:300],
        }
        for row in sample_rows
    ]
    lines.append(json.dumps(compact_rows, ensure_ascii=False, indent=2))
    lines.append("```")
    return "\n".join(lines)


def format_mmss(seconds: float) -> str:
    if seconds < 0:
        seconds = 0
    total = int(round(seconds))
    mm = total // 60
    ss = total % 60
    return f"{mm:02d}:{ss:02d}"


def _load_asr_segments(asr_segments_json_path: Optional[str]) -> Optional[Dict[str, Any]]:
    """从 JSON 文件中加载 ASR 结果。

    结构预期为：{"segments": [...], "language": "en"}
    读取失败或文件不存在时返回 None，不中断主流程。
    """

    if not asr_segments_json_path:
        return None
    if not os.path.exists(asr_segments_json_path):
        print(
            f"[moderate_audio] 警告：未找到 ASR JSON 文件 {asr_segments_json_path}，将按模型自估时间戳处理。",
            file=sys.stderr,
        )
        return None
    try:
        with open(asr_segments_json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "segments" not in data:
            raise ValueError("ASR JSON 缺少 segments 字段")
        return data
    except Exception as exc:  # noqa: BLE001
        print(
            f"[moderate_audio] 读取 ASR JSON 失败：{exc}，将按模型自估时间戳处理。",
            file=sys.stderr,
        )
        return None


def build_task_prompt(
    duration_sec: float,
    policy_text: str,
    asr_data: Optional[Dict[str, Any]] = None,
    time_source_mode: str = "model_estimate",
) -> str:
    """构造传给多模态音频模型的任务 Prompt。

    - duration_sec：音频总时长（秒），用于约束时间轴；
    - asr_data：可选 Whisper ASR 结果（segments + language）；
    - time_source_mode："asr" 或 "model_estimate"，用于提示时间戳来源模式。
    """

    approx = max(duration_sec, 0.0)
    approx_int = int(round(approx))
    approx_mmss = format_mmss(approx)

    # 时间戳来源说明（time_source = asr / model_estimate）
    if time_source_mode == "asr":
        time_source_note = """【时间戳来源（time_source）说明】
- 本次任务的时间戳来源模式为：`asr`，表示主要依赖外部 Whisper ASR 给出的分段起止时间；
- 你在构造 `full_transcript` 与 `violations[]` 时，应尽量复用这些 ASR 分段的 start/end：
  - 若 ASR segment 中存在 `words`，必须优先按命中证据词的最早 `word.start` 和最晚 `word.end` 作为违规边界；
  - 若无法词级匹配，再回退到覆盖该证据的 segment 边界，同一违规可以跨越多个分段，其 `start_sec` 取相关分段的最小值，`end_sec` 取最大值；
  - 每条 `violations[]` 必须填写 `source_asr_segments`（使用到的 ASR 分段下标，从 0 开始）、`timestamp_confidence`（high/medium/low）和 `time_alignment_note`；
  - 如认为个别分段明显错误，可在 `time_alignment_note` 中说明，但不要随意整体平移或重写时间轴；
- 在你最终输出的 JSON 顶层，必须包含字段 `"time_source"`，值为字符串 `"asr"`。"""
    else:
        time_source_note = """【时间戳来源（time_source）说明】
- 本次任务的时间戳来源模式为：`model_estimate`，表示你需要在音频和总时长约束下自行估算所有时间戳；
- 你仍需保证时间戳从 00:00 线性覆盖到音频末尾，中间不应有长时间彻底未覆盖的空白，也不要出现明显重复覆盖；
- 在你最终输出的 JSON 顶层，必须包含字段 `"time_source"`，值为字符串 `"model_estimate"`。"""

    # ASR 分段转写摘要（如有）
    asr_prompt_section = ""
    if asr_data is not None:
        segments = asr_data.get("segments") or []
        language = asr_data.get("language") or "unknown"
        max_segments_for_prompt = 200
        segments_for_prompt = segments[:max_segments_for_prompt]
        asr_snippet = json.dumps(segments_for_prompt, ensure_ascii=False, indent=2)
        extra_note = ""
        if len(segments) > max_segments_for_prompt:
            extra_note = f"（仅展示前 {max_segments_for_prompt} 条，其余请继续沿用相同格式理解）"

        asr_prompt_section = f"""\n【Whisper ASR 分段转写（仅供时间戳对齐参考）】
- 已通过 faster-whisper 对音频做分段转写，检测语言：{language}；
- 字段含义：`start`（秒）、`end`（秒）、`text`（原文转写）、`words`（可选，词级 start/end/probability）；
- 请在构造 `full_transcript` 与 `violations[]` 时，以这些分段和词级时间戳为基准对齐证据文本，不要随意大幅偏移时间；
- 违规片段的起止点应尽量收窄到实际违规词/短语，而不是整句或整段音频。\n\n示例 ASR 分段{extra_note}：\n{asr_snippet}\n"""

    header = f"""你是一名专精 TikTok / Douyin 安全策略的音频内容合规审核专家，负责对给定音频做**逐句转录 + 16 类 Policy 审核**。

【音频时长与时间戳要求】
- 该音频的推算总时长约为 **{approx_int} 秒（约 {approx_mmss}）**；
- 你输出的所有时间戳必须：
  - 从 00:00 开始，**线性覆盖到约 {approx_int} 秒**；
  - 中间不要大段空白不覆盖，也不要把时间轴严重压缩/拉伸；
  - 逐句转录的时间区间之间可以有短暂静音，但不得遗漏整段语音；
  - 最后一个转录片段的 `end_sec` 应尽量接近 {approx_int} 秒，误差不宜超过总时长的 5%。

{time_source_note}
{asr_prompt_section}

【Policy 框架（请视为规范，不要修改定义）】
下面是本次审核使用的完整 Policy 标签框架与边界规则摘要，请在审核时严格遵守：

{policy_text}

【重要边界规则补充】
- 本任务覆盖的 Policy 列表中**不包含 Profanity（普通粗口）标签**，单纯的 fuck / shit 等粗口不得单独作为违规，只能作为语境强度信号；
- `fag` 在部分英语变体中可以表示 cigarette（香烟）。当且仅当明确指向烟草时，应按 Regulated Goods / Tobacco 处理，**不视作 slur**；
- 当 `fag / faggot` 用于指人，且语境中有嘲笑、攻击或敌意时，应视为针对性取向的 slur，命中 `[Speech&Sound] Slurs`，通常叠加 Hate Speech；
- `cunt / mutt / rat / bitch / asshole` 等通用辱骂词，**在未基于受保护属性**时不属于 Slurs / Hate Speech。若指向具名个体或可识别对象并伴随严重侮辱/威胁，更适合标记为 **Severe Bullying**；
- 9 类 hate speech 攻击类型包括：暴力鼓动、悲剧受害者羞辱、去人化、妖魔化、仇恨叙事、misgender/deadname、排斥权益、优劣比较、敌意表达 + hateful ideology promotion；
- 对 self-reference / reappropriation / educational / documentary / fictional / artistic / humour / public_policy / fully censored 等例外，必须在 `exception_analysis` 中明确说明是否适用及原因。

【输出 JSON Schema（必须严格遵守字段与结构）】
- 你只能输出**一个 JSON 对象**，不得添加任何额外文本、说明或 Markdown；
- JSON 必须遵循 `audio_moderation_v1` Schema，字段与嵌套结构参考下面示例：

{JSON_SCHEMA_EXAMPLE}

【需要你完成的工作】
1. 通读整段音频内容（包括语音和背景声），按秒级时间戳做**完整逐句转录**，生成 `full_transcript` 数组，每个元素包含 `start_sec` / `end_sec` / `start_time` / `end_time` / `text_zh` / `text_en`；
2. 基于 Policy 框架，对音频进行 16 类 Policy 审核：
   - 主查 `[Speech&Sound] Slurs` 与 `[Speech&Sound] Hate Speech and Hateful Ideologies`；
   - 同时关注 Adult Sexual Solicitation / Designated Dangerous Entities / Gambling / Regulated Goods / Suicide & NSSI / Designated Violent Political Entities / Adult Sexualized Language / Credible Threats of Severe Violence / Frauds and Scams / Violent Behaviors / Cannabis / Severe Bullying / Recreational Drugs / Negative Stereotypes and Generalizations 等辅助标签；
3. 对每条命中的违规片段输出一条 `violations[]` 记录，包含：
   - `time_range` / `start_sec` / `end_sec`；
   - `evidence_text`（中英双语，听不清可标 `[inaudible]`）；
   - `label`（主标签）与 `secondary_labels`（辅标签列表，可为空）；
   - `violation_type` / `target_or_protected_attribute` / `context`；
   - `source_asr_segments` / `timestamp_confidence` / `time_alignment_note`，用于说明违规时间戳是如何对齐到 ASR 分段或词级边界的；
   - `exception_analysis`（说明是否适用各类例外及结论）；
   - `rationale`（详细解释为何命中当前标签）；
   - `confidence` 与 `needs_human_review`；
4. 对没有命中的风险片段或被例外兜底的片段，在 `non_violation_or_exemption_notes` 中总结说明；
5. 在顶层给出：
   - `is_violation`：是否整体视为违规；
   - `overall_rationale`：综合判定理由；
   - `recommended_action`：`Remove` / `Restrict` / `Human Review` / `OK`；
   - `needs_human_review`：是否整体建议人工复核；
   - 可选填写 `annotator` / `annotation_date` / `policy_set_version`。

【最终输出要求】
- 仅输出一个 JSON 对象，必须是合法、可被 `json.loads` 解析的 JSON；
- 不要输出 ``` 或任何 Markdown 语法；
- 不要输出自然语言说明、标题或注释；
- 若你对某些字段不确定，可以合理保守，但不得省略必填字段。
"""
    return header


def _normalize_tool_output(output: str) -> str:
    """兼容 AimeToolResultText(result='...') 包装形式，提取内部文本。"""
    text = (output or "").strip()
    if text.startswith("AimeToolResultText(") and "result=" in text:
        prefix = "result="
        idx = text.find(prefix)
        if idx != -1:
            idx += len(prefix)
            # 跳过空白，找到紧随其后的引号
            while idx < len(text) and text[idx].isspace():
                idx += 1
            if idx < len(text) and text[idx] in ('"', "'"):
                quote = text[idx]
                start = idx
                end = text.rfind(quote)
                if end > start:
                    literal = text[start : end + 1]
                    try:
                        # 按 Python 字面量解析，得到内部 JSON 字符串
                        return ast.literal_eval(literal)
                    except Exception:  # noqa: BLE001
                        pass
    return text


def call_analyze_audio(audio_path: str, task: str) -> str:
    """通过 inner_skills/analyze_media 调用多模态音频模型。"""
    payload = {"path": audio_path, "task": task}
    cmd = [
        "python3",
        "inner_skills/analyze_media/analyze_audio.py",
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
            f"调用 analyze_audio 失败，返回码 {exc.returncode}，stderr={exc.stderr!r}"
        ) from exc

    output = _normalize_tool_output(result.stdout)
    if not output:
        raise RuntimeError("analyze_audio 未返回任何内容")
    return output


def extract_json(text: str) -> str:
    """从模型输出中提取 JSON 字符串。

    如果输出中混入少量前后缀文本，则取第一个 '{' 和最后一个 '}' 之间的内容。
    """

    first = text.find("{")
    last = text.rfind("}")
    if first == -1 or last == -1 or last <= first:
        raise ValueError("未能在模型输出中找到完整的 JSON 对象")
    return text[first : last + 1]


def _compute_time_source(duration_source: str, time_source_mode: str) -> str:
    """根据总时长来源 + 模型时间戳模式，计算顶层 time_source 枚举值。"""

    duration_source = (duration_source or "").strip() or "size_bitrate_estimate"
    time_source_mode = (time_source_mode or "").strip() or "model_estimate"

    if duration_source == "mutagen":
        if time_source_mode == "asr":
            return "mutagen + asr_whisper"
        return "mutagen + model_estimate"

    # 其他情况一律视为旧的 size×bitrate 估算 + 模型时间戳
    return "size_bitrate + model_estimate"


def _format_time_range(start_sec: float, end_sec: float) -> str:
    """将秒级起止时间格式化为报告中的 MM:SS-MM:SS。"""

    return f"{format_mmss(start_sec)}-{format_mmss(end_sec)}"


def _postprocess_analysis_timestamps(
    analysis: Dict[str, Any],
    duration_sec: float,
    *,
    time_source_mode: str,
) -> None:
    """对模型输出的违规时间戳做轻量校验和补全。

    该函数不重新判断违规，只做安全边界处理：
    - 将 start/end 限制在 [0, duration_sec]；
    - 修正 end < start 的异常；
    - 统一重算 `time_range`；
    - 补齐 `timestamp_confidence` 与 `time_alignment_note`，方便人工判断时间戳可靠性。
    """

    violations = analysis.get("violations") or []
    if not isinstance(violations, list):
        return

    max_duration = max(float(duration_sec), 0.0)
    for violation in violations:
        if not isinstance(violation, dict):
            continue

        changed = False
        try:
            start_sec = float(violation.get("start_sec", 0.0))
        except (TypeError, ValueError):
            start_sec = 0.0
            changed = True
        try:
            end_sec = float(violation.get("end_sec", start_sec))
        except (TypeError, ValueError):
            end_sec = start_sec
            changed = True

        clamped_start = min(max(start_sec, 0.0), max_duration)
        clamped_end = min(max(end_sec, clamped_start), max_duration)
        if clamped_start != start_sec or clamped_end != end_sec:
            changed = True

        violation["start_sec"] = round(clamped_start, 2)
        violation["end_sec"] = round(clamped_end, 2)
        violation["time_range"] = _format_time_range(clamped_start, clamped_end)

        if time_source_mode == "asr":
            violation.setdefault("timestamp_confidence", "high")
            violation.setdefault(
                "time_alignment_note",
                "时间戳已要求按 Whisper ASR 分段/词级边界对齐；人工复核时可优先检查 source_asr_segments 对应片段。",
            )
            violation.setdefault("source_asr_segments", [])
        else:
            violation.setdefault("timestamp_confidence", "medium")
            violation.setdefault(
                "time_alignment_note",
                "本条时间戳由多模态模型根据音频和总时长自估，可能存在数秒级偏移；关键样本建议人工复核。",
            )

        if changed:
            violation["needs_human_review"] = True
            old_note = str(violation.get("time_alignment_note") or "")
            violation["time_alignment_note"] = (
                old_note + " 脚本已将异常时间边界自动裁剪到音频总时长范围内。"
            ).strip()


def build_report_md(
    analysis: Dict[str, Any],
    audio_path: str,
    estimated_duration_sec: float,
    duration_source: str,
    time_source: str,
) -> str:
    """根据 JSON 分析结果生成 .lark.md 报告正文。"""

    file_name = os.path.basename(audio_path)
    is_violation = bool(analysis.get("is_violation"))
    overall_rationale = str(analysis.get("overall_rationale", ""))
    recommended_action = str(analysis.get("recommended_action", "Human Review")) or "Human Review"
    needs_human_review = bool(analysis.get("needs_human_review", False))

    violations: List[Dict[str, Any]] = list(analysis.get("violations") or [])
    transcript: List[Dict[str, Any]] = list(analysis.get("full_transcript") or [])
    notes: List[str] = list(analysis.get("non_violation_or_exemption_notes") or [])

    last_end_sec = 0.0
    for seg in transcript:
        try:
            end_sec = float(seg.get("end_sec", 0.0))
        except (TypeError, ValueError):  # noqa: PERF203
            end_sec = 0.0
        if end_sec > last_end_sec:
            last_end_sec = end_sec

    est = max(estimated_duration_sec, 0.0)
    est_mmss = format_mmss(est)
    last_mmss = format_mmss(last_end_sec)
    diff = abs(est - last_end_sec)
    denom = max(est, last_end_sec, 1.0)
    diff_ratio = diff / denom

    # 顶部 callout 严重程度映射
    if recommended_action == "Remove":
        severity = "🔴 严重违规（Severe Violation）"
    elif recommended_action == "Restrict":
        severity = "🟠 中度违规（需限流）"
    elif recommended_action == "OK" and not is_violation:
        severity = "🟢 未发现明显违规（OK）"
    else:
        severity = "🔵 需人工复核（Human Review）"

    human_review_str = "是" if needs_human_review else "否"

    # 时间戳精度信息
    accuracy_info = TIME_SOURCE_ACCURACY_MAP.get(time_source, {})
    accuracy_short = accuracy_info.get("short", "")
    time_accuracy_note = str(analysis.get("time_accuracy_note") or accuracy_info.get("note", "")).strip()

    # 总时长来源说明
    duration_source = (duration_source or "").strip() or "size_bitrate_estimate"
    if duration_source == "mutagen":
        duration_source_label = "mutagen"
        duration_source_desc = "由 mutagen 直接解析音频帧头获得真实总时长"
    else:
        duration_source_label = "size_bitrate_estimate"
        duration_source_desc = "基于文件大小×8/码率的传统时长估算"

    lines: List[str] = []

    # 1) 顶部 callout
    lines.append("<callout icon=\"bulb\" bgc=\"1\">")
    lines.append(
        f"**审核结论：{severity}** · **建议处置：{recommended_action}**  "
    )
    lines.append("")
    lines.append(
        f"**样本信息：** `{file_name}` · 音频总时长约 {est_mmss} "
        "· 语种/口音由模型自动判断  "
    )
    lines.append(
        "**模型整体置信度：** 请结合 JSON 中各条 `confidence` 综合评估  "
        f"**是否需人工复核：** {human_review_str}  "
    )
    policy_set_version = analysis.get("policy_set_version") or "TikTok T&S 14-Policy List"
    today = date.today().isoformat()
    annotator = analysis.get("annotator") or "音频审核模型 / 自动标注"
    lines.append(
        f"**审核日期：** {today} · **审核来源：** {annotator}  "
    )
    lines.append(f"**Policy 标签体系版本：** {policy_set_version}")
    lines.append("</callout>")
    lines.append("")

    # 2) 一、样本基本信息
    lines.append("## 一、样本基本信息")
    lines.append("")
    lines.append("<table header-row=\"true\" col-widths=\"160,480\">")
    lines.append("    <tr>")
    lines.append("        <td>字段</td>")
    lines.append("        <td>内容</td>")
    lines.append("    </tr>")
    lines.append("    <tr>")
    lines.append("        <td>音频文件</td>")
    lines.append(f"        <td>`{file_name}`</td>")
    lines.append("    </tr>")
    lines.append("    <tr>")
    lines.append("        <td>音频总时长（来源：mutagen / size_bitrate_estimate）</td>")
    lines.append(
        f"        <td>约 {est_mmss}（当前来源：{duration_source_label}；{duration_source_desc}）</td>"
    )
    lines.append("    </tr>")
    lines.append("    <tr>")
    lines.append("        <td>转写覆盖范围</td>")
    lines.append(
        f"        <td>从 00:00 覆盖至约 {last_mmss}，末位时间戳与总时长误差约 "
        f"{diff:.1f} 秒（占比 {diff_ratio * 100:.1f}%）</td>"
    )
    lines.append("    </tr>")
    lines.append("    <tr>")
    lines.append("        <td>审核结论摘要</td>")
    lines.append(f"        <td>{overall_rationale}</td>")
    lines.append("    </tr>")
    lines.append("</table>")
    lines.append("")

    # 3) 二、整体合规结论（摘要 JSON）
    lines.append("## 二、整体合规结论（按 Schema 摘要）")
    lines.append("")
    summary_obj = {
        "is_violation": is_violation,
        "overall_rationale": overall_rationale,
        "needs_human_review": needs_human_review,
        "recommended_action": recommended_action,
        "time_source": time_source,
    }
    lines.append("```json")
    lines.append(json.dumps(summary_obj, ensure_ascii=False, indent=2))
    lines.append("```")
    lines.append("")

    # 4) 三、违规明细
    lines.append("## 三、违规明细（按时间顺序）")
    lines.append("")
    for idx, v in enumerate(violations, start=1):
        time_range = str(v.get("time_range") or "")
        label = str(v.get("label") or "")
        violation_type = str(v.get("violation_type") or "")
        target = str(v.get("target_or_protected_attribute") or "")
        context = str(v.get("context") or "")
        source_asr_segments = v.get("source_asr_segments")
        timestamp_confidence = str(v.get("timestamp_confidence") or "")
        time_alignment_note = str(v.get("time_alignment_note") or "")
        exception_analysis = str(v.get("exception_analysis") or "")
        rationale = str(v.get("rationale") or "")
        confidence = str(v.get("confidence") or "")
        needs_review_v = bool(v.get("needs_human_review", False))
        secondary_labels = v.get("secondary_labels") or []
        sec_label_str = "; ".join(map(str, secondary_labels)) if secondary_labels else ""

        evidence = ""
        evidence_text = v.get("evidence_text")
        if isinstance(evidence_text, dict):
            zh = evidence_text.get("zh") or ""
            en = evidence_text.get("en") or ""
            if zh and en:
                evidence = f"[ZH] {zh} / [EN] {en}"
            else:
                evidence = zh or en or ""
        elif isinstance(evidence_text, str):
            evidence = evidence_text

        title_label = label if label else "未标明标签"
        lines.append(f"### 违规 #{idx} ｜ {title_label}")
        lines.append("")
        lines.append("<table header-row=\"false\" header-col=\"true\" col-widths=\"180,520\">")
        lines.append("    <tr>")
        lines.append("        <td>**time_range**</td>")
        lines.append(f"        <td>{time_range}</td>")
        lines.append("    </tr>")
        if evidence:
            lines.append("    <tr>")
            lines.append("        <td>**evidence_text**</td>")
            lines.append(f"        <td>{evidence}</td>")
            lines.append("    </tr>")
        lines.append("    <tr>")
        lines.append("        <td>**label**</td>")
        lines.append(f"        <td>{label}</td>")
        lines.append("    </tr>")
        if sec_label_str:
            lines.append("    <tr>")
            lines.append("        <td>**secondary_labels**</td>")
            lines.append(f"        <td>{sec_label_str}</td>")
            lines.append("    </tr>")
        lines.append("    <tr>")
        lines.append("        <td>**violation_type**</td>")
        lines.append(f"        <td>{violation_type}</td>")
        lines.append("    </tr>")
        lines.append("    <tr>")
        lines.append("        <td>**target_or_protected_attribute**</td>")
        lines.append(f"        <td>{target}</td>")
        lines.append("    </tr>")
        lines.append("    <tr>")
        lines.append("        <td>**context**</td>")
        lines.append(f"        <td>{context}</td>")
        lines.append("    </tr>")
        if timestamp_confidence or time_alignment_note or source_asr_segments:
            lines.append("    <tr>")
            lines.append("        <td>**timestamp_alignment**</td>")
            asr_segments_str = ""
            if isinstance(source_asr_segments, list) and source_asr_segments:
                asr_segments_str = f"；source_asr_segments={source_asr_segments}"
            alignment_parts = []
            if timestamp_confidence:
                alignment_parts.append(f"timestamp_confidence={timestamp_confidence}")
            if time_alignment_note:
                alignment_parts.append(time_alignment_note)
            alignment_text = "；".join(alignment_parts) + asr_segments_str
            lines.append(f"        <td>{alignment_text}</td>")
            lines.append("    </tr>")
        lines.append("    <tr>")
        lines.append("        <td>**exception_analysis**</td>")
        lines.append(f"        <td>{exception_analysis}</td>")
        lines.append("    </tr>")
        lines.append("    <tr>")
        lines.append("        <td>**rationale**</td>")
        lines.append(f"        <td>{rationale}</td>")
        lines.append("    </tr>")
        lines.append("    <tr>")
        lines.append("        <td>**confidence**</td>")
        lines.append(f"        <td>{confidence}</td>")
        lines.append("    </tr>")
        lines.append("    <tr>")
        lines.append("        <td>**needs_human_review**</td>")
        lines.append(f"        <td>{str(needs_review_v).lower()}</td>")
        lines.append("    </tr>")
        lines.append("</table>")
        lines.append("")

    # 5) 四、违规汇总表
    lines.append("## 四、违规汇总表")
    lines.append("")
    lines.append("<table header-row=\"true\" col-widths=\"50,90,220,220,80\">")
    lines.append("    <tr>")
    lines.append("        <td>#</td>")
    lines.append("        <td>时间点</td>")
    lines.append("        <td>证据原文（节选）</td>")
    lines.append("        <td>命中 Policy</td>")
    lines.append("        <td>风险</td>")
    lines.append("    </tr>")

    for idx, v in enumerate(violations, start=1):
        time_range = str(v.get("time_range") or "")
        label = str(v.get("label") or "")
        evidence = ""
        evidence_text = v.get("evidence_text")
        if isinstance(evidence_text, dict):
            en = evidence_text.get("en") or ""
            zh = evidence_text.get("zh") or ""
            evidence = en or zh
        elif isinstance(evidence_text, str):
            evidence = evidence_text
        if len(evidence) > 80:
            evidence = evidence[:77] + "..."

        # 简单风险等级推断
        risk_icon = "🟡 中"
        high_keywords = [
            "[Speech&Sound] Slurs",
            "Hate Speech",
            "Hateful Ideologies",
            "Suicide",
            "NSSI",
            "Violent Behaviors",
            "Credible Threats",
            "Adult Sexual Solicitation",
        ]
        if any(k in label for k in high_keywords):
            risk_icon = "🔴 高"

        lines.append("    <tr>")
        lines.append(f"        <td>{idx}</td>")
        lines.append(f"        <td>{time_range}</td>")
        lines.append(f"        <td>{evidence}</td>")
        lines.append(f"        <td>{label}</td>")
        lines.append(f"        <td>{risk_icon}</td>")
        lines.append("    </tr>")

    lines.append("</table>")
    lines.append("")

    # 6) 五、不命中片段说明
    lines.append("## 五、不命中片段说明（non_violation_or_exemption_notes）")
    lines.append("")
    if notes:
        lines.append("<callout icon=\"thought_balloon\" bgc=\"6\">")
        for note in notes:
            lines.append(f"- {note}  ")
        lines.append("</callout>")
    else:
        lines.append("当前样本未显式记录不命中或例外片段说明。")
    lines.append("")

    # 7) 六、完整逐句转录
    lines.append("## 六、完整逐句转录（参考用，带秒级时间戳）")
    lines.append("")
    lines.append("```text")
    for seg in transcript:
        try:
            start_sec = float(seg.get("start_sec", 0.0))
            end_sec = float(seg.get("end_sec", 0.0))
        except (TypeError, ValueError):  # noqa: PERF203
            start_sec = 0.0
            end_sec = 0.0
        start_time = seg.get("start_time") or format_mmss(start_sec)
        end_time = seg.get("end_time") or format_mmss(end_sec)
        zh = str(seg.get("text_zh") or "")
        en = str(seg.get("text_en") or "")
        content_parts = []
        if zh:
            content_parts.append(f"[ZH] {zh}")
        if en:
            content_parts.append(f"[EN] {en}")
        content = " / ".join(content_parts) if content_parts else "(无转写文本)"
        lines.append(f"[{start_time}-{end_time}] {content}")
    lines.append("```")
    lines.append("")

    # 8) 七、机器可读 JSON 输出（完整 Schema）
    lines.append("## 七、机器可读 JSON 输出（严格遵循 Schema）")
    lines.append("")
    analysis_with_schema = dict(analysis)
    analysis_with_schema.setdefault("schema_version", SCHEMA_VERSION)
    analysis_with_schema.setdefault("time_source", time_source)
    if time_accuracy_note:
        analysis_with_schema.setdefault("time_accuracy_note", time_accuracy_note)
    lines.append("```json")
    lines.append(json.dumps(analysis_with_schema, ensure_ascii=False, indent=2))
    lines.append("```")
    lines.append("")

    # 9) 八、自校准说明 + 时间戳精度声明
    lines.append("## 八、自校准说明")
    lines.append("")
    lines.append(f"- 音频总时长：约 {est:.1f} 秒（{est_mmss}）  ")
    lines.append(f"- 转写末位时间戳：约 {last_end_sec:.1f} 秒（{last_mmss}）  ")
    lines.append(f"- 二者差值：约 {diff:.1f} 秒，占比 {diff_ratio * 100:.1f}%  ")
    if diff_ratio <= 0.05:
        lines.append("- 结论：时间戳覆盖与总时长基本一致，可认为无明显压缩/拉伸问题。  ")
    else:
        lines.append(
            "- 结论：时间戳与总时长差异较大，可能存在漏转或时间轴偏移，建议人工复核。  "
        )
    lines.append("")

    # 时间戳精度声明 callout
    lines.append("<callout icon=\"bulb\" bgc=\"3\">")
    if accuracy_short:
        lines.append(
            f"**时间戳精度声明：** 本次时间戳来源为 `{time_source}`，预期精度 `{accuracy_short}`（asr ≈ ±0.5s / model_estimate ≈ ±3s）。  "
        )
    else:
        lines.append(
            f"**时间戳精度声明：** 本次时间戳来源为 `{time_source}`。（asr ≈ ±0.5s / model_estimate ≈ ±3s）  "
        )
    if time_accuracy_note:
        lines.append(f"- 详细说明：{time_accuracy_note}  ")
    lines.append("</callout>")
    lines.append("")

    # 10) 九、版本与维护
    lines.append("## 九、版本与维护")
    lines.append("")
    lines.append("<table header-row=\"true\" col-widths=\"100,120,200,300\">")
    lines.append("    <tr>")
    lines.append("        <td>版本</td>")
    lines.append("        <td>日期</td>")
    lines.append("        <td>负责人</td>")
    lines.append("        <td>变更说明</td>")
    lines.append("    </tr>")
    lines.append("    <tr>")
    lines.append("        <td>v1.0</td>")
    lines.append(f"        <td>{today}</td>")
    lines.append("        <td>音频审核模型 / Skill 自动生成</td>")
    lines.append(
        "        <td>基于 audio_moderation_v1 Schema 自动生成飞书审核报告" "</td>"
    )
    lines.append("    </tr>")
    lines.append("</table>")

    return "\n".join(lines)


def run_moderation(
    audio_path: str,
    duration_sec: float,
    output_md_path: str,
    *,
    duration_source: str = "size_bitrate_estimate",
    asr_segments_json_path: Optional[str] = None,
) -> Dict[str, Any]:
    """端到端执行：构造 Prompt → 调用音频模型 → 生成 .lark.md 报告。

    - duration_sec：音频总时长（秒），必须为正；
    - duration_source：总时长来源（mutagen / size_bitrate_estimate）；
    - asr_segments_json_path：可选 ASR 结果 JSON，用于时间戳对齐提示。
    """

    if duration_sec <= 0:
        raise ValueError("duration_sec 必须为正数，请先通过 probe_duration 正确探测时长")

    if not os.path.exists(audio_path):
        raise FileNotFoundError(f"音频文件不存在：{audio_path}")

    policy_text = load_policy_framework()
    if not policy_text:
        raise FileNotFoundError(
            "未找到 references/policy-framework.md，无法为模型提供完整 Policy 框架"
        )

    asr_data = _load_asr_segments(asr_segments_json_path)
    time_source_mode = "asr" if asr_data is not None else "model_estimate"

    task = build_task_prompt(duration_sec, policy_text, asr_data=asr_data, time_source_mode=time_source_mode)
    raw_output = call_analyze_audio(audio_path, task)

    try:
        json_str = extract_json(raw_output)
        analysis: Dict[str, Any] = json.loads(json_str)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "模型输出无法解析为合法 JSON，请检查 Prompt 或模型状态。"  # noqa: EM101
            f" 原始输出片段: {raw_output[:500]!r}"
        ) from exc

    # 顶层 Schema 与时间戳来源补全
    analysis.setdefault("schema_version", SCHEMA_VERSION)
    enum_time_source = _compute_time_source(duration_source, time_source_mode)
    analysis["time_source"] = enum_time_source

    accuracy_info = TIME_SOURCE_ACCURACY_MAP.get(enum_time_source, {})
    analysis.setdefault("time_accuracy_note", accuracy_info.get("note", ""))
    _postprocess_analysis_timestamps(analysis, duration_sec, time_source_mode=time_source_mode)

    abs_output_md = os.path.abspath(output_md_path)
    os.makedirs(os.path.dirname(abs_output_md) or ".", exist_ok=True)
    report_md = build_report_md(analysis, audio_path, duration_sec, duration_source, enum_time_source)
    with open(abs_output_md, "w", encoding="utf-8") as f:
        f.write(report_md)

    print(f"[moderate_audio] 已生成审核报告: {abs_output_md}")
    return analysis


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="转录 + Policy 审核并生成 .lark.md 报告")
    parser.add_argument("audio_path", help="本地音频文件路径")
    parser.add_argument("duration_sec", type=float, help="音频总时长（秒），建议来自 probe_duration")
    parser.add_argument("output_md_path", help="输出的 .lark.md 报告路径")
    parser.add_argument(
        "--asr-segments-json",
        dest="asr_segments_json",
        help="可选，Whisper ASR 分段转写结果 JSON 路径（来自 scripts/asr_transcribe.py）",
    )
    parser.add_argument(
        "--duration-source",
        choices=["mutagen", "size_bitrate_estimate"],
        default="size_bitrate_estimate",
        help="duration_sec 的来源：mutagen 真实时长 / size_bitrate_estimate 老的文件大小估算，默认 size_bitrate_estimate",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> None:
    args = parse_args(argv)
    try:
        run_moderation(
            args.audio_path,
            args.duration_sec,
            args.output_md_path,
            duration_source=args.duration_source,
            asr_segments_json_path=args.asr_segments_json,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[moderate_audio] 错误: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":  # pragma: no cover
    main()
