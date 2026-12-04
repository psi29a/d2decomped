# SPDX-License-Identifier: GPL-3.0-or-later
"""SEVT.CPP char classifier on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sevt_char_classify.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0042fde0 FUN_0042fe70

Two byte-identical `SOURCE/SEVT.CPP` functions, read from the disassembly and
run on game.exe's own code.  Each takes three stack arguments (stdcall `ret
0xc`); only the third (a pointer, read at `EBP+0x10`) is used.  The pointed-to
byte is classified into 0/1: let `c` be the byte and `idx = c - 0x22`; if
`idx <= 0x3a` (unsigned) and `TABLE[idx] == 0` return 0, else take the identity
path (0 when `c <= 0x20`, else 1 when `c < 0x7f`).  Both share the same 64-byte
table content; `FUN_0042fde0` reads it at `0x42fe20` and `FUN_0042fe70` at
`0x42feb0`.  No return side effects.  `FUN_0042fde0` is the jump target of the 9-byte
trampoline `FUN_0042fef0` (`PUSH EBP; MOV EBP,ESP; POP EBP; JMP 0x42fde0`) and
has a data xref from `FUN_00435330` (at `0x435460`).  `FUN_0042fe70` has two
data xrefs (from `FUN_00432100` at `0x4321e7` and from code at `0x43027c`) and
no call sites.

The oracle drives each function directly with a random pointer to a heap byte
and checks the returned EAX, over 1000 random bytes plus a fixed set of edge
cases (the table's zero entries and the [0x21, 0x7e] boundaries) that make the
planted mutants catchable.  Checks game.exe only: d2d has no port of these
SEVT.CPP classifiers.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF

# The 64-byte table at 0x42fe20 (FUN_0042fde0).
# Only indices 0..0x3a are read; 0x3b..0x3f hold padding (0xcc).
TABLE = (
    0, 0, 1, 0, 1, 1, 1, 1, 0, 1, 0, 1, 1, 0, 1, 1,
    1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 1, 0, 0, 1, 1,
    1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
    1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 204, 204, 204, 204, 204,
)


def identity(c):
    """The identity path: 0 when c <= 0x20, else 1 when c < 0x7f."""
    if c <= 0x20:
        return 0
    return 1 if c < 0x7F else 0


def classify(char, table=TABLE):
    """Stock model: the byte is classified into 0/1."""
    c = char & 0xFF
    idx = (c - 0x22) & M32
    if idx <= 0x3A:
        t = table[idx]
        if t == 0:
            return 0
    return identity(c)


def expected_classify(char, mutation):
    """Result the classifier should return, with the named mutation planted."""
    c = char & 0xFF
    idx = (c - 0x22) & M32
    if mutation == "always_zero":
        # bug: never return one.
        return 0
    if mutation == "always_one":
        # bug: always return one.
        return 1
    if mutation == "no_table":
        # bug: ignore the table lookup, always take the identity path.
        return identity(c)
    if mutation == "wrong_offset":
        # bug: index the table at (c - 0x23), off by one.
        idx = (c - 0x23) & M32
        if idx <= 0x3A:
            t = TABLE[idx]
            if t == 0:
                return 0
        return identity(c)
    if mutation == "wrong_thresh_20":
        # bug: identity path uses c <= 0x21 instead of c <= 0x20.
        if idx <= 0x3A and TABLE[idx] == 0:
            return 0
        if c <= 0x21:
            return 0
        return 1 if c < 0x7F else 0
    if mutation == "wrong_thresh_7f":
        # bug: identity path uses c < 0x7e instead of c < 0x7f.
        if idx <= 0x3A and TABLE[idx] == 0:
            return 0
        if c <= 0x20:
            return 0
        return 1 if c < 0x7E else 0
    return classify(c)


class Rig:
    """An emulator that calls the char classifier and requires a clean return."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000

    def run(self, address, char):
        """Call the classifier with a heap byte and require EIP at the return
        sentinel and a clean stack (the function cleans its own args via
        `ret 0xc`).  Returns the EAX result."""
        machine = self.machine
        buf = machine.alloc(4)
        machine.w32(buf, char)
        # three stack args; only the third (a2, EBP+0x10) is the pointer.
        machine.call(address, 0, 0, buf, ecx=0, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != self.base:
            raise SystemExit(
                f"FUN_{address:08x} left the stack dirty: {esp:08x} (want {self.base:08x})"
            )
        return machine.mu.reg_read(UC_X86_REG_EAX)


def input_cases(rng, count):
    """List of per-function input bytes.  A fixed set of edge cases comes first
    so the table's zero entries and the [0x21, 0x7e] boundaries are exercised
    deterministically; the rest is random."""
    cases = [
        0x00, 0x20, 0x21, 0x22, 0x23, 0x34, 0x35, 0x37, 0x42, 0x44, 0x47,
        0x60, 0x62, 0x63, 0x5c, 0x5d, 0x7e, 0x7f, 0x80, 0xFF, 0x41, 0x3a,
    ]
    while len(cases) < count:
        cases.append(rng.getrandbits(8))
    return cases


def check_row(rig, seed, count, row, mutation=None):
    """Test one row (with an optional planted mutation).  Returns None when every
    case matches, else a message."""
    name, func = row
    rng = random.Random(seed)
    machine = rig.machine
    for number, char in enumerate(input_cases(rng, count)):
        got = rig.run(func, char)
        want = expected_classify(char, mutation)
        if got != want:
            return (f"case {number} FUN_{func:08x} ({name}) "
                    f"char=0x{char:02x} got={got:#x} want={want:#x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = (args.exe or Path(os.environ.get(
        "D2_GAME_EXE", str(Path(emu.data_path()) / "bin" / "game.exe"))))
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    ROWS = [
        ("char_classify", 0x42FDE0),
        ("char_classify_twin", 0x42FE70),
    ]
    ran = len(input_cases(random.Random(args.seed), args.count))
    for row in ROWS:
        difference = check_row(rig, args.seed, args.count, row)
        if difference:
            raise SystemExit(f"FAIL {difference}")
    print(f"ok: {ran * len(ROWS)} cases across {len(ROWS)} SEVT.CPP classifiers")
    if args.mutation_check:
        MUTS = ("always_zero", "always_one", "no_table", "wrong_offset",
                "wrong_thresh_20", "wrong_thresh_7f")
        for row in ROWS:
            name, func = row
            for mutation in MUTS:
                caught = check_row(rig, args.seed, args.count, row, mutation)
                if not caught:
                    raise SystemExit(
                        f"FAIL mutation {mutation} (FUN_{func:08x}) not caught")
                print(f"caught {name}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
