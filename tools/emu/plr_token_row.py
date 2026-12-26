# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0065b480 (plr_token_row) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python plr_token_row.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0065b480

two stack words, callee pops eight bytes (RET 8): the merged player token table's row getter
(datatbls.md:825 — the merge stores Mode1 0x96d4dc, Mode2 0x96d4e0 and
Mode3 0x96d4e4 = block + t * 0x34 with the count at 0x96d4d8). An index
at or past the count answers 0 before anything else; a clear Mode1 is
fatal (line 0x110); kind 0 then reads Mode2 and kind 1 Mode3, each as
index * 0x34 added to its base, answering the pointer unless it is zero
(lines 0x113 and 0x116), and any other kind answers 0 without touching a
base. engine_cof_request.py hooks this address as its "t2" callee and
engine_mode_token.py's player lookups are hooked too, so nothing else runs
its body; this is its first claim.

Mutants, each on the model side only: the Mode1 gate checked before the
count; the count test signed so a negative index passes; kind 0 reading
the mode base; a zero row pointer answered instead of taking the fatal
path; every non-zero kind collapsed onto the mode base; the row stride
read as 0x38. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x65B480
M32 = 0xFFFFFFFF
STRIDE = 0x34

COUNT_VAR = 0x96D4D8                  # t + m of the merged block
MODE1 = 0x96D4DC                      # the block itself, zero means not loaded
MODE2 = 0x96D4E0                      # player token rows
MODE3 = 0x96D4E4                      # player mode rows, behind the tokens

BLOCK_A = 0x2A100000                  # a scripted Mode2 base with real row bytes
BLOCK_B = 0x2A101000                  # a scripted Mode3 base
STRING = 0x6CC837                     # the empty string the diagnostic gets


class Rig:
    """Hooks the diagnostic callees; records their arguments."""

    def __init__(self, machine):
        self.calls = []
        machine.hook(0x408090, self.assert_address, 0)
        machine.hook(0x408A60, self.report, 0)
        machine.hook(0x681E09, self.fatal, 1)

    def assert_address(self, machine):
        self.calls.append(("assert", machine.arg(0)))
        return 0xCAFEBABE

    def report(self, machine):
        self.calls.append(("report", machine.arg(0), machine.arg(1)))
        return 0

    def fatal(self, machine):
        """The exit stock never returns from: stop the emulation right here."""
        self.calls.append(("fatal", machine.arg(0)))
        machine.mu.emu_stop()
        return 0


def fatal_at(line):
    """The recorded calls of the internal-error path for one assert line."""
    return [("assert", line), ("report", STRING, 0xCAFEBABE), ("fatal", (-1) & M32)]


def expect(case, gate_first=False, signed_index=False, kind0_uses_mode3=False,
           zero_ptr_answered=False, kinds_collapse=False, stride_wrong=False):
    """The expected (eax or None for a stop, calls); each flag is one mutant's bend."""
    index = case["index"]
    negative = bool((index >> 31) & 1)
    past_count = index >= case["count"] and not (signed_index and negative)
    if past_count and not gate_first:
        return (0, [])
    if case["mode1"] == 0:
        return (None, fatal_at(0x110))
    if past_count:
        return (0, [])
    kind = str(case["kind"])
    line = 0x113
    if kind == "0":
        base_name = "mode" if kind0_uses_mode3 else "type"
    elif kind == "1" or kinds_collapse:
        base_name, line = "mode", 0x116
    else:
        return (0, [])                                    # other kinds never reach a base
    base = case["mode2_base"] if base_name == "type" else case["mode3_base"]
    stride = 0x38 if stride_wrong else STRIDE
    row = (base + index * stride) & M32
    if row != 0:
        return (row, [])
    if zero_ptr_answered:
        return (0, [])
    return (None, fatal_at(line))


def scenario(machine, case):
    """Write the count and the three table pointers; each base holds real row bytes."""
    machine.w32(COUNT_VAR, case["count"])
    machine.w32(MODE1, case["mode1"])
    machine.w32(MODE2, case["mode2_base"])
    machine.w32(MODE3, case["mode3_base"])


