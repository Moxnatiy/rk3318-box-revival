# DDR init blobs (TPL)

These are Rockchip DDR initialisation blobs used as the external TPL (`ROCKCHIP_TPL`)
in the mainline U-Boot idbloader.

| File | Notes |
|------|-------|
| `rk3328_ddr_v1.16.bin` | **The blob this board actually ships** (UART prints `DDR version 1.16 20190713`). This is the one embedded in `loaders/orig_333_idbloader.img`. Trains cleanly at 333/666/800 MHz on our hardware. |
| `rk3328_ddr_333MHz_v1.15.bin` | v1.15 base, provided for reference. |
| `rk3328_ddr_333MHz_v1.15-666mhz.bin` | v1.15 pre-edited to 666 MHz — demonstrates the frequency encoding. |

## Frequency encoding
Inside the blob's parameter block there are **six consecutive little-endian uint16**
values, each equal to the target clock in **MHz** (ddr2 / lpddr2 / ddr3 / lpddr3 /
ddr4 / lpddr4). Examples: `333 = 4D 01`, `400 = 90 01`, `666 = 9A 02`, `800 = 20 03`,
`933 = A5 03`. In `rk3328_ddr_333MHz_v1.15.bin` the field is at offset `0x4408`; inside
the assembled `orig_333_idbloader.img` (v1.16 TPL) it is at `0x4c48`.

The important lesson (learned the hard way): the **generic rkbin `rk3328_ddr_*_v1.22`
blob fails DDR training above 333 MHz on this board**, while v1.15 / v1.16 train fine at
666 and 800. Use the blob your board was validated with.

## Credit
`rk3328_ddr_v1.16.bin`, `rk3328_ddr_333MHz_v1.15*.bin` come from
**[hexdump0815/u-boot-misc](https://github.com/hexdump0815/u-boot-misc)** (`misc.rk3328/`),
whose 333→666 MHz freq-hack idea is the basis of the DDR overclock here. The blobs
themselves are Rockchip binaries redistributed via
**[rockchip-linux/rkbin](https://github.com/rockchip-linux/rkbin)**.
