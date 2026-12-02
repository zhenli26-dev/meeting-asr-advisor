#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
会议录音转写（纯 CPU / SenseVoice-Small int8 ONNX）

适用: 无独立显卡的办公笔记本（A 档）。不依赖 PyTorch。
流程: ffmpeg 转 16kHz 单声道 -> silero-VAD 切分 -> SenseVoice 逐段识别 -> 带时间戳输出

用法:
    python transcribe.py 会议.mp3
    python transcribe.py 会议.mp3 -o output --threads 16
    python transcribe.py 会议.mp3 --language en
    python transcribe.py --check            # 仅检查环境与模型

输出:
    output/<文件名>.txt            纯文本
    output/<文件名>.md             Markdown 稿（带时间戳）
    output/<文件名>.timeline.txt   逐段带起止时间
    output/benchmark.json          速度与规模指标
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path

HF_ENDPOINT = os.environ.get("HF_ENDPOINT", "https://hf-mirror.com")
REPO = "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"
VAD_REPO = "csukuangfj/vad"
FILES = {
    "model.int8.onnx": f"{HF_ENDPOINT}/{REPO}/resolve/main/model.int8.onnx",
    "tokens.txt": f"{HF_ENDPOINT}/{REPO}/resolve/main/tokens.txt",
    "silero_vad.onnx": f"{HF_ENDPOINT}/{VAD_REPO}/resolve/main/silero_vad.onnx",
}


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def human(sec):
    m, s = divmod(sec, 60)
    if m >= 60:
        h, m = divmod(int(m), 60)
        return f"{h}小时{m}分{s:.0f}秒"
    return f"{int(m)}分{s:.1f}秒" if m else f"{s:.1f}秒"


def ts(sec):
    return f"{int(sec // 3600):02d}:{int((sec % 3600) // 60):02d}:{sec % 60:05.2f}"


def download(url, dst: Path):
    """带断点续传与进度显示的下载"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    have = dst.stat().st_size if dst.exists() else 0
    req = urllib.request.Request(url, headers={"User-Agent": "meeting-asr/1.0"})
    if have:
        req.add_header("Range", f"bytes={have}-")
    try:
        resp = urllib.request.urlopen(req, timeout=60)
    except Exception as e:
        raise RuntimeError(f"下载失败: {url}\n{e}")

    total = resp.headers.get("Content-Length")
    total = int(total) + have if total else None
    mode = "ab" if have else "wb"
    done = have
    t0 = time.time()
    last = 0.0
    with open(dst, mode) as f:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            pct = done / total if total else 0
            if pct - last >= 0.1:
                last = pct
                spd = done / max(time.time() - t0, 0.01) / 1024
                log(f"  {dst.name}  {pct*100:5.1f}%  {done/1024/1024:.0f}MB  {spd:.0f}KB/s")
    return dst


def ensure_models(model_dir: Path):
    missing = [n for n in FILES if not (model_dir / n).exists()
               or (model_dir / n).stat().st_size < 1024]
    if missing:
        log(f"模型缺失 {len(missing)} 个，开始下载到 {model_dir}")
        for name in missing:
            log(f"下载 {name} ...")
            download(FILES[name], model_dir / name)
        log("模型下载完成")
    return model_dir


def to_wav(src: Path, dst: Path):
    """任意音频 -> 16kHz 单声道 16bit WAV"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    exe = None
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        exe = "ffmpeg"
    cmd = [exe, "-y", "-i", str(src), "-ac", "1", "-ar", "16000",
           "-vn", "-acodec", "pcm_s16le", str(dst)]
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="ignore")
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg 转码失败:\n{p.stderr[-1500:]}")
    dur = None
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", p.stderr)
    if m:
        h, mi, se = m.groups()
        dur = int(h) * 3600 + int(mi) * 60 + float(se)
    return dur


def read_wav(path: Path):
    import numpy as np
    with wave.open(str(path), "rb") as f:
        if f.getnchannels() != 1 or f.getsampwidth() != 2:
            raise RuntimeError("需要 16bit 单声道 WAV")
        sr = f.getframerate()
        data = f.readframes(f.getnframes())
    return sr, np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0


