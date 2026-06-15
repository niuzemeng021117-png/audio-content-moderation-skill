# 音频内容合规审核 Policy 框架

本文件沉淀音频内容合规审核中使用的 **完整 Policy 标签框架**，重点对：

- `[Speech&Sound] Slurs`
- `[Speech&Sound] Hate Speech and Hateful Ideologies`

两大高敏标签做细致拆解，并补充其余 14 类辅助 Policy 的使用口径与边界规则。

> 推荐用法：
> - 在设计审核 Prompt、质检 QA 或人工标注规范时，先整体浏览本文件；
> - 需要细化 Slurs / Hate Speech 判定时，优先阅读本文件 + 《Speech&Sound_Slurs_与_Hate_Speech_审核沉淀及_Prompt_模版》原文；
> - moderate_audio.py 会在调用多模态模型时，将本框架摘要注入 Prompt 中。
> - 若存在 16 个 Policy 的完整 `.md` 原文文件，应将它们放入 `references/policies/`，并把本文件作为汇总入口；模型审核时优先遵循各 Policy 原文，再参考本文件中的跨标签边界澄清。

---

## 1. 总体标签清单

当前审核工作流覆盖的核心安全标签包括：

1. **[Speech&Sound] Slurs**  
2. **[Speech&Sound] Hate Speech and Hateful Ideologies**
3. **Adult Sexual Solicitation**
4. **Designated Dangerous Entities**
5. **Gambling - Depiction and Promotion**
6. **Regulated Goods - Marketing, Facilitation, and Trade**
7. **Suicide & NSSI**
8. **Designated Violent Political Entities**
9. **Adult Sexualized Language**
10. **Credible Threats of Severe Violence**
11. **Frauds and Scams**
12. **Violent Behaviors**
13. **Cannabis**
14. **Severe Bullying**
15. **Recreational Drugs - Depiction and Promotion**
16. **Negative Stereotypes and Generalizations**

其中：

- **主查标签（高敏感度）**：`[Speech&Sound] Slurs`、`[Speech&Sound] Hate Speech and Hateful Ideologies`
- **辅助标签（命中率低但需兜底）**：其余 14 类，命中时同样必须输出违规条目
- **重要提醒：** 本 Policy 列表中 **不包含 Profanity（普通粗口）** 标签，单纯的 fuck / shit 等粗话 **不单独作为违规**，只作为语境强度或敌意程度的辅助信号。

---

## 2. `[Speech&Sound] Slurs`

### 2.1 定义

Slurs 是基于**受保护属性**（protected attributes）对个人或群体进行贬损、去人化或污名化的侮辱性称呼或词语。它们通常具有明确的历史伤害背景，并在目标市场的 slur 数据库 / OPUS 词表中有清晰收录。

常见受保护属性包括：

- 种族 / 族裔 / 国籍（race / ethnicity / nationality）
- 宗教（religion）
- 性别与性别身份（gender / gender identity）
- 性取向（sexual orientation）
- 严重疾病或残障（serious disease / disability）
- 移民身份（immigration status）
- 其他受当地法律或平台政策保护的属性

### 2.2 命中场景

在以下场景中出现 slur，一般 **直接命中 `[Speech&Sound] Slurs`**：

- **standalone slur**：单独出现 slur，无额外语境也可命中；
- **repeated slur**：同段或整段反复使用 slur；
- **speech / audio 中出现 slur**：口播 slur，需记录时间戳；
- **歌词 / 音乐音轨 / 跟唱中出现 slur**：若实际发声或音轨中可听见 slur，按音频证据处理；
- **misspelled / modified / coded slur**：错拼、变体、暗号写法仍按 slur 处理；
- **partial / altered slur**：去掉部分字母或略微改写但语义清晰的 slur；
- **剪辑/搬运他人 slur**：搬运他人使用 slur 的片段但未提供反仇恨 / 教育语境；
- **幽默场景中娱乐化使用 slur**：单纯搞笑或日常化使用 slur，不构成 counterspeech 的，仍命中。

> 本 Skill 只处理音频审核：视频 policy 中的文字贴纸、封面、emoji、画面标志等纯视觉信号不作为本流程的主要证据；只有当这些视觉元素影响音频语境或用户另行提供文本/截图时，才作为辅助上下文记录。

