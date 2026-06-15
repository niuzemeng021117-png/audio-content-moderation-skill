# 音频内容合规审核输出 Schema

本文件定义 **机器可读 JSON 输出** 的统一 Schema，用于：

- moderate_audio.py 在调用多模态模型时约束输出格式；
- 生成 `.lark.md` 审核报告中的「整体合规结论」与「机器可读 JSON 输出」章节；
- 供下游训练管线或数据平台直接消费。

> 约定：
> - 所有时间相关字段统一使用 **秒（float）** 与 **`MM:SS` 字符串** 两种形式；
> - 若模型无法给出精确小数，可使用整数秒，但必须覆盖从 `00:00` 到音频末尾；
> - 字段命名以小写加下划线为主，枚举值统一使用英文。

---

## 1. 顶层结构

```json
{
  "schema_version": "audio_moderation_v1",
  "is_violation": true,
  "overall_rationale": "整体判定理由，简要概括主要风险点",
  "recommended_action": "Remove",
  "time_source": "mutagen + model_estimate",
  "time_accuracy_note": "mutagen 解析真实总时长 + 模型自估逐句时间戳：总时长约 ±0.05 秒，段内时间戳精度约 ±3 秒。",
  "violations": [ /* 违规明细数组，见下文 */ ],
  "non_violation_or_exemption_notes": [
    "不命中或豁免片段说明 1",
    "不命中或豁免片段说明 2"
  ],
  "full_transcript": [ /* 逐句转录数组，见下文 */ ],
  "needs_human_review": false,
  "annotator": "可选：标注人邮箱或 ID，例如 niuzemeng@bytedance.com",
  "annotation_date": "可选：标注日期，ISO 格式，例如 2026-06-08",
  "policy_set_version": "可选：所用 Policy 版本，例如 TikTok T&S 14-Policy List · v2.0"
}
```

### 1.1 字段说明

| 字段名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| `schema_version` | string | 是 | Schema 版本号，当前固定为 `audio_moderation_v1`，便于后续兼容多版本 |
| `is_violation` | boolean | 是 | 是否整体视为违规（只要存在任一严重违反 Policy 的内容即为 true） |
| `overall_rationale` | string | 是 | 对本条音频综合判定的自然语言说明，覆盖主要违规点、例外分析与关键证据 |
| `recommended_action` | string | 是 | 推荐处置动作：`Remove` / `Restrict` / `Human Review` / `OK` |
| `time_source` | string | 是 | 时间戳来源组合，枚举值：`mutagen + asr_whisper` / `mutagen + model_estimate` / `size_bitrate + model_estimate`，分别对应 mutagen 真实总时长 + Whisper ASR / mutagen 真实总时长 + 模型自估时间戳 / 旧的 size×bitrate 估算 + 模型自估时间戳 |
| `time_accuracy_note` | string | 否 | 可选，对当前 `time_source` 下总时长与段内时间戳预期精度的文字说明，例如 “mutagen 解析真实总时长 + 模型自估逐句时间戳：总时长 ±0.05 秒，段内 ±3 秒” |
| `violations` | array<object> | 是（可为空数组） | 违规明细列表，每个元素描述一条独立违规片段，见 2. 节 |
| `non_violation_or_exemption_notes` | array<string> | 否 | 对不命中或被例外兜底的片段进行文字说明，用于辅助人工快速理解决策边界 |
| `full_transcript` | array<object> | 是 | 完整逐句转录（含时间戳与中英双语），见 3. 节 |
| `needs_human_review` | boolean | 是 | 是否整体上仍建议人工复核（如语境极度模糊、涉及本地敏感议题等） |
| `annotator` | string | 否 | 可选，人工审核或标注人的身份信息（邮箱 / 花名） |
| `annotation_date` | string | 否 | 可选，审核日期，推荐 `YYYY-MM-DD` 或 `YYYY-MM-DDTHH:MM:SS` 格式 |
| `policy_set_version` | string | 否 | 可选，当前使用的 Policy 集版本说明 |

---

## 2. `violations[]` 违规明细结构

每条违规对应一段时间范围内的具体证据与判定理由。

```json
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
    "[Speech&Sound] Hate Speech and Hateful Ideologies",
    "Negative Stereotypes and Generalizations"
  ],
  "violation_type": "slur (standalone) / dehumanization / hateful_narrative / violence / threat / bullying / fraud / gambling / drugs / other",
  "target_or_protected_attribute": "被攻击的群体、个体或受保护属性描述",
  "context": "standalone / repeated / song_lyrics / rap / documentary / educational / fictional / artistic / humour / satire / news / public_policy / self_reference / reappropriation / bullying_peer / bullying_public_figure / unclear / other",
  "source_asr_segments": [3, 4],
  "timestamp_confidence": "high",
  "time_alignment_note": "违规边界按 ASR 词级时间戳定位；若无词级命中，则回退到覆盖该证据的 ASR 分段。",
  "exception_analysis": "是否存在 self-reference / reappropriation / educational / documentary / fictional / artistic / humour / public_policy / fully_censored 等例外，以及为什么适用或不适用",
  "rationale": "详细说明为何将该片段判为当前 label 的违规，包括受保护属性、攻击类型（9 类 hate speech 攻击之一）与多模态信号",
  "confidence": "high / medium / low",
  "needs_human_review": false
}
```

### 2.1 字段说明

