# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004df980 (sound state enabled check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sound_state_enabled.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004df980

FUN_004df980 takes no arguments and returns EAX 0 or 1 (XOR for the zero,
MOV EAX,1 for the hit). It first reads the dword gate DAT_0x7c8c78 — the
"sound present" flag FUN_004df880 also returns verbatim (menu.md's enabled
functions list) — and zero ends with 0 without any further call. Otherwise it
calls sound_get_8817ac (FUN_00514c90, the getter of DAT_0x8817ac) and returns 1
only when that value is exactly 1 or exactly 2; any other value gives 0.

The only call sites are FUN_0047ce50 at 0x47ce53 (stores the result into the
record's +0x124) and a tail jump to T90 at 0x47ce60; menu.md describes that
neighbourhood as the audio option init region.

The harness writes the gate dword per case, hooks sound_get_8817ac with a
per-case value and counts its calls (zero when the gate is clear, one
otherwise), then compares EAX against the model. Draws use gate values 0, 1,
-1 and other nonzero dwords; state values 0..3 plus extremes so states near
the accepted pair are covered on both sides. Mutants: accept only exactly 1,
run the lookup even with a clear gate, and invert the gate's meaning; each
must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4DF980

GATE_G = 0x7C8C78               # dword "sound present" flag (FUN_004df880 returns it)
GETTER = 0x514C90               # sound_get_8817ac: returns DAT_0x8817ac


def model(gate_bits, state_bits, mutation):
    gate_set = gate_bits != 0
    if mutation == "gate_inverted":                  # bug: the zero flag gates instead
        gate_set = gate_bits == 0
    called = gate_set or mutation == "gate_ignored"  # bug: the lookup runs regardless
    if not called:
        return 0, False
    state_true = state_bits in (1, 2)
    if mutation == "state_exactly_one":              # bug: state 2 no longer counts
        state_true = state_bits == 1
    return int(state_true), True


MUTATIONS = ("state_exactly_one", "gate_ignored", "gate_inverted")


def run_case(machine, state, gate_bits, state_bits, mutation):
    machine.w32(GATE_G, gate_bits)
    state["calls"] = 0
    want, expect_call = model(gate_bits, state_bits, mutation)

    result = machine.call(ADDR, limit=2_000)

    problems = []
    if (state["calls"] == 1) != expect_call:
        problems.append(f"getter called {state['calls']} time(s), want {1 if expect_call else 0}")
    if result & 0xFFFFFFFF != want:
        problems.append(f"EAX={result & 0xFFFFFFFF:#x} want {want:#x}")
    return problems


def draw_cases(rng, count):
    cases = []
    gates = (0, 1, -1 & 0xFFFFFFFF, 2, rng.randrange(1 << 32))
    states = (0, 1, 2, 3, 4, -1 & 0xFFFFFFFF, 0x7FFFFFFF, rng.randrange(5))
    for _ in range(count):
        cases.append((rng.choice(gates), rng.choice(states)))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    state = {"calls": 0, "value": [1]}

    def getter(e):
        state["calls"] += 1
        return state["value"][0] & 0xFFFFFFFF

    machine.hook(GETTER, getter, 0)

    saved_gate = machine.r32(GATE_G)
    try:
        cases = draw_cases(rng, args.count)

        for number, (gate, st) in enumerate(cases):
            state["value"][0] = st
            problems = run_case(machine, state, gate, st, None)
            if problems:
                raise SystemExit(f"case {number}: gate={gate:#x} state={st:#x}: " + "; ".join(problems))
        print(f"ok: {len(cases)} cases of FUN_004df980 (sound_state_enabled)")

        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = None
                for number, (gate, st) in enumerate(cases):
                    state["value"][0] = st
                    problems = run_case(machine, state, gate, st, mutation)
                    if problems:
                        caught = (number, problems[0])
                        break
                if caught is None:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught {mutation}: case {caught[0]} {caught[1]}")
    finally:
        machine.w32(GATE_G, saved_gate)


if __name__ == "__main__":
    main()