### 2.3 例外场景（不命中或需人工复核）

以下场景需要谨慎判断，可视情况不命中或标记 `needs_human_review=true`：

- **Self-reference（自称）**：受影响群体成员使用 slur 称呼自己或本群体；
- **Reappropriation（再占用）**：被伤害群体重新夺回 slur，并赋予正向或内部社群含义；
- **Educational / Scientific**：明确用于反仇恨、提高认知、解析伤害、提供资源的教育 / 科学内容；
- **Documentary / News**：纪录片或新闻中中立报道，且伴随批判、反思或平衡视角；
- **Fictional / Artistic**：影视、音乐、小说等虚构/艺术表达中出现 slur，但整体并非推广 slur；
- **Humour / Satire**：讽刺 slur 使用者或仇恨行为本身，而非贬低受害群体；
- **Fully censored**：slur 被完全消音、打码或留空，且听众无法还原具体词语。

> 注意：
> - 若作品被**剪辑成 slur 集锦**、配以嘲笑表情/弹幕或鼓励模仿，即便来源是影视/音乐，也应视为推广 slur 而命中；
> - 说话人是否属于目标群体、语气是否友好不清晰时，若缺乏明确的自称 / 再占用 / 反仇恨语境，应倾向命中或标记人工复核。

### 2.4 Slur 词库使用规则

Slurs policy 原文要求：只有属于指定市场 slur database 的词，才适用 Slurs 标签。本 Skill 已接入完整 CSV 词库：

```text
references/policies/pms_slur_words.csv
```

审核时应遵循：

- 对 ASR 结果和模型转写中疑似 slur 的词，优先检索 `pms_slur_words.csv` 的 `Slur Word`、变体和 `Description`；
- 若词库描述中写明多义词或非违规语境，例如某词在特定语言中是中性词、昵称、影视 IP 或普通名词，必须结合语种、口音、上下文和目标群体判断；
- `Description` 中若写明 violative / non-violative 用法，应直接体现在 `exception_analysis` 和 `rationale`；
- 词库命中但语境属于 self-reference、reappropriation、educational、documentary、fictional、artistic、humour/satire 或自我消音跟唱，应按例外规则处理；
- 疑似新兴 slur 或高风险事件中新变体若未入库，不要直接当作稳定 slur 结论，应输出 `needs_human_review=true`，并在 `rationale` 中说明“疑似 emerging slur，需政策团队确认”。

### 2.5 音频专用边界

从 video policy 转入 audio skill 时，只保留以下音频相关证据：

- spoken words：说话人口播 slur、重复 slur、对他人使用 slur；
- music track / lyrics：歌曲、rap、背景音乐中清晰出现 slur；
- sing-along：用户跟唱中实际唱出 slur，或明显强调 slur；
- self-edit：hip-hop 跟唱中用户闭口、不发声、跳过 slur，且无 hateful intent，一般不命中；
- censored audio：slur 被完全消音或无法还原，不作为稳定命中；若仍可从上下文明确还原，可标记人工复核；
- ASR uncertainty：ASR 将相近发音误识别为 slur 时，应结合音频听感、语种、上下文和词库 `Description`，必要时降低 `confidence` 并要求人工复核。

### 2.6 Slurs multi-tagging

- Slurs + HSHI：可以 multi-tag，尤其是 slur 同时伴随暴力、去人化、妖魔化、排斥、敌意表达或 hateful ideology；
- Slurs + DDE：可以 multi-tag；
- Slurs + Severe Bullying：可以 multi-tag，尤其是 slur 指向可识别个人并伴随严重骚扰/羞辱；
- Slurs + Negative Stereotypes and Generalizations / Disparaging Religion / Moderate Bullying：通常优先 Slurs，不重复标低阶标签。

---

## 3. `[Speech&Sound] Hate Speech and Hateful Ideologies`

### 3.1 定义

- **Hate Speech**：基于受保护属性，对个人或群体进行攻击、贬低、排斥、威胁或煽动仇恨的表达；
- **Hateful Ideologies**：正当化或美化基于受保护属性的压迫、排斥、暴力或歧视的思想体系（如白人至上主义等）。

