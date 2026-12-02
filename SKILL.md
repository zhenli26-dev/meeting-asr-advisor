---
name: meeting-asr-advisor
description: 会议录音转文字与纪要的四档本地化方案。用于把会议、路演、访谈、讲座录音转成带时间戳的转写稿，并进一步产出结构化纪要与行动项甘特图；也用于判断某台电脑该跑哪一档模型、或在不具备条件时推荐云端平台与 AI 录音硬件。触发词：会议转写、录音转文字、语音转纪要、本地 Whisper、SenseVoice、FunASR、会议纪要自动化、录音笔推荐、转写免费额度。
agent_created: true
---

# 会议语音转纪要 · 四档方案

把会议录音转成文字、纪要、行动项与甘特图。按机器条件分四档，先探测硬件再选路线。

档位定义与完整参数见 `references/tiers.md`；转写之后的处理契约见 `references/pipeline.md`。

## 何时使用

- 需要把一段会议 / 路演 / 访谈 / 讲座录音转成文字
- 需要判断"我这台电脑能不能本地跑、要跑多久、该选哪个模型"
- 需要在不具备本地条件时给出云端或硬件采购建议
- 需要把转写稿进一步做成结构化纪要、行动项与排期图

## 第一步：探测硬件，不要凭猜测定档

```bash
python scripts/detect_hardware.py
```

脚本输出档位（A/B/C/D）与下一步命令。判定规则：

| 档位 | 条件 | 方案 |
|---|---|---|
| **A** 办公本 | 无独显，CPU ≥ 6 核，内存 ≥ 12GB | sherpa-onnx + SenseVoice-Small int8 |
| **B** 独显机 | 独显且显存 ≥ 6GB | faster-whisper large-v3-turbo / large-v3 |
| **C** 云端 | 上述不满足，或机器太老 | 阿里云 / 腾讯云 / 讯飞听见 / 通义听悟 |
| **D** 硬件 | 用户不想折腾、要随身 | 讯飞、得到等设备 |

补充判据（硬件之外）：

- 会议**以中文为主** → A 档的 SenseVoice 中文不劣于 Whisper 且快 3–5 倍，不必迷信独显
- 会议**多语种 / 中英混说 / 需字级时间戳** → B 档
- 内容**涉密不可上云** → 只能 A 或 B，排除 C
- 需**批量处理历史存档** → A 或 B，D 档硬件不适合批量

## A 档执行流程

1. 装依赖：

```bash
python -m venv .venv-asr
.venv-asr/Scripts/python -m pip install sherpa-onnx imageio-ffmpeg numpy -i https://pypi.tuna.tsinghua.edu.cn/simple
```

2. 转写（模型缺失会自动从 hf-mirror 下载，约 231MB）：

```bash
python scripts/transcribe.py 会议.mp3 -o output --threads 16
```

3. 产出 `output/<名>.txt`、`<名>.md`（带时间戳）、`<名>.timeline.txt`、`benchmark.json`。

速度预期：16 核约 15–17× 实时；8–12 核约 8–11×；4 核约 3–5×。5 分钟内出 1 小时会议稿的前提是 6 核以上且性能核较多的 CPU，否则应如实告知需要等待更久（夜间批处理同样可用），不要虚报速度。

A 档不支持说话人分离与字级时间戳。用户需要时改 B 档或云端。

## B 档执行流程

1. 按显存选模型（详见 `references/tiers.md` 的四小档）：

| 显存 | 组合 |
|---|---|
| 6GB | turbo **int8** + pyannote，串行执行 |
| 8GB | turbo **fp16** + pyannote；LLM 上云或串行 |
| 12GB | large-v3 fp16 或 turbo + 分人 + 8B 量化 |
| 16GB+ | large-v3 fp16 + 大 batch + 14B |

2. 参数基线：

```python
from faster_whisper import WhisperModel
model = WhisperModel("large-v3-turbo", device="cuda",
                     compute_type="float16", cpu_threads=8)
segments, info = model.transcribe(
    "meeting.wav", language="zh", beam_size=5,
    vad_filter=True,
    vad_parameters=dict(min_silence_duration_ms=500),
    condition_on_previous_text=False,
    initial_prompt="术语：中台、GMV、履约、SKU。",
)
```

