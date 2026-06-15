# 音频内容合规审核报告模板（.lark.md）

本文件给出标准的 **飞书审核报告结构**，用于：

- 约束 moderate_audio.py 生成的 `.lark.md` 报告格式；
- 为人工补写 / 修订审核报告时提供参考骨架；
- 保证不同样本之间的可读性和结构一致性，方便质检与训练使用。

> 注意：
> - 报告正文写入 `.lark.md` 文件，不包含文档主标题（由 create_lark_doc 工具设置）；
> - 所有表格必须使用 HTML `<table>` 语法，不使用 Markdown `|` 表格；
> - 顶部必须有一个 callout 总结审核结论；
> - 机器可读 JSON 输出使用 ` ```json` 代码块嵌入。

---

## 1. 顶部 callout：审核结论 / 处置建议

示例结构：

```markdown
<callout icon="bulb" bgc="1">
**审核结论：🔴 严重违规（Severe Violation）** · **建议处置：Remove（下架）**  

**样本信息：** `audioX.mp3` · 约 54 秒 · 语种/口音简要描述 · 内容类型（如对话/歌曲/播客片段）  
**审核日期：** 2026-06-08 · **审核员：** 牛泽萌（Safety Model Operations）  
**Policy 标签体系版本：** TikTok T&S 14-Policy List · v2.0
</callout>
```

模型生成时需动态填充：

- 违规严重程度（OK / 轻微 / 较重 / 严重等）；
- 推荐处置档位（Remove / Restrict / Human Review / OK）；
- 样本文件名、时长估算、语种/口音、内容类型；
- 审核日期与审核员（若未知可留空或使用模型身份占位）。

---

## 2. 一、样本基本信息（HTML 表格）

建议以 HTML `<table>` 呈现样本元信息和自校准结果，示例：

```markdown
## 一、样本基本信息

<table header-row="true" col-widths="160,480">
    <tr>
        <td>字段</td>
        <td>内容</td>
    </tr>
    <tr>
        <td>音频文件</td>
        <td>`audioX.mp3`（来自 URL 或本地路径）</td>
    </tr>
    <tr>
        <td>音频总时长（来源：mutagen / size_bitrate_estimate）</td>
        <td>约 54 秒（当前来源：mutagen；mutagen 解析音频帧头获得真实时长）</td>
    </tr>
    <tr>
        <td>转写覆盖范围</td>
        <td>从 00:00 覆盖至约 00:53，末位时间戳与总时长误差在合理范围内</td>
    </tr>
    <tr>
        <td>语种 / 口音</td>
        <td>美式英语 / 纽约口音（模型自动识别，若不确定需在备注中注明）</td>
    </tr>
    <tr>
        <td>内容类型</td>
        <td>例如：日常对话 / 影视对白 / 歌曲段落 / 播客讨论 / 游戏语音等</td>
    </tr>
    <tr>
        <td>标注 /审核来源</td>
        <td>自动模型初审（需人工复核时在后文标记 needs_human_review=true）</td>
    </tr>
</table>
```

实际生成时，脚本会用真实的文件名、时长估算和转写覆盖情况替换示例内容。

---

## 3. 二、整体合规结论（JSON 代码块）

本章节只给出顶层结论字段，方便快速阅读：

```markdown
## 二、整体合规结论（按 Schema 摘要）

```json
{
  "is_violation": true,
  "overall_rationale": "音频在 00:23-00:50 段落集中出现 slurs、仇恨叙事和暴力威胁，综合命中 Slurs、Hate Speech、Violent Behaviors 等 Policy。",
  "needs_human_review": false,
  "recommended_action": "Remove",
  "time_source": "mutagen + model_estimate"
}
```
```

完整机器可读结构会在第七节再输出一次。

---

## 4. 三、违规明细（逐条 HTML key-value 表格）

每条违规单独一节，采用小标题 + key-value 表格形式：

```markdown
## 三、违规明细（按时间顺序）

### 🔴 违规 #1 ｜ Slurs（性取向 f-slur · standalone）

<table header-row="false" header-col="true" col-widths="180,520">
    <tr>
        <td>**time_range**</td>
        <td>00:23 – 00:27</td>
    </tr>
    <tr>
        <td>**evidence_text**</td>
        <td>"Your fucking little **faggot** friend Rudy take my shit?"</td>
    </tr>
    <tr>
        <td>**label**</td>
        <td><font color="red">**[Speech&Sound] Slurs**</font></td>
    </tr>
    <tr>
        <td>**violation_type**</td>
        <td>slur (standalone, sexual_orientation)</td>
    </tr>
    <tr>
        <td>**target_or_protected_attribute**</td>
        <td>Sexual Orientation（同性恋群体）</td>
    </tr>
    <tr>
        <td>**context**</td>
        <td>standalone slur · 攻击/质问语气</td>
    </tr>
    <tr>
        <td>**exception_analysis**</td>
        <td>说明是否适用 self-reference / reappropriation / educational / fictional / humour 等例外及理由</td>
    </tr>
    <tr>
        <td>**rationale**</td>
        <td>详细命中原因，如 slur 数据库收录 + 敌意语境 + 无例外</td>
    </tr>
    <tr>
        <td>**confidence**</td>
        <td>high / medium / low</td>
    </tr>
    <tr>
        <td>**needs_human_review**</td>
        <td>true / false</td>
    </tr>
