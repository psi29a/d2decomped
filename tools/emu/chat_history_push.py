# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0043f510 (chat_history_push) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chat_history_push.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043f510

FUN_0043f510 takes the line in ESI and answers nothing (73 bytes,
0x43f510..0x43f559). chatdlg.md:101 describes the ten 0x100-byte history lines
at 0x77b1d8 with the count in DAT_0077bd50, and chatdlg.md:327 gives this
function's row; `FUN_004423b0` (`chatdlg_typed_line`) is its caller. Four steps:

1. `memcpy(0x77b2d8, 0x77b1d8, 0x900)` through 0x683840: the nine older lines
   move down one, which overwrites the tenth with what was the ninth.
2. The line in ESI is copied to 0x77b1d8, one byte at a time, and the copy
   stops after the NUL that ends it, so the rest of the first line keeps its
   old bytes.
3. `DAT_0077bd50` is incremented and clamped to 10: the store runs after the
   compare and before the branch, so a count already at or above 10 is written
   back as 10.
4. RET.

## The oracle

`0x683840` is hooked with no stack popped (the caller cleans its three pushes
with `ADD ESP,0xc`, as in tools/emu/storm_mem_move.py) and records the three
words it is given, then copies them itself so the move is observable. Each case
writes the ten history lines and the count into the emulator's own copy of .bss,
calls the function with ESI on a line, and compares the hook event, the whole
history, the count and EIP, ESP and EAX against a model written from the
disassembly. The 73-byte body is compared byte for byte before any case runs.
Mutants `move_skipped`, `move_wrong_source`, `move_wrong_size`, `copy_stops_early`,
`copy_overwrites_nul`, `count_not_bumped`, `clamp_missing` and `clamp_off_by_one`
plant model faults; each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x43F510
NAME = "chat_history_push"
HISTORY = 0x77B1D8           # the ten lines, newest first (chatdlg.md:101)
COUNT = 0x77BD50             # DAT_0077bd50, how many lines are filled
COPY = 0x683840              # memcpy(dst, src, size), cdecl
LINE_SIZE = 0x100            # bytes per history line
LINE_COUNT = 10              # the array holds this many
MOVE_SIZE = LINE_SIZE * (LINE_COUNT - 1)     # the 0x900 the move covers
CLAMP = 10                   # the count is clamped to this
LIMIT = 20000                # the copy loop runs one iteration per line byte
STOCK = ("680009000068d8b1770068d8b27700e81c432400bad8b1770083c40c8bc62bd6"
         "8a08880c0283c00184c975f4a150bd770083c00183f80aa350bd77007c0ac705"
         "50bd77000a000000c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case fills the history and calls FUN_0043f510."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.events = []
        self.machine.hook(COPY, self._copy, 0)

    def _copy(self, machine):
        """0x683840: the three words are the pushes still on the stack; the hook
        performs the copy itself and answers nothing, so the move stays observable."""
        # arg(0) is the destination: the pushes leave the size first, so the
        # destination is the first word read back off the stack.
        (dst, src, size) = (machine.arg(0), machine.arg(1), machine.arg(2))
        self.events.append(("copy", dst, src, size))
        machine.mu.mem_write(dst, bytes(machine.mu.mem_read(src, size)))
        return 0                      # no stack popped: the caller cleans ADD ESP,0xc

    def run(self, case):
        """(seed, lines, count, line): fill the globals, then call with ESI on the
        line, which the case puts on the emulator's heap."""
        (seed, lines, count, line) = case
        machine = self.machine
        for index in range(LINE_COUNT):
            # The slots are 0x100 bytes; the case supplies the line text and NUL.
            machine.mu.mem_write(HISTORY + LINE_SIZE * index,
                                 bytes(lines[index]) + b"\x00" * (LINE_SIZE - len(lines[index])))
        machine.w32(COUNT, count & 0xFFFFFFFF)
        # The line goes on the emulator's heap; ESI has to be an address.
        address = machine.alloc(LINE_SIZE + 16)
        machine.mu.mem_write(address, bytes(line))
        self.events = []
        machine.call(ADDR, regs={"esi": address}, limit=LIMIT)
        return {"events": list(self.events),
                "lines": [bytes(machine.read(HISTORY + LINE_SIZE * i, LINE_SIZE))
                          for i in range(LINE_COUNT)],
                "count": machine.r32(COUNT),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eax": machine.mu.reg_read(UC_X86_REG_EAX)}


def model(rig, case, mutation=None):
    """What FUN_0043f510 should leave behind, from the disassembly and the case."""
    (seed, lines, count, line) = case
    events = []
    held = [bytes(l) + b"\x00" * (LINE_SIZE - len(l)) for l in lines]
    src = HISTORY
    dst = HISTORY + LINE_SIZE
    size = MOVE_SIZE
    if mutation == "move_skipped":
        pass
    elif mutation == "move_wrong_source":
        src = HISTORY + LINE_SIZE
    elif mutation == "move_wrong_size":
        size = MOVE_SIZE - LINE_SIZE
    events.append(("copy", dst, src, size))
    moved = held[0:LINE_COUNT - 1]
    if mutation == "move_wrong_source":
        moved = held[1:LINE_COUNT]
    if mutation == "move_wrong_size":
        moved = moved[0:LINE_COUNT - 2] + held[LINE_COUNT - 1:LINE_COUNT]
    # The copy moves the nine lines into slots 1..9 and leaves slot 9 alone.
    out = [b""] * LINE_COUNT
    if mutation != "move_skipped":
        for index in range(min(len(moved), LINE_COUNT - 1)):
            out[index + 1] = moved[index]
    # The byte copy stops after the NUL; the rest of the first line keeps its bytes.
    first = bytearray(held[0])
    stop = max(line.index(0), 0) if mutation == "copy_stops_early" else line.index(0) + 1
    if mutation == "copy_overwrites_nul":
        stop -= 1
    for index in range(min(stop, LINE_SIZE)):
        first[index] = line[index]
    out[0] = bytes(first)
    if mutation == "count_not_bumped":
        new_count = count
    else:
        new_count = count + 1
        if mutation == "clamp_missing":
            pass
        elif mutation == "clamp_off_by_one":
            new_count = max(new_count, CLAMP + 1) if new_count > CLAMP else new_count
        else:
            new_count = min(new_count, CLAMP)
    return {"events": events,
            "lines": out,
            "count": new_count,
            "eip": emu.RET_MAGIC,
            # The three pushes go away with the caller's ADD ESP,0xc, so the RET
            # lands ESP where the call found it.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            # The clamp writes memory only; EAX keeps the incremented count.
            "eax": (count + 1) & 0xFFFFFFFF}


def fixed_cases():
    """(seed, lines, count, line): a full history, an empty one and a long line."""
    def filler(tag):
        return [bytes([tag, 0]) + bytes((i + tag) & 0xFF for i in range(LINE_SIZE - 2))
                for _ in range(LINE_COUNT)]

    return [(0x11, filler(0x10), 0, b"/who\x00"),
            (0x22, filler(0x20), 1, b"hello\x00"),
            (0x33, filler(0x30), 9, b"x" * (LINE_SIZE - 1) + b"\x00"),
            (0x44, filler(0x40), 10, b"y\x00"),
            (0x55, filler(0x50), 11, b"\x00"),
            (0x66, filler(0x60), 0, bytes(range(1, LINE_SIZE)) + b"\x00")]


def random_case(rng):
    def line():
        body = bytes(rng.choice((0x20, 0x41, 0xFF, rng.getrandbits(8)))
                     for _ in range(rng.randrange(0, 24)))
        return body + b"\x00"

    lines = [line() + bytes(rng.getrandbits(8) for _ in range(LINE_SIZE - 32))
             for _ in range(LINE_COUNT)]
    return (rng.getrandbits(8), lines, rng.choice((0, 1, 9, 10, rng.getrandbits(5))), line())


def describe(key, got, want):
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if key == "lines":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                at = next((j for j in range(min(len(left or b""), len(right or b"")))
                           if left[j] != right[j]), None)
                return (f"lines[{i}]: len got={len(left or b'')} want={len(right or b'')}"
                        f" first byte {at}: got={(left[at] if at is not None else None)}"
                        f" want={(right[at] if at is not None else None)}")
        return f"lines got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("events", "lines", "count", "eip", "esp", "eax"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case[1:3]!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


MUTATIONS = ("move_skipped", "move_wrong_source", "move_wrong_size",
             "copy_stops_early", "copy_overwrites_nul", "count_not_bumped",
             "clamp_missing", "clamp_off_by_one")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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