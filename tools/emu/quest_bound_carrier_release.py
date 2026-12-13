# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00544f20 (quest_bound_carrier_release) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_bound_carrier_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00544f20

FUN_00544f20 is the gate quests-act3.md names in "The Golden Bird": EDX a
unit, ECX a game it never reads. It takes [unit+0x74] — null returns at once —
then runs FUN_00620bb0 on the unit (its room) and FUN_0061a1b0 on that answer,
asks FUN_006427f0 whose low byte must be 2, reads the quest record through the
pointer stored at unit +0x74, requires its word +0xe0 to be 0x14 and its byte
+0xa to be 1, and tail-jumps into the carrier release FUN_005bacf0 with ECX
the record and EDX the unit. Its one caller is FUN_005a0180's mask-1 leg in
FUN_005421a0's type flags (collision.md batch 28); both quest docs point here.

The oracle hooks all four callees: the three chained ones record their argument
and hand back scripted values, and the jump target records the record and unit
it receives. The pointer at +0x74, its target and the record's two tested
fields are all written per case; five planted defects — the null-pointer gate,
the act compare, each of the record's tests, and a wrong unit field offset —
each diverge on their own fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x544F20
ROOM_OF = 0x620BB0                           # FUN_00620bb0(unit): the unit's room; its answer feeds the next
TRANSFORM = 0x61A1B0                         # FUN_0061a1b0(room): transforms that answer
ACT_QUERY = 0x6427F0                         # FUN_006427f0: act index, low byte compared against ACT_ACT3
RELEASE = 0x5BACF0                           # FUN_005bacf0 (carrier release), the tail-jump target
ACT_ACT3 = 2                                 # the act compare's constant
REC_SIZE = 0xE8
RECORD_FIELD_E0 = 0xE0                       # the record word compared against RECORD_WORD
RECORD_BYTE_A = 0xA                          # the record byte compared against RECORD_BYTE
RECORD_WORD = 0x14
RECORD_BYTE = 1
UNIT_FIELD = 0x74                            # the pointer read on the unit
UNIT_ALT_FIELD = 0x78                        # a second slot, for the wrong-field mutant


class CaseFailure(Exception):
    pass


