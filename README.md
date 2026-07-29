# RK3318 TV Box Revival

**From a bootlooping no-name Android box to a stable, overclocked Armbian machine — and the story of a failing 50-cent regulator that looked like random software bugs for days.**

> 🌐 English (this file) · [🇺🇦 Українська версія](README.uk.md)

This is the full write-up of bringing a generic **RK3318/RK3328 "N5NOVA" TV box** back to life (the chip identifies itself as `RK322H`; 4 GB DDR3, Mali-450, 58 GB eMMC, Samsung `K4B4G0446` memory) and then pushing it well past its factory limits. Every file that actually worked is included, so you can repeat this on your own box.

---

## TL;DR — results

| What | Before | After | Gain |
|------|--------|-------|------|
| **Stability** | memory-corruption panics every ~10–20 min | rock-solid | the real cause was a **failed VTT regulator (RT9045)** — replaced |
| **DDR** | 333 MHz | **666 / 800 MHz** | memory bandwidth **~2×** (MCBLOCK 1371 → 3028 MiB/s) |
| **CPU** | capped at 1008 MHz | **1296 MHz** (factory max) | **+29 %** CPU performance |
| **RAM bandwidth, both applied** | MCBLOCK 1371 MiB/s | **4360 MiB/s** | **3.2×** (DDR 800 + CPU 1296) |

Both overclocks stay within factory limits: the DDR blob and the CPU voltages come from the
vendor's own firmware. Nothing here is overvolted beyond what the box already shipped with.

---

## The hardware

| | |
|---|---|
| SoC | Rockchip RK3318/RK3328, quad Cortex-A53, Mali-450 MP2 |
| RAM | 4 GB DDR3, **32-bit bus, single rank**, Samsung `K4B4G0446` (DDR3-1600 rated) |
| eMMC | Samsung 58.2 GiB |
| DDR VTT | **Richtek RT9045** termination regulator ← the culprit in this story |
| Wi-Fi/BT | **AP6330** (Broadcom BCM4330), 2.4 GHz, `brcmfmac` |
| Debug UART | ttyS2 @ **1500000** baud |

---

## The journey

### 1. Getting back in: tooling
The box was stuck in a DDR/Boot1 bootloop, so the first job was talking to the BootROM.
`rkdeveloptool` needed two fixes to build on macOS: a VLA that trips `-Werror` in `main.cpp`,
and `CMD_TIMEOUT` in `RKComm.h`, which defaults to `0` — meaning a failed transfer hangs forever.

One macOS quirk cost hours: libusb will not deliver the Maskrom control transfer unless the
USB-OTG cable is **plugged in after** the board is already in Maskrom. Once we knew that,
`rkdeveloptool db` worked every time.

### 2. Backups first
Before writing anything, we took a **full backup**. The stock Android allowed enough access
(`ro.debuggable=1`) to run `adb root` and `dd` every partition, so we archived the loader area,
u-boot, trust and the stock device trees (`dtb/stock-android-boot_kernel.dts`). Those stock
device trees later turned out to be the key to the CPU overclock.

### 3. Armbian on eMMC, and picking a kernel
Armbian went onto eMMC with Paolo Sabatino's RK3318 multitool. The kernel branch made a
huge difference:
* **6.3.13** — floods the log with `[CRTC] vblank wait timed out`, broken VOP, ~7 fps.
* **6.18-current** — **panics while idle** (`Attempted to kill the idle task`).
* **7.1-edge** — fixes both. Use this one, and `apt-mark hold` it.

### 4. The instability that would not go away 🐛
Then the real trouble started: **random memory corruption**. Nonsense pointers,
stack-protector panics, Oopses in completely unrelated subsystems (nftables, dbus, thermal,
cpuidle…), each crash in a new place. That pattern points at faulty hardware, not a driver bug.

We worked through a long list of **wrong theories**:
* Bad RAM chips? No — U-Boot pattern tests with CRC came back 100 % clean.
* CPU DVFS too aggressive? Capping the frequency helped a little.
* CPU deep idle? `cpuidle.off=1` cut the crash rate — a clue, but not the cure.

