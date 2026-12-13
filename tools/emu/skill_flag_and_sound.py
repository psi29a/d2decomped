# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c9420 (skill_flag_and_sound) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_flag_and_sound.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c9420

FUN_004c9420 (0x4c9420..0x4c9456, 55 bytes) takes ECX a unit; two callers
reach it with that register — the skill callback FUN_004c7890 dispatches on
the current skill record's +0x2e short (0x43 -> FUN_004ca000, 0x4c here,
0x4d/0x4e -> FUN_004c8b80; skills.md) and the 0xa5 packet handler at
0x45d723 (net-packets.md). The body:

  - FUN_006439f0 (the unit's skill lookup by id, collision.md/pet-ai.md; it
    forwards to FUN_00643810) with ECX the unit and EDX untouched;
  - a record back? then skill_get_flags (FUN_006446a0, stdcall, the pushed
    handle) reads its +0xc word and bit 0 of the low byte (TEST AL, 1) asks
    for the mark: skill_set_flags (FUN_00644660, pushed handle then word)
    writes flags | 2. Without a record the flag step is skipped;
  - FUN_004ca900 (unit, 0x9e3): collision.md's "is a sound in this category
    already playing on this unit", run whether or not a record was found;
  - a tail jump to FUN_004ba840 with ECX that answer — the loop/renew entry
    over the global playing-sound list (DAT_007c5458).

Every callee is hooked here, so this checks the function's own flow: which
calls run in what order, with which unit, record, flags word, handle and
sound category — and that EAX carries the tail target's answer out. The
meaning of category 0x9e3 and of the two flag bits is not traced here.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4c9420                      # skill_flag_and_sound: ECX the unit
LOOKUP = 0x6439f0                    # the unit's skill lookup (registers)
GET_FLAGS = 0x6446a0                 # skill_get_flags: stdcall, one pushed handle
SET_FLAGS = 0x644660                 # skill_set_flags: stdcall, pushed handle then word
SOUND_CHECK = 0x4ca900               # FUN_004ca900: ECX the unit, EDX a category
CATEGORY = 0x9e3                     # the constant this function passes
TAIL = 0x4ba840                      # the tail target; hooked, its answer becomes EAX


class CaseFailure(Exception):
    pass


def make_rec(machine):
    block = machine.alloc(0x20)
    machine.mu.mem_write(block, b"\x11" * 0x20)
    return block


