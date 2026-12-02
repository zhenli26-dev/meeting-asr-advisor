# meeting-asr-advisor

把会议录音转成转写稿、会议纪要、行动项与甘特图。按机器条件分四档：办公笔记本、独显机器、云端平台、AI 录音硬件。

这是一个 [WorkBuddy](https://www.workbuddy.cn) / Claude Skills 格式的技能包，也可以脱离 Skill 体系，直接当作 Python 工具链使用。

## 四档速查

| 档位 | 适用机器 | 方案 | 1 小时会议 | 单次成本 |
|---|---|---|---|---|
| **A** 办公本 | 无独显，6 核以上 / 12GB+ | sherpa-onnx + SenseVoice-Small int8 | 3.5–4.5 分钟 | 0 元 |
| **B** 独显机 | RTX 3060 6GB 起 | faster-whisper large-v3-turbo / large-v3 | 1.5–3 分钟 | 0 元 |
| **C** 云端 | 任意机器 | 阿里云 / 腾讯云 / 讯飞听见 / 通义听悟 / 飞书妙记 | 3–10 分钟 | 免费额度内 0 元 |
| **D** 硬件 | 不想折腾、需随身 | 讯飞、得到等 AI 录音设备 | 实时 | 设备成本 |

不确定自己属于哪一档，先跑硬件自检：

```bash
python scripts/detect_hardware.py
```

## 实测数据

基准机：Intel Core Ultra 7 155H（16 核 22 线程）/ 31.5GB / Intel Arc 集显 / 无独显。

输入：一段 2018 年路演录音，mp3 128kbps 44.1kHz 立体声，转 16kHz 单声道后 4493 秒。

| 指标 | 实测值 |
|---|---|
| 音频时长 | 1:14:53 |
| 转写耗时 | **4 分 32 秒** |
| 实时率 | **16.5×** |
| 语音段数 | 1267 段 |
| 有效语音占比 | 82.4% |
| 输出字数 | 23,312 字 |
| 折合 1 小时会议 | 约 3.6 分钟 |

## 安装

### 作为技能使用

```bash
git clone https://github.com/zhenli26-dev/meeting-asr-advisor.git \
  ~/.workbuddy/skills/meeting-asr-advisor
```

之后在对话中说"帮我把这段会议录音转成纪要"即可触发，也可以直接 `/meeting-asr-advisor`。

### 作为普通脚本使用

```bash
python -m venv .venv-asr
.venv-asr/bin/pip install sherpa-onnx imageio-ffmpeg numpy -i https://pypi.tuna.tsinghua.edu.cn/simple
.venv-asr/bin/python scripts/transcribe.py 会议.mp3 -o output --threads 16
```

模型（约 231MB）在首次运行时自动从 hf-mirror 下载到 `~/.cache/sensevoice-onnx`。如需更换镜像源，设置环境变量 `HF_ENDPOINT`。

## 使用

```bash
# 1. 探测硬件，确定档位
python scripts/detect_hardware.py

# 2. 转写（A 档）
python scripts/transcribe.py 会议.mp3 -o output --threads 16

# 3. 术语修正
cp assets/glossary.example.csv glossary.csv   # 改成你自己的术语
python scripts/glossary_fix.py output/会议.txt -g glossary.csv
```

转写产出：

```
output/
├── 会议.txt              纯文本
├── 会议.md               带时间戳的 Markdown 稿
├── 会议.timeline.txt     逐段起止时间
└── benchmark.json        速度与规模指标
```

## 目录结构

```
meeting-asr-advisor/
├── SKILL.md                    技能主文件（触发条件、四档路由、执行流程）
├── scripts/
│   ├── detect_hardware.py      硬件自检与判档
│   ├── transcribe.py           A 档转写（CPU，含模型自动下载）
│   └── glossary_fix.py         术语表替换与命中报告
├── references/
│   ├── tiers.md                四档完整参数、中英文精度表、云额度、硬件价格
│   └── pipeline.md             纪要 JSON 契约、排期算法、校验清单
└── assets/
    └── glossary.example.csv    术语替换表模板
```

## 三个设计决策

**1. A 档放弃 PyTorch。** 官方 funasr 依赖 torch，而 torch 的 CPU wheel 在普通网络下可能慢到不可用（本机实测 14KB/s，10 分钟仅下载 7.5MB）。改用 sherpa-onnx 后安装 3 分钟完成，体积小一个数量级，这是办公本能落地的唯一现实路径。

**2. 中文场景不迷信 Whisper 大模型。** 229MB 的 SenseVoice-Small 在中文 CER 上不劣于 1.5GB 的 Whisper-large-v3-turbo，速度却快 3–5 倍。有没有独显决定的是"等多久"，不是"准不准"。

**3. 禁止让大模型算日期。** 模型输出的"12-15 开始、12-22 结束、工期 5 天"几乎必然不自洽，还会跳过周末、写出依赖倒置。正确分工是：模型判断语义（谁做什么、依赖谁、要几天），代码计算日历。

## 适用与不适用

适用：中文会议、访谈、路演、讲座的单机转写；需要全离线、数据不出本机的场景；预算为零但要求可用的场景。

不适用：需要说话人分离与字级时间戳（改 B 档或云端）；CPU 低于 4 核（走云端）；需要批量处理数百小时存档（考虑云 API）。

## 数据口径

- 模型精度来自 FLEURS / AISHELL / Common Voice / LibriSpeech 等公开测试集，各来源测试条件不一致，仅用于横向比较，不代表实际录音的绝对水平。
- 云端免费额度与硬件价格为 2026 年 12 月检索结果，随官方页面调整，使用前请以控制台或商品页为准。
- 中英文精度差异显著（英文 LibriSpeech 1.7–2.1%，中文 Common Voice 17.9%），选型时应区分语言，不要只看综合分。

## License

MIT
