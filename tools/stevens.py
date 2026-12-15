#!/usr/bin/env python3
"""Biểu đồ Stevens (số thứ tự TCP theo thời gian) đầu một vòng FL, đọc từ pcap của nhóm A.

Lấy luồng cloud -> h1 (chiều tải xuống, cổng nguồn 5000) trong <tag>_srv.pcap. Mỗi vòng bắt
đầu sau khoảng nghỉ huấn luyện, nên điểm bắt đầu vòng là gói dữ liệu đầu tiên sau một khoảng
lặng dài hơn GAP. Ghi data/ext_a_stevens_<tag>.csv (thời gian ms, số gói đã gửi) và in số gói
trong từng RTT để so với chuỗi 10, 20, 40... của slow start.

  FL_RES=/root/flext python3 tools/stevens.py A_d50_ssai1 A_d50_ssai0 --rtt 104 --round 2
"""
import argparse
import csv
import os
import struct

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.environ.get("FL_RES", os.path.join(HERE, "..", "results"))
OUT = os.path.join(HERE, "..", "data")
MSS = 1448
GAP = 0.5          # giây: khoảng nghỉ huấn luyện 1 s tách hai vòng
CLOUD, H1 = bytes([10, 0, 2, 200]), bytes([10, 0, 1, 1])


def segments(path):
    """(thời gian s, seq, độ dài payload) của các đoạn dữ liệu cloud:5000 -> h1."""
    out = []
    with open(path, "rb") as f:
        magic = f.read(24)[:4]
        endian = "<" if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
        nano = magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d")
        rec = struct.Struct(endian + "IIII")
        while hdr := f.read(16):
            sec, frac, incl, _ = rec.unpack(hdr)
            d = f.read(incl)
            if len(d) < 54 or d[12:14] != b"\x08\x00" or d[23] != 6:
                continue
            if d[26:30] != CLOUD or d[30:34] != H1:
                continue
            ihl = (d[14] & 0x0F) * 4
            total = struct.unpack("!H", d[16:18])[0]
            t = 14 + ihl
            sport, _, seq = struct.unpack("!HHI", d[t:t + 8])
            plen = total - ihl - (d[t + 12] >> 4) * 4
            if sport == 5000 and plen > 0:
                out.append((sec + frac / (1e9 if nano else 1e6), seq, plen))
    return out


def round_start(segs, k):
    """Chỉ số đoạn trọng số đầu tiên của vòng k (1 = vòng đầu của lần chạy).

    Sau khoảng nghỉ, server gửi ACK 20 byte kết thúc vòng trước, đánh giá mô hình rồi mới gửi
    header GLOBAL 20 byte và trọng số; mốc thời gian là đoạn cỡ MSS đầu tiên.
    """
    starts = [0] + [i for i in range(1, len(segs)) if segs[i][0] - segs[i - 1][0] > GAP]
    i = starts[k - 1]
    while segs[i][2] < MSS // 2:
        i += 1
    return i


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tags", nargs="+")
    ap.add_argument("--rtt", type=float, required=True, help="RTT cơ sở (ms) để chia loạt gói")
    ap.add_argument("--round", type=int, default=2)
    ap.add_argument("--window", type=float, default=700, help="độ dài cửa sổ vẽ (ms)")
    a = ap.parse_args()
    for tag in a.tags:
        segs = segments(os.path.join(RES, f"{tag}_srv.pcap"))
        i0 = round_start(segs, a.round)
        t0, s0 = segs[i0][0], segs[i0][1]
        rows, bursts = [], {}
        for t, seq, plen in segs[i0:]:
            ms = (t - t0) * 1000
            if ms > a.window:
                break
            rows.append({"t_ms": f"{ms:.2f}", "pkt": f"{((seq - s0) % 2 ** 32 + plen) / MSS:.1f}"})
            bursts[int(ms // a.rtt)] = bursts.get(int(ms // a.rtt), 0) + 1
        with open(os.path.join(OUT, f"ext_a_stevens_{tag}.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["t_ms", "pkt"])
            w.writeheader()
            w.writerows(rows)
        print(f"{tag}: gói trong từng RTT đầu vòng {a.round}:",
              [bursts.get(k, 0) for k in range(int(a.window // a.rtt) + 1)])


if __name__ == "__main__":
    main()