FIXED_CASES = [
    # Past the count: 0 before anything else, even with Mode1 clear.
    {"index": 7, "count": 5, "kind": 0, "mode1": 0, "mode2_base": BLOCK_A, "mode3_base": BLOCK_B},
    # Within the count with Mode1 clear: fatal line 0x110.
    {"index": 3, "count": 5, "kind": 0, "mode1": 0, "mode2_base": BLOCK_A, "mode3_base": BLOCK_B},
    # Kind 0, row 3 of the token block answers base + 3 * 0x34.
    {"index": 3, "count": 5, "kind": 0, "mode1": BLOCK_A, "mode2_base": BLOCK_A, "mode3_base": BLOCK_B},
    # Kind 1, row 3 of the mode block answers its own base + 3 * 0x34.
    {"index": 3, "count": 5, "kind": 1, "mode1": BLOCK_A, "mode2_base": BLOCK_A, "mode3_base": BLOCK_B},
    # A zero row pointer is fatal: Mode2 clear with index 0 answers line 0x113.
    {"index": 0, "count": 5, "kind": 0, "mode1": BLOCK_A, "mode2_base": 0, "mode3_base": BLOCK_B},
    # The same for the mode block at line 0x116.
    {"index": 0, "count": 5, "kind": 1, "mode1": BLOCK_A, "mode2_base": BLOCK_A, "mode3_base": 0},
    # Any other kind answers 0 without touching a base, even with both clear.
    {"index": 0, "count": 5, "kind": 2, "mode1": BLOCK_A, "mode2_base": 0, "mode3_base": 0},
    # A negative index is past the count unsigned: 0, not a row behind the block.
    {"index": (-1) & M32, "count": 5, "kind": 0, "mode1": BLOCK_A, "mode2_base": BLOCK_A, "mode3_base": BLOCK_B},
]


def make_case(rng):
    """A scripted world: a count, a Mode1 loaded or clear, both bases set or clear and
    an index at, below or past the count — signed values included."""
    count = rng.randrange(0, 8)
    kind = rng.choice((0, 0, 1, 1, 2, 3, (-1) & M32))
    index = rng.choice((rng.randrange(count + 2), count + rng.randrange(3),
                        (-1) & M32, rng.getrandbits(8)))
    return {"index": index, "count": count, "kind": kind,
            "mode1": BLOCK_A if rng.random() < 0.7 else 0,
            "mode2_base": BLOCK_A if rng.random() < 0.75 else 0,
            "mode3_base": BLOCK_B if rng.random() < 0.75 else 0}


def verify(machine, rig, case, bend=None):
    """Run the real function and diff EAX and the recorded calls against the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    scenario(machine, case)
    rig.calls.clear()
    got_eax = machine.call(ADDR, case["index"], case["kind"], limit=5_000) & M32
    want_row, want_calls = expect(case, **(bend or {}))
    problems = []
    if rig.calls != want_calls:
        problems.append(f"calls {rig.calls}, the model says {want_calls}")
    if want_row is None:
        if not any(call[0] == "fatal" for call in rig.calls):
            problems.append("the fatal path did not stop")
        return problems
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if (machine.mu.reg_read(UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry through a plain RET 8")
    if got_eax != want_row:
        problems.append(f"eax {got_eax:#x}, the model says {want_row:#x}")
    return problems


MUTATION_BENDS = {
    "mode1_gate_checked_first": {"gate_first": True},
    "index_bound_signed": {"signed_index": True},
    "kind0_reads_mode_base": {"kind0_uses_mode3": True},
    "zero_row_answered_not_fatal": {"zero_ptr_answered": True},
    "nonzero_kinds_collapse_to_mode": {"kinds_collapse": True},
    "stride_read_as_0x38": {"stride_wrong": True},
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
    rig = Rig(machine)
    for base in (BLOCK_A, BLOCK_B):
        machine.mu.mem_write(base, bytes(((i * 13) & 0xFF) | 0x80 for i in range(0x200)))
    rng = random.Random(args.seed)
    cases = [dict(fixed) for fixed in FIXED_CASES]
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        problems = verify(machine, rig, case)
        if problems:
            raise SystemExit(f"case {index}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} plr_token_row")

    if args.mutation_check:
        for name, bend in MUTATION_BENDS.items():
            caught = None
            for index, case in enumerate(cases):
                problems = verify(machine, rig, case, bend)
                if problems:
                    caught = (index, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {name} not caught")
            print(f"caught FUN_{ADDR:08x}.{name} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()