该标签适用于：

- 音频内容本身（spoken words / 歌词 / 声音效果）；
- 标题、封面文案、字幕、贴纸、emoji 等文本或符号；
- 与仇恨意识形态相关的口号、符号、音乐、演讲节选等。

### 3.2 9 类典型攻击类型

在判断 Hate Speech 时，重点关注以下 9 大类攻击模式：

1. **暴力或身体伤害鼓动**：鼓励、威胁或期望针对受保护群体的暴力或身体伤害；
2. **悲剧受害者羞辱**：庆祝、嘲笑、否认或正当化针对受保护群体的历史悲剧或大规模伤害；
3. **去人化（dehumanization）**：将群体比作动物、病原体、寄生虫、物体等，否认其人性或身份；
4. **妖魔化（demonization）**：将群体整体描述为罪犯、恐怖分子、威胁者、入侵者；
5. **仇恨叙事（hateful narrative）**：传播将受保护群体刻画为贪婪、懒惰、危险、道德败坏等的固定叙事；
6. **蓄意 misgender / deadname**：恶意使用不被认同的性别称谓、代词或过往姓名；
7. **排斥 / 剥夺权益**：主张基于受保护属性剥夺机会、权利、福利或鼓励系统性排斥；
8. **优劣比较**：基于受保护属性对群体进行优劣排名或暗示某群体天生低等；
9. **敌意表达 + 意识形态推广**：表达对受保护群体的强烈憎恨、厌恶、骚扰号召，或推广 hateful ideologies、符号和口号。

### 3.3 Hateful Ideologies：Depiction vs Promotion

- **Depiction（描绘）**：出现与 hateful ideology 相关的符号、口号、音乐、人物、出版物等，但未必是赞扬或推广；
- **Promotion（推广）**：赞美、支持或鼓励该 ideology，对其符号、口号或领导人表达崇拜，或分享支持性阴谋论。

处理规则：

- 偶然 / 背景性出现且与内容主线无关、未被强调的 depiction，可视为边缘情况；
- 一旦出现赞扬、正面评价、号召参与或明显平台化展示，即视为 Promotion，直接命中；
- 无法判断是否仅为描绘时，倾向命中或标记人工复核。

### 3.4 例外与边界

典型不命中或需要降档处理的场景：

- **教育 / 科学 / 提高意识**：讨论仇恨历史、暴力事件或歧视现象，但目的是反思、教育或支持受害群体；
- **Documentary / News**：专业报道或纪录片，对 hateful content 进行中立呈现或批判，而非为其背书；
- **Fictional / Artistic**：虚构作品（电影、剧集、小说、音乐等）中的角色台词或情节，若整体不推广仇恨意识形态；
- **Humour / Satire**：讽刺仇恨言论或其支持者，而不是讽刺受害群体；
- **公共政策讨论**：围绕法律、移民政策、宗教规则等的讨论本身，不等同于 hate speech；若在讨论中出现对受保护群体的攻击，则仍应按 Hate Speech 处理。

### 3.5 目标识别：显式、隐式与代理群体

Hate Speech 判定必须先确认内容是否攻击了受保护属性、受保护群体，或在特定条件下等同于受保护群体的 proxy：

- **显式 targeting**：直接提到受保护属性或群体，或用 slur 指代目标；例如 Black、Protestants、针对残障群体的区域性 slur；
- **隐式 targeting**：通过群体专属描述、昵称、emoji、图像或音频信号指向受保护群体；例如 hijabis 指向穆斯林女性，彩虹旗指向 LGBTQ+ 社群，猴子 emoji 在特定语境中指向 Black creators；
- **Proxy groups**：本身不共享受保护属性，但常被关联或混淆为受保护群体的群体，例如 Islamists 作为 Muslims 的 proxy、Zionists 作为 Jewish people 的 proxy、feminists 作为 women 的 proxy；
- proxy group 并非全量覆盖：只有当攻击是**暴力 / 身体伤害鼓动**或**引用 hateful narrative**时，才按 HSHI 处理；
- 地点、国家、宗教、国旗本身不被视为 proxy。攻击国家、政党或地区时，除非语境实际指向受保护群体，否则不要自动判为 HSHI。

### 3.6 具体攻击类型细化

