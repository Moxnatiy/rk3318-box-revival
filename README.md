# RK3318 TV Box Revival

**From a bootlooping no-name Android box to a stable, overclocked Armbian machine — and the failing few-cent DDR termination regulator that spent days masquerading as random software bugs.**

> 🌐 English (this file) · [🇺🇦 Українська версія](README.uk.md)

This is the full story of resurrecting a generic **RK3318/RK3328 "N5NOVA" TV box** (chip reports `RK322H`, 4 GB DDR3, Mali-450, 58 GB eMMC, Samsung `K4B4G0446` chips) and pushing it well past its factory limits — with every working artifact attached so you can reproduce it on your own box.

---

## TL;DR — results

| What | Before | After | Gain |
|------|--------|-------|------|
| **Stability** | random memory-corruption panics every ~10–20 min | rock-solid | root cause was a **dead VTT regulator (RT9045)**, replaced |
| **DDR** | 333 MHz | **666 / 800 MHz** | memory bandwidth **~2×** (MCBLOCK 1371 → 3028 MiB/s) |
| **CPU** | capped at 1008 MHz | **1296 MHz** (factory max) | **+29 %** compute |
| **Combined RAM bandwidth** | MCBLOCK 1371 MiB/s | **4360 MiB/s** | **3.2×** (DDR 800 + CPU 1296) |

All overclocks use **factory-validated blobs and voltages** — no exotic mods, no extra over-volting beyond what the vendor firmware itself used.

---

## The hardware

| | |
|---|---|
| SoC | Rockchip RK3318/RK3328, quad Cortex-A53, Mali-450 MP2 |
| RAM | 4 GB DDR3, **32-bit bus, single rank**, Samsung `K4B4G0446` (DDR3-1600 rated) |
| eMMC | Samsung 58.2 GiB |
| DDR VTT | **Richtek RT9045** termination regulator ← the villain of this story |
| Wi-Fi/BT | AP6255 / BCM43xx |
| Debug UART | ttyS2 @ **1500000** baud |

---

## The journey

### 1. Resurrection & tooling
The box was stuck in a DDR/Boot1 bootloop. First we needed to talk to the BootROM.
`rkdeveloptool` had to be built from source on macOS with two fixes (a VLA `-Werror` in
`main.cpp`, and `CMD_TIMEOUT` in `RKComm.h` which defaults to `0` = infinite hang).

A macOS-specific gotcha cost hours: libusb won't deliver the Maskrom vendor control
transfer unless the USB-OTG cable is **re-plugged after** the board is already in Maskrom.
Once we knew that, `rkdeveloptool db` worked reliably.

### 2. Backups first
Before writing anything we pulled a **full backup** — the stock Android was rooted enough
(`ro.debuggable=1`) to `adb root` + `dd` every partition, and we archived the loader area,
u-boot, trust, and the stock DTBs (`dtb/stock-android-boot_kernel.dts`). Those stock DTBs
turned out to be the key to the CPU overclock later.

### 3. Armbian on eMMC & the kernel lottery
Armbian went onto eMMC via Paolo Sabatino's RK3318 multitool. The kernel branch mattered
enormously:
* **6.3.13** — `[CRTC] vblank wait timed out` flood, broken VOP, ~7 fps.
* **6.18-current** — kernel **panics in idle** (`Attempted to kill the idle task`).
* **7.1-edge** — fixes both. This is the one to use (`apt-mark hold` it).

### 4. The instability that wouldn't die 🐛
Then the real nightmare: **random memory corruption**. Garbage pointers, stack-protector
panics, Oopses in wildly different subsystems (nftables, dbus, thermal, cpuidle…), every
crash somewhere new — the signature of hardware memory corruption, not a software bug.

We chased a long list of **red herrings**:
* Bad RAM? No — U-Boot CRC pattern tests were 100 % clean.
* CPU DVFS too aggressive? Capping frequency helped a bit.
* CPU deep-idle? `cpuidle.off=1` reduced the crash rate — a clue, but not the cure.

The tell: it crashed **without HDMI, was steadier with HDMI**, and always after sustained
load. `memtester` would pass its own locked region while the *kernel* corrupted around it.
Something was failing under memory-bus stress and heat.

