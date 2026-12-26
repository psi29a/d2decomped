#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fdb40 (clipboard_paste_text) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python clipboard_paste_text.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fdb40

FUN_004fdb40 takes no arguments (99 bytes, 0x4fdb40..0x4fdba3; the 0x16
paste of d2win-messages.md: it returns the clipboard's format-1 text).
Measured body:

1. IsClipboardFormatAvailable(1) gates; a zero answer returns the string at
   0x6cc837. OpenClipboard then runs with the window handle FUN_004f59a0
   reads from DAT_007c8cbc, and a zero answer returns the same string.
2. GetClipboardData(1) hands a handle in ESI; a null one skips to the end.
   GlobalLock on it then feeds _strncpy (FUN_00687330, which copies at most
   0x200 bytes and zero-fills the rest) with the buffer at 0x841b80, then
   GlobalUnlock runs; a null lock answer also skips to the end.
3. CloseClipboard always runs last and the buffer address is returned; on
   the skip paths that buffer keeps whatever it held (the oracle zeroes it).

## The oracle

The six Win32 imports have no emulator handlers, so each cell's stub slot
is answered per instance from the case: the available and open answers, the
clipboard handle, the lock answer and a planted clipboard text. _strncpy
runs for real into 0x841b80, which is read back after every run. The
observations are EAX, the buffer text and the recorded calls. Mutants
`format_gate_is_zero`, `open_call_skipped`, `empty_data_returns_error_string`,
`strncpy_count_is_0x1ff`, `unlock_call_missing` and `close_before_unlock`
plant model faults; each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FDB40
NAME = "clipboard_paste_text"
CELL_AVAILABLE = 0x6CC528        # IsClipboardFormatAvailable(1)
CELL_OPEN = 0x6CC524             # OpenClipboard(hwnd)
CELL_GET = 0x6CC454              # GetClipboardData(1)
CELL_LOCK = 0x6CC368             # GlobalLock(handle)
CELL_UNLOCK = 0x6CC364           # GlobalUnlock(handle)
CELL_CLOSE = 0x6CC51C            # CloseClipboard()
BUFFER_WORD = 0x841B80           # the static destination and every answer's value
TEXT_PTR = 0x6CC837              # the string a failed gate returns
HANDLE_WORD = 0x7C8CBC           # DAT_007c8cbc, read by FUN_004f59a0
COPY_SIZE = 0x200
LIMIT = 20000
STOCK = ("6a 01" "ff 15 28 c5 6c 00" "85 c0" "75 06" "b8 37 c8 6c 00" "c3"
         "e8 49 7e ff ff" "50" "ff 15 24 c5 6c 00" "85 c0" "74 ea" "56" "6a 01"
         "ff 15 54 c4 6c 00" "8b f0" "85 f6" "74 25" "56" "ff 15 68 c3 6c 00"
         "85 c0" "74 1a" "68 00 02 00 00" "50" "68 80 1b 84 00" "e8 a4 97 18 00"
         "83 c4 0c" "56" "ff 15 64 c3 6c 00" "ff 15 1c c5 6c 00" "b8 80 1b 84 00"
         "5e" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator whose six clipboard imports are answered from the case."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.calls = []
        self.clipboard = machine.alloc(0x300)
        self.available = 0
        self.open_ret = 0
        self.data = 0
        self.lock_flag = 0

        # Each cell's stub slot is replaced per instance; handlers read their
        # arguments through the emulator and answer from the case fields.
        def override(cell, kind):
            slot = machine.r32(cell)
            name, _ = machine.slots[slot]
            if kind == "available":
                def handler(instance):
                    self.calls.append((kind, instance.arg(0) & 0xFFFFFFFF))
                    return (self.available & 0xFFFFFFFF, 1)
            elif kind == "open":
                def handler(instance):
                    self.calls.append((kind, instance.arg(0) & 0xFFFFFFFF))
                    return (self.open_ret & 0xFFFFFFFF, 1)
            elif kind == "get":
                def handler(instance):
                    self.calls.append((kind, instance.arg(0) & 0xFFFFFFFF))
                    return (self.data & 0xFFFFFFFF, 1)
            elif kind == "lock":
                def handler(instance):
                    self.calls.append((kind, instance.arg(0) & 0xFFFFFFFF))
                    return ((self.clipboard if self.lock_flag else 0), 1)
            elif kind == "unlock":
                def handler(instance):
                    self.calls.append((kind, instance.arg(0) & 0xFFFFFFFF))
                    return (1, 1)
            else:
                def handler(instance):
                    self.calls.append((kind,))
                    return (1, 0)
            machine.slots[slot] = (name, handler)

        for cell, kind in ((CELL_AVAILABLE, "available"), (CELL_OPEN, "open"),
                           (CELL_GET, "get"), (CELL_LOCK, "lock"),
                           (CELL_UNLOCK, "unlock"), (CELL_CLOSE, "close")):
            override(cell, kind)

    def run(self, case):
        (hwnd, available, open_ret, data, lock_flag, text) = case
        machine = self.machine
        self.calls = []
        self.available = available & 0xFFFFFFFF
        self.open_ret = open_ret & 0xFFFFFFFF
        self.data = data & 0xFFFFFFFF
        self.lock_flag = lock_flag & 0xFFFFFFFF
        machine.w32(HANDLE_WORD, hwnd & 0xFFFFFFFF)
        machine.mu.mem_write(self.clipboard, text + b"\x00")
        machine.mu.mem_write(BUFFER_WORD, bytes(COPY_SIZE))
        result = machine.call(ADDR, limit=LIMIT)
        raw = bytes(machine.read(BUFFER_WORD, COPY_SIZE))
        buffer_text = raw.split(b"\x00", 1)[0].decode("latin-1")
        return {"eax": result & 0xFFFFFFFF, "buffer": buffer_text,
                "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_004fdb40 should leave: EAX, the buffer text and the calls."""
    (hwnd, available, open_ret, data, lock_flag, text) = case
    prefix = text.split(b"\x00", 1)[0]
    count = 0x1FF if mutation == "strncpy_count_is_0x1ff" else COPY_SIZE
    calls = [("available", 1)]
    if not available or mutation == "format_gate_is_zero":
        return {"eax": TEXT_PTR, "buffer": "", "calls": tuple(calls)}
    if mutation != "open_call_skipped":
        calls.append(("open", hwnd & 0xFFFFFFFF))
        if open_ret == 0:
            return {"eax": TEXT_PTR, "buffer": "", "calls": tuple(calls)}
    calls.append(("get", 1))
    if not data:
        if mutation == "empty_data_returns_error_string":
            return {"eax": TEXT_PTR, "buffer": "", "calls": tuple(calls)}
        calls.append(("close",))
        return {"eax": BUFFER_WORD, "buffer": "", "calls": tuple(calls)}
    calls.append(("lock", data & 0xFFFFFFFF))
    if not lock_flag:
        calls.append(("close",))
        return {"eax": BUFFER_WORD, "buffer": "", "calls": tuple(calls)}
    buffer_text = prefix[:count].decode("latin-1")
    tail = [] if mutation == "unlock_call_missing" else [("unlock", data & 0xFFFFFFFF)]
    if mutation == "close_before_unlock":
        tail = [("close",)] + tail
    calls.extend(tail)
    calls.append(("close",))
    return {"eax": BUFFER_WORD, "buffer": buffer_text, "calls": tuple(calls)}


def fixed_cases():
    """(the handle word, the available and open answers, the clipboard handle,
    the lock answer flag, the planted clipboard text)."""
    return [
        (0x000A_0B0C, 1, 1, 0x0000_3141, 1, b"Paste text"),   # the whole chain succeeds
        (0x0000_0001, 0, 1, 0x0000_0055, 1, b"ignored"),      # format gate: early string
        (0x0000_00F0, 1, 0, 0x0000_0066, 1, b"never"),        # OpenClipboard fails
        (0x0000_0100, 1, 1, 0x0000_7777, 0, b"locked out"),   # GlobalLock answers null
        (0x0000_0200, 1, 1, 0x0000_0000, 1, b"no data"),      # no clipboard data at all
        (0x0000_0300, 1, 1, 0x0000_8888, 1, b"Z" * 0x200),    # the buffer fills exactly
    ]


def random_case(rng):
    alphabet = "abcXYZ .-\r\n"
    length = rng.choice((0, rng.randrange(1, 0x40), rng.randrange(0x40, 0x201)))
    text = bytes(rng.choice(alphabet.encode()) for _ in range(length))
    return (rng.getrandbits(32), rng.randrange(2), rng.randrange(2),
            rng.choice((0, rng.getrandbits(32))), rng.randrange(2), text)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "buffer", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("format_gate_is_zero", "open_call_skipped",
             "empty_data_returns_error_string", "strncpy_count_is_0x1ff",
             "unlock_call_missing", "close_before_unlock")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.exists():
        raise SystemExit(f"{exe} does not exist")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()