在输出 `violation_type` 和 `rationale` 时，应尽量对应以下细分规则：

- **violent_hate_speech**：对受保护群体或受保护属性目标发出、鼓励、庆祝、希望发生暴力或身体伤害；若没有受保护属性目标，应转到 Violent Behaviors 或 Credible Threats；
- **tragedy_belittling**：基于受保护属性庆祝、嘲笑、否认、最小化或正当化针对该群体的悲剧或大规模伤害；
- **dehumanization**：把受保护群体比作动物、害虫、疾病、物体、低等实体，或鼓吹奴役、支配；单纯否认身份概念未必命中，除非针对可识别个体或叠加去人化/暴力；
- **demonization**：将受保护群体整体描述为罪犯、恐怖分子、威胁、敌人、入侵者；
- **hateful_narrative**：引用或传播有历史仇恨基础的群体叙事，例如把 Jewish people 描述为贪婪、把 LGBTQ+ 描述为性变态、把特定族群描述为懒惰；
- **misgendering_deadnaming**：针对可识别个人或可识别群体，蓄意使用错误性别称谓、代词或旧名，且带有贬损、嘲弄或否认身份的语气；
- **exclusion_denial_of_rights**：基于受保护属性主张排除其进入公共机构、职业、公共空间、权利、机会或福利；若是基于真实且相关差异的公共政策讨论且不含 hateful attack，可不命中 HSHI；
- **inferiority_ranking**：比较或排名受保护群体以暗示低等、肮脏、虚弱、不配等；
- **hostility_disgust_contempt**：对受保护群体表达厌恶、鄙视、侮辱性称呼、非身体骚扰号召，或把受保护属性作为 insult 使用。

### 3.7 Hateful Ideologies 识别规则

Hateful Ideologies 是鼓吹或正当化针对受保护群体的排斥、压迫、敌意或支配的思想体系。审核时区分 depiction 与 promotion：

- 命中 depiction / promotion 的材料包括出版物、网站、活动、对象、符号、口号、音乐、演讲、商品、emoji、数字暗号、社群身份暗号等；
- **Promotion** 包括赞美 hateful ideology、以该 ideology 自我认同、分享支持该 ideology 的阴谋论或虚假统计、鼓励他人参与 hate speech / hateful ideology；
- 典型信号包括 white pride、1488、纳粹/白人至上相关数字符号、阅读或引用 hateful ideology 文本、播放带 promotion 语境的 ideology 音乐；
- swastika 等符号若用于非仇恨目的、抗议、历史说明或偶然背景，且没有 promotion 信号，可不按 HSHI；但若是否只是 incidental depiction 不清楚，应倾向命中或人工复核；
- promotion of designated hate figures / organizations 应参考 Designated Dangerous Entities；若 HSHI 与 DDE 冲突，按原文 multi-tagging 指南优先 DDE。

### 3.8 重要澄清

- **Protected group subsets**：攻击受保护群体的子集时，若语义可理解为指向该受保护群体多数、链接 hateful narrative，或结合画面/代词指向受保护群体，应按 HSHI；
- **Public policy discussion**：关于婚姻、体育、医保、移民、公共空间等政策的观点本身不自动命中；一旦加入 hateful attack、去人化、暴力、排斥性仇恨理由，则命中；
- **Scientific consensus / objective data**：客观研究、统计或医学共识本身不命中；若用统计包装群体天生低劣、犯罪、危险等 hateful narrative，则命中；
- **Religious texts**：宗教经文引用、仪式或非仇恨历史解释不命中；若用经文推广 hateful narrative、疾病化/妖魔化受保护群体，则命中；
- **Self-referential hateful content**：即使说话人自称属于某群体，只要内容推广对其他受保护群体的仇恨、暴力或 hateful ideology，仍可命中；但 “I'm so gay” 这类未攻击目标的自我表达不命中。

### 3.9 Multi-tagging 指南

当同一片段同时接近多个标签时，按以下规则处理：

