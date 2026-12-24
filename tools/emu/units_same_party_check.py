#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004c5910: Check whether two units belong to the same party via roster lookup.

    cd tools/emu && .venv/bin/python units_same_party_check.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c5910
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004C5910
MONSTER_OWNER = 0x00479150
ROSTER_SAME_PARTY = 0x0047A520
CALL_LIMIT = 20000

CLAIMS = (
    "null_b_zero_id",
    "null_a_zero_id",
    "skip_monster_lookup",
    "monster_lookup_on_non_1",
    "no_early_return_neg1",
    "no_bool_normalize",
)


def model(has_a, id_a, has_b, type_b, id_b, owner_ret, party_ret, defect=None):
    events = []
    if not has_b:
        eff_b = 0 if defect == "null_b_zero_id" else 0xFFFFFFFF
    else:
        eff_b = id_b
        do_lookup = type_b == 1
        if defect == "skip_monster_lookup":
            do_lookup = False
        elif defect == "monster_lookup_on_non_1":
            do_lookup = True
        if do_lookup:
            events.append(("owner", id_b))
            eff_b = owner_ret
            if eff_b == 0xFFFFFFFF and defect != "no_early_return_neg1":
                return 0, tuple(events)

    if not has_a:
        eff_a = 0 if defect == "null_a_zero_id" else 0xFFFFFFFF
    else:
        eff_a = id_a

    events.append(("party", eff_a, eff_b))
    ret = party_ret if defect == "no_bool_normalize" else (1 if party_ret != 0 else 0)
    return ret, tuple(events)


def fixed_cases():
    return [
        (False, 0, False, 0, 0, 0, 0),
        (False, 0, False, 0, 0, 0, 5),
        (True, 0x11, False, 0, 0, 0, 1),
        (False, 0, True, 0, 0x22, 0, 1),
        (True, 0x11, True, 0, 0x22, 0, 0),
        (True, 0x11, True, 0, 0x22, 0, 7),
        (True, 0x11, True, 1, 0x33, 0x44, 3),
        (True, 0x11, True, 1, 0x33, 0xFFFFFFFF, 1),
        (False, 0, True, 1, 0x33, 0xFFFFFFFF, 1),
        (True, 0x11, True, 2, 0x55, 0x66, 2),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        has_a = rng.choice((True, True, False))
        id_a = rng.randint(0, 0xFFFF)
        has_b = rng.choice((True, True, False))
        type_b = rng.choice((0, 1, 1, 2, 3))
        id_b = rng.randint(0, 0xFFFF)
        owner_ret = rng.choice((0xFFFFFFFF, rng.randint(1, 0xFFFF)))
        party_ret = rng.choice((0, 1, 2, 0x80000001))
        cases.append((has_a, id_a, has_b, type_b, id_b, owner_ret, party_ret))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4C5910)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit_a = machine.alloc(0x20)
    unit_b = machine.alloc(0x20)
    state = {"owner_ret": 0, "party_ret": 0, "events": []}

    def hook_owner(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append(("owner", ecx))
        return state["owner_ret"]

    def hook_party(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("party", ecx, edx))
        return state["party_ret"]

    machine.hook(MONSTER_OWNER, hook_owner, 0)
    machine.hook(ROSTER_SAME_PARTY, hook_party, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_a, id_a, has_b, type_b, id_b, owner_ret, party_ret in cases:
        state["owner_ret"] = owner_ret
        state["party_ret"] = party_ret
        state["events"].clear()
        if has_a:
            machine.view("unit", unit_a).id = id_a & 0xFFFFFFFF
        if has_b:
            machine.view("unit", unit_b).type = type_b
            machine.view("unit", unit_b).id = id_b & 0xFFFFFFFF
        ret = machine.call(
            FUNC,
            ecx=unit_a if has_a else 0,
            edx=unit_b if has_b else 0,
            limit=CALL_LIMIT,
        )
        actuals.append((ret, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