| 字段名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| `time_range` | string | 是 | 人类可读的时间范围，`MM:SS-MM:SS` 或 `MM:SS.s-MM:SS.s` 形式，用于报告展示 |
| `start_sec` | number | 是 | 起始时间（秒），用于机器精确定位，通常从 0.0 开始递增 |
| `end_sec` | number | 是 | 结束时间（秒），应不小于 `start_sec`，整体不应远超音频总时长 |
| `evidence_text` | object | 是 | 证据文本，要求提供中英双语（模型无法翻译时可只给一语种，其余置空） |
| `evidence_text.zh` | string | 否 | 中文转写或概括；中文样本时可为原文；否则为简要翻译 |
| `evidence_text.en` | string | 否 | 英文逐字转写或解释；英文样本时可为原文 |
| `label` | string | 是 | 主标签，例如 `[Speech&Sound] Slurs`、`Violent Behaviors` 等，必须来自 Policy 框架列表 |
| `secondary_labels` | array<string> | 否 | 叠加风险标签列表，如同时命中 Hate Speech 与 Negative Stereotypes 等 |
| `violation_type` | string | 是 | 更细粒度的违规类型描述，用英文枚举 + 补充说明，便于下游聚合 |
| `target_or_protected_attribute` | string | 是 | 被攻击对象或受保护属性的自然语言描述（如 `Sexual Orientation – gay men`） |
| `context` | string | 是 | 片段出现的语境类型，帮助理解是否适用例外 |
| `source_asr_segments` | array<number> | 否 | 启用 ASR 时，记录该违规证据对齐到的 ASR 分段下标（从 0 开始）；若未启用 ASR 可为空数组或省略 |
| `timestamp_confidence` | string | 否 | 时间戳置信度：`high` / `medium` / `low`。ASR 词级命中通常为 high，ASR 段级回退为 medium，纯模型自估或边界不确定为 low/medium |
| `time_alignment_note` | string | 否 | 说明该违规片段的时间边界如何确定，例如“按 ASR 词级 start/end 对齐”或“模型自估，建议人工复核” |
| `exception_analysis` | string | 是 | 对所有可能例外（self-reference / reappropriation / educational / documentary / fictional / artistic / humour / public_policy / fully_censored 等）的评估结论 |
| `rationale` | string | 是 | 详细判定理由，要求清晰解释为何命中当前 label 与 violation_type |
| `confidence` | string | 是 | 置信度等级：`high` / `medium` / `low` |
| `needs_human_review` | boolean | 是 | 是否建议对该条违规单独进行人工复核 |

---

## 3. `full_transcript[]` 逐句转录结构

`full_transcript` 用于承载**完整逐句转录**，同时满足训练与人工复核需要。

```json
{
  "start_sec": 0.0,
  "end_sec": 5.2,
  "start_time": "00:00",
  "end_time": "00:05",
  "text_zh": "逐句转写的中文文本（或中文译文）",
  "text_en": "Sentence-level transcription in English",
  "note": "可选：说话人变化、背景音说明、与违规片段的关系等"
}
```

### 3.1 字段说明

| 字段名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| `start_sec` | number | 是 | 当前语句起始时间（秒） |
| `end_sec` | number | 是 | 当前语句结束时间（秒） |
| `start_time` | string | 是 | `MM:SS` 格式的人类可读起始时间 |
| `end_time` | string | 是 | `MM:SS` 格式的人类可读结束时间 |
| `text_zh` | string | 否 | 中文转写或译文；中文音频时可为原文 |
| `text_en` | string | 否 | 英文逐句转写；英文音频时可为原文 |
| `note` | string | 否 | 备注，例如说话人 ID、背景音描述、笑声/音乐等提示 |

### 3.2 时间覆盖要求

- 第一个元素的 `start_sec` 应接近 `0.0`，时间戳从 `00:00` 开始覆盖全段；
- 相邻语句之间不应存在长时间未覆盖的 gap（除非明确说明为空白、静音或背景音乐）；
- 最后一个元素的 `end_sec` 应与**音频总时长的基准值**尽量接近（误差 ±5% 内为宜，基准值通常为 `probe_duration` 的 `duration_sec`）；
- 若模型对部分时段内容无法听清或语言不明，可在 `text_zh` / `text_en` 填入 `[inaudible]` 或简单说明，但仍需保留时间戳以覆盖该区间。

---

## 4. 示例：与审核报告结构的映射

在 `.lark.md` 审核报告中：

- **「二、整体合规结论」** 章节的 JSON 代码块通常只展示：`is_violation`、`overall_rationale`、`needs_human_review`、`recommended_action`、`time_source` 五个字段；
- **「七、机器可读 JSON 输出」** 章节会以 `json` 代码块形式嵌入**完整顶层 JSON**，完全遵循本文件定义的 Schema（包含 `time_source` 与 `time_accuracy_note`）；
- **「三、违规明细」** 与 **「四、违规汇总表」** 章节由 `violations[]` 衍生得到；
- **「六、完整逐句转录」** 章节由 `full_transcript[]` 以 `text` 代码块或列表方式渲染；
- **「五、不命中片段说明」** 章节由 `non_violation_or_exemption_notes` 直接转写。

通过保持 JSON Schema 与文本报告结构的一致性，可以：

- 让多模态模型一次性输出结构化结果；
- 由脚本稳定生成高可读性的 Feishu 审核报告；
- 方便下游训练 / 统计 / 质检直接消费 JSON 数据。
