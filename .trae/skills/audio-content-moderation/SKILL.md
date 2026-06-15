---
name: audio-content-moderation
description: 将音频内容转写并按照 Slurs / Hate Speech 等 16 类 Policy 进行合规审核，自动生成结构化的飞书审核报告并发布文档。适用于音频审核、音频违规排查、内容合规评估、标注音频训练样本、Slurs 与 Hate Speech 案例沉淀等场景，触发词包括：音频审核、音频违规、内容合规、Slurs、Hate Speech、标注音频。
---

## 关于本 Skill

本 Skill 封装了「音频内容合规审核」完整 SOP：

- 输入：一个音频 URL 或本地音频文件路径；
- 输出：结构化的飞书审核报告（`.lark.md` → 通过 create_lark_doc 生成飞书文档，密级 L2）；
- 覆盖能力：
  - 基于 `scripts/probe_duration.py` 的**真实时长探测**（mutagen 优先，失败时回退到 file_size × 8 / bitrate 估算），在 JSON 顶层记录 `time_source` 与 `time_accuracy_note`，约束时间戳覆盖范围；
  - 默认尝试接入 faster-whisper ASR，提供**词级 + 分段级时间戳**作为基准转写，显著提升违规片段边界对齐精度；依赖缺失时自动降级为模型自估；
  - 调用多模态音频模型完成**逐句转写 + 16 类 Policy 审核**，主查 Slurs / Hate Speech；
  - 按统一 JSON Schema 输出机器可读结果；
  - 生成带 callout、HTML 表格、逐句转录与 JSON 代码块的飞书审核报告；
  - 一键发布到飞书，标题遵循「音频审核报告 - <短摘要>」格式。

> 典型问题：
> - 「请帮我审核这段音频有没有 Slurs / Hate Speech？」
> - 「需要一份完整的音频合规审核报告，可以直接发给质检 / 产品看。」
> - 「帮我把这条音频标注成训练样本，输出机器可读 JSON。」

---

## 场景与触发词

在以下场景中调用本 Skill：

- 审核音频是否命中 **[Speech&Sound] Slurs** 或 **[Speech&Sound] Hate Speech and Hateful Ideologies**；
- 需要对音频做 **14 类 Policy 列表** 的全面巡检（Adult Sexual Solicitation、Designated Dangerous Entities、Gambling、Regulated Goods、Suicide & NSSI、Designated Violent Political Entities、Adult Sexualized Language、Credible Threats of Severe Violence、Frauds and Scams、Violent Behaviors、Cannabis、Severe Bullying、Recreational Drugs、Negative Stereotypes and Generalizations 等）；
- 希望输出一份结构化的飞书审核报告，直接给运营 / 标注 / 模型训练同学使用；
- 希望沉淀 Slurs / Hate Speech 审核案例到飞书文档中。

触发关键词示例：

- 「音频审核 / 音频违规 / 内容合规 / Slurs / Hate Speech / 标注音频 / 精确时间戳 / Whisper 转录」；
- 「帮我写一份这条音频的飞书审核报告」；
- 「按之前的 Slurs & Hate Speech 模板生成报告」。

---

## 整体工作流总览（Step1 → Step5）

### 时间戳精度三档说明

<table header-row="true" col-widths="200,220,220">
    <tr>
        <td>模式</td>
        <td>时间戳来源组合（time_source）</td>
        <td>预期精度</td>
    </tr>
    <tr>
        <td>默认优先（mutagen + ASR 词级对齐）</td>
        <td>`mutagen + asr_whisper`</td>
        <td>总时长误差约 ±0.05 秒，违规词/短语边界优先按 ASR word timestamps 对齐，预期约 ±0.5 秒</td>
    </tr>
    <tr>
        <td>降级（mutagen + 模型估算）</td>
        <td>`mutagen + model_estimate`</td>
        <td>总时长误差约 ±0.05 秒，段内时间戳精度约 ±3 秒</td>
    </tr>
    <tr>
        <td>手动关闭 ASR（`--no-asr`）</td>
        <td>`mutagen + model_estimate`</td>
        <td>仅在资源受限、ASR 依赖不可用或不需要精确定位时使用</td>
    </tr>
    <tr>
        <td>旧码率反推 fallback</td>
        <td>`size_bitrate + model_estimate`</td>
        <td>总时长误差约 ±2%，段内时间戳精度约 ±3 秒</td>
    </tr>
