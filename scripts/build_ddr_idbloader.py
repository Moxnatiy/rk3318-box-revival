#!/usr/bin/env python3
"""
build_ddr_idbloader.py  --  Retune the DDR frequency of a WORKING Rockchip idbloader.

Why this approach:
  The DDR init blob (TPL) inside a Rockchip idbloader stores its target frequency as
  SIX consecutive little-endian uint16 values = the frequency in MHz
  (ddr2/lpddr2/ddr3/lpddr3/ddr4/lpddr4). e.g. 333 -> 0x014D (bytes 4D 01),
  666 -> 0x029A (9A 02), 800 -> 0x0320 (20 03).

  Building an idbloader from scratch (mkimage + a foreign SPL) FAILS on RK3318/RK3328:
  the DDR trains ("OUT" on UART) but the SPL never starts. The reliable method is to take
  the *exact working* idbloader from your board and change ONLY those 6 bytes, leaving the
  SPL, header and sizes untouched. That is what this script does.

Usage:
  ./build_ddr_idbloader.py <working_idbloader.img> <target_mhz> [-o out.img] [--offset 0xNNNN]

  If --offset is omitted the script auto-detects the frequency field (a run of 6 equal
  LE-uint16 whose value is a plausible DDR clock in 200..1200 MHz).

  Then flash <out.img> to eMMC sector 64 (see scripts/FLASHING.md).

DISCLAIMER: overclocking DDR can corrupt data or prevent boot. Keep the original
idbloader for recovery. Frequencies above the RAM chip's rating are unsupported.
"""
import sys, struct, argparse

def find_freq_field(data):
    """Return offset of a run of 6 equal LE-uint16 in the DDR-clock range."""
    best = None
    for off in range(0, len(data) - 12):
        v = struct.unpack_from("<H", data, off)[0]
        if not (200 <= v <= 1200):
            continue
        if all(struct.unpack_from("<H", data, off + 2 * k)[0] == v for k in range(6)):
            # prefer the first plausible hit
            best = (off, v)
            break
    return best

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("mhz", type=int)
    ap.add_argument("-o", "--output")
    ap.add_argument("--offset", help="freq field offset, e.g. 0x4c48 (auto-detect if omitted)")
    a = ap.parse_args()

    data = bytearray(open(a.input, "rb").read())

    if a.offset:
        off = int(a.offset, 0)
        cur = struct.unpack_from("<H", data, off)[0]
    else:
        hit = find_freq_field(data)
        if not hit:
            sys.exit("ERROR: could not auto-detect DDR frequency field; pass --offset")
        off, cur = hit

    if not (200 <= a.mhz <= 1200):
        sys.exit("ERROR: refusing implausible frequency %d MHz" % a.mhz)

    val = a.mhz.to_bytes(2, "little")
    for k in range(6):
        data[off + 2 * k:off + 2 * k + 2] = val

    out = a.output or ("idbREAL_ddr%d.img" % a.mhz)
    open(out, "wb").write(data)
    print("freq field @ 0x%04x : %d MHz -> %d MHz" % (off, cur, a.mhz))
    print("wrote %s (%d bytes)" % (out, len(data)))
    print("flash: rkdeveloptool db MiniLoaderAll.bin && rkdeveloptool wl 64 %s && rkdeveloptool rd" % out)

if __name__ == "__main__":
    main()
