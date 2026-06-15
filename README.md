# audio-content-moderation

音频内容合规审核 Skill，用于对音频进行转写、时间戳对齐，并按照 Slurs / Hate Speech and Hateful Ideologies 等 Policy 生成结构化审核报告。

## 内容

- `SKILL.md`：Skill 主说明文件。
- `.trae/skills/audio-content-moderation/SKILL.md`：已安装到 TRAE 工作区的 Skill 文件副本。
- `scripts/`：音频下载、时长探测、ASR、审核、报告生成和飞书发布脚本。
- `references/`：Policy 框架、输出 Schema、报告模板和已接入的 Policy 原文。

## 已接入 Policy

- `references/policies/01_speech_sound_slurs.md`
- `references/policies/02_speech_sound_hate_speech_and_hateful_ideologies.md`
- `references/policies/pms_slur_words.csv`

## 默认入口

```bash
python3 scripts/pipeline.py <url_or_path> [--title TITLE] [--bitrate-kbps 128] [--no-asr] [--asr-model small]
```

默认会尝试启用 faster-whisper ASR，以提升违规片段的时间戳精度；依赖不可用时会自动降级为模型自估时间戳。