</table>

### Step 0：优先使用一键流水线

在大多数场景下，直接使用一键脚本即可完成全流程：

```bash
python3 scripts/pipeline.py <url_or_path> [--title TITLE] [--bitrate-kbps 128] [--no-asr] [--asr-model small]
```

- `url_or_path`：音频 URL（http/https）或本地路径；
- `--title`：可选，自定义飞书文档标题；若不指定，会根据审核结果自动生成形如「音频审核报告 - 存在违规（Remove）· [Speech&Sound] Slurs / Hate Speech」的标题；
- `--bitrate-kbps`：在回退到 size×bitrate 估算时使用的码率，默认 128 kbps；
- 默认会尝试开启 faster-whisper ASR 分段 + 词级转写，用作违规片段时间戳基准（仅在 `probe_duration` 成功使用 mutagen 时生效）；
- `--no-asr`：可选，手动关闭 ASR，退回模型自估时间戳；仅在资源受限或明确不需要精确定位时使用；
- `--use-asr`：兼容旧调用，当前已是默认开启；
- `--asr-model`：可选，ASR 使用的 Whisper 模型尺寸，默认 `small`，推荐在资源有限环境下使用 `tiny` 或 `small`。

> 时间戳质量要求：每条 `violations[]` 必须尽量收窄到真正违规词/短语的起止边界，而不是整句或整段；启用 ASR 时需在 JSON 中补充 `source_asr_segments`、`timestamp_confidence`、`time_alignment_note`，报告会展示这些字段供人工复核。

> 在 AIME 中通过 bash 调用时，必须设置 `include_secrets=true`，
> 保证下游多模态模型与飞书文档工具可以访问 `AIME_USER_CLOUD_JWT` 等凭证。

### Step 1：下载音频（仅 URL 场景）

使用 `scripts/download_and_estimate.py`：

```bash
python3 scripts/download_and_estimate.py <url> <output_path> [--bitrate-kbps 128]
```

- 使用 **curl** 从指定 URL 下载音频；
- 下载完成后会打印：
  - 下载路径：`[download_and_estimate] 已下载到: ...`；
  - 文件大小：`[download_and_estimate] 文件大小: XXX bytes`；
  - 估算时长：`[download_and_estimate] 估算总时长: YYY 秒 (假设码率 128.0 kbps)`；
- 时长估算公式（仅作为粗略参考，正式审核会在 Step2 中通过 `scripts/probe_duration.py` 使用 mutagen 获取更精确总时长）：

```text
estimated_duration_sec = file_size_bytes * 8 / (bitrate_kbps * 1000)
```

### Step 2：时长自校准（mutagen 优先）

- Step 1 或 pipeline 会先完成下载，然后调用 `scripts/probe_duration.py` 对本地音频做真实时长探测：
  - 优先使用 mutagen 解析音频帧头，得到 `duration_sec`、真实 `bitrate_kbps`、`channels` 与 `sample_rate`；
  - mutagen 不可用或解析失败时，回退到 `file_size × 8 / bitrate` 的旧估算路径，`source = size_bitrate_estimate`；
- 在后续转写 + 审核 Prompt 中，必须显式写入：
  - 「音频总时长 ≈ X 秒（约 MM:SS），时间戳必须从 00:00 线性覆盖到约 X 秒，不要压缩 / 拉伸时间轴」；
- `moderate_audio.py` 会在生成报告时，对比：
  - 音频总时长（来自 `probe_duration` 的 `duration_sec`，并记录 `duration_source`）；
  - 逐句转录数组 `full_transcript` 中最后一个片段的 `end_sec`；
  - 在报告的「自校准说明」章节输出误差及是否需要人工复核；
  - 同时在顶层 JSON 中补充：
    - `time_source`：`mutagen + asr_whisper` / `mutagen + model_estimate` / `size_bitrate + model_estimate`；
    - `time_accuracy_note`：三种 time_source 对应的时间戳精度说明。

