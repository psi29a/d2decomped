# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's quake-decal forwarder, FUN_004cecc0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u quake_decal_forward.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004cecc0

collision.md:2486 reads FUN_004cecc0 as a fastcall wrapper: ECX and EDX go through
unchanged, the first stack word is a record id, and the gate is the second stack word.
A gate in [0xc9, 0xe1) calls `FUN_004cea00` twice with 6; a gate outside that range and
a multiple of 4 calls it once with 0x14; any other gate is a no-op. Its caller
`FUN_004d5310` (andycontrol0) passes the record's +0x22 short and the missile age.

The body calls nothing but `FUN_004cea00`, so the oracle hooks it, records every
(unit, missile, row, magnitude) it receives and answers a fixed word. The real call
then checks that list, the EAX the wrapper leaves behind — the last forwarded call's
result, or on the no-op path the gate-derived result masked() gives — the
`RET 0x8` stack and the preserved EBX, ESI, EDI and EBP.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4CECC0
FORWARD = 0x4CEA00                      # FUN_004cea00, the sole callee
ROW_LOW, ROW_HIGH = 0xC9, 0xE0          # the gated range, both ends in
ROW_SPAN = 0x17                         # CMP ECX, 0x17 / JA on (row - ROW_LOW)
MAG_TWICE, MAG_ONCE = 6, 0x14
MASK = 3                                # the multiple-of-four test
STACK_ARGS = 2
ECX_IN, EDX_IN = 0x210040, 0x210880     # the unit and the missile, forwarded as they come
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344
FORWARD_ANSWER = 0x1A2B3C4C
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Case:
    """One call: the record id and the gating value, both on the stack."""

    def __init__(self, row, gate):
        self.row = row & 0xFFFFFFFF
        self.gate = gate & 0xFFFFFFFF


class World:
    """The rig: FUN_004cea00 replaced by a recorder."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        machine.hook(FORWARD, self.forward, STACK_ARGS)

    def reset(self):
        self.calls = []

    def forward(self, machine):
        """One forwarded call: the unit and missile in registers, two words on the stack."""
        mu = machine.mu
        self.calls.append((mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                           machine.arg(0), machine.arg(1)))
        return FORWARD_ANSWER


def entry_stack():
    """The ESP machine.call starts FUN_004cecc0 at: a return word plus the two stack args."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + STACK_ARGS)


def gated(row, claim):
    """The gate value the branch test sees, for one claim."""
    if claim == "row_range_upper_exclusive":
        return (row - ROW_LOW) < ROW_SPAN - 1
    if claim == "row_range_lower_off_by_one":
        return (row - (ROW_LOW - 1)) & 0xFFFFFFFF <= ROW_SPAN
    return (row - ROW_LOW) & 0xFFFFFFFF <= ROW_SPAN


def multiple(gate, claim):
    """The multiple-of-four test as one claim bends it."""
    if claim == "multiple_test_dropped":
        return True
    if claim == "multiple_test_bit_wrong":
        return (gate & 4) == 0
    if claim == "multiple_test_inverted":
        return (gate & MASK) != 0
    if claim == "sign_bit_ignored":
        return (gate & MASK) == 0 and gate < 0x80000000
    return (gate & MASK) == 0


def masked(gate, claim=None):
    """The EAX the no-op path leaves: the masked gate, run through the sign arithmetic."""
    value = gate & 0x80000003
    if value < 0x80000000:
        return value
    if claim == "no_op_path_eax_wrong":
        return (value - 1) & 0xFFFFFFFF
    return (((value - 1) | 0xFFFFFFFC) + 1) & 0xFFFFFFFF


