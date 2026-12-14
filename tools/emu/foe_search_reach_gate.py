# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's reach gate around the target search, FUN_005dde50.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u foe_search_reach_gate.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 005dde50

FUN_005dde50 (foe_search_reach_gate) is fastcall (ECX the game, EDX the monster) with
four stack words: the AI control, the out-distance word, the out-in-melee word and a
reach. It runs the target search FUN_005dd7f0 (monster-ai.md:95: fastcall ECX game,
EDX monster; stack: AI control, out distance, out in-melee) and returns its answer
only when the distance the search wrote is within the reach; otherwise it returns 0.
pet-ai.md:74 reads this as the second foe pass, "only if within 0x18".

The search itself walks the unit lists, so the oracle replaces it with a hook that
records the three words and the two registers it was given, writes a planted distance
and in-melee value into the two out words and returns a planted answer. What is
checked here is the wrapper: which word goes into which slot, which registers travel
on, and the reach compare.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5DDE50
SEARCH = 0x5DD7F0
MASK32 = 0xFFFFFFFF
BLOCK = 0x20


class CaseFailure(Exception):
    pass


class Case:
    """One call: what the planted search answers and the reach the caller sets."""

    def __init__(self, found=1, distance=8, melee=0, limit=0x18):
        self.found = found
        self.distance = distance
        self.melee = melee
        self.limit = limit


class Search:
    """Stands in for FUN_005dd7f0: three stack words, two registers, two out words."""

    def __init__(self, machine):
        self.case = Case()
        self.calls = []
        machine.hook(SEARCH, self.run, 3)

    def run(self, machine):
        control, distance_word, melee_word = machine.arg(0), machine.arg(1), machine.arg(2)
        self.calls.append((control, distance_word, melee_word,
                           machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX)))
        machine.w32(distance_word, self.case.distance & MASK32)
        machine.w32(melee_word, self.case.melee & MASK32)
        return self.case.found & MASK32


class Scene:
    def __init__(self, machine, search):
        self.search = search
        self.control = machine.alloc(BLOCK)
        self.distance_word = machine.alloc(8)
        self.melee_word = machine.alloc(8)
        for block in (self.distance_word, self.melee_word):
            machine.mu.mem_write(block, bytes([0xC3]) * 8)

    def words(self, machine):
        return (machine.r32(self.distance_word), machine.r32(self.melee_word))


def model(case, scene, claim=None):
    """The answer and the call record the real call should leave."""
    found = case.found & MASK32
    signed = case.distance - (MASK32 + 1) if case.distance >= 0x80000000 else case.distance
    near = signed <= case.limit
    if claim == "distance_unsigned":                 # the compare would read the word unsigned
        near = case.distance <= case.limit
    elif claim == "limit_exclusive":                # a distance equal to the reach would drop
        near = signed < case.limit
    elif claim == "melee_word_read":                # the in-melee word would stand for the distance
        near = case.melee <= case.limit
    answer = found if found != 0 and near else 0
    if claim == "distance_ignored":                 # the reach compare would be left out
        answer = found
    elif claim == "result_dropped":                 # the search's answer would be thrown away
        answer = 0
    slots = (scene.control, scene.distance_word, scene.melee_word)
    if claim == "control_slot_swapped":             # the first stack slot would take the melee word
        slots = (scene.melee_word, scene.distance_word, scene.control)
    registers = (case.game, case.monster)
    if claim == "registers_dropped":               # ECX and EDX would not travel on
        registers = (0, 0)
    return answer, slots, registers


def describe(case, scene):
    return (f"found {case.found & MASK32:#x} distance {case.distance & MASK32:#x} "
            f"melee {case.melee & MASK32:#x} reach {case.limit:#x}")


def verify(machine, search, scene, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    search.case = case
    search.calls.clear()
    got = machine.call(ADDR, scene.control, scene.distance_word, scene.melee_word, case.limit,
                       ecx=case.game, edx=case.monster)
    answer, slots, registers = model(case, scene, claim)
    if got != answer:
        raise CaseFailure(f"{describe(case, scene)}: real {got:#x}, model wants {answer:#x}")
    if len(search.calls) != 1:
        raise CaseFailure(f"{describe(case, scene)}: the search ran {len(search.calls)} times")
    if search.calls[0][:3] != slots:
        raise CaseFailure(f"{describe(case, scene)}: slots {[hex(v) for v in search.calls[0][:3]]}, "
                          f"model wants {[hex(v) for v in slots]}")
    if search.calls[0][3:] != registers:
        raise CaseFailure(f"{describe(case, scene)}: registers "
                          f"{[hex(v) for v in search.calls[0][3:]]}, model wants "
                          f"{[hex(v) for v in registers]}")
    if scene.words(machine) != (case.distance & MASK32, case.melee & MASK32):
        raise CaseFailure(f"{describe(case, scene)}: the out words moved to "
                          f"{[hex(v) for v in scene.words(machine)]}")
    return got


FIXED = (
    Case(found=1, distance=8, limit=0x18),                            # within the reach
    Case(found=1, distance=0x18, limit=0x18),                         # exactly at the reach
    Case(found=1, distance=0x19, limit=0x18),                         # one past the reach
    Case(found=0, distance=8, limit=0x18),                            # the search finds nothing
    Case(found=0, distance=0x40, limit=0x18),
    Case(found=1, distance=0xFFFFFFF8, limit=0x18),                   # a negative distance
    Case(found=1, distance=0, limit=0),                               # a reach of zero
    Case(found=1, distance=1, limit=0),
    Case(found=1, distance=0x20, melee=0x20, limit=0x1C),             # the pet's own reach
    Case(found=1, distance=0x30, melee=0x10, limit=0x1C),             # the two words disagree
    Case(found=1, distance=0x7FFFFFFF, limit=0x7FFFFFFF),
    Case(found=0x2A, distance=3, melee=7, limit=0x18),                # an answer that is not 1
)

CLAIMS = (
    "distance_ignored",
    "limit_exclusive",
    "distance_unsigned",
    "melee_word_read",
    "result_dropped",
    "control_slot_swapped",
    "registers_dropped",
)


def build(machine, seed, rng):
    """A random answer, planted words and reach."""
    return Case(rng.choice((0, 0, 1, 1, rng.getrandbits(32))),
                rng.choice((0, 1, 8, 0x18, 0x19, rng.getrandbits(32), rng.getrandbits(8) - 0x80)),
                rng.getrandbits(32),
                rng.choice((0, 1, 0x18, 0x1C, 0x40, rng.getrandbits(31))))


def main():
    parser = argparse.ArgumentParser(description="the reach gate around the target search")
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
    search = Search(machine)

    made = 0
    for case in FIXED:
        case.game, case.monster = machine.alloc(0x40), machine.alloc(0x40)
        try:
            verify(machine, search, Scene(machine, search), case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = build(machine, args.seed + made, rng)
        case.game, case.monster = machine.alloc(0x40), machine.alloc(0x40)
        try:
            verify(machine, search, Scene(machine, search), case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005dde50 foe_search_reach_gate")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            note = ""
            for probe in range(40):
                case = FIXED[probe % len(FIXED)]
                case.game, case.monster = machine.alloc(0x40), machine.alloc(0x40)
                try:
                    verify(machine, search, Scene(machine, search), case, claim)
                except CaseFailure as err:
                    caught = True
                    note = str(err)
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005dde50.{claim} — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()