### Step 3：转录 + 16 类 Policy 审核

使用 `scripts/moderate_audio.py`：

```bash
python3 scripts/moderate_audio.py <audio_path> <duration_sec> <output_md_path> \
  [--asr-segments-json ASR_JSON] [--duration-source mutagen|size_bitrate_estimate]
```

- `audio_path`：本地音频路径；
- `duration_sec`：音频总时长（通常来自 Step 2 中 `probe_duration.py` 的输出）；
- `output_md_path`：输出 `.lark.md` 报告路径；
- `--asr-segments-json`：可选，来自 `scripts/asr_transcribe.py` 的 ASR 结果 JSON 路径；
- `--duration-source`：可选，`mutagen` / `size_bitrate_estimate`，与 Step 2 中的 `source` 一致，不传则默认 `size_bitrate_estimate`；

内部流程：

1. 读取 `references/policy-framework.md`，获得完整的 Policy 列表与 Slurs/Hate Speech 边界规则；
2. 构造大 Prompt，重点包括：
   - 总时长 ≈ X 秒，时间戳从 00:00 线性覆盖到约 X 秒；
   - 若提供 `--asr-segments-json`，则注入 Whisper ASR 分段转写作为基准转录，并声明 `time_source = "asr"`，要求模型严格在 ASR 给出的 [start_sec, end_sec] 时间窗内对齐证据原文；
   - 若未提供 ASR，则 `time_source = "model_estimate"`，时间戳完全由模型在总时长约束下自估；
   - 主查 `[Speech&Sound] Slurs` 与 `[Speech&Sound] Hate Speech and Hateful Ideologies`；
   - 辅助查 14 类 Policy（Adult Sexual Solicitation / Designated Dangerous Entities / Gambling / Regulated Goods / Suicide & NSSI / Designated Violent Political Entities / Adult Sexualized Language / Credible Threats of Severe Violence / Frauds and Scams / Violent Behaviors / Cannabis / Severe Bullying / Recreational Drugs / Negative Stereotypes and Generalizations）；
   - 重要边界：
     - 14 类 Policy 列表中**没有 Profanity**，单纯粗口不单列违规；
     - `fag` 作为 cigarette 时按烟草处理，不算 slur；指人且带攻击时才视作性取向 slur；
     - `cunt / mutt / rat` 等通用辱骂在未基于受保护属性时归入 Severe Bullying（如攻击具名个体），而非 Slurs；
     - 9 类 Hate Speech 攻击类型 + self-reference / reappropriation / educational / documentary / fictional / artistic / humour / fully censored / public policy 等例外；
3. `moderate_audio.py` 通过命令：

```bash
python3 inner_skills/analyze_media/analyze_audio.py '{"path": "<audio_path>", "task": "<PROMPT>"}'
```

   调用多模态 LLM，要求其**仅输出一个 JSON 对象**，结构遵循 `audio_moderation_v1` Schema（详见 `references/output-schema.md`）；
4. 脚本对返回内容进行 JSON 解析（容错处理前后少量多余文本），得到：
   - `is_violation / overall_rationale / recommended_action / needs_human_review`；
   - `violations[]`（逐条违规，包含 time_range / evidence_text（双语）/ label / violation_type / target_or_protected_attribute / context / exception_analysis / rationale / confidence / needs_human_review 等）；
   - `non_violation_or_exemption_notes[]`；
   - `full_transcript[]`（逐句转录，含秒级时间戳和中英文文本）。

> 调用 moderate_audio.py 时，同样建议在 bash 中设置 include_secrets=true，
> 确保 inner_skills/analyze_media 能调用到多模态模型。

### Step 4：生成 .lark.md 审核报告

`moderate_audio.py` 会根据 JSON 结果生成结构化的 `.lark.md` 报告，结构参见：