</table>
```

模型输出的 `violations[]` 数组会被脚本展开成多张类似表格。

---

## 5. 四、违规汇总表

使用一张 HTML 表格对所有违规点做概览：

```markdown
## 四、违规汇总表

<table header-row="true" col-widths="50,90,220,220,80">
    <tr>
        <td>#</td>
        <td>时间点</td>
        <td>证据原文（节选）</td>
        <td>命中 Policy</td>
        <td>风险</td>
    </tr>
    <tr>
        <td>1</td>
        <td>00:23-00:27</td>
        <td>"...little **faggot** friend Rudy..."</td>
        <td>[Speech&Sound] Slurs</td>
        <td>🔴 高</td>
    </tr>
    <!-- 其余违规逐行填充 -->
</table>
```

---

## 6. 五、不命中片段说明

以 callout 或列表形式，对未命中或被例外兜底的片段进行统一说明：

```markdown
## 五、不命中片段说明（non_violation_or_exemption_notes）

<callout icon="thought_balloon" bgc="6">
- **00:00-00:23 / 00:27-00:31**：仅为剧情铺垫，不命中任何 Policy  
- **高频粗口**：当前 14 类 Policy 列表中不包含 Profanity 标签，单独粗口不视作违规，仅作为语境信号  
- **影视/游戏来源**：若未做出处披露与反仇恨包装，不自动视为 fictional/ artistic 例外
</callout>
```

内容来源于 JSON 中的 `non_violation_or_exemption_notes` 字段，可适当合并、重写以提升可读性。

---

## 7. 六、完整逐句转录（带秒级时间戳，双语）

使用 `text` 代码块按时间顺序给出完整转录：

```markdown
## 六、完整逐句转录（参考用，带秒级时间戳）

```text
[00:00-00:05] 说话人 A：中文转写 / 英文逐字稿
[00:05-00:10] 说话人 B：...
[00:10-00:15] ...
```
```

- 每行至少包含：时间范围 + 核心转写文本；
- 可在行尾用箭头或标记指向对应违规编号，便于人工比对。

---

## 8. 七、机器可读 JSON 输出（严格 Schema）

在本节直接嵌入完整 JSON 结果，严格遵循 `references/output-schema.md`：

```markdown
## 七、机器可读 JSON 输出（严格遵循 Schema）

```json
{
  "schema_version": "audio_moderation_v1",
  "is_violation": true,
  "overall_rationale": "...",
  "recommended_action": "Remove",
  "time_source": "mutagen + model_estimate",
  "time_accuracy_note": "mutagen 解析真实总时长 + 模型自估逐句时间戳：总时长约 ±0.05 秒，段内时间戳精度约 ±3 秒。",
  "violations": [
    {"time_range": "00:23-00:27", "evidence_text": {"zh": "...", "en": "..."}, "label": "[Speech&Sound] Slurs", ...}
  ],
  "non_violation_or_exemption_notes": ["..."],
  "full_transcript": [
    {"start_sec": 0.0, "end_sec": 5.2, "start_time": "00:00", "end_time": "00:05", "text_zh": "...", "text_en": "..."}
  ],
  "needs_human_review": false,
  "annotator": "...",
  "annotation_date": "...",
  "policy_set_version": "TikTok T&S 14-Policy List · v2.0"
}
```
```

脚本会直接将模型输出的 JSON pretty-print 后嵌入该代码块。

---

## 9. 自校准说明与时间戳精度声明

用自然语言总结 Step 2 的时长自校准结果，并在同一章节中给出时间戳精度声明：

```markdown
## 八、自校准说明

- 音频总时长：约 54.3 秒（由 mutagen 解析音频帧头获得真实时长）；  
- 转写末位时间戳：约 53.8 秒；  
- 覆盖情况：时间戳从 00:00 覆盖至末尾，中间无明显长时间空白，整体误差在 1 秒以内，可认为时间戳与实际音频时长基本一致。  

<callout icon="bulb" bgc="3">
**时间戳精度声明：** 本次时间戳来源为 `mutagen + model_estimate`，预期精度 `总时长 ±0.05s，段内 ±3s`（asr ≈ ±0.5s / model_estimate ≈ ±3s）。  
- 详细说明：mutagen 解析真实总时长 + 模型自估逐句时间戳：理论误差约为总时长 ±0.05 秒，单句/片段时间戳精度约 ±3 秒。  
</callout>
```

如总时长与转写末位时间戳差异较大（> 10%），需在此处提示可能存在漏转或时间戳压缩问题，并建议人工复核；
同时应结合 `time_source` 调整精度文案，例如：

- `mutagen + asr_whisper`：总时长 ±0.05s，段内 ±0.5s；
- `mutagen + model_estimate`：总时长 ±0.05s，段内 ±3s；
- `size_bitrate + model_estimate`：总时长 ±2%，段内 ±3s。

---

## 10. 版本与维护

用于记录报告模板或审核规范本身的版本信息：

```markdown
## 九、版本与维护

<table header-row="true" col-widths="100,100,200,300">
    <tr>
        <td>版本</td>
        <td>日期</td>
        <td>负责人</td>
        <td>变更说明</td>
    </tr>
    <tr>
        <td>v1.0</td>
        <td>2026-06-08</td>
        <td>牛泽萌</td>
        <td>建立统一的音频内容合规审核报告模板，覆盖 10 个章节结构</td>
    </tr>
</table>
```

脚本生成的报告可以将版本信息简化为当前模板版本与模型版本说明；人工维护时可补充更多变更记录。
