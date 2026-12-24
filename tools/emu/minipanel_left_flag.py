# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0047ea60 (minipanel_left_flag) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python minipanel_left_flag.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0047ea60

FUN_0047ea60 (0x47ea60..0x47eb4f, no arguments, plain RET). minipanel_layout.py cites
it as the left side of the mini-panel bar: FUN_0047f710 draws by which side a panel
is open (this one left, FUN_0047eb50 right), and it writes DAT_007bc96c with its
answer.

The body, seen in the disassembly of 0x47ea60..0x47eb4f (DumpBytes on 2026-12-14):
it walks fifteen fixed indices of the UI state table through FUN_004538d0 (the
getter behind DAT_007a27c0, an array read with ECX as index), stops at the first
nonzero result, stores 0 or 1 into DAT_007bc96c, then probes index 0x24 once more
and forces the flag to 1 when that one is up. Since 0x24 also sits inside the walk,
the closing force changes the answer only through an extra probe event. The return
value is the final flag.

    probe order: 0x17 0x19 0x1a 0xc 0x1c 0x1d 0x18 0x3 0x10 0x16 0x24 0x2 0xf 0x14 0x1b, then 0x24

The oracle runs game.exe's own code with FUN_004538d0 hooked as a recorder (plain
RET, ECX index), scripting one value per index. The observables are the ordered
probe events, the returned flag and DAT_007bc96c afterwards; a mutant plants one
wrong rule in the model and must disagree on a case. Checked directly by this
script with --mutation-check.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x47EA60
NAME = "minipanel_left_flag"
STATE_GETTER = 0x4538D0     # UI state table read, ECX index, plain RET
GLOBAL_FLAG = 0x7BC96C      # written with the answer (and forced to 1 by probe 0x24)
SENTINEL = 0xDEADBEEF

PROBES = (0x17, 0x19, 0x1A, 0x0C, 0x1C, 0x1D, 0x18, 0x03, 0x10, 0x16, 0x24, 0x02, 0x0F, 0x14, 0x1B)
FINAL_PROBE = 0x24


def plan(case, mutation=None):
    """The probe events and final flag the real function should produce."""
    state = case["state"]
    probes = list(PROBES)
    if mutation == "probe_order_swapped":
        probes[4], probes[5] = probes[5], probes[4]     # the two adjacent indices trade places
    elif mutation == "first_probe_skipped":
        probes = probes[1:]                             # the model drops the opening index
    events = []
    flag = 0
    for index in probes:
        value = state.get(index, 0) & 0xFFFFFFFF
        events.append(("probe", index, value))
        truthy = (value == 1) if mutation == "one_only_truthy" else value != 0
        if truthy:
            flag = 1
            if mutation == "short_circuit_disabled":
                continue               # the planted bug keeps probing all fifteen
            break

    skip_final = flag and mutation == "final_probe_skipped_when_flagged"
    final_value = state.get(FINAL_PROBE, 0) & 0xFFFFFFFF
    if not skip_final:
        events.append(("probe", FINAL_PROBE, final_value))
        if final_value:
            flag = 1
    return {"ret": flag, "global": flag, "events": events}


def fixed_cases():
    """Specs of the fake state tables; each also drives at least one mutant to disagree."""
    return [
        # an all-zero table: fifteen probes plus the final one, flag stays 0.
        {"state": {}},
        # a truthy value above 1 at the first index stops the walk there.
        {"state": {0x17: 3}},
        # nonzero at two positions; the walk stops at the earlier one.
        {"state": {0x1A: 8, 0x10: 2}},
        # all zero but index 0x24 up: the forced path sets the flag to 1.
        {"state": {0x24: 5}},
        # an early flag together with 0x24 up: the final probe still runs.
        {"state": {0x17: 1, 0x24: 6}},
        # a truthy value of 2 mid-walk: nonzero is what counts, not one.
        {"state": {0x18: 2}},
        # two adjacent probes nonzero in both orders' positions (the swap mutant diverges).
        {"state": {0x1C: 4, 0x1D: 5}},
        # only the last probed index is up.
        {"state": {0x1B: 9}},
    ]


def random_case(rng):
    state = {}
    for index in list(PROBES) + [rng.randrange(0, 0x25)]:
        if rng.random() < 0.35:
            state[index] = rng.choice([0, 1, 2, -1, 0x7FFFFFFF]) & 0xFFFFFFFF
    return {"state": state}


MUTATIONS = ("probe_order_swapped", "short_circuit_disabled", "one_only_truthy",
             "first_probe_skipped", "final_probe_skipped_when_flagged")


class Rig:
    """One emulator; each case scripts one value per probed index."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.state = {}
        self.events = []
        self.machine.hook(STATE_GETTER, self._state_get, 0)

    def _state_get(self, e):
        index = e.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        value = self.state.get(index, 0) & 0xFFFFFFFF
        self.events.append(("probe", index, value))
        return value

    def run(self, case):
        m = self.machine
        self.state = dict(case["state"])
        self.events = []
        m.w32(GLOBAL_FLAG, SENTINEL)
        ret = m.call(FUNC, limit=1_000_000) & 0xFFFFFFFF
        return {"ret": ret, "global": m.r32(GLOBAL_FLAG) & 0xFFFFFFFF, "events": list(self.events)}


def compare(got, expected, case):
    for key in ("ret", "global"):
        if got[key] != expected[key]:
            return (f"case FUN_{FUNC:08x} inputs={case!r} {key}: got={got[key]!r} "
                    f"want={expected[key]!r}")
    g, w = got["events"], expected["events"]
    if len(g) != len(w):
        return (f"case FUN_{FUNC:08x} inputs={case!r} events length: got={len(g)} want={len(w)}")
    for index in range(len(w)):
        if g[index] != w[index]:
            return (f"case FUN_{FUNC:08x} inputs={case!r} event {index}: "
                    f"got={g[index]!r} want={w[index]!r}")
    return None


def check(exe, seed, count, mutation=None):
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for case in cases:
        got = rig.run(case)
        expected = plan(case, mutation)
        difference = compare(got, expected, case)
        if difference:
            return difference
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != \
            "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf":
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()