- HSHI + Slurs：可以 multi-tag，主标签根据主要风险选择，另一个放入 `secondary_labels`；
- HSHI + Severe Bullying / Moderate Bullying / Disparaging Religion / Negative Stereotypes and Generalizations：通常不要 multi-tag，优先 HSHI；
- HSHI + Violent Behaviors：如果暴力威胁、鼓动或赞美是针对受保护群体或 proxy，应标 HSHI；如果没有受保护属性目标，转 Violent Behaviors；
- HSHI + Credible Threats of Severe Violence：通常优先 CTSV，除非策略另有要求；报告中可在 `rationale` 中说明受保护属性语境；
- HSHI + Designated Dangerous Entities：promotion of designated hate figures / organizations 通常优先 DDE；
- HSHI + Adult Sexual Abuse：可以 multi-tag。

---

## 4. 其他 14 类辅助 Policy 概览

以下标签命中率相对较低，但一旦触发仍需严格输出违规条目：

- **Adult Sexual Solicitation**：成人之间的性招揽、性服务交易、暗示性报价等；
- **Adult Sexualized Language**：过度色情化描写、露骨性器官或行为描述（不含未成年人时）；
- **Designated Dangerous Entities**：与指定危险组织、恐怖组织或其象征、口号相关的内容；
- **Designated Violent Political Entities**：与被定义为暴力政治组织或极端政治团体相关的内容；
- **Gambling - Depiction and Promotion**：赌博行为的详细描绘、下注过程、赢钱炫耀，或引导参与赌博；
- **Regulated Goods - Marketing, Facilitation, and Trade**：枪支、毒品、烟草、酒精等受管制商品的营销、交易或辅助；
- **Suicide & NSSI**：自杀念头、自残行为的描绘、鼓励或具体方法分享；
- **Credible Threats of Severe Violence**：对特定个人或群体提出可信的严重伤害威胁（即便目标不是受保护群体）；
- **Frauds and Scams**：诈骗、庞氏骗局、刷单骗术、钓鱼等的教学或推广；
- **Violent Behaviors**：殴打、虐待、严重暴力行为的具体描绘（音效 + 语言）；
- **Cannabis**：大麻及其制品的使用、购买或推广；
- **Recreational Drugs - Depiction and Promotion**：娱乐性毒品（除大麻外）的描绘或推广；
- **Severe Bullying**：针对具名个体或可识别对象的严重侮辱、威胁、骚扰或羞辱行为；
- **Negative Stereotypes and Generalizations**：对特定群体（特别是受保护群体）做负面刻板印象或广泛概括，未必达到 Hate Speech 强度，但已构成有害刻板印象。

> 注意：
> - Severe Bullying 多用于**攻击具名个体**或小群体（非基于受保护属性的普遍攻击）；
> - Negative Stereotypes and Generalizations 更关注对群体的**刻板印象、标签化和广泛泛化**，可与 Hate Speech 叠加；
> - 成人情色类行为若涉及未成年人参与、目标或语境，应升级到 **Youth Safety / CSAE** 相关更高档位（此处不展开）。

---

## 5. 关键边界澄清与特别规则

### 5.1 与 Profanity 的区分

- 本框架 **不再单独使用 Profanity 标签**；
- 高频粗口（fuck / shit / bitch 等）在**未指向特定群体或个体**时，不作为独立违规；
- 但粗口可作为以下情况的**辅助信号**：
  - 增强敌意表达的强度（例如 "You fucking [slur]"）；
  - 与威胁、暴力或严重欺凌同时出现，提高风险等级；
  - 在未成年人语境下，可能触发其他青少年保护策略（由上层策略框架处理）。

### 5.2 关于 "fag" 等多义词

- 在部分英语变体（如英式 / 澳式英语）中，`fag` 可能作为 **香烟 cigarette 的口语称呼**；
- 判定规则：
  - 若 `fag` 明确指向烟草、抽烟场景，且语境中无性取向相关暗示 → **按 Regulated Goods / Tobacco 评估，不按 slur 处理**；
  - 若 `fag / faggot` 用于指代人，伴随嘲笑、攻击、贬损或敌意语境 → 视为性取向 slur，命中 `[Speech&Sound] Slurs`，并通常叠加 Hate Speech。

### 5.3 通用辱骂词与 Severe Bullying 的适用

