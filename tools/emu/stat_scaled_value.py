# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064aba0 (stat_scaled_value) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python stat_scaled_value.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064aba0

`FUN_0064aba0` (`0x64aba0..0x64ac30`, 145 bytes, a plain `RET` with no prologue)
scales a value by one of the client's own stats. Its inputs arrive in registers:
the code in ECX, the unit in EAX and the value to scale in ESI. From
`Disasm.java 0x64aba0..0x64ac30` on 2026-12-22:

    0064aba0  the code minus 1 compared unsigned against 0xb; above it and the
              call answers 0 through XOR EAX,EAX / RET
    0064abac  MOVZX ECX, byte[ECX + 0x64ac48]: a row index out of twelve bytes
              (00 01 04 02 03 04 04 04 04 04 04 02) and then
              JMP [ECX*4 + 0x64ac34], five entries: the four arms below and the
              answer of 0
    each arm  unit_stat_value(unit in EAX, a stat id, layer 0) through
              FUN_00625480 (RET 0xc); a zero answer leaves through that same
              answer of 0, otherwise MulDiv(ESI, the answer, 100) through
              FUN_00483360 (ECX and EDX plus one stack word) answers and its
              result comes back in EAX

The row table picks a stat id per code: 1 for 0x149, 2 for 0x14a, 4 for 0x14b,
5 for 0x14c and 12 for 0x14b; codes 3 and 6 through 11 map to the row whose
entry is the answer of 0. `XrefsTo 0x64aba0` lists two call sites, `0x64b987`
and `0x64b997`, both in `FUN_0064b860`: it loads a code and a unit and adds each
answer into one of its own two accumulators.

## The oracle

The rig hooks the two callees — `unit_stat_value` with the three words of its
`RET 0xc`, and `MulDiv` with ECX, EDX and its stack word — and answers each from
the case. The observables are the ordered calls with their arguments: which
stat id the lookup is asked for, which unit and layer it is handed, and both
operands of the scaling with its divisor. Seventeen fixed cases take one for each code
the range accepts, then the code below it, the code above it, a stat that
answers 0, a negative value to scale and a value equal to that answer. `--mutation-check` plants twelve model
defects and requires a run to catch one: `the_code_index_is_not_decremented`,
`the_code_bound_is_ten_instead_of_eleven`,
`the_stat_of_the_first_code_is_another_one`,
`the_stat_of_the_last_mapping_is_another_one`,
`the_codes_without_a_stat_ask_for_one`,
`the_zero_stat_answer_still_scales`,
`the_layer_handed_the_stat_lookup_is_not_zero`,
`the_unit_is_not_handed_to_the_stat_lookup`,
`the_operands_of_the_scaling_switch_places`,
`the_scaling_divisor_is_another_number`,
`the_stat_lookup_gets_the_code_as_its_stat` and
`the_codes_above_twelve_are_clamped_to_the_last_row`.

Run it with `cd tools/emu && ./.venv/bin/python stat_scaled_value.py --exe
/path/to/game.exe [--count N] [--mutation-check]`. The d2d side of this scaling
is not compared here; skills.md documents MulDiv's own arithmetic.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x64ABA0
NAME = "stat_scaled_value"

STAT_VALUE = 0x625480         # unit_stat_value(unit, stat id, layer): RET 0xc
MUL_DIV = 0x483360            # MulDiv(ECX, EDX, one stack word): RET 0x4

# The twelve row bytes at 0x64ac48 and the five entries of the jump table at
# 0x64ac34, read out of game.exe; None is the entry whose arm answers 0.
ROW_INDEXES = (0, 1, 4, 2, 3, 4, 4, 4, 4, 4, 4, 2)
ROW_STATS = (0x149, 0x14A, 0x14B, 0x14C, None)
FIRST_CODE = 1                # the code whose row byte sits at index 0
LAST_CODE = 12                # and the last one the range accepts
SCALING_DIVISOR = 0x64        # the stack word each arm of the jump table hands MulDiv
NO_STAT_INDEX = 4             # the row whose jump-table entry answers 0

CALL_LIMIT = 300


class CaseFailure(Exception):
    """A difference between a run and the model."""


def _u32(value):
    return value & 0xFFFF_FFFF


def stat_of(code, claim=None):
    """The stat id one code asks for: None where no arm reaches a lookup."""
    index = code - FIRST_CODE
    if claim == "the_code_index_is_not_decremented":
        index = code
    elif claim == "the_stat_lookup_gets_the_code_as_its_stat":
        return code
    if 0 <= index < len(ROW_INDEXES):
        row = ROW_INDEXES[index]
    elif claim == "the_codes_above_twelve_are_clamped_to_the_last_row" and index >= len(ROW_INDEXES):
        row = ROW_INDEXES[-1]
    else:
        return None
    if claim == "the_stat_of_the_first_code_is_another_one" and code == FIRST_CODE:
        return 0x14A
    if claim == "the_stat_of_the_last_mapping_is_another_one" and code == LAST_CODE:
        return 0x14A
    return ROW_STATS[row]


def in_range(code, claim=None):
    """Whether the unsigned range check at the entry lets a code through."""
    index = code - FIRST_CODE
    if claim == "the_code_index_is_not_decremented":
        index = code
    if claim == "the_code_bound_is_ten_instead_of_eleven":
        return 0 <= index <= 10
    return 0 <= index <= 11


