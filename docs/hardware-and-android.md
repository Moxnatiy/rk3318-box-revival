# Hardware & stock Android reference

*(English first, Ukrainian below — [Українською ↓](#залізо-та-стоковий-android-довідка))*

## The box: "N5NOVA"

A generic Chinese Android TV box sold as **N5NOVA**. Like most "RK3318" boxes it is
really an **RK3328-class die** — the BootROM reports itself as **`RK322H`, `ChipType 0x11`**.
Mainline Linux drives it as a generic `rk3318-box` (closest vendor DT:
`rk3328-box-liantong-avb`; compatible fallback `rk3318-evb`).

| Component | Detail |
|-----------|--------|
| SoC | Rockchip RK3318/RK3328 — quad Cortex-A53, Mali-450 MP2 (Utgard) |
| RAM | **4 GB DDR3**, 32-bit bus, single rank, **Samsung `K4B4G0446`** (DDR3-1600). DDR reports: `Bus Width=32 Col=11 Bank=8 Row=16 CS=1 Die Bus-Width=16 Size=4096MB ddrconfig:3` |
| DDR VTT | **Richtek RT9045** termination regulator (the failure point — see main README §5) |
| eMMC | Samsung **58.2 GiB** (59640 MB) → `/dev/mmcblk2` |
| GPU | Mali-450 MP2 → `lima` (GLES 2.0) |
| VPU | `rkvdec` (H.264/HEVC/VP9) + `hantro` (VP8/MPEG-2); `RGA` 2D engine; `IEP` |
| Wi-Fi/BT | Broadcom (`brcmfmac`), AP6255-class module, 2.4 GHz |
| Ethernet | integrated PHY (`rk_gmac`) |
| Debug UART | ttyS2, pads on the PCB, **1500000 baud** |

## Stock Android — what was on it

The box shipped with Android on **vendor U-Boot 2017.09**. It ran stock Android for only a
couple of short boots before we reflashed — so, in hindsight, **stock stability was never
really proven**. That matters: the failing RT9045 was almost certainly already degrading,
but Android's conservative 333 MHz DDR / low clocks stressed it far less than a Linux
desktop under load, so it *looked* fine.

**The stock firmware was rootable enough to back everything up without desoldering:**
`su` denied a shell, but the build had `ro.debuggable=1` and `ro.adb.secure=0`, so:

```sh
rkdeveloptool rd                 # reset the box back into Android
adb root                         # full root (thanks to ro.debuggable)
adb exec-out "dd if=/dev/block/by-name/uboot"  > uboot.img
adb exec-out "dd if=/dev/block/by-name/trust"  > trust.img
# ...repeat per partition
```

Why not read it over Maskrom? The Maskrom `db`+`rl` path on macOS only returns the **first
16 MB** (0xCC padding beyond); a full read needs true Loader mode (PID `0x330c`) which never
completes over macOS USB. **adb-root was the reliable full-backup route.**
`/sys/firmware/fdt` gives the live runtime device tree.

### Stock partition map (GPT, LBA sectors)
| Partition | Start (sector) |
|-----------|----------------|
| uboot | 16384 |
| trust | 24576 |
| misc | 32768 |
| baseparameter | 40960 |
| resource | 43008 |
| kernel | 75776 |
| dtb | 141312 |
| dtbo | 149504 |
| boot | 192512 |

**Nuance:** the `dtb` and `resource` partitions are **empty** — this vendor's U-Boot loads
the FDT from inside the Android `boot` image (embedded dtb), not from the `dtb` partition.
The pristine stock device tree we extracted is in [`../dtb/stock-android-boot_kernel.dts`](../dtb/stock-android-boot_kernel.dts);
it is where the **factory CPU OPP table (up to 1.296 GHz @ 1.35 V)** came from.

---

<a name="залізо-та-стоковий-android-довідка"></a>
# Залізо та стоковий Android (довідка)

## Приставка: «N5NOVA»

Типова китайська Android-приставка під маркою **N5NOVA**. Як і більшість «RK3318»-боксів,
насправді це **кристал класу RK3328** — BootROM рапортує себе як **`RK322H`, `ChipType 0x11`**.
Mainline Linux працює з нею як із загальним `rk3318-box` (найближчий вендорний DT —
`rk3328-box-liantong-avb`; сумісний фолбек `rk3318-evb`).

| Компонент | Деталі |
|-----------|--------|
| SoC | Rockchip RK3318/RK3328 — quad Cortex-A53, Mali-450 MP2 |
| RAM | **4 ГБ DDR3**, 32-бітна шина, single rank, **Samsung `K4B4G0446`** (DDR3-1600) |
| DDR VTT | **Richtek RT9045** — регулятор термінації (точка відмови, див. README §5) |
| eMMC | Samsung **58.2 ГіБ** → `/dev/mmcblk2` |
| GPU | Mali-450 MP2 → `lima` (GLES 2.0) |
| VPU | `rkvdec` (H.264/HEVC/VP9) + `hantro` (VP8/MPEG-2); `RGA` 2D; `IEP` |
| Wi-Fi/BT | Broadcom (`brcmfmac`), модуль класу AP6255, 2.4 ГГц |
| Ethernet | інтегрований PHY (`rk_gmac`) |
| Debug UART | ttyS2, площадки на платі, **1500000 бод** |

## Стоковий Android — що там було

Приставка йшла з Android на **вендорному U-Boot 2017.09**. Стоковий Android відпрацював лише
кілька коротких завантажень до перепрошивки — тож, оглядаючись, **стабільність стоку так і не
була доведена**. Це важливо: несправний RT9045 майже напевно вже деградував, але консервативні
333 МГц DDR / низькі частоти Android навантажували його значно менше за десктоп Linux, тому все
*виглядало* нормально.

**Стокова прошивка була достатньо відкритою, щоб зняти повний бекап без випоювання eMMC:**
`su` не давав shell, але збірка мала `ro.debuggable=1` і `ro.adb.secure=0`, тож:

```sh
rkdeveloptool rd                 # повернути бокс в Android
adb root                         # повний root (завдяки ro.debuggable)
adb exec-out "dd if=/dev/block/by-name/uboot" > uboot.img   # і так по кожному розділу
```

Чому не читати через Maskrom? Шлях Maskrom `db`+`rl` на macOS повертає лише **перші 16 МБ**
(далі 0xCC); повне читання потребує справжнього Loader-режиму (PID `0x330c`), який на macOS-USB
не завершується. **adb-root був надійним способом повного бекапу.** `/sys/firmware/fdt` дає
живий runtime device tree.

**Нюанс:** розділи `dtb` і `resource` — **порожні**: вендорний U-Boot вантажить FDT із самого
Android-образу `boot` (вбудований dtb), а не з розділу `dtb`. Витягнутий стоковий device tree —
[`../dtb/stock-android-boot_kernel.dts`](../dtb/stock-android-boot_kernel.dts); саме звідти взято
**заводську таблицю OPP процесора (до 1.296 ГГц @ 1.35 В)**.
