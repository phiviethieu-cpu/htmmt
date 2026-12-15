#!/usr/bin/env python3
"""Demo bufferbloat: ping qua chặng WAN 1 Mbps khi đang có tải, hàng đợi FIFO so với fq_codel.

Edge Node h2 tải xuống từ Cloud bằng iperf3 (hai luồng TCP) trên cổng 5000, cổng duy nhất
firewall cho qua; iperf3 server chỉ phục vụ một client mỗi lúc. Trong lúc đó h1 ping Cloud.
In cấu hình hàng đợi thật trên r1-eth1 và 10 dòng ping cho mỗi chế độ. Offload tắt như khi đo
(run_experiments.run_one) để hàng đợi chứa gói cỡ MTU chứ không phải gói GSO 64 KB.

  sudo python3 tools/demo_aqm.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "code"))
from mininet.log import setLogLevel  # noqa: E402

from topo import make_net, tune  # noqa: E402

BW, DELAY = 1, 20


def main():
    os.system("modprobe -a sch_fq_codel")
    setLogLevel("critical")
    for qdisc in ("fifo", "fq_codel"):
        net = make_net(n=2, bw_wan=BW, wan_delay=f"{DELAY}ms")
        net.start()
        tune(net, BW, DELAY, qdisc=qdisc)
        for node in net.hosts + net.switches:
            for intf in node.intfList():
                if intf.name != "lo":
                    node.cmd(f"ethtool -K {intf.name} tso off gso off gro off")
        h1, h2, cloud, r1 = net.get("h1", "h2", "cloud", "r1")
        # Bỏ dòng HTB, cắt phần tham số phụ của fq_codel cho gọn
        qs = [line.split(" memory_limit")[0].replace(" flows 1024 quantum 1514", "")
              for line in r1.cmd("tc qdisc show dev r1-eth1").strip().splitlines() if "htb" not in line]
        print(f"=== Hàng đợi {qdisc.upper()}, WAN {BW} Mbps ===")
        print("r1# tc qdisc show dev r1-eth1")
        print("\n".join(qs))
        cloud.cmd("iperf3 -s -p 5000 -D")
        time.sleep(1)
        h2.cmd("iperf3 -c 10.0.2.200 -p 5000 -P 2 -t 30 -R > /dev/null &")
        time.sleep(6)                     # chờ hàng đợi đầy
        print("h1# ping -c 10 -i 0.5 10.0.2.200   (h2 đang tải xuống)")
        out = h1.cmd("ping -c 10 -i 0.5 10.0.2.200").strip().splitlines()
        print("\n".join(line for line in out if "time=" in line or "rtt" in line or "transmitted" in line))
        print()
        for h in (h2, cloud):
            h.cmd("pkill iperf3")
        net.stop()


if __name__ == "__main__":
    main()
