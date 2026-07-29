#!/bin/sh
# enable_cpu_1296_opp.sh -- unlock the factory CPU max (1.296 GHz) on RK3318/RK3328 Armbian.
#
# The mainline rk3318-box.dtb ships the 1200 & 1296 MHz operating points but marks them
# status = "disabled", so the cpufreq driver only exposes 600/816/1008 MHz. The stock
# Android DTB runs 1.296 GHz at 1.35 V (vdd_arm), well within the pwm-regulator's 1.40 V max.
#
# This script enables both OPPs and sets the *factory* voltages taken from the stock DTB:
#     1200 MHz -> 1.275 V (0x137478)   1296 MHz -> 1.350 V (0x149970)
#
# Run as root on the box. A reboot is required. The original DTB is backed up as .orig.
# Recompiled with dtc. cpufreq thermal throttling (trip @ 80 C) stays intact.
set -e
DTB=/boot/dtb/rockchip/rk3318-box.dtb
[ -f "$DTB" ] || { echo "DTB not found: $DTB (adjust for your board)"; exit 1; }

cp -n "$DTB" "${DTB}.orig"
dtc -I dtb -O dts "$DTB" -o /tmp/cur.dts 2>/dev/null

python3 - "$DTB" <<'PY'
import sys
lines = open("/tmp/cur.dts").read().split("\n")
out, blk = [], None
for ln in lines:
    s = ln.strip()
    if s.startswith("opp-1200000000 {"): blk = "1200"
    elif s.startswith("opp-1296000000 {"): blk = "1296"
    elif s == "};" and blk: blk = None
    if blk == "1200" and "opp-microvolt" in s: ln = ln.replace("0x124f80", "0x137478")  # 1.275 V
    if blk == "1296" and "opp-microvolt" in s: ln = ln.replace("0x137478", "0x149970")  # 1.350 V
    if blk and s.startswith('status = "disabled"'): continue  # enable the OPP
    out.append(ln)
open("/tmp/new.dts", "w").write("\n".join(out))
PY

dtc -I dts -O dtb /tmp/new.dts -o /tmp/new.dtb   # warnings are normal for round-tripped DTBs
cp /tmp/new.dtb "$DTB"
echo "installed patched DTB (backup: ${DTB}.orig). Reboot, then:"
echo "  cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_available_frequencies  # expect 600000 816000 1008000 1200000 1296000"
echo "keep it across package updates:  apt-mark hold linux-dtb-edge-rockchip64 linux-image-edge-rockchip64"