- `references/report-template.md` —— 报告模板与 Lark Markdown 片段示例；

报告固定包含 10 个部分：

1. 顶部 callout：审核结论 + 处置建议 + 样本信息；
2. **一、样本基本信息**（HTML 表格，含文件名、音频总时长来源、转写覆盖情况等）；
3. **二、整体合规结论**（精简版 JSON 代码块，只保留顶层几个字段，并展示 `time_source` 摘要）；
4. **三、违规明细**（每条违规一张 key-value HTML 表格）；
5. **四、违规汇总表**（所有违规点的列表汇总）；
6. **五、不命中片段说明**（non_violation_or_exemption_notes）；
7. **六、完整逐句转录**（带秒级时间戳，双语 text 代码块）；
8. **七、机器可读 JSON 输出**（完整顶层 JSON，严格遵循 Schema，包含 `time_source` 与 `time_accuracy_note`）；
9. **八、自校准说明 + 时间戳精度声明**（音频总时长 vs 转写末位时间戳，对齐程度与时间戳精度 callout）；
10. **九、版本与维护**（当前报告生成版本与变更说明）。

### Step 5：发布到飞书文档

使用 `scripts/publish_to_lark.py`：

```bash
python3 scripts/publish_to_lark.py <md_path> <title>
```

- `md_path`：由 moderate_audio.py 或 pipeline.py 生成的 `.lark.md` 审核报告路径；
- `title`：飞书文档标题，推荐格式为：

```text
音频审核报告 - <短摘要>
例如：音频审核报告 - 存在违规（Remove）· [Speech&Sound] Slurs / Hate Speech
```

内部通过：

```bash
python3 inner_skills/lark-doc/scripts/lark_doc_toolset/create_lark_doc.py '{
  "file_path": "<abs_md_path>",
  "title": "<title>",
  "secure_label": "L2"
}'
```

创建飞书文档，密级固定为 **L2（内部）**。

> 发布步骤必须在 AIME 中通过 bash 调用并设置 include_secrets=true，
> 以便 create_lark_doc 工具拿到飞书访问凭证。

---

## 核心脚本说明

### scripts/download_and_estimate.py

- 从 URL 下载音频并做一次基于文件大小的粗略时长估算；
- 强制使用 curl（满足「用 curl 从 URL 下载」的要求），并打印文件大小；
- 支持通过 `--bitrate-kbps` 调整码率假设；
- 对下载失败、文件大小异常等场景会直接报错退出。

### scripts/moderate_audio.py

- 对本地音频执行转写 + 16 类 Policy 审核；
- Prompt 中显式注入：
  - 总时长 ≈ X 秒，要求时间戳从 00:00 线性覆盖到约 X 秒；
  - 若提供 ASR 分段（`--asr-segments-json`），则注入 Whisper ASR 结果，并要求模型在 ASR 给出的时间窗内对齐违规证据；
  - 完整 Slurs / Hate Speech Policy 框架及边界规则；
  - 16 类 Policy 列表及 9 类 Hate Speech 攻击类型；
  - Profanity 不单独出标签、`fag` 语境消歧、通用辱骂与 Severe Bullying 的归属等关键 clarifications；
- 通过 inner_skills/analyze_media/analyze_audio.py 调用多模态模型，约束其输出为单个 JSON；
- 使用 `references/output-schema.md` 定义的 `audio_moderation_v1` Schema 解析结果并生成 `.lark.md` 报告，同时在顶层 JSON 中补充 `time_source` 与 `time_accuracy_note` 信息，并在报告第 8 章追加"时间戳精度声明" callout。

### scripts/publish_to_lark.py

- 负责最后一步：调用 create_lark_doc 将 `.lark.md` 审核报告转为飞书文档；
- 固定 `secure_label = "L2"`，不会生成公开文档；
- 打印底层工具返回的输出（通常包含飞书链接），供调用者记录。

### scripts/pipeline.py

