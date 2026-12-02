#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
术语修正：用维护好的 CSV 替换表修正转写稿中的专有名词错认。

用法:
    python glossary_fix.py 转写稿.txt
    python glossary_fix.py 转写稿.txt -g glossary.csv -o output
    python glossary_fix.py 转写稿.txt --dump-misses

CSV 格式（首行表头，允许 # 注释行）:
    wrong,right,note
    起名资本,启明资本,公司名
    齐鸣资本,启明资本,公司名

输出:
    <名>.fixed.txt        修正后的正文
    glossary_report.md    每条规则的命中次数
"""
import argparse
import csv
import sys
from pathlib import Path


def load_glossary(path: Path):
    rules = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for i, row in enumerate(reader):
            if not row or not row[0].strip() or row[0].startswith("#"):
                continue
            if i == 0 and row[0].strip().lower() in ("wrong", "错误", "错词"):
                continue
            wrong = row[0].strip()
            right = row[1].strip() if len(row) > 1 else ""
            note = row[2].strip() if len(row) > 2 else ""
            if wrong:
                rules.append((wrong, right, note))
    # 长词优先，避免「启明」先被替换导致「启明资本」规则失效
    rules.sort(key=lambda r: len(r[0]), reverse=True)
    return rules


def main():
    ap = argparse.ArgumentParser(description="术语修正")
    ap.add_argument("input", help="转写稿（txt 或 md）")
    ap.add_argument("-g", "--glossary", default="glossary.csv", help="替换表 CSV")
    ap.add_argument("-o", "--outdir", default=None, help="输出目录，默认与输入同目录")
    args = ap.parse_args()

    src = Path(args.input)
    if not src.exists():
        print(f"找不到文件: {src}")
        sys.exit(1)

    gl = Path(args.glossary)
    if not gl.exists():
        print(f"找不到替换表: {gl}")
        print("可从 assets/glossary.example.csv 复制一份开始维护")
        sys.exit(1)

    rules = load_glossary(gl)
    text = src.read_text(encoding="utf-8")

    counts = []
    out = text
    for wrong, right, note in rules:
        n = out.count(wrong)
        if n:
            out = out.replace(wrong, right)
        counts.append((wrong, right, n, note))

    outdir = Path(args.outdir) if args.outdir else src.parent
    outdir.mkdir(parents=True, exist_ok=True)
    dst = outdir / (src.stem + ".fixed.txt")
    dst.write_text(out, encoding="utf-8")

    total = sum(c[2] for c in counts)
    report = ["# 术语修正报告", "",
              f"- 源文件：{src.name}",
              f"- 替换表：{gl.name}（{len(rules)} 条规则）",
              f"- 命中总数：{total} 处", "",
              "| 错词 | 改为 | 命中 | 备注 |", "|---|---|---|---|"]
    for wrong, right, n, note in counts:
        mark = f"**{n}**" if n else "0"
        report.append(f"| {wrong} | {right} | {mark} | {note} |")

    miss = [c for c in counts if c[2] == 0]
    if miss:
        report += ["", f"未命中的规则 {len(miss)} 条（可考虑清理）：",
                   "、".join(c[0] for c in miss)]

    (outdir / "glossary_report.md").write_text("\n".join(report), encoding="utf-8")

    print(f"完成：{total} 处替换，输出 {dst}")
    print(f"报告：{outdir / 'glossary_report.md'}")
    if total == 0:
        print("提示：没有任何规则命中，可能是替换表不匹配这份稿件，或稿件不含这些错词。")


if __name__ == "__main__":
    main()
