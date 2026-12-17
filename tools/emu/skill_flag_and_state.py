# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004ca000 (skill_flag_and_state) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_flag_and_state.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ca000

FUN_004ca000 (0x4ca000..0x4ca02b, 44 bytes) takes ECX a unit and lets EDX
pass through; the skill callback FUN_004c7890 dispatches on the current
skill record's +0x2e short (0x43 here, 0x4c -> FUN_004c9420, 0x4d/0x4e ->
FUN_004c8b80; skills.md) and the 0xa5 packet handler at 0x45d6fb calls it too
(net-packets.md). The body:

  - FUN_006439f0 (the unit's skill lookup by id, skills.md:829) with ECX the
    unit and EDX untouched, a skill record back in EAX;
  - skill_get_flags (FUN_006446a0, stdcall ret 4, the pushed record) reads
    the record's +0xc word — 0 for a null record (skills.md:3338) — and bit 0
    of the low byte (TEST AL, 1) asks for the mark: skill_set_flags
    (FUN_00644660, stdcall ret 8, pushed record then word) writes flags | 2;
  - the state setter FUN_00639db0 (unit, state, on; stdcall ret 0xc,
    skills.md:2761) runs with (unit, 0x36, 0) — state 0x36 off, its meaning
    not traced here — whether or not a record was found;
  - the answer of that call is the EAX the plain RET carries out (the
    sibling FUN_004c9420 ends in a tail jump to the playing-sound walker
    instead; skills.md:3139).

The callees are hooked here, so this checks the function's own flow: which
calls run in what order, with which unit, record, flags word and state, and
that EAX and the ESP the PUSH ESI/PUSH EDI prologue restores come back right.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4CA000                      # skill_flag_and_state: ECX the unit, EDX passes through
LOOKUP = 0x6439F0                    # the unit's skill lookup (ECX the unit, EDX the id)
GET_FLAGS = 0x6446A0                 # skill_get_flags: stdcall ret 4, one pushed record
SET_FLAGS = 0x644660                 # skill_set_flags: stdcall ret 8, pushed record then word
STATE_OFF = 0x639DB0                 # state setter: (unit, state, on), stdcall ret 0xc
STATE = 0x36                         # the state this function turns off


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
        self.rec = 0                  # what the skill lookup answers
        self.flags_word = 0           # what skill_get_flags answers
        self.state_reply = 0          # what the state setter answers (the final EAX)
        machine.hook(LOOKUP, self._lookup, 0)
        machine.hook(GET_FLAGS, self._get_flags, 1)
        machine.hook(SET_FLAGS, self._set_flags, 2)
        machine.hook(STATE_OFF, self._state_off, 3)

    def _reg(self, e, reg):
        return e.mu.reg_read(reg) & 0xFFFFFFFF

    def _lookup(self, e):
        self.calls.append(("lookup", self._reg(e, UC_X86_REG_ECX),
                           self._reg(e, UC_X86_REG_EDX)))
        return self.rec & 0xFFFFFFFF

    def _get_flags(self, e):
        self.calls.append(("get_flags", e.arg(0)))
        return self.flags_word & 0xFFFF

    def _set_flags(self, e):
        record, flags = e.arg(0), e.arg(1)
        self.calls.append(("set_flags", record, flags & 0xFFFFFFFF))
        return 0

    def _state_off(self, e):
        self.calls.append(("state_off", e.arg(0), e.arg(1), e.arg(2)))
        return self.state_reply & 0xFFFFFFFF


def real_flow(case):
    """The (call log, final EAX) the stock entry produces for one case."""
    unit = case["unit"]
    calls = [("lookup", unit, case["edx"])]
    calls.append(("get_flags", case["rec"]))
    flags = case["flags"] if case["rec"] != 0 else 0   # a null record reads 0
    if flags & 1:                                      # TEST AL, 1 — the low byte only
        calls.append(("set_flags", case["rec"], (flags | 2) & 0xFFFF))
    calls.append(("state_off", unit, STATE, 0))
    return calls, case["state_reply"] & 0xFFFFFFFF


def mutated_flow(case, mutation):
    """The same for a bent model; `mutation` must diverge on some fixed case."""
    unit = case["unit"]
    rec = case["rec"]
    flags = case["flags"] if rec != 0 else 0
    calls = [("lookup", unit, case["edx"])]
    if mutation == "get_flags_skipped_without_rec" and rec == 0:
        pass                                            # the flag read waits for a record
    else:
        calls.append(("get_flags", rec))
    if mutation == "no_flag_gate":                      # the mark without bit 0
        if rec != 0:
            calls.append(("set_flags", rec, (flags | 2) & 0xFFFF))
    elif mutation == "test_full_word":                  # any set bit of the word
        if flags != 0:
            calls.append(("set_flags", rec, (flags | 2) & 0xFFFF))
    elif mutation == "set_without_or":                  # the raw word goes back
        if flags & 1:
            calls.append(("set_flags", rec, flags & 0xFFFF))
    elif flags & 1:
        calls.append(("set_flags", rec, (flags | 2) & 0xFFFF))
    if mutation == "state_off_skipped":                 # the function stops before the setter
        return calls, 0
    state = STATE + 1 if mutation == "state_wrong" else STATE
    on = 1 if mutation == "on_wrong" else 0
    calls.append(("state_off", unit, state, on))
    return calls, case["state_reply"] & 0xFFFFFFFF


# Fixed scenarios; each bend below must diverge from at least one of them.
# case: unit, rec the lookup's answer (0 for none), flags the word get_flags
# answers, edx the id that passes through, state_reply the scripted setter answer.
FIXED_CASES = [
    # bit 0 set on a record: the mark runs with flags | 2
    {"unit": 0x1000, "rec": None, "flags": 1, "edx": 0x515, "state_reply": 0x99},
    # only a high bit of the word set: the low byte says no mark
    {"unit": 0x2000, "rec": None, "flags": 0x100, "edx": 0, "state_reply": 3},
    # no record: the flag read still runs (it answers 0), the state step still runs
    {"unit": 0x3000, "rec": 0, "flags": 5, "edx": 0x2a, "state_reply": 1},
    # a record whose flags word is 0
    {"unit": 0x4000, "rec": None, "flags": 0, "edx": 0x7fffffff, "state_reply": 0},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("no_flag_gate", "the mark runs even without bit 0 of the flags word"),
    ("test_full_word", "any set bit of the whole word triggers the mark, not just bit 0"),
    ("set_without_or", "the raw flags word is stored instead of flags | 2"),
    ("get_flags_skipped_without_rec", "the flag read waits for a record, the stock runs it with the null too"),
    ("state_wrong", "the state passed to the setter is 0x37, not 0x36"),
    ("on_wrong", "the setter gets on = 1, not 0"),
    ("state_off_skipped", "the function returns before the state setter"),
]


def build_case(machine, spec):
    case = dict(spec)
    case["rec"] = make_rec(machine) if spec["rec"] is None else 0
    return case


def random_case(rng):
    unit = rng.randrange(0x1000, 0xF0000000)
    rec = 0 if rng.random() < 0.4 else rng.randrange(0x1000, 0xF0000000) // 0x20 * 0x20
    return {"unit": unit, "rec": rec, "flags": rng.getrandbits(16),
            "edx": rng.getrandbits(32), "state_reply": rng.getrandbits(32)}


def check_case(world, case, mutation=None):
    world.calls = []
    world.rec = case["rec"]
    world.flags_word = case["flags"] if case["rec"] != 0 else 0
    world.state_reply = case["state_reply"]
    want = mutated_flow(case, mutation) if mutation else real_flow(case)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000
    eax = world.machine.call(ADDR, ecx=case["unit"], edx=case["edx"], limit=300)
    got = (list(world.calls), eax & 0xFFFFFFFF)
    if world.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("instruction cap")
    sp = world.machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != entry_sp:
        raise CaseFailure(f"ESP: got {sp:#x}, the plain RET wants {entry_sp:#x}")
    diffs = []
    if got[0] != want[0]:
        diffs.append(f"calls: got {got[0]}, model says {want[0]}")
    if got[1] != (want[1] & 0xFFFFFFFF):
        diffs.append(f"EAX: got {got[1]:#x}, model says {want[1] & 0xFFFFFFFF:#x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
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
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} skill_flag_and_state")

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
    print("mutants ok")


if __name__ == "__main__":
    main()