The useful clue was this: it crashed **with no HDMI attached and held up better with HDMI**,
and it always died after a stretch of load. `memtester` would pass cleanly inside its own
locked region while the *kernel* was being corrupted around it. Something was giving way
under memory-bus traffic and heat.

### 5. The breakthrough: a failed VTT regulator (RT9045) 🎯
Next to the DRAM sits an **RT9045**, the DDR **termination regulator**. Its only job is to
hold **VTT = VDDQ/2 ≈ 0.75 V**. Measuring it on a running board told the whole story:

| Pin | Should be | Measured | |
|-----|-----------|----------|---|
| VIN (VDDQ) | 1.5 V | 1.53 V | ✅ fine |
| REFIN | VDDQ/2 ≈ 0.77 V | 0.770 V | ✅ reference is correct |
| **VTT output** | **steady 0.75 V** | **0.49–0.6 V, drifting — and 0 V at the moment of every crash** | ❌ **output stage failing** |

The reference voltage was spot on, but the output stage could not hold it, and it **dropped
to 0 V exactly when the kernel panicked**, while VDDQ stayed at 1.55 V. The DRAM never lost
power — it lost *termination*, and that corrupts the bus as soon as there is traffic on it.
The regulator also ran hot, which explains the "dies after about 15 minutes" behaviour: it
was overheating and shutting down.

**Replacing the RT9045 fixed all of it.** Days of "software" instability came down to one
failing regulator. With the hardware healthy, the box was finally stable — and only then was
DDR overclocking worth trying.

> Takeaway: when memory corruption shows up in a *different* subsystem every time and the
> backtrace is nonsense, measure the DRAM supply and termination rails before you keep
> blaming the kernel.

### 6. DDR overclock: 333 → 666 / 800 MHz
The vendor ran the memory at a very conservative **333 MHz**, even though the chips are
DDR3-1600 (800 MHz) parts.

The frequency lives in the **TPL (the DDR init blob)** inside the idbloader, stored as six
little-endian uint16 values holding the clock in MHz (`333 = 4D 01`, `666 = 9A 02`,
`800 = 20 03`).

Two approaches that **failed**, and why they are worth knowing:
1. The generic **rkbin `rk3328_ddr_v1.22`** blob **cannot train the memory above 333 MHz**
   on this board (`rd addr … 0xFFFFFFFF … ERR`). Use the blob your board shipped with.
2. **Building a new idbloader from parts** (`mkimage` plus the existing SPL) trains the
   memory fine (`OUT` on the UART), but the **SPL never starts** and the board hangs. The
   header and the handoff to the SPL have to stay byte-for-byte identical.

What **does** work: take the board's *own working* idbloader and change **only the six
frequency bytes** (offset `0x4c48` on ours), leaving the SPL, the header and all sizes alone.
That is what [`scripts/build_ddr_idbloader.py`](scripts/build_ddr_idbloader.py) does. This
board's own blob is **v1.16** (`DDR version 1.16 20190713`).

Results (mbw, MiB/s, with the CPU still at 1008 MHz):

| | 333 | 666 | 800 |
|--|-----|-----|-----|
| MEMCPY | 624 | 1224 | 1228 |
| MCBLOCK | 1371 | 3028 | 3317 |

**666 MHz doubles the bandwidth.** Going from 666 to 800 changes almost nothing, because the
single-channel 32-bit controller and the CPU become the limit. So 666 MHz is the sensible
choice, while 800 MHz is the memory's rated maximum and also runs fine. Ready-made loaders
for every step are in [`loaders/`](loaders/).

### 7. CPU back to its factory maximum: 1.296 GHz
The cpufreq driver only offered **600/816/1008 MHz**, yet the stock Android device tree runs
this chip at up to **1.296 GHz @ 1.35 V**. It turned out the mainline `rk3318-box.dtb`
*already contains* the 1200 and 1296 MHz operating points — they are just marked
`status = "disabled"`.