### 5. The breakthrough: a dead VTT regulator (RT9045) 🎯
Next to the DRAM sits an **RT9045**, a DDR **termination regulator**. Its only job is to
hold **VTT = VDDQ/2 ≈ 0.75 V**. Probing it live told the whole story:

| Pin | Should be | Measured | |
|-----|-----------|----------|---|
| VIN (VDDQ) | 1.5 V | 1.53 V | ✅ fine |
| REFIN | VDDQ/2 ≈ 0.77 V | 0.770 V | ✅ reference OK |
| **VTT out** | **0.75 V steady** | **0.49–0.6 V, bouncing → 0 V at the instant of every crash** | ❌ **dead output stage** |

The reference was perfect but the power stage couldn't hold it — and **collapsed to 0 V
exactly when the kernel panicked**, while VDDQ stayed at 1.55 V. The DRAM never lost power;
it lost *termination*, which corrupts the bus under load. The chip also ran hot (thermal
shutdown → the "crashes after ~15 min" pattern).

**Replacing the RT9045 fixed everything.** Every "software" instability we'd fought for
days was one failing termination regulator. With healthy hardware, the box was finally
stable — and DDR overclocking became worth attempting.

> Lesson: when memory corruption lands in a *different* subsystem every time and the
> backtrace is garbage, suspect the DRAM power/termination rails before the kernel.

### 6. DDR overclock: 333 → 666 / 800 MHz
The vendor ran DDR at a conservative **333 MHz**; the chips are DDR3-1600 (800 MHz) parts.

The DDR frequency is baked into the **TPL (DDR init blob)** inside the idbloader, encoded
as six little-endian uint16 = MHz (`333 = 4D 01`, `666 = 9A 02`, `800 = 20 03`).

Two things that **did not work**, and why they matter:
1. The generic **rkbin `rk3328_ddr_v1.22`** blob **fails DDR training above 333** on this
   board (`rd addr … 0xFFFFFFFF … ERR`). Use the blob your board shipped with.
2. **Building a fresh idbloader** (`mkimage` + a re-used SPL) makes DDR train (`OUT`) but
   the **SPL never starts** — the board hangs. The header/SPL handoff must stay byte-exact.

The method that **works**: take the board's *own working* idbloader and change **only the
6 frequency bytes** (at offset `0x4c48` here), leaving SPL, header and sizes untouched.
See [`scripts/build_ddr_idbloader.py`](scripts/build_ddr_idbloader.py). The board's native
blob is **v1.16** (`DDR version 1.16 20190713`).

Results (mbw, MiB/s, at CPU 1008):

| | 333 | 666 | 800 |
|--|-----|-----|-----|
| MEMCPY | 624 | 1224 | 1228 |
| MCBLOCK | 1371 | 3028 | 3317 |

**666 MHz doubles bandwidth**; 666 → 800 barely moves (the single-channel 32-bit controller
+ CPU become the bottleneck — a real plateau). 666 is the sweet spot; 800 is the chip's
rated ceiling and also works. Pre-built loaders for the whole ladder are in
[`loaders/`](loaders/).

### 7. CPU to factory max: 1.296 GHz
The cpufreq driver only exposed **600/816/1008 MHz**. The stock Android DTB, though, runs
up to **1.296 GHz @ 1.35 V**. It turned out the mainline `rk3318-box.dtb` *already contains*
the 1200 & 1296 MHz operating points — just marked `status = "disabled"`.

The fix ([`scripts/enable_cpu_1296_opp.sh`](scripts/enable_cpu_1296_opp.sh),
[`dtb/cpu-opp-1296.diff`](dtb/cpu-opp-1296.diff)): enable both OPPs and set the **factory
voltages** from the stock DTB (1200 → 1.275 V, 1296 → 1.35 V). The `vdd_arm` PWM regulator
(max 1.40 V) scales correctly — verified at **1.3505 V** under load. Result: all four cores
at 1.296 GHz, **+29 %** in `sysbench cpu` (782 → 1010 events/s), 66 °C under full load
(throttle trips at 80 °C).

### 8. Cleanup
With the RT9045 fixed, the `cpuidle.off=1` workaround was no longer needed and **deep sleep
was restored**. Governor set to **ondemand** (scales to 1.296 GHz under load, drops at idle)
for the CPU, **performance** for the weak GPU.