def expected(case, claim=None):
    """What one case hands over: its calls in order and the answer it gets back."""
    code = case["code"]
    # a mutant that clamps past the last code keeps them inside the range check too
    clamped = claim == "the_codes_above_twelve_are_clamped_to_the_last_row" and code > LAST_CODE
    if not in_range(code, claim) and not clamped:
        return {"calls": (), "eax": 0}

    stat = stat_of(code, claim)
    asks_anyway = claim == "the_codes_without_a_stat_ask_for_one"
    if stat is None and not asks_anyway:
        return {"calls": (), "eax": 0}
    asked = ROW_STATS[ROW_INDEXES[0]] if stat is None else stat

    layer = 1 if claim == "the_layer_handed_the_stat_lookup_is_not_zero" else 0
    unit = 0 if claim == "the_unit_is_not_handed_to_the_stat_lookup" else _u32(case["unit"])
    calls = [("stat", unit, asked, layer)]

    answer = case["stat_answer"]
    divisor = SCALING_DIVISOR + (1 if claim == "the_scaling_divisor_is_another_number" else 0)
    scaled_a, scaled_b = _u32(case["value"]), _u32(answer)
    if claim == "the_operands_of_the_scaling_switch_places":
        scaled_a, scaled_b = scaled_b, scaled_a
    if answer or claim == "the_zero_stat_answer_still_scales":
        calls.append(("muldiv", scaled_a, scaled_b, divisor))
        return {"calls": tuple(calls), "eax": _u32(case["scaled_answer"])}
    return {"calls": tuple(calls), "eax": 0}


class Rig:
    """The emulated game with the stat lookup and MulDiv hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.stat_answer = 0
        self.scaled_answer = 0
        machine.hook(STAT_VALUE, self.on_stat_value, 3)
        machine.hook(MUL_DIV, self.on_mul_div, 1)

    def on_stat_value(self, machine):
        """The unit, the stat id and the layer it was handed."""
        self.calls.append(("stat", _u32(machine.arg(0)), _u32(machine.arg(1)), _u32(machine.arg(2))))
        return self.stat_answer

    def on_mul_div(self, machine):
        """Both operands of the scaling and its divisor."""
        self.calls.append(("muldiv", _u32(machine.mu.reg_read(emu.UC_X86_REG_ECX)),
                           _u32(machine.mu.reg_read(emu.UC_X86_REG_EDX)), _u32(machine.arg(0))))
        return self.scaled_answer


def verify(machine, rig, case, claim=None):
    """One run of the real function against the model's expectation."""
    rig.calls = []
    rig.stat_answer = _u32(case["stat_answer"])
    rig.scaled_answer = _u32(case["scaled_answer"])
    machine.call(FUNC, ecx=_u32(case["code"]),
                 regs={"eax": _u32(case["unit"]), "esi": _u32(case["value"])}, limit=CALL_LIMIT)

    want = expected(case, claim)
    got = {"calls": tuple(rig.calls), "eax": _u32(machine.mu.reg_read(UC_X86_REG_EAX))}
    for label in ("calls", "eax"):
        if got[label] != want[label]:
            raise CaseFailure(f"{label}: got {got[label]!r} want {want[label]!r}")


def make_case(machine, rng, **overrides):
    """A code with a unit and a value to scale."""
    case = {"code": rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13)),
            "unit": _u32(machine.alloc(0x100)),
            "value": rng.choice((0, 1, -1, 100, -40_000, rng.randrange(-1 << 16, 1 << 16))),
            "stat_answer": rng.choice((0, 0, 1, 50, 0x100, rng.randrange(1 << 16))),
            "scaled_answer": rng.choice((0, 7, -3, rng.randrange(-1 << 20, 1 << 20)))}
    case.update(overrides)
    return case


def fixed_cases(machine):
    """Every code the range accepts, the two outside it and the shapes around them."""
    def case(**overrides):
        base = {"unit": _u32(machine.alloc(0x100)), "value": 40_000, "code": 1,
                "stat_answer": 75, "scaled_answer": 30_000}
        base.update(overrides)
        return base

    return [
        case(code=code) for code in range(FIRST_CODE, LAST_CODE + 1)
    ] + [
        case(code=0),                                        # below the range
        case(code=LAST_CODE + 1),                            # above it
        case(code=1, stat_answer=0),                         # a stat that answers 0
        case(code=5, value=-40_000),                         # a negative value to scale
        case(code=4, value=75),                              # a value equal to the stat's answer
    ]


MUTATIONS = ("the_code_index_is_not_decremented", "the_code_bound_is_ten_instead_of_eleven",
             "the_stat_of_the_first_code_is_another_one", "the_stat_of_the_last_mapping_is_another_one",
             "the_codes_without_a_stat_ask_for_one", "the_zero_stat_answer_still_scales",
             "the_layer_handed_the_stat_lookup_is_not_zero", "the_unit_is_not_handed_to_the_stat_lookup",
             "the_operands_of_the_scaling_switch_places", "the_scaling_divisor_is_another_number",
             "the_stat_lookup_gets_the_code_as_its_stat",
             "the_codes_above_twelve_are_clamped_to_the_last_row")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases(machine)
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(machine, rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                verify(machine, rig, case, claim)
            except CaseFailure as err:
                return f"case {index} code={case['code']}: {err}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} ({NAME}, {len(fixed)} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()