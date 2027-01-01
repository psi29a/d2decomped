# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005042f0 (composite_set_mode) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python composite_set_mode.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005042f0

FUN_005042f0 is a fastcall (ECX a composite, EDX a mode) with a plain RET.
It walks the composite's COF list (+0xb8 points at a block whose first dword
is the first node; a node carries the COF record at +0 and the next node at
+4) for the first COF whose +4 equals the mode. Without one it returns 0 and
writes nothing. With one it reads the COF's +0x14 record and stores into the
composite: +0x20 the mode, +0xc that record's byte +1 (frames), +8 = 0,
+0x10 its dword +0x18 (speed), +5 its byte +2 (layers), and returns 1. A null
composite or a null +0x14 record takes the internal-error path (assert lines
0x8bf and 0x3dd, runtime-support.md "The internal-error path"), which exits
the game. Callers FUN_00438ad0, FUN_00439210, FUN_0043a460, FUN_005066c0 and
FUN_00504f80 (composite_set_look, which ends with this call).

The oracle builds the composite block with sentinel fields, the node chain
and the COF records with their +0x14 records, then reads the five composite
fields and the return. The assert reporter FUN_00408a60 is hooked to raise
FatalCall and the caller-address helper FUN_00408090 to answer 0; a fatal
case expects the raise.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5042f0               # composite_set_mode itself
ASSERT_CALLER = 0x408090      # returns its caller's return address, a plain RET (runtime-support.md)
ASSERT_REPORT = 0x408a60      # the internal-error reporter; exits the game
COMPOSITE_BLOCK = 0xc0        # covers +0xb8, the COF list pointer
COF_BLOCK = 0x20              # covers +0x14, the record pointer
SUB_BLOCK = 0x20              # covers +0x18, the speed dword
NODE_BLOCK = 8                # {the COF record, the next node}
HEAD_BLOCK = 8                # the block +0xb8 points at, its first dword the first node
LIMIT = 2000
# the sentinel fields the composite starts with, so a miss leaves them readable
SENTINELS = {"0x20": 0x11111111, "0xc": 0x22222222, "0x8": 0x33333333,
             "0x10": 0x44444444, "0x5": 0x5a}


class FatalCall(RuntimeError):
    """A game fatal path reached in a synthetic oracle case."""


def w8(machine, addr, value):
    machine.mu.mem_write(addr, struct.pack("<B", value & 0xFF))


def r8(machine, addr):
    return machine.read(addr, 1)[0]


class Rig:
    """The two assert-path hooks, installed once per emulator."""

    def __init__(self, machine):
        machine.hook(ASSERT_CALLER, lambda e: 0, 0)
        machine.hook(ASSERT_REPORT, self.on_report, 0)

    def on_report(self, e):
        raise FatalCall("fatal")


def build_case(machine, case):
    """Write the composite's sentinel fields, the node chain and the COF records."""
    composite = machine.alloc(COMPOSITE_BLOCK)
    machine.w32(composite + 0x20, SENTINELS["0x20"])
    machine.w32(composite + 0xc, SENTINELS["0xc"])
    machine.w32(composite + 8, SENTINELS["0x8"])
    machine.w32(composite + 0x10, SENTINELS["0x10"])
    w8(machine, composite + 5, SENTINELS["0x5"])
    case["composite"] = composite
    nodes = []
    for cof in case["cofs"]:
        record = machine.alloc(COF_BLOCK)
        machine.w32(record + 4, cof["mode"])
        sub = 0
        if not cof["sub_null"]:
            sub = machine.alloc(SUB_BLOCK)
            w8(machine, sub + 1, cof["frames"])
            w8(machine, sub + 2, cof["layers"])
            machine.w32(sub + 0x18, cof["speed"])
        machine.w32(record + 0x14, sub)
        node = machine.alloc(NODE_BLOCK)
        machine.w32(node + 0, record)
        nodes.append(node)
    for first, second in zip(nodes, nodes[1:]):
        machine.w32(first + 4, second)
    head = machine.alloc(HEAD_BLOCK)
    machine.w32(head + 0, nodes[0] if nodes else 0)
    machine.w32(composite + 0xb8, head)


def predict(case, bend=None):
    """The expected fatal flag, return and composite fields, from the inputs only.

    ``bend`` distorts the model; each bend must diverge somewhere.
    """
    if case["null_composite"] and bend != "null_composite_ignored":
        return {"fatal": True, "ret": None, "fields": None}
    found = None
    for cof in case["cofs"]:
        if cof["mode"] == case["mode_in"]:
            found = cof
            break
    if bend == "match_last":
        found = None
        for cof in case["cofs"]:
            if cof["mode"] == case["mode_in"]:
                found = cof
    if bend == "mode_not_compared" and case["cofs"]:
        found = case["cofs"][0]
    if found is not None and found["sub_null"] and bend != "sub_null_ignored":
        return {"fatal": True, "ret": None, "fields": None}
    if found is None or found["sub_null"]:
        if bend == "miss_still_writes" and found is None:
            fields = dict(SENTINELS)
            fields["0x20"] = case["mode_in"]
            return {"fatal": False, "ret": 1, "fields": fields}
        return {"fatal": False, "ret": 0, "fields": dict(SENTINELS)}
    fields = {
        "0x20": case["mode_in"],
        "0xc": found["frames"] & 0xFF,
        "0x8": 0,
        "0x10": found["speed"],
        "0x5": found["layers"] & 0xFF,
    }
    if bend == "mode_store_dropped":
        fields["0x20"] = SENTINELS["0x20"]
    if bend == "zero_store_dropped":
        fields["0x8"] = SENTINELS["0x8"]
    if bend == "frames_from_cof":       # the COF record's own byte +1 is zero in the block
        fields["0xc"] = 0
    if bend == "layers_from_cof":
        fields["0x5"] = 0
    if bend == "speed_from_cof":
        fields["0x10"] = 0
    ret = 1
    if bend == "return_zero_on_hit":
        ret = 0
    return {"fatal": False, "ret": ret, "fields": fields}


