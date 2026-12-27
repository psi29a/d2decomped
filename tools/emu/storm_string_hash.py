# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00413CE0 (storm_string_hash) in stock game.exe 1.14d.

    cd tools/emu && D2_MPQ_DIR=/path/to/game-data .venv/bin/python -u storm_string_hash.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: 00413ce0

FUN_00413CE0 takes three stack words (ret 0xc): a string pointer at [EBP+8],
a flag byte at [EBP+0xC] and an unsigned seed at [EBP+0x10]. It is the "Storm
string hash" described by docs/research/re/chat-ignorelist.md:88-99; callers
pass (name, 1, line) for case-sensitive file/line hashing (FUN_00411670) and
(name, 0, 0) elsewhere. A NULL pointer reports error 0x57 through
FUN_0041C340 (unnamed; cited by address) and returns 0. A zero seed becomes
the default 0x7FED7FED. When the flag's bit 0 is clear, each byte folds
'a'..'z' to upper case and then '/' (0x2f) becomes '\\' (0x5c); the fold test
is `test byte, 1`, so even flag values such as 2 still fold. Per byte:
diff = TABLE[ch >> 4] - TABLE[ch & 0xf] from the 16-dword table at 0x6CEE30,
then acc = (acc + c) ^ diff and c = 33*c + ch + acc + 3, all mod 2^32, with
c starting at 0xEEEEEEEE. An empty string returns the seed or default
unchanged; a final accumulator of 0 is returned as 1.

The oracle runs the mapped function on fixed and random inputs and compares
the return value and the NULL-report event against an independent model that
re-derives the algorithm from the disassembly (capstone, 2026-12-25) and
reads the table from the executable image. `--mutation-check` plants one
defect per run in the model; every mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x413CE0
NULL_REPORTER = 0x41C340     # stores the error code, reports it, ret 4
TABLE_ADDR = 0x6CEE30        # 16 unsigned dwords; diff = T[ch >> 4] - T[ch & 0xf]
IMAGE_BASE = 0x400000
M32 = 0xFFFFFFFF
DEFAULT_SEED = 0x7FED7FED    # a zero seed is replaced by this
SEED_START = 0xEEEEEEEE      # the second accumulator's starting value
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000

MUTATIONS = (
    "case_fold_dropped", "slash_fold_dropped", "seed_default_skipped",
    "zero_result_kept", "mult_32", "nibble_tables_swapped",
    "flag_bit_inverted",
)

TABLE = None


def load_table(exe_bytes):
    """Read the 16-dword nibble table from the mapped image's file bytes."""
    global TABLE
    start = TABLE_ADDR - IMAGE_BASE
    chunk = exe_bytes[start:start + 64]
    assert len(chunk) == 64, "image too short for the nibble table"
    TABLE = struct.unpack("<16I", chunk)


class Rig:
    """Mapped image, one hook for the NULL-path error reporter."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(NULL_REPORTER, self.report_null, 1)

    def report_null(self, current):
        """Record the error code pushed before FUN_0041C340; its result is unused."""
        self.events.append(("null_line", current.arg(0)))
        return 0

    def run(self, case):
        """Call the function on one case; require normal return and RET cleanup."""
        text = case["text"]
        pointer = self.machine.put(text + b"\0") if text is not None else 0
        self.events.clear()
        result = self.machine.call(ADDR, pointer, case["flag"], case["seed"],
                                   limit=20000)
        machine = self.machine.mu
        assert machine.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, "did not return"
        assert machine.reg_read(UC_X86_REG_ESP) == SP_INIT, "wrong RET 0xc cleanup"
        return result & M32, list(self.events)


def model(case, mutation=None):
    """Independent reimplementation of the disassembled algorithm."""
    text, flag, seed = case["text"], case["flag"], case["seed"]
    if text is None:
        return 0, [("null_line", 0x57)]
    acc = seed
    if acc == 0 and mutation != "seed_default_skipped":
        acc = DEFAULT_SEED
    carry = SEED_START
    fold = ((flag & 1) == 1) if mutation == "flag_bit_inverted" else (flag & 1) == 0
    for character in text:
        current = character
        if fold:
            if mutation != "case_fold_dropped" and 0x61 <= current <= 0x7A:
                current -= 0x20
            if mutation != "slash_fold_dropped" and current == 0x2F:
                current = 0x5C
        high, low = current >> 4, current & 0xF
        if mutation == "nibble_tables_swapped":
            high, low = low, high
        diff = (TABLE[high] - TABLE[low]) & M32
        acc = ((acc + carry) ^ diff) & M32
        multiplier = 32 if mutation == "mult_32" else 33
        carry = (multiplier * carry + current + acc + 3) & M32
    if acc == 0 and mutation != "zero_result_kept":
        return 1, []
    return acc, []


def fixed_cases():
    """Cases whose inputs alone kill every mutant; always run, even at --count 1.

    The zero-result case solves the loop algebraically: for one byte 'A' with
    flag 1, seed 0x68837826 makes acc land on exactly 0, so the real function
    returns the fix-up 1 (zero_result_kept diverges there).
    """
    return [
        {"text": None, "flag": 0, "seed": 0},                 # NULL report path
        {"text": b"", "flag": 0, "seed": 0},                  # empty, default seed
        {"text": b"", "flag": 1, "seed": 0x55},               # empty, explicit seed
        {"text": b"Name", "flag": 0, "seed": 0, "want": 0xD21EC097},   # case fold
        {"text": b"a/b", "flag": 0, "seed": 0, "want": 0x9A8D8E80},    # slash fold
        {"text": b"A", "flag": 1, "seed": 0x68837826, "want": 1},      # zero fix-up
        {"text": b"abc", "flag": 2, "seed": 0x11111111},       # even flag still folds
        {"text": b"\xe9\xff", "flag": 1, "seed": 0x7F112233},  # high bytes index T past 8
    ]


def random_case(rng):
    """Random text (possibly NULL or empty), any flag bit pattern, any seed."""
    alphabet = bytes(range(0x21, 0x7f)) + b"/\\ \xe9\xff\x80\xc3"
    length = rng.randrange(13)
    text = bytes(rng.choice(alphabet) for _ in range(length)) if length else b""
    if rng.random() < 0.05:
        text = None
    return {"text": text, "flag": rng.randrange(4),
            "seed": rng.choice((0, 0)) or rng.getrandbits(32)}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got_result, got_events = rig.run(case)
        want_result, want_events = model(case, mutation)
        if got_result != want_result:
            return (f"case {number} FUN_{ADDR:08x} inputs={case!r}: "
                    f"got={got_result:#x} want={want_result:#x}")
        if got_events != want_events:
            return (f"case {number} FUN_{ADDR:08x} inputs={case!r}: "
                    f"events got={got_events!r} want={want_events!r}")
        if "want" in case and got_result != case["want"]:
            return (f"case {number} FUN_{ADDR:08x} inputs={case!r}: "
                    f"anchored got={got_result:#x} want={case['want']:#x}")
    return None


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
    exe_bytes = exe.read_bytes()
    if hashlib.sha256(exe_bytes).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    load_table(exe_bytes)
    rig = Rig(emu.Emu(str(exe)))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for "
          f"FUN_{ADDR:08x} storm_string_hash")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()