class World:
    def __init__(self, machine):
        self.machine = machine
        self.events = []                    # ("room_of", unit) / ("transform", r1) / ("act", r2) / ("release", rec, unit)
        self.room_answer = 0
        self.transform_answer = 0
        self.act_answer = 0
        machine.hook(ROOM_OF, self._room_of, 1)
        machine.hook(TRANSFORM, self._transform, 1)
        machine.hook(ACT_QUERY, self._act_query, 1)
        machine.hook(RELEASE, self._release, 0)

    def _room_of(self, e):
        self.events.append(("room_of", e.arg(0)))
        return self.room_answer

    def _transform(self, e):
        self.events.append(("transform", e.arg(0)))
        return self.transform_answer

    def _act_query(self, e):
        self.events.append(("act", e.arg(0)))
        return self.act_answer

    def _release(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        self.events.append(("release", ecx, edx))
        return 0


def build_record(machine, spec):
    """A quest record with the two tested fields written to spec's values."""
    rec = machine.alloc(REC_SIZE)
    machine.mu.mem_write(rec + RECORD_FIELD_E0, struct.pack("<I", spec["e0"]))
    machine.mu.mem_write(rec + RECORD_BYTE_A, bytes((spec["a"] & 0xFF,)))
    return {"rec": rec, "e0_ok": (spec["e0"] & 0xFFFFFFFF) == RECORD_WORD,
            "a_ok": (spec["a"] & 0xFF) == RECORD_BYTE}


def build_ctx(machine, spec):
    """A case: the unit block with both slots written and the record's two
    fields where the real code reads them."""
    unit = machine.alloc(0x20)
    machine.mu.mem_write(unit, bytes(0x20))
    rec74 = build_record(machine, spec["rec74"]) if spec["rec74"] else None
    rec78 = build_record(machine, spec["rec78"]) if spec["rec78"] else None
    if rec74:
        slot = machine.alloc(4)
        machine.w32(slot, rec74["rec"])
        machine.w32(unit + UNIT_FIELD, slot)
    if rec78:
        slot = machine.alloc(4)
        machine.w32(slot, rec78["rec"])
        machine.w32(unit + UNIT_ALT_FIELD, slot)
    return {"unit": unit, "slot74": rec74, "slot78": rec78,
            "r1": spec["r1"], "r2": spec["r2"], "act_ret": spec["act_ret"]}


def predict(ctx, mutation):
    """What a model of this gate emits as its event log for one case; `mutation`
    bends the logic and must diverge on some fixed case."""
    rec = ctx["slot78" if mutation == "unit_field_at_plus_78" else "slot74"]
    events = []
    if rec is None and mutation != "skips_null_gate":
        return events
    events += [("room_of", ctx["unit"]), ("transform", ctx["r1"]), ("act", ctx["r2"])]
    if not ((ctx["act_ret"] & 0xFF) == ACT_ACT3 or mutation == "act_gate_ignored"):
        return events
    if rec is None:      # the null-gate mutant got past a null pointer; nothing to check or release
        return events
    e0_ok = rec["e0_ok"] or mutation == "word_e0_test_dropped"
    a_ok = rec["a_ok"] or mutation == "byte_a_test_dropped"
    if e0_ok and a_ok:
        events.append(("release", rec["rec"], ctx["unit"]))
    return events


def check_case(world, ctx, mutation=None):
    world.room_answer = ctx["r1"]
    world.transform_answer = ctx["r2"]
    world.act_answer = ctx["act_ret"]
    want = predict(ctx, mutation)
    machine = world.machine
    world.events = []
    machine.call(ADDR, edx=ctx["unit"], limit=400)
    halted = machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    got = list(world.events)
    diffs = []
    if not halted:
        diffs.append("instruction cap: the run did not return")
    if got != want:
        diffs.append(f"events: got {got}, model says {want}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios; each bend below diverges from its own case.
GOOD_RECORD = {"e0": RECORD_WORD, "a": RECORD_BYTE}
BAD_E0_RECORD = {"e0": 0x15, "a": RECORD_BYTE}
BAD_A_RECORD = {"e0": RECORD_WORD, "a": 0}


def spec(rec74=None, rec78=None, act_ret=ACT_ACT3, r1=0x11111111, r2=0x22222222):
    return {"rec74": rec74, "rec78": rec78, "act_ret": act_ret, "r1": r1, "r2": r2}


FIXED_CASES = [
    spec(),                                        # no pointer at +0x74: returns before any call
    spec(GOOD_RECORD),                             # the full gate passes: the release fires
    spec(GOOD_RECORD, act_ret=3),                  # a different act: the chain runs, nothing releases
    spec(BAD_E0_RECORD),                           # the word test fails on its own
    spec(BAD_A_RECORD),                            # the byte test fails on its own
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("skips_null_gate", "the null-pointer check at +0x74 is dropped"),
    ("unit_field_at_plus_78", "+0x78 is read instead of +0x74"),
    ("act_gate_ignored", "the act compare against 2 is dropped"),
    ("word_e0_test_dropped", "the record's word +0xe0 test is dropped"),
    ("byte_a_test_dropped", "the record's byte +0xa test is dropped"),
]


def random_case(rng):
    return spec(rec74=None if rng.random() < 0.25 else dict(GOOD_RECORD),
                rec78=None if rng.random() < 0.7 else dict(BAD_E0_RECORD),
                act_ret=rng.getrandbits(32),
                r1=rng.randrange(0x7FFFFFFF), r2=rng.randrange(0x7FFFFFFF))


def run_cases(world, machine, cases, mutation=None):
    for case_index, spec_ in enumerate(cases):
        ctx = build_ctx(machine, spec_)
        try:
            check_case(world, ctx, mutation=mutation)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261213)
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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    run_cases(world, machine, cases)
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec_ in enumerate(FIXED_CASES):
            ctx = build_ctx(machine, spec_)
            try:
                check_case(world, ctx, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()