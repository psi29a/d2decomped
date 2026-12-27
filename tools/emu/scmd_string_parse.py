#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c3da0 (scmd_string_parse) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python scmd_string_parse.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c3da0

FUN_006c3da0 is SCMD's string-setting parser (storm-cmd.md, "String parse":
"the whole rest is consumed. The value is a new copy ... also copied into the
variable up to its size"); its single caller FUN_006c4820 hands it the record
in EDI, the text in ESI and an out word on the stack (103 bytes,
0x6c3da0..0x6c3e06). Its steps:

1. The real strlen at 0x413750 measures the text and the out word gets that
   length: the whole rest is consumed.
2. With an old value at record +0x3c it is freed through SMemFree
   (0x412650) tagged ".\\SOURCE\\SCMD.CPP" (the string at 0x6fcc30) and
   SCMD.CPP line 0x8b; the hook records it because the tag is the claim's
   evidence.
3. SMemAlloc (0x413020, names.tsv: size, file, line, flags) takes
   strlen+1 with the same tag at line 0x8c; the hook answers a fixed buffer.
   The truncated narrow copy FUN_004135d0 (writes from offset 0 of its
   destination, bounded by destination + n - 1) puts the text into it and the
   pointer is stored at +0x3c.
4. When the record's variable area exists (+0x2c a pointer, +0x30 its size),
   the same copy runs into it up to that size; otherwise none. The function's
   EAX is the last copy's answer, which under the oracle's contract is 0.

## The oracle

Each case plants a text, an old-value word and a variable area, then reads
back EAX, the recorded calls (free with its tag and line, alloc with its size
and line, each copy with its destination, copied length and bound), the store
at +0x3c, both buffers' contents and the out word. strlen and the record's
gates run for real; the allocator, the free and the copy are hooked (the
bnet_gateway_label.py precedent) because their bodies own process memory the
claim does not cover. Mutants `free_is_skipped`, `alloc_size_without_the_nul`,
`alloc_line_is_the_free_line`, `out_length_counts_the_nul`,
`the_variable_copy_always_runs` and `the_stored_pointer_is_the_old_value`
plant model faults; each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C3DA0
NAME = "scmd_string_parse"
ALLOC = 0x413020               # SMemAlloc(size, file, line, flags), nstack 4
FREE = 0x412650                # SMemFree(ptr, file, line, flags), nstack 4
COPY = 0x4135D0                # truncated narrow copy (dst, src, size), nstack 3
FILE_TAG = 0x6FCC30            # ".\SOURCE\SCMD.CPP" in game memory
FREE_LINE = 0x8B               # PUSH 0x8b at 0x6c3db7 (storm-cmd.md)
ALLOC_LINE = 0x8C              # the PUSH 0x8c word that reaches SMemAlloc
COPY_ALL = 0x7FFF_FFFF         # PUSH 0x7fffffff at 0x6c3de2
VAR_DEST = 0x2C                # the record's variable-area pointer
VAR_SIZE = 0x30                # its size word
VALUE = 0x3C                   # the record's current value pointer
LIMIT = 20000
STOCK = ("55" "8b ec" "56" "e8 a7 f9 d4 ff" "8b 4d 08" "89 01" "8b 47 3c"
         "85 c0" "74 12" "6a 00" "68 8b 00 00 00" "68 30 cc 6f 00" "50"
         "e8 89 e8 d4 ff" "6a 00" "68 8c 00 00 00" "68 30 cc 6f 00" "56"
         "e8 77 f9 d4 ff" "83 c0 01" "50" "e8 3e f2 d4 ff" "68 ff ff ff 7f"
         "56" "50" "89 47 3c" "e8 df f7 d4 ff" "8b 47 2c" "85 c0" "74 0b"
         "8b 57 30" "52" "56" "50" "e8 cd f7 d4 ff" "5d" "c2 04 00")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


def cstr(machine, pointer):
    """A planted NUL-terminated string as text."""
    return bytes(machine.mu.mem_read(pointer, 0x140)).split(b"\x00", 1)[0].decode("latin-1")


