#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
探测本机硬件并按会议转写四档模型给出建议档位。

用法:
    python detect_hardware.py            # 人类可读报告
    python detect_hardware.py --json     # 机器可读

判定规则（详见 references/tiers.md）:
    B 档  独立显卡 且 显存 >= 6GB
    A 档  无独显 但 CPU 核心 >= 6 且 内存 >= 12GB
    C 档  其余情况（云端）
"""
import json
import os
import platform
import shutil
import subprocess
import sys


def run(cmd, timeout=15):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="ignore")
        return p.stdout.strip() if p.returncode == 0 else ""
    except Exception:
        return ""


def cpu_info():
    name = platform.processor() or ""
    cores = os.cpu_count() or 1
    if sys.platform == "win32":
        out = run(["powershell", "-NoProfile", "-Command",
                   "(Get-CimInstance Win32_Processor).Name"])
        if out:
            name = out.splitlines()[0].strip()
        c = run(["powershell", "-NoProfile", "-Command",
                 "(Get-CimInstance Win32_Processor).NumberOfCores"])
        try:
            cores = int(c.splitlines()[0].strip())
        except Exception:
            pass
    elif sys.platform == "darwin":
        name = run(["sysctl", "-n", "machdep.cpu.brand_string"]) or "Apple Silicon"
        try:
            cores = int(run(["sysctl", "-n", "hw.perflevel0.physicalcpu"]) or cores)
        except Exception:
            pass
    else:
        try:
            with open("/proc/cpuinfo", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if "model name" in line:
                        name = line.split(":", 1)[1].strip()
                        break
        except Exception:
            pass
    return {"name": name or "unknown", "physical_cores": cores,
            "logical_threads": os.cpu_count() or 1}


def mem_gb():
    if sys.platform == "win32":
        out = run(["powershell", "-NoProfile", "-Command",
                   "[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB,1)"])
        try:
            return float(out.splitlines()[0].strip())
        except Exception:
            return None
    if sys.platform == "darwin":
        try:
            return round(int(run(["sysctl", "-n", "hw.memsize"])) / 1024**3, 1)
        except Exception:
            return None
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    return round(int(line.split()[1]) / 1024**2, 1)
    except Exception:
        pass
    return None


def gpu_info():
    """返回 (型号, 显存GB, 是否独立显卡)"""
    # 1) NVIDIA
    if shutil.which("nvidia-smi") or os.path.exists(r"C:\Windows\System32\nvidia-smi.exe"):
        exe = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
        out = run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
        if out:
            line = out.splitlines()[0]
            parts = [x.strip() for x in line.split(",")]
            if len(parts) >= 2:
                try:
                    return parts[0], round(float(parts[1]) / 1024, 1), True
                except ValueError:
                    return parts[0], None, True

    if sys.platform == "win32":
        out = run(["powershell", "-NoProfile", "-Command",
                   "Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }"])
        names = [n.strip() for n in out.splitlines() if n.strip()]
        if not names:
            return None, None, False
        name = names[0]
        low = name.lower()
        discrete_kw = ("nvidia", "radeon rx", "arc a", "arc b", "geforce", "rtx", "gtx")
        integrated_kw = ("intel", "uhd", "iris", "vega", "radeon graphics", "arc(tm) graphics")
        is_discrete = any(k in low for k in discrete_kw) and not any(k in low for k in integrated_kw)
        return name, None, is_discrete

    if sys.platform == "darwin":
        out = run(["system_profiler", "SPDisplaysDataType"])
        for line in out.splitlines():
            if "Chipset Model" in line:
                return line.split(":", 1)[1].strip(), None, False
        return None, None, False

    out = run(["lspci"])
    for line in out.splitlines():
        if "VGA" in line or "3D controller" in line:
            return line.split(":", 2)[-1].strip(), None, False
    return None, None, False


def disk_free_gb(path):
    try:
        return round(shutil.disk_usage(path).free / 1024**3, 1)
    except Exception:
        return None


def decide(cpu, ram, gpu_name, vram_gb, is_discrete):
    cores = cpu["physical_cores"]
    threads = cpu["logical_threads"]

    # B 档：独显且显存够
    if is_discrete and vram_gb is not None and vram_gb >= 6:
        if vram_gb >= 12:
            sub = "B3"
            note = "可同驻 ASR + 分人 + 本地 8B 模型；精度优先可用 large-v3 fp16"
        elif vram_gb >= 8:
            sub = "B2"
            note = "turbo fp16 + 分人；本地 LLM 需串行或改云端"
        else:
            sub = "B1"
            note = "turbo int8 + 分人；显存紧张，必须串行编排"
        return "B", sub, note

    # 独显但显存未知（如 AMD/Intel 独显未报显存）
    if is_discrete and vram_gb is None:
        return "B", "B?", "检测到独立显卡但读不到显存，建议手动确认是否 ≥6GB"

    # A 档：CPU 够强
    if cores >= 6 and (ram is None or ram >= 12):
        if cores >= 12:
            return "A", "A1", "预计 14–17× 实时，1 小时会议 3.5–4.5 分钟"
        return "A", "A2", "预计 8–11× 实时，1 小时会议 5.5–7.5 分钟"
    if cores >= 4 and (ram is None or ram >= 8):
        return "A", "A3", "预计 3–5× 实时，1 小时会议 12–20 分钟，建议夜间批处理"

    return "C", "C1", "CPU 或内存不足，建议走云端方案"


def main():
    os_type = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")
    cpu = cpu_info()
    ram = mem_gb()
    gpu_name, vram, is_discrete = gpu_info()
    free = disk_free_gb(".")

    tier, sub, note = decide(cpu, ram, gpu_name, vram, is_discrete)

    result = {
        "os": os_type,
        "cpu": cpu,
        "ram_gb": ram,
        "gpu": {"name": gpu_name, "vram_gb": vram, "discrete": is_discrete},
        "disk_free_gb": free,
        "tier": tier,
        "tier_detail": sub,
        "note": note,
    }

    if "--json" in sys.argv:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print("=" * 56)
    print(" 会议转写 · 本机硬件自检")
    print("=" * 56)
    print(f" 系统      {os_type}")
    print(f" CPU       {cpu['name']}")
    print(f"            {cpu['physical_cores']} 核 / {cpu['logical_threads']} 线程")
    print(f" 内存      {ram} GB" if ram else " 内存      未知")
    if gpu_name:
        vram_s = f"{vram} GB" if vram else "显存未知"
        print(f" 显卡      {gpu_name}（{vram_s}，{'独显' if is_discrete else '集显'}）")
    else:
        print(" 显卡      未检测到")
    if free:
        print(f" 磁盘可用  {free} GB")
    print("-" * 56)
    print(f" 建议档位  {tier} 档（{sub}）")
    print(f" 说明      {note}")
    print("-" * 56)

    if tier == "A":
        print(" 下一步:")
        print("   pip install sherpa-onnx imageio-ffmpeg numpy -i https://pypi.tuna.tsinghua.edu.cn/simple")
        print(f"   python scripts/transcribe.py <音频> -o output --threads {cpu['logical_threads']}")
    elif tier == "B":
        print(" 下一步:")
        print("   pip install faster-whisper")
        print("   模型选 large-v3-turbo（6–8GB）或 large-v3（12GB+），详见 references/tiers.md")
    else:
        print(" 下一步: 参考 references/tiers.md 的 C 档，选云端平台（免费额度内成本为 0）")
    print("=" * 56)


if __name__ == "__main__":
    main()
