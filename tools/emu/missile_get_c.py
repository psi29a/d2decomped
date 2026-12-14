# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's missile level read FUN_0064a210 (ret 4, one stack argument).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u missile_get_c.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0064a210

FUN_0064a210 (`missile_get_c`) reads the word at `data + 0xc` of a missile request and
sign-extends it, behind the same three gates as `FUN_0064a190` (`missile_get_14`):
the pointer, the type word at `+0` being 3, and the data pointer at `+0x14`. A gate
that fails answers 0 (measured 2026-12-14). Its setter is `FUN_0064a1e0`, named
`missile_set_c` in names.tsv; its neighbour `FUN_0064a280` reads the word at
`data + 0xa`, which collision.md:2449 pairs with this one as the missile's own
skill and level.

XrefsTo counts 162 references and gaps.tsv lists 72 ported callers, so the oracle
keeps to the function itself: it builds the request and its data block in memory,
runs the real function with no hook and checks the returned dword, negative values
included.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x64A210
TYPE = 3
DATA_OFF = 0x14
LEVEL_OFF = 0xC
SKILL_OFF = 0xA
ABOVE_OFF = 0xE
ABOVE_WORD = 0xBEEF


class CaseFailure(Exception):
    pass


MASK32 = 0xFFFFFFFF


def sign16(value):
    """What MOVSX of the low word would leave in EAX."""
    word = value & 0xFFFF
    return (word - 0x10000) & MASK32 if word & 0x8000 else word


class Case:
    """One request: the type word, a data block or none, and the two words it carries."""

    def __init__(self, kind=TYPE, has_data=True, level=0, skill=0, null=False):
        self.kind = kind
        self.has_data = has_data
        self.level = level
        self.skill = skill
        self.null = null


class Scene:
    def __init__(self, request, data):
        self.request = request
        self.data = data


def prepare(machine, case):
    """The request block and its data; returns the Scene."""
    if case.null:
        return Scene(0, 0)
    request = machine.alloc(0x40)
    machine.w32(request, case.kind)
    data = 0
    if case.has_data:
        data = machine.alloc(0x40)
        machine.mu.mem_write(data + LEVEL_OFF, (case.level & 0xFFFF).to_bytes(2, "little"))
        machine.mu.mem_write(data + SKILL_OFF, (case.skill & 0xFFFF).to_bytes(2, "little"))
        machine.mu.mem_write(data + ABOVE_OFF, (ABOVE_WORD).to_bytes(2, "little"))
        machine.w32(data + 0x14, 0x20)
    machine.w32(request + DATA_OFF, data)
    return Scene(request, data)


def model(case):
    """The sign-extended level word, or 0 when a gate fails."""
    if case.null or case.kind != TYPE or not case.has_data:
        return 0
    return sign16(case.level)


def describe(scene):
    return f"request {scene.request:#x}, data {scene.data:#x}"


def verify(machine, scene, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    ret = machine.call(ADDR, scene.request)
    want = model(case)

    if claim == "null_request_answers_one":         # a null pointer would answer 1
        want = 1 if case.null else want
    elif claim == "type_gate_dropped":              # any type word would be read
        want = sign16(case.level) if case.has_data and not case.null else 0
    elif claim == "type_neighbour_counts":          # type 4 would pass the gate too
        want = sign16(case.level) if case.has_data and not case.null \
            and case.kind in (TYPE, TYPE + 1) else 0
    elif claim == "data_gate_dropped":              # a missing data block would answer the level
        want = sign16(case.level) if case.kind == TYPE and not case.null else 0
    elif claim == "zero_extend_word":               # MOVZX would leave the word unsigned
        want = (case.level & 0xFFFF) if case.has_data and not case.null else 0
    elif claim == "low_byte_only":                  # the low byte alone would come back
        want = (case.level & 0xFF) if case.has_data and not case.null else 0
    elif claim == "reads_the_skill_word":           # data + 0xa would be read
        want = sign16(case.skill) if case.has_data and not case.null else 0
    elif claim == "level_offset_up":                # the word at +0xe would be read
        want = sign16(ABOVE_WORD) if case.has_data and not case.null else 0
    elif claim == "returns_data":                   # the data pointer would come back
        want = scene.data
    elif claim is not None:
        raise ValueError(claim)

    if ret != want:
        raise CaseFailure(f"{describe(scene)}: real {ret:#x}, model wants {want:#x}")
    return ret


FIXED = (
    Case(null=True),                                         # a null request pointer
    Case(kind=0, level=3),                                   # type 0
    Case(kind=2, level=3),                                   # type 2, one below
    Case(kind=4, level=3),                                   # type 4, one above
    Case(kind=3, has_data=False, level=3),                   # the type is right, the data is missing
    Case(level=0),                                           # the right shape, a zero level
    Case(level=1),
    Case(level=0x7FFF),                                      # the largest positive word
    Case(level=0x8000),                                      # sign-extends to -32768
    Case(level=0xFFFF),                                      # sign-extends to -1
    Case(level=0xFF00),                                      # sign-extends to -256
    Case(level=5, skill=9),                                  # the skill word differs from the level
    Case(level=0, skill=7),
)

CLAIMS = (
    "null_request_answers_one",
    "type_gate_dropped",
    "type_neighbour_counts",
    "data_gate_dropped",
    "zero_extend_word",
    "low_byte_only",
    "reads_the_skill_word",
    "level_offset_up",
    "returns_data",
)


def build(machine, seed, rng):
    """A random request: a type near 3, a data block, and words around the sign boundary."""
    kind = rng.choice((2, 3, 3, 3, 4, 0))
    has_data = rng.randrange(5) != 0
    level = rng.choice((0, 1, 2, 5, 0x7FFF, 0x8000, 0xFFFF, 0xFF00, rng.getrandbits(16)))
    skill = rng.choice((0, 1, 7, 9, rng.getrandbits(16)))
    return Case(kind, has_data, level, skill)


def main():
    parser = argparse.ArgumentParser(description="the missile level read")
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
    print(f"ok: {made} cases for FUN_0064a210 missile_get_c")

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
            print(f"caught FUN_0064a210.{claim} — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()