### 9. Graphics & video acceleration — what actually works
| Capability | Status |
|------------|--------|
| 3D / OpenGL ES | ✅ hardware (lima / Mali-450, GLES 2.0) — but a weak old GPU |
| 2D desktop | ⚠️ modesetting + glamor on lima; Mali-450 is too weak, so heavy desktops stay CPU-bound. The RGA 2D engine exists but Xorg doesn't use it |
| HW video **decode** | ✅ present in silicon: `rkvdec` (H.264 / HEVC / VP9) + `hantro` (VP8 / MPEG-2) as V4L2 stateless |
| **Browser** video decode | ❌ Chromium doesn't use V4L2 stateless on mainline ARM — video is CPU-decoded |
| HW video **encode** | ❌ no encoder node exposed by the mainline driver |

Bottom line: hardware decode is real, but only through a **media player** (GStreamer
`v4l2slh264dec` / `v4l2slvp9dec`, `mpv --hwdec=drm`, or **Kodi**), not the browser. See
[PINE64's Mainline Hardware Decoding](https://wiki.pine64.org/wiki/Mainline_Hardware_Decoding).

---

## Reproduce it

```sh
# --- DDR overclock (any frequency) ---
# take YOUR board's working idbloader (or loaders/orig_333_idbloader.img) and retune it:
python3 scripts/build_ddr_idbloader.py loaders/orig_333_idbloader.img 666
# enter Maskrom, then flash (see scripts/FLASHING.md):
rkdeveloptool db loaders/MiniLoaderAll.bin && rkdeveloptool wl 64 idbREAL_ddr666.img && rkdeveloptool rd

# --- CPU to 1.296 GHz (on the box, as root) ---
sudo sh scripts/enable_cpu_1296_opp.sh && reboot
```

Full flashing & recovery guide: [`scripts/FLASHING.md`](scripts/FLASHING.md).

## What's in this repo
```
loaders/      working idbloaders — orig 333 (recovery), DDR 666 & 800, MiniLoaderAll,
              full 16 MB loader backup, experimental/ ladder (400…933)
ddr-blobs/    the RK3328 DDR TPL blobs + frequency-encoding notes (credits inside)
dtb/          stock & patched rk3318-box.dtb, the CPU-OPP diff, stock Android DTS
docs/         hardware-and-android.md, notes-and-gotchas.md (detailed bilingual reference)
scripts/      build_ddr_idbloader.py, enable_cpu_1296_opp.sh, uart_bridge.py, FLASHING.md
```
Deliberately **excluded**: the approaches that didn't work (fresh-built idbloaders that hang,
the v1.22-400 blob that fails training, db-test loaders) — they live on only as lessons above.

## 📚 Deep-dive documentation
* [`docs/hardware-and-android.md`](docs/hardware-and-android.md) — full board identity
  (N5NOVA / `RK322H`), hardware table, the stock-Android story, how we backed it up over
  `adb root`, and the stock GPT partition map.
* [`docs/notes-and-gotchas.md`](docs/notes-and-gotchas.md) — every hard-won detail: macOS
  `rkdeveloptool` build/USB quirks, flashing traps, the DDR-overclock pitfalls, and the full
  "we blamed software for days but it was a dying regulator" cautionary tale.

## Credits & references
* **[hexdump0815/u-boot-misc](https://github.com/hexdump0815/u-boot-misc)** — RK3328 DDR blobs and the 666 MHz freq-hack idea.
* **[rockchip-linux/rkbin](https://github.com/rockchip-linux/rkbin)** — Rockchip DDR/loader binaries.
* **Paolo Sabatino** — the RK3318 multitool used to install Armbian.
* **[Armbian](https://www.armbian.com/)** — the OS and the 7.1-edge kernel.
* **[PINE64 Mainline Hardware Decoding](https://wiki.pine64.org/wiki/Mainline_Hardware_Decoding)** — the video-decode reality check.

## ⚠️ Disclaimer
Overclocking DDR/CPU and rewriting the bootloader can corrupt data or brick the device.
Everything here is provided as-is, with no warranty. Keep `loaders/orig_333_idbloader.img`
and `loaders/loader_full_16M_backup.img` for recovery, and never flash frequencies beyond
your RAM/SoC ratings. These artifacts were built for one specific board revision; verify
against your own hardware.