MUTATIONS = {
    "null_composite_ignored": "a null composite answers 0 instead of taking the internal-error path",
    "sub_null_ignored": "a null +0x14 record answers 0 instead of taking the internal-error path",
    "match_last": "the walk takes the last matching COF instead of the first",
    "mode_not_compared": "the walk takes the first COF whatever its mode",
    "frames_from_cof": "frames come from the COF record's own byte +1",
    "layers_from_cof": "layers come from the COF record's own byte +2",
    "speed_from_cof": "speed comes from the COF record's own +0x18",
    "mode_store_dropped": "+0x20 keeps its sentinel instead of the mode",
    "zero_store_dropped": "+8 keeps its sentinel instead of 0",
    "miss_still_writes": "the model stores the mode and returns 1 although no COF matched",
    "return_zero_on_hit": "the model returns 0 although the COF matched",
}


def make_case(rng):
    pool = [5, 7, 8, 11, rng.randrange(0x100)]
    cofs = [{
        "mode": rng.choice(pool),
        "sub_null": rng.random() < 0.15,
        "frames": rng.randrange(0, 0x100),
        "layers": rng.randrange(0, 0x100),
        "speed": rng.randrange(0, 0x10000),
    } for _ in range(rng.randrange(0, 4))]
    return {
        "mode_in": rng.choice(pool),
        "cofs": cofs,
        "null_composite": rng.random() < 0.1,
    }


FIXED_CASES = [
    # one COF matches: the fields come from its +0x14 record
    {"mode_in": 7, "null_composite": False, "cofs": [
        {"mode": 7, "sub_null": False, "frames": 0x11, "layers": 0x22, "speed": 0x1234}]},
    # the mode is not in the list: nothing written, 0 back
    {"mode_in": 8, "null_composite": False, "cofs": [
        {"mode": 7, "sub_null": False, "frames": 0x11, "layers": 0x22, "speed": 0x1234}]},
    # two COFs carry the mode: the first one wins
    {"mode_in": 7, "null_composite": False, "cofs": [
        {"mode": 7, "sub_null": False, "frames": 0x11, "layers": 0x22, "speed": 0x1234},
        {"mode": 7, "sub_null": False, "frames": 0x99, "layers": 0xaa, "speed": 0xbeef}]},
    # the matching COF's +0x14 record is null: the internal-error path
    {"mode_in": 7, "null_composite": False, "cofs": [
        {"mode": 7, "sub_null": True, "frames": 0, "layers": 0, "speed": 0}]},
    # a null composite: the internal-error path
    {"mode_in": 7, "null_composite": True, "cofs": [
        {"mode": 7, "sub_null": False, "frames": 0x11, "layers": 0x22, "speed": 0x1234}]},
    # the match is the second COF
    {"mode_in": 8, "null_composite": False, "cofs": [
        {"mode": 7, "sub_null": False, "frames": 0x11, "layers": 0x22, "speed": 0x1234},
        {"mode": 8, "sub_null": False, "frames": 0x33, "layers": 0x44, "speed": 0x5678}]},
    # an empty list: 0 back, nothing written
    {"mode_in": 7, "null_composite": False, "cofs": []},
    # the matched record's fields are zero: zeros go over the sentinels
    {"mode_in": 5, "null_composite": False, "cofs": [
        {"mode": 5, "sub_null": False, "frames": 0, "layers": 0, "speed": 0}]},
]


def observe(machine, case, ret, fatal):
    """What the run left: the fatal flag, the return and the five composite fields."""
    if fatal:
        return {"fatal": True, "ret": None, "fields": None}
    composite = case["composite"]
    return {
        "fatal": False,
        "ret": ret,
        "fields": {
            "0x20": machine.r32(composite + 0x20),
            "0xc": machine.r32(composite + 0xc),
            "0x8": machine.r32(composite + 8),
            "0x10": machine.r32(composite + 0x10),
            "0x5": r8(machine, composite + 5),
        },
    }


def first_diff(want, got):
    for key in want:
        if want[key] != got[key]:
            return f"{key}: the model says {want[key]!r}, the function gives {got[key]!r}"
    return None


def run_case(machine, case):
    build_case(machine, case)
    ecx = 0 if case["null_composite"] else case["composite"]
    try:
        ret = machine.call(FUNC, edx=case["mode_in"], ecx=ecx, limit=LIMIT)
    except FatalCall:
        return observe(machine, case, None, True)
    return observe(machine, case, ret, False)


def check_case(machine, case):
    got = run_case(machine, case)
    want = predict(case)
    diff = first_diff(want, got)
    if diff is not None:
        raise SystemExit(f"case {case}: {diff}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    got = run_case(machine, case)
    want = predict(case, bend=name)
    diff = first_diff(want, got)
    if diff is not None:
        return diff
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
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
    Rig(machine)                       # the assert-path hooks, installed once
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} composite_set_mode")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()
