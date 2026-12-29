# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00401740 (crash_folder_install) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python crash_folder_install.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00401740

FUN_00401740 takes the source string in ECX and a plain RET (79 bytes,
0x401740..0x40178b). Its only caller is `error_system_init` (FUN_00408ce0),
which passes the folder `exe_folder_fill` left on its stack; crash-report.md
cites DAT_0098a280 as the folder of the BlizzardError command line with its
writer untraced. This is that writer. Measured body:

1. A budget of 0x3ff counts down over each copied character while the source
   keeps going; the copy runs to DAT_0098a280 one byte at a time. The NUL is
   copied inside the budget normally.
2. Spending the whole budget on characters takes the cut: a NUL goes out at
   the truncation point and the source's own length is measured from it. An
   empty or fitting string just lands in the buffer.
3. EAX = the source length on every path. When that length reaches 0x400 the
   first buffer byte is zeroed, leaving the rest; a shorter string keeps what
   was written.

## The oracle

Each case pre-fills the 0x400-byte buffer with `.` and calls with a planted
NUL-terminated string; the observations are EAX, EIP, ESP and all 0x400
buffer bytes against a model from the disassembly. Lengths straddle the 0x3ff
budget and the 0x400 refusal on both sides. Mutants `budget_one_more`,
`cut_leaves_sentinel`, `keep_long_paths`, `return_truncated_len`,
`empty_not_written` and `return_plus_one` plant model faults; each is caught
at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x401740
NAME = "crash_folder_install"
FOLDER = 0x98A280              # the report folder buffer, 0x400 bytes wide
FILLER = b"."                  # what the buffer holds before the call
BUDGET = 0x3FF                 # characters a copy may spend before the cut
REFUSAL = 0x400                # lengths at or above it zero the first byte
LIMIT = 400000                 # long sources copy and scan byte by byte
STOCK = ("56" "57" "be80a29800" "8bc1" "bfff030000" "8bff" "8a10" "8816"
         "83c601" "83c001" "84d2" "7407" "83ef01" "75ed" "eb04" "85ff"
         "7510" "c60600" "8d642400" "8a10" "83c001" "84d2" "75f7" "2bc1"
         "83e801" "3d00040000" "5f" "5e" "7207" "c60580a2980000" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case pre-fills the folder buffer and calls."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.scratch = machine.alloc(0x2000)

    def run(self, case):
        (seed, text) = case
        machine = self.machine
        source = self.scratch
        machine.mu.mem_write(source, bytes(text) + b"\0")
        machine.mu.mem_write(FOLDER, FILLER * REFUSAL)
        result = machine.call(ADDR, ecx=source, limit=LIMIT)
        return {"eax": result,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "buf": bytes(machine.read(FOLDER, REFUSAL))}


def model(rig, case, mutation=None):
    """What FUN_00401740 should answer: the length and the buffer's bytes."""
    (seed, text) = case
    # The native copy stops at the first NUL, so an embedded one ends the string.
    length = bytes(text).index(0) if 0 in bytes(text) else len(text)
    budget = REFUSAL if mutation == "budget_one_more" else BUDGET
    copied = min(length, budget)
    written = bytearray(FILLER * REFUSAL)
    written[:copied] = bytes(text)[:copied]
    # The NUL lands at the copy's stop, whether the loop reached it or the cut wrote it;
    # a stop past the window leaves no byte for it inside the observations.
    is_cut = length >= budget
    if not (is_cut and mutation == "cut_leaves_sentinel") and copied < REFUSAL:
        written[copied] = 0
    if length >= REFUSAL and mutation != "keep_long_paths":
        written[0] = 0
    if mutation == "empty_not_written" and length == 0:
        written = bytearray(FILLER * REFUSAL)
    answer = length + 1 if mutation == "return_plus_one" else length
    if mutation == "return_truncated_len":
        answer = min(length, BUDGET)
    return {"eax": answer & 0xFFFFFFFF,
            "eip": emu.RET_MAGIC,
            # The pushes and pops balance; ESP ends at the call base.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            "buf": bytes(written)}


def fixed_cases():
    """(seed, text): lengths on both sides of the budget and the refusal."""
    return [
        (0, b""),                               # empty: a NUL lands in the buffer
        (1, b"abc"),                            # a fitting string
        (2, b"A" * 0x3FD),                      # one below the cut
        (3, b"B" * BUDGET),                     # the whole budget on characters
        (4, b"C" * REFUSAL),                    # at the refusal length
        (5, b"D" * (REFUSAL + 1)),              # above it
        (6, b"E" * 0x900),                      # far above: a long source
        (7, b"C:\\D2\\game.exe\xfc\xf0"),       # high bytes and separators
    ]


def random_case(rng):
    length = rng.choice((rng.getrandbits(4), BUDGET - 1, BUDGET, BUDGET + 1,
                         REFUSAL - 1, REFUSAL, REFUSAL + 1, rng.getrandbits(12)))
    return (rng.getrandbits(16), bytes(rng.getrandbits(8) for _ in range(length)))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "buf"):
            if got[key] != want[key]:
                first = next((index for index in range(REFUSAL)
                              if got[key][index] != want[key][index]), None) \
                    if key == "buf" else None
                detail = f" (byte {first})" if first is not None else ""
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r}{detail} want={want[key]!r}")
    return None


MUTATIONS = ("budget_one_more", "cut_leaves_sentinel", "keep_long_paths",
             "return_truncated_len", "empty_not_written", "return_plus_one")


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