def model(case, claim=None):
    """The forwarded calls and the answer, from the case alone."""
    row = case.row
    if claim == "row_id_forwarded_wrong":
        row = (row + 1) & 0xFFFFFFFF
    elif claim == "gate_forwarded_as_the_row_id":
        row = case.gate
    unit = 0 if claim == "unit_forward_dropped" else ECX_IN
    missile = 0 if claim == "missile_forward_dropped" else EDX_IN

    calls = []
    if gated(case.gate, claim):
        magnitude = MAG_ONCE if claim == "magnitude_twice_wrong" else MAG_TWICE
        for _ in range(1 if claim == "second_call_dropped" else 2):
            calls.append((unit, missile, row, magnitude))
    elif multiple(case.gate, claim):
        magnitude = MAG_TWICE if claim == "magnitude_once_wrong" else MAG_ONCE
        calls.append((unit, missile, row, magnitude))

    if calls:
        answer = FORWARD_ANSWER
    elif claim == "answer_dropped":
        answer = 0
    elif claim == "answer_returns_the_row_id":
        answer = case.row
    else:
        answer = masked(case.gate, claim)       # the no-op path leaves its own EAX behind
    return calls, answer


CLAIMS = (
    "row_range_upper_exclusive",
    "row_range_lower_off_by_one",
    "second_call_dropped",
    "magnitude_twice_wrong",
    "magnitude_once_wrong",
    "multiple_test_dropped",
    "multiple_test_bit_wrong",
    "multiple_test_inverted",
    "sign_bit_ignored",
    "row_id_forwarded_wrong",
    "gate_forwarded_as_the_row_id",
    "unit_forward_dropped",
    "missile_forward_dropped",
    "answer_dropped",
    "answer_returns_the_row_id",
    "no_op_path_eax_wrong",
)


def fixed_cases():
    """(name, Case): both branches, their edges, and the no-op gate."""
    return [
        ("row_low_edge", Case(0xC9, 0xC9)),
        ("row_high_edge", Case(0x22, 0xE0)),
        ("row_range_interior", Case(7, 0xD0)),
        ("just_below_the_range", Case(0x1e, 0xC8)),
        ("just_above_the_range", Case(0x1e, 0xE1)),
        ("multiple_of_four", Case(0x20, 0x100)),
        ("gate_not_a_multiple", Case(0x20, 0x101)),
        ("zero_gate", Case(9, 0)),
        ("zero_row_in_the_range", Case(0, 0xCD)),
        ("negative_gate_multiple_of_four", Case(0x22, 0x80000004)),
        ("negative_gate_not_a_multiple", Case(0x22, 0x80000002)),
        ("negative_gate_outside_the_range_multiple_of_four", Case(1, 0xFFFFFFD0)),
    ]


def random_cases(rng, count):
    cases = []
    edges = [0, 1, 2, 3, 4, 0xC7, 0xC8, 0xC9, 0xCA, 0xDF, 0xE0, 0xE1, 0xE2,
             0x100, 0x101, 0x7FFFFFFC, 0x80000000, 0x80000004, 0xFFFFFFFC]
    for _ in range(count):
        gate = rng.choice(edges) if rng.randrange(2) else rng.getrandbits(32)
        row = rng.choice(edges[:14]) if rng.randrange(2) else rng.randrange(0x40)
        cases.append(("random", Case(row, gate)))
    return cases


def describe(case):
    return f"row={case.row:#x} gate={case.gate:#x}"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.reset()
    sp = entry_stack()
    calls, want_answer = model(case, claim)
    machine.call(ADDR, case.row, case.gate, ecx=ECX_IN, edx=EDX_IN, limit=CALL_LIMIT,
                 regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN})
    diffs = []
    if world.calls != calls:
        diffs.append(f"the forwarder sent {world.calls}, the model wants {calls}")
    answer = machine.mu.reg_read(UC_X86_REG_EAX)
    if answer != want_answer:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4 + 4 * STACK_ARGS:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4 + 4 * STACK_ARGS:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN),
                                 (UC_X86_REG_EDI, EDI_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the quake-decal forwarder of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_004cecc0 quake_decal_forward")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_004cecc0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
