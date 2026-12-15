#!/usr/bin/env python3
"""Topo Edge-Cloud cho thí nghiệm FL.

  Mạng biên 10.0.1.0/24                                   Mạng cloud 10.0.2.0/24
  h1..hN --(100M,1ms)-- s1 --(100M,1ms)-- agg (Edge Aggregator, 10.0.1.100)
                         |
                         +--(100M)-- r1 --(BW_WAN, DELAY, LOSS)-- s2 --(100M,1ms)-- cloud (10.0.2.200)
                              Edge Gateway: router + firewall iptables
                              r1-eth0 10.0.1.254, r1-eth1 10.0.2.254

Chạy thử tương tác:  sudo python3 topo.py --n 4 --bw-wan 10 --delay 50ms --loss 1
Chặng WAN là chặng biên-cloud: BW_WAN (Mbps), DELAY (một chiều) và LOSS (% mỗi chiều)
được netem/HTB áp lên cả hai đầu link r1-s2.
"""
import argparse
import math

from mininet.cli import CLI
from mininet.link import TCLink
from mininet.log import setLogLevel
from mininet.net import Mininet
from mininet.node import Node, OVSBridge
from mininet.topo import Topo

FL_PORT = 5000


class LinuxRouter(Node):
    """Host Linux bật chuyển tiếp IP, có firewall iptables kiểu stateful."""

    def config(self, **params):
        super().config(**params)
        self.cmd("sysctl -w net.ipv4.ip_forward=1")
        # Firewall: mặc định chặn mọi gói đi xuyên router
        self.cmd("iptables -P FORWARD DROP")
        self.cmd("iptables -A FORWARD -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT")
        # Chỉ cho Edge Node mở kết nối FLSync tới Cloud Server, và cho ping để đo RTT
        self.cmd(f"iptables -A FORWARD -s 10.0.1.0/24 -d 10.0.2.200 -p tcp --dport {FL_PORT} "
                 "-m conntrack --ctstate NEW -j ACCEPT")
        self.cmd("iptables -A FORWARD -p icmp --icmp-type echo-request -j ACCEPT")

    def terminate(self):
        self.cmd("sysctl -w net.ipv4.ip_forward=0")
        super().terminate()


class EdgeCloudTopo(Topo):
    def build(self, n=6, bw_wan=100, wan_delay="20ms", loss=0, queue=200):
        s1 = self.addSwitch("s1")   # Edge Switch
        s2 = self.addSwitch("s2")   # switch phía cloud
        r1 = self.addNode("r1", cls=LinuxRouter, ip="10.0.1.254/24")
        gw_edge, gw_cloud = "via 10.0.1.254", "via 10.0.2.254"
        for i in range(1, n + 1):
            h = self.addHost(f"h{i}", ip=f"10.0.1.{i}/24", defaultRoute=gw_edge)
            self.addLink(h, s1, bw=100, delay="1ms", max_queue_size=queue)
        agg = self.addHost("agg", ip="10.0.1.100/24", defaultRoute=gw_edge)
        cloud = self.addHost("cloud", ip="10.0.2.200/24", defaultRoute=gw_cloud)
        self.addLink(s1, agg, bw=100, delay="1ms", max_queue_size=queue)
        self.addLink(r1, s1, intfName1="r1-eth0", params1={"ip": "10.0.1.254/24"},
                     bw=100, max_queue_size=queue)
        self.addLink(r1, s2, intfName1="r1-eth1", params1={"ip": "10.0.2.254/24"},
                     bw=bw_wan, delay=wan_delay, loss=loss or None, max_queue_size=queue)
        self.addLink(s2, cloud, bw=100, delay="1ms", max_queue_size=queue)


def make_net(**kw):
    # OVSBridge: switch L2 học địa chỉ, không cần controller
    return Mininet(topo=EdgeCloudTopo(**kw), link=TCLink, switch=OVSBridge,
                   autoSetMacs=True)


def wan_intfs(net):
    """Hai đầu của chặng WAN r1-s2 (r1-eth1 và cổng s2 đối diện)."""
    for link in net.links:
        if {link.intf1.node.name, link.intf2.node.name} == {"r1", "s2"}:
            return [link.intf1, link.intf2]
    raise RuntimeError("không tìm thấy link r1-s2")


def tune(net, bw_wan, wan_delay_ms, loss=0, queue=200, ssai=1, cc="cubic", qdisc="fifo",
         fix_limit=True):
    """Cấu hình tầng giao vận và hàng đợi sau net.start(); mặc định giữ nguyên TCP như cũ.

    ssai      : net.ipv4.tcp_slow_start_after_idle trên mọi host (1 là mặc định của Linux)
    cc        : thuật toán điều khiển tắc nghẽn (cubic hoặc bbr); cần modprobe tcp_bbr trước
    qdisc     : "fifo" giữ hàng đợi đuôi bỏ (tail drop) của netem, "fq_codel" gắn AQM
                fq_codel làm hàng đợi con của netem ở cả hai đầu chặng WAN
    fix_limit : giới hạn netem = queue + số gói đang bị giữ để tạo trễ (xem Mục Q2 trong báo cáo),
                để hàng đợi nghẽn thực sự còn đủ `queue` gói
    Mỗi Mininet host là một network namespace riêng, nên sysctl chỉ áp cho host đó.
    """
    for h in net.hosts:
        h.cmd(f"sysctl -qw net.ipv4.tcp_slow_start_after_idle={ssai} "
              f"net.ipv4.tcp_congestion_control={cc}")
    in_flight = math.ceil(bw_wan * 1e6 * wan_delay_ms / 1000 / 8 / 1514)
    limit = 10000 if qdisc == "fq_codel" else queue + (in_flight if fix_limit else 0)
    loss_opt = f" loss {loss}%" if loss else ""
    for i in wan_intfs(net):
        i.node.cmd(f"tc qdisc change dev {i.name} parent 5:1 handle 10: netem limit {limit} "
                   f"delay {wan_delay_ms}ms{loss_opt}")
        if qdisc == "fq_codel":
            i.node.cmd(f"tc qdisc add dev {i.name} parent 10:1 handle 20: fq_codel")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--bw-wan", type=float, default=100)
    ap.add_argument("--delay", default="20ms", help="độ trễ một chiều chặng WAN")
    ap.add_argument("--loss", type=float, default=0, help="tỉ lệ mất gói chặng WAN, %%")
    ap.add_argument("--no-ssai", action="store_true", help="tắt tcp_slow_start_after_idle")
    ap.add_argument("--cc", default="cubic", choices=["cubic", "bbr"])
    ap.add_argument("--qdisc", default="fifo", choices=["fifo", "fq_codel"])
    a = ap.parse_args()
    setLogLevel("info")
    net = make_net(n=a.n, bw_wan=a.bw_wan, wan_delay=a.delay, loss=a.loss)
    net.start()
    if a.no_ssai or a.cc != "cubic" or a.qdisc != "fifo":
        tune(net, a.bw_wan, float(a.delay.rstrip("ms")), a.loss, ssai=0 if a.no_ssai else 1,
             cc=a.cc, qdisc=a.qdisc)
    CLI(net)
    net.stop()