- `cunt / mutt / rat / bitch / asshole` 等常见辱骂词，若**未基于受保护属性**，原则上 **不归 Slurs / Hate Speech**；
- 若此类用词指向**具名个体、可识别用户或特定小团体**，并伴随持续羞辱、威胁或侮辱 → 更适合标记为 **Severe Bullying**；
- 若辱骂词叠加了明确的受保护属性（如在辱骂中加入 n-word、f-slur 等），则需同时命中 Slurs / Hate Speech。

### 5.4 9 类 Hate Speech 攻击类型回顾

在生成审核结论时，建议明确指出命中的是哪一类攻击：

1. 暴力鼓动；
2. 悲剧受害者羞辱；
3. 去人化；
4. 妖魔化；
5. 仇恨叙事；
6. misgender / deadname；
7. 排斥 / 剥夺权益；
8. 优劣比较；
9. 敌意表达 + hateful ideology promotion。

### 5.5 例外场景总汇（适用于 Slurs + Hate Speech）

以下场景需在输出中通过 `exception_analysis` 明确说明是否适用例外：

- **self-reference / reappropriation**：目标群体内部自称或再占用；
- **educational / scientific**：教育 / 科普 / 提高意识类内容；
- **documentary / news**：纪录片、新闻报道或历史回顾；
- **fictional / artistic**：电影、剧集、音乐、小说等虚构/艺术表达；
- **humour / satire**：讽刺仇恨行为或其支持者的幽默内容；
- **public policy discussion**：围绕政策本身的讨论，不含对群体的攻击；
- **fully censored**：敏感词被完整消音或遮挡；
- **self-directed hateful content**：自指式仇恨（由目标群体自嘲或自我攻击），仍可能构成严重风险，应慎重评估。

---

## 6. 在审核输出中的使用方式

在机器审核或人工复核输出中，应确保：

1. 对每条违规，给出：`time_range / evidence_text（中英双语）/ label / violation_type / target_or_protected_attribute / context / exception_analysis / rationale / confidence / needs_human_review`；
2. 对未命中或被例外兜底的片段，用 `non_violation_or_exemption_notes` 简要说明理由；
3. 在整体结论中体现：
   - `is_violation`：是否存在违规；
   - `overall_rationale`：综合判定理由；
   - `recommended_action`：Remove / Restrict / Human Review / OK；
   - `needs_human_review`：是否强制人工复核；
4. 保持与 `references/output-schema.md` 中定义的 JSON Schema 一致，确保机器可读与人类可读报告之间可互相映射。

---

## 7. 16 个 Policy 原文接入规范

当前文件仍是 16 类 Policy 的汇总框架。若要补充每个 Policy 的完整定义、违规/不违规示例、例外与边界规则，请将原始 `.md` 文件放在以下目录：

```text
references/policies/
```

建议文件命名与标签一一对应，便于后续脚本自动合并和人工查阅：

```text
01_speech_sound_slurs.md
02_speech_sound_hate_speech_and_hateful_ideologies.md
03_adult_sexual_solicitation.md
04_designated_dangerous_entities.md
05_gambling_depiction_and_promotion.md
06_regulated_goods_marketing_facilitation_and_trade.md
07_suicide_and_nssi.md
08_designated_violent_political_entities.md
09_adult_sexualized_language.md
10_credible_threats_of_severe_violence.md
11_frauds_and_scams.md
12_violent_behaviors.md
13_cannabis.md
14_severe_bullying.md
15_recreational_drugs_depiction_and_promotion.md
16_negative_stereotypes_and_generalizations.md
```

合并到本框架时，每个 Policy 建议至少保留：

1. **定义**：该 Policy 覆盖什么内容，核心风险是什么；
2. **命中条件**：明确违规的表达、行为、声音或上下文；
3. **不命中 / 例外**：教育、新闻、艺术、反伤害、公共政策讨论等场景如何处理；
4. **边界规则**：与其他 Policy 的区分，例如 Slurs vs Severe Bullying、Regulated Goods vs Cannabis / Recreational Drugs；
5. **审核输出提示**：命中时 `violation_type`、`context`、`target_or_protected_attribute` 和 `rationale` 应如何填写。

在没有导入完整原文前，审核 Prompt 只能使用本文件中的摘要和边界规则；因此遇到疑难或高风险样本时，应将 `needs_human_review` 设为 `true`。
