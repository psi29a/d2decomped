# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's missile field read FUN_0064a190 (ret 4, one stack argument).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u missile_get_14.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0064a190

FUN_0064a190 (`missile_get_14`) reads the flags dword at `data + 0x14` out of a
missile request, with three gates before it: the pointer, the type word at `+0` being
3, and the data pointer at `+0x14`. A gate that fails answers 0 (measured 2026-12-14).
Its counterpart `FUN_0064a1c0`, named `missile_set_14` in names.tsv, walks the same
two hops and stores.

Three call sites (XrefsTo, 2026-12-14): `FUN_005ad730` asks it twice, once for bit 0
and once for bit 1, and raises the damage record's 0x20 and 0x80 accordingly
(`0x5ad88a`, `0x5ad897`; the chain fan_owner_events.py checks), and `FUN_0059fa30`
or's 2 into the result before storing it (`0x59fe96`).

The oracle builds the request and its data block in memory and runs the real function
on them with no hook, checking the returned dword.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x64A190
TYPE = 3
DATA_OFF = 0x14
FLAGS_OFF = 0x14


MASK32 = 0xFFFFFFFF


def sign16(value):
    """What MOVSX of the low word would leave in EAX."""
    word = value & 0xFFFF
    return (word - 0x10000) & MASK32 if word & 0x8000 else word


class CaseFailure(Exception):
    pass


class Case:
    """One request: the type word, a data block or none, and the flags dword."""

    def __init__(self, kind=TYPE, has_data=True, flags=0, null=False):
        self.kind = kind
        self.has_data = has_data
        self.flags = flags
        self.null = null


class Scene:
    def __init__(self, request, data, flags):
        self.request = request
        self.data = data
        self.flags = flags      # the dword the data block holds, or None


def prepare(machine, case):
    """The request block and its data; returns the Scene, or a null request pointer."""
    if case.null:
        return Scene(0, 0, None)
    request = machine.alloc(0x40)
    machine.w32(request, case.kind)
    data = 0
    flags = None
    if case.has_data:
        data = machine.alloc(0x40)
        flags = case.flags
        machine.w32(data + FLAGS_OFF, flags)
    machine.w32(request + DATA_OFF, data)
    return Scene(request, data, flags)


def model(case):
    """The flags dword, or 0 when a gate fails."""
    if case.null or case.kind != TYPE or not case.has_data:
        return 0
    return case.flags


def describe(scene):
    return f"request {scene.request:#x}, data {scene.data:#x}"


def verify(machine, scene, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    ret = machine.call(ADDR, scene.request)
    want = model(case)

    if claim == "null_request_answers_one":         # a null pointer would answer 1
        want = 1 if case.null else want
    elif claim == "type_gate_dropped":              # any type word would be read
        want = case.flags if case.has_data and not case.null else 0
    elif claim == "type_neighbour_counts":          # type 4 would pass the gate too
        want = case.flags if case.has_data and not case.null \
            and case.kind in (TYPE, TYPE + 1) else 0
    elif claim == "data_gate_dropped":              # a missing data block would answer the flags
        want = case.flags if case.kind == TYPE and not case.null else 0
    elif claim == "flags_offset_up":                # the dword at +0x18 would be read
        want = machine.r32(scene.data + FLAGS_OFF + 4) if scene.data else 0
    elif claim == "flags_offset_down":              # the dword at +0x10 would be read
        want = machine.r32(scene.data + FLAGS_OFF - 4) if scene.data else 0
    elif claim == "returns_request":                # the request pointer would come back
        want = scene.request
    elif claim == "returns_data":                   # the data pointer would come back
        want = scene.data
    elif claim == "sign_extended_word":             # the word at +0x14, sign extended
        want = sign16(case.flags) if case.has_data and not case.null else 0
    elif claim == "low_byte_only":                  # the low byte alone would come back
        want = (case.flags & 0xFF) if case.has_data and not case.null else 0
    elif claim is not None:
        raise ValueError(claim)

    if ret != want:
        raise CaseFailure(f"{describe(scene)}: real {ret:#x}, model wants {want:#x}")
    return ret


FIXED = (
    Case(null=True),                                         # a null request pointer
    Case(kind=0, flags=0x20),                               # type 0
    Case(kind=2, flags=0x20),                               # type 2, one below
    Case(kind=4, flags=0x20),                               # type 4, one above
    Case(kind=3, has_data=False, flags=0x20),               # the type is right, the data is missing
    Case(kind=2, has_data=False),
    Case(flags=0),                                          # the right shape, no flags
    Case(flags=1),                                          # bit 0, the record's 0x20
    Case(flags=2),                                          # bit 1, the record's 0x80
    Case(flags=3),
    Case(flags=0x80),
    Case(flags=0x10000),                                    # a bit above the byte the callers test
    Case(flags=0xFFFFFFFF),
)

CLAIMS = (
    "null_request_answers_one",
    "type_gate_dropped",
    "type_neighbour_counts",
    "data_gate_dropped",
    "flags_offset_up",
    "flags_offset_down",
    "returns_request",
    "returns_data",
    "sign_extended_word",
    "low_byte_only",
)


def build(machine, seed, rng):
    """A random request: a type near 3, a data block, and flags around the tested bits."""
    kind = rng.choice((2, 3, 3, 3, 4, 0))
    has_data = rng.randrange(5) != 0
    flags = rng.choice((0, 1, 2, 3, 0x80, 0x100, 0x10000, 0xFFFEFFFF, rng.getrandbits(32)))
    return Case(kind, has_data, flags)


def main():
    parser = argparse.ArgumentParser(description="the missile request field read")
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

    made = 0
    for case in FIXED:
        scene = prepare(machine, case)
        try:
            verify(machine, scene, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = build(machine, args.seed + made, rng)
        scene = prepare(machine, case)
        try:
            verify(machine, scene, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0064a190 missile_get_14")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            note = ""
            for probe in range(40):
                case = FIXED[probe % len(FIXED)]
                scene = prepare(machine, case)
                try:
                    verify(machine, scene, case, claim)
                except CaseFailure as err:
                    caught = True
                    note = str(err)
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0064a190.{claim} — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()