The fix ([`scripts/enable_cpu_1296_opp.sh`](scripts/enable_cpu_1296_opp.sh),
[`dtb/cpu-opp-1296.diff`](dtb/cpu-opp-1296.diff)) enables both entries and sets the **factory
voltages** taken from the stock device tree: 1.275 V for 1200 MHz, 1.35 V for 1296 MHz. The
`vdd_arm` PWM regulator (1.40 V max) follows along correctly — we measured **1.3505 V** under
load. The result: all four cores at 1.296 GHz, **+29 %** in `sysbench cpu` (782 → 1010
events/s), 66 °C under full load (thermal throttling starts at 80 °C).

### 8. Tidying up
With the RT9045 replaced, the `cpuidle.off=1` workaround was no longer needed, so **deep
sleep is back on**. The CPU governor is **ondemand** (goes up to 1.296 GHz under load, drops
back when idle); the GPU stays on **performance**, since the weak Mali-450 needs all the
help it can get.

### 9. Graphics and video acceleration — what actually works
| Capability | Status |
|------------|--------|
| 3D / OpenGL ES | ✅ hardware (lima / Mali-450, GLES 2.0) — a weak, old GPU, but it works |
| 2D desktop | ⚠️ modesetting + glamor on lima; the Mali-450 can't keep up, so heavy desktops still lean on the CPU. The RGA 2D engine exists in silicon, but Xorg doesn't use it |
| Hardware video **decoding** | ✅ present and driven: `rkvdec` (H.264 / HEVC / VP9) and `hantro` (VP8 / MPEG-2), exposed as V4L2 stateless decoders |
| Video decoding **in the browser** | ❌ Chromium on regular ARM Linux doesn't talk to V4L2 stateless decoders, so browser video is decoded on the CPU |
| Hardware video **encoding** | ❌ the mainline driver exposes no encoder device |

In short: hardware decoding is real, but you get it through a **media player** — GStreamer
(`v4l2slh264dec` / `v4l2slvp9dec`), `mpv --hwdec=drm`, or **Kodi** — not through the browser.
See [PINE64's Mainline Hardware Decoding](https://wiki.pine64.org/wiki/Mainline_Hardware_Decoding).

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
We deliberately **left out** the things that failed — the from-scratch idbloaders that hang,
the v1.22 blob that won't train above 333 MHz, the db-test loaders. They survive only as
lessons in the text above.

## 📚 More documentation
* [`docs/hardware-and-android.md`](docs/hardware-and-android.md) — what this board actually is
  (N5NOVA / `RK322H`), the full hardware table, the stock-Android story, how the backup was
  taken over `adb root`, and the stock partition map.
* [`docs/notes-and-gotchas.md`](docs/notes-and-gotchas.md) — the details that cost us hours:
  building `rkdeveloptool` on macOS, the Maskrom USB quirk, flashing traps, DDR-overclock
  pitfalls, and the full story of blaming software for days when it was a dying regulator.

## Credits and references
* **[hexdump0815/u-boot-misc](https://github.com/hexdump0815/u-boot-misc)** — the RK3328 DDR blobs and the original 666 MHz frequency-patch idea.
* **[rockchip-linux/rkbin](https://github.com/rockchip-linux/rkbin)** — Rockchip's DDR and loader binaries.
* **Paolo Sabatino** — the RK3318 multitool used to install Armbian.
* **[Armbian](https://www.armbian.com/)** — the OS and the 7.1-edge kernel.
* **[PINE64: Mainline Hardware Decoding](https://wiki.pine64.org/wiki/Mainline_Hardware_Decoding)** — the reality check on video decoding.

## ⚠️ Disclaimer
Overclocking the DDR or CPU and rewriting the bootloader can corrupt your data or leave the
device unbootable. Everything here is provided as-is, with no warranty. Keep
`loaders/orig_333_idbloader.img` and `loaders/loader_full_16M_backup.img` around for
recovery, and don't flash frequencies beyond what your RAM and SoC are rated for. These
files were built for one specific board revision — check them against your own hardware.
