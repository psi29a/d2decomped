#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00447ab0 (comcallback_chat_line_send) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python comcallback_chat_line_send.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00447ab0

FUN_00447ab0 takes the line in EDX and its colour on the stack (80 bytes,
0x447ab0..0x447b00). Its callers are the ComCallback event-1/2 helpers at
0x449350 and 0x4493e0; FUN_00449350 formats "<name> has joined the channel."
(comcallback.md) and pushes colour 5 before the call. Measured body:

1. A 0x480-byte stack buffer is zero-filled (rep stosd, 0x120 dwords).
2. FUN_00526e40 (the UTF-8 copy of tbl-strings.md) converts the line into
   that buffer with a capacity of 0x240 units (stack argument).
3. FUN_00446a90 runs its post-processing helper on the buffer.
4. FUN_0043e610 adds the buffer to the chat box DAT_0077bd8c with the
   colour from the stack; EAX = 1 and RET 4.

## The oracle

Each case plants a line at the heap and calls with EDX = that pointer and
the colour pushed, hooking the three callees to record what they are handed:
the buffer's zero-fill, the convert source and capacity, the process argument
and the dispatch text/colour, plus EAX, EIP and ESP. Mutants `buf_not_zeroed`,
`wrong_capacity`, `skip_process`, `convert_after_process`,
`off_by_one_colour` and `wrong_return` plant model faults; each is caught at
the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x447AB0
NAME = "comcallback_chat_line_send"
CONVERT = 0x526E40             # the UTF-8 copy (tbl-strings.md): ECX dest, EDX src, n on stack
PROCESS = 0x446A90             # post-processing helper: one stack argument
DISPATCH = 0x43E610            # chat box add: ECX text, EDX colour, plain RET
BUF_BYTES = 0x480              # the zero-filled stack buffer
CAPACITY = 0x240               # units the convert may write
LIMIT = 5000                   # the body is short once the callees are hooked
STOCK = ("55" "8b ec" "81 ec 80 04 00 00" "57" "33 c0" "b9 20 01 00 00"
         "8d bd 80 fb ff ff" "f3 ab" "68 40 02 00 00" "8d 8d 80 fb ff ff"
         "e8 67 f3 0d 00" "8d 85 80 fb ff ff" "50" "e8 ab ef ff ff"
         "8b 55 08" "8d 8d 80 fb ff ff" "e8 1d 6b ff ff" "b8 01 00 00 00"
         "5f" "8b e5" "5d" "c2 04 00")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with the three callees hooked; each case plants a line."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.scratch = machine.alloc(0x2000)
        self.text_ptr = None
        self.buf = None
        self.events = []

        def on_convert(e):
            buf = e.mu.reg_read(UC_X86_REG_ECX)
            self.buf = buf
            zeroed = bytes(e.read(buf, BUF_BYTES)) == b"\x00" * BUF_BYTES
            source_ok = e.mu.reg_read(UC_X86_REG_EDX) == self.text_ptr
            self.events.append(("convert", zeroed, source_ok, e.arg(0)))
            return buf

        def on_process(e):
            self.events.append(("process", e.arg(0) == self.buf))
            return 0

        def on_dispatch(e):
            self.events.append(("dispatch", e.mu.reg_read(UC_X86_REG_ECX) == self.buf,
                                e.mu.reg_read(UC_X86_REG_EDX)))
            return 0

        machine.hook(CONVERT, on_convert, 1)
        machine.hook(PROCESS, on_process, 1)
        machine.hook(DISPATCH, on_dispatch, 0)

    def run(self, case):
        (colour, text) = case
        machine = self.machine
        self.text_ptr = self.scratch
        self.buf = None
        self.events = []
        machine.mu.mem_write(self.scratch, bytes(text) + b"\0")
        result = machine.call(ADDR, colour, edx=self.scratch, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "events": tuple(self.events)}


def model(rig, case, mutation=None):
    """What FUN_00447ab0 should answer: 1 and the calls it hands the buffer to."""
    (colour, text) = case
    capacity = CAPACITY - 1 if mutation == "wrong_capacity" else CAPACITY
    zeroed = False if mutation == "buf_not_zeroed" else True
    events = [("convert", zeroed, True, capacity)]
    if mutation != "skip_process":
        events.append(("process", True))
    if mutation == "convert_after_process":
        events = [events[1], events[0]]
    colour_seen = (colour + 1) & 0xFFFFFFFF if mutation == "off_by_one_colour" else colour
    events.append(("dispatch", True, colour_seen))
    answer = 0 if mutation == "wrong_return" else 1
    return {"eax": answer,
            "eip": emu.RET_MAGIC,
            # The pushes and pops balance; ESP ends at the call base.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            "events": tuple(events)}


def fixed_cases():
    """(colour, text): a join line, an empty one, UTF-8 accents and high bytes."""
    return [
        (5, b"Player has joined the channel."),   # what FUN_00449350 sends
        (0, b""),                                 # an empty line, colour 0
        (4, b"\xc3\xa9\xe2\x80\x99"),             # UTF-8 accents, no NUL inside
        (1, b"\xff" * 0x30),                      # high bytes throughout
        (2, b"x" * (CAPACITY * 2)),               # a line past the convert's capacity
        (3, b"\x00tail"),                         # an embedded NUL ends the line early
    ]


def random_case(rng):
    length = rng.choice((rng.getrandbits(6), CAPACITY, CAPACITY * 2, rng.getrandbits(11)))
    colour = rng.choice((rng.getrandbits(4), rng.getrandbits(32)))
    return (colour & 0xFFFFFFFF, bytes(rng.getrandbits(8) for _ in range(length)))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "events"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("buf_not_zeroed", "wrong_capacity", "skip_process",
             "convert_after_process", "off_by_one_colour", "wrong_return")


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