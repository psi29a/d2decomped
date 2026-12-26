# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004dca30 (song_ambience_clear) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python song_ambience_clear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004dca30

No arguments, plain RET: the song and ambience words cleared for a new
game (sound.md:381). The byte at [+0x220] of the block DAT_007a0438 points
at gates the whole body: nonzero returns at once. With it clear, seven
globals (0x7c89d0..0x7c89e4 and 0x7c8a04) are zeroed whether or not there
is a buffer; otherwise the block behind get_7bc99c (FUN_00481810) is
filled with zeros for ((1 - get_7bc9b0()) + get_7bc9b4()) * 4 bytes, the
two getters being plain reads of DAT_007bc9b0 and DAT_007bc9b4. A null
block skips only the fill. sound_hdr_lifecycle.py hooks this address away
as an event inside the initialize wrapper and never runs its body; the
plumbing table entry has no ported counterpart, so this is its first
claim.

Mutants, each on the model side only: the gate inverted (clear when the
byte is set); a null block keeping the globals dirty; the fill one dword
short (the constant 1 read as 0); the first global kept; the last global
(0x7c8a04) kept. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4DCA30
M32 = 0xFFFFFFFF

GATE_BASE = 0x7A0438                  # the launch block pointer
GATE_OFFSET = 0x220                   # its clear-means-reset byte
FIRST_GLOBAL = 0x7C89D0               # six dwords from here...
GLOBAL_COUNT = 6
TOP_GLOBAL = 0x7C8A04                 # ...plus this one, past the gap
BLOCK_PTR = 0x7BC99C                  # get_7bc99c's storage
COUNT_LOW = 0x7BC9B0                  # get_7bc9b0's storage
COUNT_HIGH = 0x7BC9B4                 # get_7bc9b4's storage

LAUNCH = 0x2A100000                   # the launch block this oracle scripts itself in main()
BLOCK = 0x2A101000                    # the sound block and its dwords


def expect(case, gate_inverted=False, null_keeps_globals=False, size_short=False,
           first_kept=False, top_kept=False):
    """The expected (globals, zeroed dword count); each flag is one mutant's bend."""
    gate = case["gate"]
    cleared = (gate == 0) if not gate_inverted else (gate != 0)
    globals_out = list(case["globals"])
    zeros = 0
    if cleared:
        if not (case["block"] == 0 and null_keeps_globals):
            for index in range(1 if first_kept else 0, GLOBAL_COUNT):
                globals_out[index] = 0
            if not top_kept:
                globals_out[GLOBAL_COUNT] = 0
        if case["block"]:
            ones = 0 if size_short else 1
            zeros = max(ones - case["low"] + case["high"], 0)
    return globals_out, zeros


FIXED_CASES = [
    # The gate byte set: nothing changes, dirty globals and a patterned block stay.
    {"gate": 1, "block": BLOCK, "low": 0, "high": 3,
     "globals": [0x11, 0x2222, 0x333333, 0x4444444, 0x55555555, 0x6666666, 0x7777777],
     "pattern": [0xAAAAAAAA] * 16},
    # A null block clears the globals but fills nothing.
    {"gate": 0, "block": 0, "low": 2, "high": 5,
     "globals": [0x81, 0x92, 0xA3, 0xB4, 0xC5, 0xD6, 0xE7],
     "pattern": [0x5A5A5A5A] * 16},
    # Four dwords of the block go: (1 - 0 + 3) * 4 bytes.
    {"gate": 0, "block": BLOCK, "low": 0, "high": 3,
     "globals": [0x111, 0x222, 0x333, 0x444, 0x555, 0x666, 0x777],
     "pattern": [(i + 1) * 0x01010101 for i in range(16)]},
    # One dword only: (1 - 2 + 2), so a short count would clear nothing here.
    {"gate": 0, "block": BLOCK, "low": 2, "high": 2,
     "globals": [0x881, 0x992, 0xA33, 0xB44, 0xC55, 0xD66, 0xE77],
     "pattern": [(i + 1) * 0x02020202 for i in range(16)]},
]


def make_case(rng):
    """A scripted world: a gate byte either side of zero, a block or null, counts that
    keep the fill inside the test buffer, and every global distinct."""
    gate = rng.choice((0, 0, rng.getrandbits(8)))
    low = rng.randrange(0, 6)
    high = rng.randrange(low - 1, 40) if low else rng.randrange(0, 40)
    block = BLOCK if rng.random() < 0.75 else 0
    return {"gate": gate, "block": block, "low": low, "high": high,
            "globals": [rng.getrandbits(31) | (index + 1 << 24) for index in range(7)],
            "pattern": [rng.getrandbits(32) for _ in range(64)]}


def scenario(machine, case):
    """Write the launch block, its gate byte and every scripted variable."""
    machine.mu.mem_write(LAUNCH, bytes((0x10 + i % 7) for i in range(0x300)))
    machine.w32(GATE_BASE, LAUNCH)
    machine.mu.mem_write(LAUNCH + GATE_OFFSET, bytes((case["gate"],)))
    machine.w32(BLOCK_PTR, case["block"] if case["block"] else 0)
    machine.w32(COUNT_LOW, case["low"])
    machine.w32(COUNT_HIGH, case["high"])
    for index, value in enumerate(case["globals"]):
        where = FIRST_GLOBAL + 4 * index if index < GLOBAL_COUNT else TOP_GLOBAL
        machine.w32(where, value)
    machine.mu.mem_write(BLOCK, b"".join(value.to_bytes(4, "little") for value in case["pattern"]))


def verify(machine, case, bend=None):
    """Run the real function and diff globals and block against the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    scenario(machine, case)
    machine.call(ADDR, limit=5_000)
    problems = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if (machine.mu.reg_read(UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry through a plain RET")
    want_globals, zeros = expect(case, **(bend or {}))

    def dword_at(address):
        raw = machine.read(address, 4)
        return int.from_bytes(raw, "little") if len(raw) == 4 else -1

    got_globals = [dword_at(FIRST_GLOBAL + 4 * index if index < GLOBAL_COUNT else TOP_GLOBAL)
                   for index in range(GLOBAL_COUNT + 1)]
    if got_globals != want_globals:
        diff = [index for index in range(len(want_globals)) if got_globals[index] != want_globals[index]]
        problems.append(f"globals differ at {diff}")
    pattern = case["pattern"]
    count = len(pattern)
    want_block = [0] * zeros + pattern[zeros:]
    raw = machine.read(BLOCK, 4 * count)
    got_block = [int.from_bytes(raw[4 * i:4 * i + 4], "little") for i in range(count)]
    if got_block != want_block:
        diff = [index for index in range(count) if got_block[index] != want_block[index]]
        problems.append(f"block differs at dwords {diff[:6]}")
    return problems


MUTATION_BENDS = {
    "gate_inverted": {"gate_inverted": True},
    "null_block_keeps_globals": {"null_keeps_globals": True},
    "fill_one_dword_short": {"size_short": True},
    "first_global_kept": {"first_kept": True},
    "top_global_kept": {"top_kept": True},
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = [dict(fixed) for fixed in FIXED_CASES]
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        problems = verify(machine, case)
        if problems:
            raise SystemExit(f"case {index}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} song_ambience_clear")

    if args.mutation_check:
        for name, bend in MUTATION_BENDS.items():
            caught = None
            for index, case in enumerate(cases):
                problems = verify(machine, case, bend)
                if problems:
                    caught = (index, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {name} not caught")
            print(f"caught FUN_{ADDR:08x}.{name} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()