- 将上述 Step1–Step5 串联为一键流水线：
  - 若输入为 URL：调用 download_and_estimate 下载 → probe_duration（mutagen 优先）探测总时长 → （可选）asr_transcribe 获取 ASR 分段 → moderate_audio → publish_to_lark；
  - 若输入为本地路径：跳过下载，直接调用 probe_duration 探测总时长 → （可选）asr_transcribe → moderate_audio → publish_to_lark；
- 自动为飞书文档生成短摘要标题（可被 `--title` 覆盖）；
- 是推荐的默认入口脚本。

---

## 参考文档

执行本 Skill 涉及的 Policy 与输出格式均沉淀在 references/ 目录：

- `references/policy-framework.md`  
  - 完整说明 16 类 Policy 标签（含 Slurs / Hate Speech 的定义、9 类攻击类型、例外、边界澄清等）；
  - 包含关键规则：14 类 Policy 列表中不含 Profanity、`fag` 的语境消歧、通用辱骂与 Severe Bullying 的归属等。
  - 若存在 `references/policies/*.md`，`scripts/moderate_audio.py` 会自动把这些 Policy 原文追加到审核 Prompt 中；原文优先级高于本摘要。

- `references/policies/02_speech_sound_hate_speech_and_hateful_ideologies.md`
  - 已接入 `policy/Video - Hate Speech and Hateful Ideologies.md` 原文；
  - 审核 Hate Speech and Hateful Ideologies 时必须优先参考该文件中的 targeting、proxy group、public policy、scientific consensus、religious texts、hateful ideologies depiction/promotion、multi-tagging 等细则。

- `references/policies/01_speech_sound_slurs.md`
  - 已接入 `policy/Video - Slurs.md` 原文，但本 Skill 仅采用其中与 audio 相关的 speech/audio、music track、lyrics、sing-along、censored audio、self-reference/reappropriation、educational/documentary/fictional/artistic/humour 例外等规则；
  - 纯视觉信号（贴纸、封面、字幕、emoji、画面 logo 等）不作为本音频流程的主证据，除非用户另行提供文本/截图作为辅助上下文。

- `references/policies/pms_slur_words.csv`
  - 已接入 slur database 词库，共 2295 条；
  - 审核 Slurs 时必须优先依据该 CSV 的 `Slur Word`、`Description` 和原始字段中的语种/市场/变体信息，特别注意多义词、昵称、非违规语境和 reappropriation/self-reference。

- `references/output-schema.md`  
  - 定义 `audio_moderation_v1` JSON Schema；
  - 详细列出顶层字段、`violations[]`、`full_transcript[]` 的字段含义与枚举值；
  - 说明 JSON 与飞书报告各章节的映射关系。

- `references/report-template.md`  
  - 给出标准的 `.lark.md` 审核报告 10 章节模板；
  - 包含 callout、HTML `<table>`、`text`/`json` 代码块的具体写法示例；
  - 供 moderate_audio.py 生成报告时对齐结构，也供人工修订时参考。

在需要深入理解 Policy 或调整输出格式时，按需读取以上 reference 文件。模型在常规执行时只需遵循本 SKILL.md 中的流程与脚本调用方式即可完成 70–80% 的任务。

### 16 个 Policy 原文补充规则

如用户提供 16 个 Policy 的 `.md` 原文文件，应统一放入：

```text
references/policies/
```

文件名建议采用 `01_xxx.md` 到 `16_xxx.md` 的顺序编号。执行审核时，`moderate_audio.py` 会自动读取该目录下全部 `.md` 文件，并将其作为「Policy 原文补充」追加进模型 Prompt。若某个 Policy 原文与 `policy-framework.md` 摘要存在差异，优先遵循 Policy 原文；若不同 Policy 之间出现边界冲突，再参考 `policy-framework.md` 的跨标签澄清。

当前已接入：

- `01_speech_sound_slurs.md`：来自 `policy/Video - Slurs.md`。
- `02_speech_sound_hate_speech_and_hateful_ideologies.md`：来自 `policy/Video - Hate Speech and Hateful Ideologies.md`。
- `pms_slur_words.csv`：来自 `policy/pms_slur_words.csv`，作为 Slurs 标签词库依据。