class Rig:
    """One emulator with the allocator, the free and the copy hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.calls = []
        self.record = machine.alloc(0x200)
        self.text_buf = machine.alloc(0x200)
        self.var_buf = machine.alloc(0x200)
        self.alloc_buf = machine.alloc(0x300)
        self.out_cell = machine.alloc(8)

        def on_alloc(e):
            size, file, line, flags = (e.arg(index) & 0xFFFFFFFF for index in range(4))
            self.calls.append(("alloc", size, file, line, flags))
            return self.alloc_buf

        def on_free(e):
            pointer, file, line, flags = (e.arg(index) & 0xFFFFFFFF for index in range(4))
            self.calls.append(("free", pointer, file, line, flags))
            return 0

        def on_copy(e):
            destination, source, size = (e.arg(index) & 0xFFFFFFFF for index in range(3))
            copied = bytes(e.mu.mem_read(source, 0x140)).split(b"\x00", 1)[0][:max(size - 1, 0)]
            e.mu.mem_write(destination, copied + b"\x00")
            self.calls.append(("copy", destination, len(copied), size))
            return 0

        machine.hook(ALLOC, on_alloc, 4)
        machine.hook(FREE, on_free, 4)
        machine.hook(COPY, on_copy, 3)

    def run(self, case):
        (text, old, use_var, var_size) = case
        machine = self.machine
        self.calls = []
        machine.mu.mem_write(self.alloc_buf, b"\x00" * 0x300)
        machine.mu.mem_write(self.var_buf, b"\x00" * 0x200)
        machine.mu.mem_write(self.out_cell, b"\x00" * 8)
        machine.mu.mem_write(self.text_buf, text.encode() + b"\x00")
        machine.w32(self.record + VALUE, old & 0xFFFFFFFF)
        machine.w32(self.record + VAR_DEST, self.var_buf if use_var else 0)
        machine.w32(self.record + VAR_SIZE, var_size & 0xFFFFFFFF)
        result = machine.call(ADDR, self.out_cell,
                              regs={"ESI": self.text_buf, "EDI": self.record}, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF, "calls": tuple(self.calls),
                "stored": int.from_bytes(machine.read(self.record + VALUE, 4), "little"),
                "value": cstr(machine, self.alloc_buf),
                "var_value": cstr(machine, self.var_buf),
                "out": int.from_bytes(machine.read(self.out_cell, 4), "little")}


def model(rig, case, mutation=None):
    """What FUN_006c3da0 should leave: EAX and the recorded observations."""
    (text, old, use_var, var_size) = case
    length = len(text)
    out_length = length + 1 if mutation == "out_length_counts_the_nul" else length
    alloc_size = length if mutation == "alloc_size_without_the_nul" else length + 1
    alloc_line = FREE_LINE if mutation == "alloc_line_is_the_free_line" else ALLOC_LINE
    calls = []
    if old and mutation != "free_is_skipped":
        calls.append(("free", old & 0xFFFFFFFF, FILE_TAG, FREE_LINE, 0))
    calls.append(("alloc", alloc_size & 0xFFFFFFFF, FILE_TAG, alloc_line, 0))
    calls.append(("copy", rig.alloc_buf, length, COPY_ALL))
    if use_var or mutation == "the_variable_copy_always_runs":
        bound = var_size if use_var else 0
        calls.append(("copy", rig.var_buf if use_var else 0,
                      min(length, max(bound - 1, 0)), bound))
    stored = (old & 0xFFFFFFFF) if (old and mutation == "the_stored_pointer_is_the_old_value") \
        else rig.alloc_buf
    return {"eax": 0, "calls": tuple(calls), "stored": stored, "value": text,
            "var_value": text[:max(var_size - 1, 0)] if use_var else "",
            "out": out_length}


def fixed_cases():
    """(the text, the old-value word, a variable area, its size)."""
    return [
        ("hello", 0, False, 0),                    # a fresh record: nothing freed, no copy in
        ("C:\\Program Files\\game", 0xC0FF_EE01, True, 8),   # old freed; the variable cuts it
        ("", 0xDEAD_BEEF, True, 1),                # empty text with an old value and a size one
        ("W" * 0x60, 0, False, 0),                 # long text on a fresh record
        ("a b", 0xF00D_BEEF, False, 0),            # an old value freed, no variable area
    ]


def random_case(rng):
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .:*-\\/"

    def text():
        return "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 0x61)))
    use_var = rng.random() < 0.5
    return (text(), rng.choice([0, rng.getrandbits(32)]), use_var,
            rng.randrange(1, 0x41) if use_var else 0)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    keys = ("eax", "calls", "stored", "value", "var_value", "out")
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in keys:
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("free_is_skipped", "alloc_size_without_the_nul",
             "alloc_line_is_the_free_line", "out_length_counts_the_nul",
             "the_variable_copy_always_runs", "the_stored_pointer_is_the_old_value")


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