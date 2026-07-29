#!/usr/bin/env python3
"""
uart_bridge.py -- persistent serial console for the RK3318 box @ 1.5 Mbaud.

The RK3318/RK3328 debug UART runs at 1500000 baud, which macOS `stty`/`screen` often
refuse to set. This keeps the port open, logs everything to a file, and forwards anything
you type (or write to the command FIFO) to the board -- handy for catching the DDR-init
lines (`DDR3 XXXMHz ... OUT` / `ERR`) during boot.

Usage:  ./uart_bridge.py [/dev/cu.usbserial-XXXX] [logfile]
Type into the terminal to send to the board; Ctrl-C to quit.
"""
import serial, sys, threading, time

PORT = sys.argv[1] if len(sys.argv) > 1 else "/dev/cu.usbserial-0001"
LOG  = sys.argv[2] if len(sys.argv) > 2 else "uart.log"
BAUD = 1500000

def open_port():
    while True:
        try:
            return serial.Serial(PORT, BAUD, timeout=0.1)
        except Exception:
            time.sleep(0.3)

ser = open_port()
log = open(LOG, "ab", buffering=0)
print(f">> {PORT} @ {BAUD}, logging to {LOG}. Ctrl-C to quit.", flush=True)

def reader():
    global ser
    while True:
        try:
            data = ser.read(4096)
            if data:
                sys.stdout.buffer.write(data); sys.stdout.buffer.flush()
                log.write(data)
        except OSError:
            ser = open_port()

threading.Thread(target=reader, daemon=True).start()
try:
    for line in sys.stdin:
        ser.write(line.encode())
except KeyboardInterrupt:
    pass