def main():
    ap = argparse.ArgumentParser(description="会议录音转写（CPU / SenseVoice）")
    ap.add_argument("audio", nargs="?", help="音频文件路径（mp3/wav/m4a 等）")
    ap.add_argument("-o", "--outdir", default="output", help="输出目录")
    ap.add_argument("--threads", type=int, default=0, help="线程数，默认 CPU 逻辑核数-2")
    ap.add_argument("--language", default="zh", help="zh / en / ja / ko / yue / auto")
    ap.add_argument("--model-dir", default=str(Path.home() / ".cache" / "sensevoice-onnx"))
    ap.add_argument("--check", action="store_true", help="仅检查环境与模型")
    ap.add_argument("--max-speech", type=float, default=15.0, help="单段最长秒数")
    ap.add_argument("--min-silence", type=float, default=0.3, help="判定句尾的静音时长")
    args = ap.parse_args()

    model_dir = Path(args.model_dir)
    if args.check:
        log(f"模型目录: {model_dir}")
        ensure_models(model_dir)
        for n in FILES:
            p = model_dir / n
            log(f"  {n}: {p.stat().st_size/1024/1024:.1f} MB")
        log("环境就绪")
        return

    if not args.audio:
        ap.print_help()
        sys.exit(1)

    src = Path(args.audio)
    if not src.exists():
        log(f"文件不存在: {src}")
        sys.exit(1)

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    threads = args.threads or max(1, (os.cpu_count() or 4) - 2)

    t_all = time.time()
    wav = outdir / "_audio_16k.wav"
    log(f"转码 {src.name}")
    t0 = time.time()
    declared = to_wav(src, wav)
    log(f"转码完成 {human(time.time() - t0)}")

    import numpy as np
    import sherpa_onnx

    sr, samples = read_wav(wav)
    duration = len(samples) / sr
    log(f"采样率 {sr}Hz 时长 {human(duration)} 线程 {threads}")

    ensure_models(model_dir)

    t0 = time.time()
    recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(model_dir / "model.int8.onnx"),
        tokens=str(model_dir / "tokens.txt"),
        num_threads=threads,
        use_itn=True,
        language=args.language,
        debug=False,
    )
    log(f"模型加载 {human(time.time() - t0)}")

    cfg = sherpa_onnx.VadModelConfig()
    cfg.silero_vad.model = str(model_dir / "silero_vad.onnx")
    cfg.silero_vad.threshold = 0.5
    cfg.silero_vad.min_silence_duration = args.min_silence
    cfg.silero_vad.min_speech_duration = 0.25
    cfg.silero_vad.max_speech_duration = args.max_speech
    cfg.sample_rate = sr
    cfg.num_threads = 2
    vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=60)
    win = cfg.silero_vad.window_size

    log("开始识别 ...")
    t0 = time.time()
    lines, seg_count, speech = [], 0, 0
    last = 0.0

    def flush_segment(seg):
        nonlocal seg_count, speech
        arr = np.array(seg.samples, dtype=np.float32)
        if len(arr) == 0:
            return
        st = seg.start / sr
        seg_count += 1
        speech += len(arr)
        stream = recognizer.create_stream()
        stream.accept_waveform(sr, arr)
        recognizer.decode_stream(stream)
        txt = stream.result.text.strip()
        if txt:
            lines.append((st, st + len(arr) / sr, txt))

    for i in range(0, len(samples), win):
        vad.accept_waveform(samples[i:i + win])
        while not vad.empty():
            flush_segment(vad.front)
            vad.pop()
        pct = (i + win) / len(samples)
        if pct - last >= 0.1:
            last = pct
            el = time.time() - t0
            log(f"  {pct*100:5.1f}%  已用 {human(el)}  "
                f"{min(i+win, len(samples))/sr/el:.1f}x  段 {seg_count}")

    vad.flush()
    while not vad.empty():
        flush_segment(vad.front)
        vad.pop()

    infer = time.time() - t0
    log(f"识别完成 {human(infer)}")

    full = "\n".join(t for _, _, t in lines)
    stem = src.stem
    (outdir / f"{stem}.txt").write_text(full, encoding="utf-8")
    (outdir / f"{stem}.timeline.txt").write_text(
        "\n".join(f"[{ts(s)} --> {ts(e)}] {t}" for s, e, t in lines), encoding="utf-8")

    md = [f"# 转写稿：{stem}", "",
          f"- 音频时长：{human(duration)}",
          f"- 识别耗时：{human(infer)}（纯 CPU，{threads} 线程）",
          f"- 实时率：{duration/infer:.2f}×",
          f"- 语音段数：{seg_count}", ""]
    for s, _, t in lines:
        md += [f"**[{ts(s)}]** {t}", ""]
    (outdir / f"{stem}.md").write_text("\n".join(md), encoding="utf-8")

    meta = {
        "audio": src.name,
        "audio_sec": round(duration, 1),
        "audio_display": human(duration),
        "infer_sec": round(infer, 1),
        "infer_display": human(infer),
        "rtf_x": round(duration / infer, 2),
        "segments": seg_count,
        "speech_ratio": round(speech / sr / duration, 3),
        "chars": len(full),
        "threads": threads,
        "language": args.language,
        "device": "cpu",
        "model": "SenseVoiceSmall int8 (sherpa-onnx)",
        "wall_sec": round(time.time() - t_all, 1),
    }
    (outdir / "benchmark.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    log("==== 完成 ====")
    log(f"  时长 {meta['audio_display']} -> 耗时 {meta['infer_display']}  "
        f"({meta['rtf_x']}×)  共 {meta['chars']} 字")
    log(f"  输出目录: {outdir.resolve()}")
    log(f"  提示: 下一步运行 glossary_fix.py 做术语修正")


if __name__ == "__main__":
    main()