class World:
    """Records each hooked callee's arguments; replies are scripted."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []               # one tuple per hooked call
        self.lookup_reply = 0         # what the skill lookup answers
        self.flags_word = 0           # what skill_get_flags answers
        self.sound_reply = 0          # what FUN_004ca900 answers
        self.tail_reply = 0           # what the tail target answers (the final EAX)
        machine.hook(LOOKUP, self._lookup, 0)
        machine.hook(GET_FLAGS, self._get_flags, 1)
        machine.hook(SET_FLAGS, self._set_flags, 2)
        machine.hook(SOUND_CHECK, self._sound_check, 0)
        machine.hook(TAIL, self._tail, 0)

    def _reg(self, e, reg):
        return e.mu.reg_read(reg) & 0xFFFFFFFF

    def _lookup(self, e):
        self.calls.append(("lookup", self._reg(e, UC_X86_REG_ECX)))
        return self.lookup_reply & 0xFFFFFFFF

    def _get_flags(self, e):
        self.calls.append(("get_flags", e.arg(0)))
        return self.flags_word & 0xFFFF

    def _set_flags(self, e):
        handle, flags = e.arg(0), e.arg(1)
        self.calls.append(("set_flags", handle, flags & 0xFFFFFFFF))
        return 0

    def _sound_check(self, e):
        self.calls.append(("sound_check", self._reg(e, UC_X86_REG_ECX),
                           self._reg(e, UC_X86_REG_EDX)))
        return self.sound_reply & 0xFFFFFFFF

    def _tail(self, e):
        self.calls.append(("tail", self._reg(e, UC_X86_REG_ECX)))
        return self.tail_reply & 0xFFFFFFFF


def real_flow(case):
    """The (call log, final EAX) the stock entry produces for one case."""
    unit = case["unit"]
    calls = [("lookup", unit)]
    rec = case["rec"]
    if rec != 0:
        calls.append(("get_flags", rec))
        if case["flags"] & 1:         # TEST AL, 1 — the low byte only
            new = (case["flags"] | 2) & 0xFFFF
            calls.append(("set_flags", rec, new))
    calls.append(("sound_check", unit, CATEGORY))
    calls.append(("tail", case["sound_reply"]))
    return calls, case["tail_reply"] & 0xFFFFFFFF


def mutated_flow(case, mutation):
    """The same for a bent model; `mutation` must diverge on some fixed case."""
    unit, rec = case["unit"], case["rec"]
    flags = case["flags"]
    calls = [("lookup", unit)]
    if rec != 0:
        calls.append(("get_flags", rec))
        if mutation == "no_flag_gate":                 # the mark without bit 0
            new = (flags | 2) & 0xFFFF
            calls.append(("set_flags", rec, new))
        elif mutation == "test_full_word":              # TEST EAX,1 instead of AL
            if flags != 0:                              # any set bit of the word
                calls.append(("set_flags", rec, (flags | 2) & 0xFFFF))
        elif mutation == "set_without_or":              # the raw word goes back
            if flags & 1:
                calls.append(("set_flags", rec, flags & 0xFFFF))
        elif flags & 1:
            calls.append(("set_flags", rec, (flags | 2) & 0xFFFF))
    if mutation == "sound_check_only_with_skill":       # the sound waits for a record
        if rec != 0:
            calls.append(("sound_check", unit, CATEGORY))
            calls.append(("tail", case["sound_reply"]))
            return calls, case["tail_reply"] & 0xFFFFFFFF
    else:
        calls.append(("sound_check", unit, CATEGORY))
    if mutation == "tail_skipped":                      # the function stops early
        return calls, 0
    calls.append(("tail", case["sound_reply"]))
    return calls, case["tail_reply"] & 0xFFFFFFFF


def check_case(world, case, mutation=None):
    world.calls = []
    world.lookup_reply = case["rec"]
    world.flags_word = case["flags"]
    world.sound_reply = case["sound_reply"]
    world.tail_reply = case["tail_reply"]
    want = mutated_flow(case, mutation) if mutation else real_flow(case)
    eax = world.machine.call(ADDR, ecx=case["unit"], edx=0x515, limit=300)
    got = (list(world.calls), eax & 0xFFFFFFFF)
    if world.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("instruction cap")
    diffs = []
    if got[0] != want[0]:
        diffs.append(f"calls: got {got[0]}, model says {want[0]}")
    if got[1] != (want[1] & 0xFFFFFFFF):
        diffs.append(f"EAX: got {got[1]:#x}, model says {want[1] & 0xFFFFFFFF:#x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios; each bend below must diverge from at least one of them.
# case: unit, rec the lookup's answer (0 for none), flags the word get_flags
# answers, sound_reply / tail_reply scripted callee answers.
FIXED_CASES = [
    # bit 0 set on a record: the mark runs with flags | 2
    {"unit": 0x1000, "rec": None, "flags": 1, "sound_reply": 7, "tail_reply": 0x99},
    # only a high bit of the word set: the low byte says no mark
    {"unit": 0x2000, "rec": None, "flags": 0x100, "sound_reply": 3, "tail_reply": 8},
    # no record: the flag step is skipped, the sound path still runs
    {"unit": 0x3000, "rec": 0, "flags": 5, "sound_reply": 0, "tail_reply": 1},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("no_flag_gate", "the mark runs even without bit 0 of the flags word"),
    ("test_full_word", "any set bit of the whole word triggers the mark, not just bit 0"),
    ("set_without_or", "the raw flags word is stored instead of flags | 2"),
    ("sound_check_only_with_skill", "the sound check waits for a record"),
    ("tail_skipped", "the function returns before the tail jump"),
]


def build_case(machine, spec):
    case = dict(spec)
    case["rec"] = make_rec(machine) if spec["rec"] is None else 0
    return case


def random_case(rng):
    unit = rng.randrange(0x1000, 0xF0000000)
    rec = 0 if rng.random() < 0.4 else rng.randrange(0x1000, 0xF0000000) // 0x20 * 0x20
    return {"unit": unit, "rec": rec, "flags": rng.getrandbits(16),
            "sound_reply": rng.getrandbits(32), "tail_reply": rng.getrandbits(32)}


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
    cases = [build_case(machine, spec) for spec in FIXED_CASES]
    while len(cases) < args.count:
        cases.append(build_case(machine, random_case(rng)))

    for case_index, case in enumerate(cases):
        try:
            check_case(world, case)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            case = build_case(machine, spec)
            try:
                check_case(world, case, mutation=name)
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