三项必设：`condition_on_previous_text=False`（防整段重复）、`vad_filter=True`（防静音段凭空生成）、显式 `language`（防误判语种）。

3. 中文与英文精度差异明显（英文 LibriSpeech 1.7–2.1%，中文 Common Voice 17.9%）。回答"准不准"时必须区分语言，不要给综合分。

## C 档：云平台

本地不具备条件时，按需求推荐（完整额度表见 `references/tiers.md`）：

- 偶尔用、要 AI 总结 → 通义听悟（每月 10h，要点免费）或飞书妙记（每月 500 分钟，自动分人）
- 接进自有流水线 → 腾讯云（新用户 15h，1 小时音频约 3 分钟）
- 文件大（>2 小时）→ 阿里云（单文件 512MB，每日 2 小时免费）
- 要长期免费 → 组合使用，每月约 28 小时

必须提示两点：音频与文本会离开本机（涉密场景排除）；额度周期不同（阿里云按日，其余按月，腾讯云新用户包仅当月有效）。

## D 档：AI 录音硬件

用户明确表示不想折腾电脑、或需要随身 / 桌面即录时推荐。型号、价格、形态见 `references/tiers.md`。

关键区分：

- **讯飞** 机型最全（¥549 卡片 → ¥5199 墨水屏），S6 支持 20m 收音与离线模式，S8 离线版为国密加密、录音不上云，是涉密场景唯一合规选项
- **得到** GetSeed 录音卡（¥888–999）与录音台（¥2499）胜在内容整理与"发芽"关联，适合知识沉淀，不适合只要纯转写稿的人

不适用场景要如实说明：批量历史存档、自定义输出格式、高精度多人分人、预算敏感且已有电脑。

## 转写之后的三步（任何档位都要做）

1. **术语修正**：`python scripts/glossary_fix.py 转写稿.txt -g glossary.csv`。首版 20 条足够，每场会议后追加。中文 ASR 的公司名、人名几乎必错，不做这步纪要不可用。
2. **纪要 JSON**：模型只输出 `decisions / actions / risks`，`duration_days` 只给工期，`depends_on` 只给 ID，每条带 `source` 时间戳。
3. **排期与甘特图**：拓扑排序 → 工作日正推 → 关键路径 → Mermaid。**日期一律由代码算，禁止让模型心算日历。**

字段定义、算法与校验清单见 `references/pipeline.md`。

## 常见坑

| 现象 | 处理 |
|---|---|
| 整段重复输出 | `condition_on_previous_text=False` |
| 静音段凭空出字 | `vad_filter=True` + 前置 VAD 切片 |
| 长音频 OOM | 按 20–30 分钟切块，块间留 2 秒重叠；降 `batch_size` 或改 int8 |
| 说话人标签串人 | pyannote 的 `exclusive_speaker_diarization`；明确 `min/max_speakers` |
| 专有名词全错 | 术语表 + `initial_prompt` / `hotwords`，不要微调模型 |
| 行动项凭空多出 | 强制 JSON schema + `source` 时间戳 + prompt 限定"无责任人不得列为行动项" |
| 句子太碎 | 提高 `--min-silence` 到 0.5，或增大 `max_speech_duration` |

## 资源

| 文件 | 用途 |
|---|---|
| `scripts/detect_hardware.py` | 硬件自检与判档 |
| `scripts/transcribe.py` | A 档转写（CPU，含模型自动下载） |
| `scripts/glossary_fix.py` | 术语表替换与命中报告 |
| `references/tiers.md` | 四档完整参数、精度表、云额度、硬件价格 |
| `references/pipeline.md` | 纪要 JSON 契约、排期算法、校验清单 |
| `assets/glossary.example.csv` | 替换表模板 |

引用外部数据时保留口径说明：模型精度来自 FLEURS / AISHELL / Common Voice / LibriSpeech 等公开测试集，条件不一致，仅用于横向比较；云额度与硬件价格随官方页面调整。
