# Flashing & recovery (rkdeveloptool)

All commands use `rkdeveloptool`. On macOS build it from source; the stock package
needs two fixes: in `main.cpp` make `int nSectorSize` → `const int nSectorSize` (2 spots,
VLA `-Werror`), and in `RKComm.h` set `#define CMD_TIMEOUT 20000` (0 = infinite hang).

## Entering Maskrom
Power the box off. Short the eMMC **CLK** (or D0) line to GND while applying power, then
release. The BootROM, unable to read eMMC, drops to Maskrom (USB download).

**macOS quirk:** libusb will not deliver the Maskrom vendor control-transfer unless USB is
(re)plugged **after** the device is already in Maskrom. If `db` reports
`Downloading bootloader failed!`, unplug/replug the USB-OTG cable and retry.

Confirm: `rkdeveloptool ld`  → should list `... Maskrom`.

## Flash a DDR-overclock idbloader to eMMC
`MiniLoaderAll.bin` provides a known-good 333 MHz loader so `wl` (flash write) is reliable;
the target frequency is only exercised on the next real boot.

```sh
rkdeveloptool db MiniLoaderAll.bin        # bring up a stable loader (DDR 333)
rkdeveloptool wl 64 idbREAL_ddr666.img    # write idbloader to eMMC sector 64
rkdeveloptool rd                          # reset -> boots at the new DDR frequency
```

Watch the result on UART (1.5 Mbaud) or the network:
* good  → `DDR3 666MHz ... OUT` then SPL/U-Boot/kernel, box appears on the LAN.
* fail  → `... ERR` or a reset loop after `OUT` = that frequency does not train; step down.

## Restore the original (safe 333 MHz)
```sh
rkdeveloptool db MiniLoaderAll.bin && rkdeveloptool wl 64 orig_333_idbloader.img && rkdeveloptool rd
```

## Full 16 MB loader-area restore (nuclear option)
`loader_full_16M_backup.img` is sectors 0..32768 (GPT + idbloader + u-boot.itb + trust)
of the working install. rootfs starts at sector 32768, so this never touches your data.
```sh
rkdeveloptool db MiniLoaderAll.bin && rkdeveloptool wl 0 loader_full_16M_backup.img && rkdeveloptool rd
```

## Doing it from the running system instead of Maskrom
The idbloader lives in the reserved area (sector 64), never in the rootfs, so you can also
write it from Linux on the box:
```sh
dd if=idbREAL_ddr666.img of=/dev/mmcblk2 bs=512 seek=64 conv=fsync ; sync
```
If it then fails to boot, recover via Maskrom as above.
