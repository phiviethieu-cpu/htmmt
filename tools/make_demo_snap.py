#!/usr/bin/env python3
"""Vẽ ảnh terminal từ output thật của tools/demo_aqm.py (results/ext/demo_aqm.txt).

Dùng chung khung cửa sổ, font và bảng màu với make_snaps.py nhưng không có cột số dòng.
RTT được tô theo mức: đỏ khi trên 1 s, vàng khi trên 100 ms, xanh khi còn lại.

  python tools/make_demo_snap.py      # ghi Images/ext_ping_fifo.png, Images/ext_ping_fq_codel.png
"""
import os
import re

from PIL import Image, ImageDraw

import make_snaps as M

SRC = os.path.join(M.ROOT, "results", "ext", "demo_aqm.txt")
OUT = os.path.join(M.ROOT, "Images")
PROMPT, TEXT, DIM = "#61afef", "#abb2bf", "#5c6370"
RED, YELLOW, GREEN = "#e06c75", "#e5c07b", "#98c379"


def colored(line):
    """Chia một dòng output thành các đoạn (chuỗi, màu)."""
    if line.startswith(("r1#", "h1#")):
        return [(line[:3], PROMPT), (line[3:], TEXT)]
    if m := re.search(r"time=([\d.]+) ms", line):
        rtt = float(m.group(1))
        col = RED if rtt > 1000 else YELLOW if rtt > 100 else GREEN
        return [(line[:m.start()], DIM), (m.group(0), col)]
    if "packet loss" in line:
        m = re.search(r"\d+% packet loss", line)
        col = RED if not m.group(0).startswith("0%") else GREEN
        return [(line[:m.start()], TEXT), (m.group(0), col), (line[m.end():], TEXT)]
    return [(line, TEXT)]


def render(lines, title, path):
    cols = max(len(x) for x in lines) + 2
    w = int(2 * M.MARGIN + 2 * M.PAD + cols * M.CHAR_W)
    h = 2 * M.MARGIN + M.BAR_H + 2 * M.PAD + len(lines) * M.LINE_H - (M.LINE_H - M.FONT_PX)
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    for i in range(6, 0, -1):
        g = 255 - 6 * (7 - i)
        d.rounded_rectangle([M.MARGIN - i, M.MARGIN - i + 3, w - M.MARGIN + i, h - M.MARGIN + i + 3],
                            M.RADIUS + i, fill=(g, g, g))
    d.rounded_rectangle([M.MARGIN, M.MARGIN, w - M.MARGIN, h - M.MARGIN], M.RADIUS, fill=M.BG)
    cy = M.MARGIN + M.BAR_H // 2
    for k, c in enumerate(("#ff5f56", "#ffbd2e", "#27c93f")):
        cx = M.MARGIN + M.PAD + k * 20 * M.SCALE
        r = 6 * M.SCALE
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=c)
    tw = d.textlength(title, font=M.ui_font)
    d.text(((w - tw) / 2, cy), title, font=M.ui_font, fill="#8b93a1", anchor="lm")
    y = M.MARGIN + M.BAR_H + M.PAD
    for line in lines:
        x = M.MARGIN + M.PAD
        for s, col in colored(line):
            d.text((x, y), s, font=M.font, fill=col)
            x += M.font.getlength(s)
        y += M.LINE_H
    dpi = M.canvas_width(M.FULL_COLS) / (M.PAGE_CM / 2.54)
    img.save(path, dpi=(dpi, dpi))
    print(f"wrote {os.path.relpath(path, M.ROOT)} {w}x{h}")


def main():
    blocks = open(SRC, encoding="utf-8").read().strip().split("\n\n")
    for block in blocks:
        head, *lines = block.strip().splitlines()
        qdisc = "fq_codel" if "FQ_CODEL" in head else "fifo"
        title = head.strip("= ").replace("Hàng đợi ", "Mininet: hàng đợi ")
        render(lines, title, os.path.join(OUT, f"ext_ping_{qdisc}.png"))


if __name__ == "__main__":
    main()
