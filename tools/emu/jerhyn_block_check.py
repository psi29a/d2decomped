# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0059f510 (jerhyn_block_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python jerhyn_block_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0059f510

FUN_0059f510 answers one byte for the Jerhyn AI gate (its BOOL wrapper
FUN_0059f570 is QUEST_ShouldBlockJerhyn in town-npcs.md). It receives a quest
context in ECX and returns 1 the first time any condition fails, 0 only when
the whole chain holds. Reading its disassembly with the quest lookup stubbed
(FUN_00543640 is traced already): record A for kind 0xb must exist; its data
pointer at +0x18 must have byte +0xd set; a context pointer from record A's
+4 must find record B for kind 8, whose introduced byte +9 is set and whose
state byte +0xc is not 5; FUN_0059dfb0 on that context (record D for kind 0xd,
introduced, state below 4) must give 0; record A itself needs its introduced
byte +9 exactly 1 and its unsigned state byte +0xc below 2. The only caller is
the wrapper FUN_0059f570, itself inside FUN_005e7130 (town_npcs.hpp).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x59F510

LOOKUP = 0x543640        # FUN_00543640(context, kind): traced quest lookup
REC_SIZE = 0x20          # each fake record gets its own slot in the arena


class CaseFailure(Exception):
    pass


def write_byte(machine, addr, value):
    machine.mu.mem_write(addr, bytes((value & 0xFF,)))


# The seven knobs a scenario turns, in disassembly order:
#   have_a / data_flag / rec_b_intro / rec_b_state / dfb_ok / rec_a_intro / rec_a_state
KNOBS = ("have_a", "data_flag", "rec_b_intro", "rec_b_state",
         "dfb_ok", "rec_a_intro", "rec_a_state")


def build_world(machine, flags):
    """Scripted record arena: rec A (quest 0xb) with its data block and the
    context pointer at +4 that leads to rec B (quest 8) and rec D (quest 0xd).
    Returns (entry_ecx, table mapping (context, kind) to a record or None)."""
    base = machine.alloc(REC_SIZE * 6)
    cx, ctx, rec_a, data, rec_b, rec_d = (base + i * REC_SIZE for i in range(6))

    machine.w32(rec_a + 4, ctx)          # rec A's context pointer for the later lookups
    machine.w32(rec_a + 0x18, data)      # rec A's data block
    write_byte(machine, rec_a + 9, flags["rec_a_intro"])
    write_byte(machine, rec_a + 0xC, flags["rec_a_state"])
    write_byte(machine, data + 0xD, flags["data_flag"])
    write_byte(machine, rec_b + 9, flags["rec_b_intro"])
    write_byte(machine, rec_b + 0xC, flags["rec_b_state"])
    # FUN_0059dfb0 runs for real over rec D: it passes only while rec D is
    # introduced and its state byte stays below 4.
    write_byte(machine, rec_d + 9, 1 if flags["dfb_ok"] else 0)
    write_byte(machine, rec_d + 0xC, 3 if flags["dfb_ok"] else 4)

    table = {
        (cx, 0xB): rec_a if flags["have_a"] else None,
        (ctx, 8): rec_b,
        (ctx, 0xD): rec_d,
    }
    return cx, table


def _chain(flags, check_dfb=True, intro_is_one=True, state_signed=False):
    """The decision chain from the disassembly. True means the function would
    answer 1 (a condition failed). The three keyword switches exist only so
    the mutants can bend one step at a time."""
    if not flags["have_a"]:
        return True
    if not flags["data_flag"]:
        return True
    if not flags["rec_b_intro"]:
        return True
    if flags["rec_b_state"] == 5:
        return True
    if check_dfb and not flags["dfb_ok"]:
        return True
    intro = flags["rec_a_intro"]
    if intro_is_one:
        if intro != 1:
            return True
    elif intro == 0:
        return True
    state = flags["rec_a_state"]
    if state_signed and state >= 128:
        state -= 256
    return state >= 2                     # unsigned JNC skips when at or above


def model(flags):
    return _chain(flags)


# Fixed scenarios cover both sides of every branch plus its exact edges.
FIXED_CASES = [
    {**dict.fromkeys(KNOBS, False), "have_a": True, "data_flag": 1, "rec_b_intro": 1,
     "rec_b_state": 4, "dfb_ok": True, "rec_a_intro": 1, "rec_a_state": 1},   # all hold: answer 0
    {**dict.fromkeys(KNOBS, False), "have_a": True, "data_flag": 1, "rec_b_intro": 1,
     "rec_b_state": 5, "dfb_ok": True, "rec_a_intro": 1, "rec_a_state": 1},   # rec B state hits 5
    {**dict.fromkeys(KNOBS, False), "have_a": True, "data_flag": 1, "rec_b_intro": 0,
     "rec_b_state": 4, "dfb_ok": True, "rec_a_intro": 1, "rec_a_state": 1},   # record B not introduced
    {**dict.fromkeys(KNOBS, False), "have_a": True, "data_flag": 0, "rec_b_intro": 1,
     "rec_b_state": 4, "dfb_ok": True, "rec_a_intro": 1, "rec_a_state": 1},   # data flag clear
    {**dict.fromkeys(KNOBS, False), "have_a": False, "data_flag": 1, "rec_b_intro": 1,
     "rec_b_state": 4, "dfb_ok": True, "rec_a_intro": 1, "rec_a_state": 1},   # record A missing
    {**dict.fromkeys(KNOBS, False), "have_a": True, "data_flag": 1, "rec_b_intro": 1,
     "rec_b_state": 4, "dfb_ok": False, "rec_a_intro": 1, "rec_a_state": 1},  # dfb says quest D is done
    {**dict.fromkeys(KNOBS, False), "have_a": True, "data_flag": 1, "rec_b_intro": 1,
     "rec_b_state": 4, "dfb_ok": True, "rec_a_intro": 0, "rec_a_state": 1},   # rec A intro not set
    {**dict.fromkeys(KNOBS, False), "have_a": True, "data_flag": 1, "rec_b_intro": 1,
     "rec_b_state": 4, "dfb_ok": True, "rec_a_intro": 2, "rec_a_state": 1},   # rec A intro is 2: exactly one only
    {**dict.fromkeys(KNOBS, False), "have_a": True, "data_flag": 1, "rec_b_intro": 1,
     "rec_b_state": 4, "dfb_ok": True, "rec_a_intro": 1, "rec_a_state": 2},   # rec A state hits the unsigned edge
    {**dict.fromkeys(KNOBS, False), "have_a": True, "data_flag": 1, "rec_b_intro": 1,
     "rec_b_state": 4, "dfb_ok": True, "rec_a_intro": 1, "rec_a_state": 0xFF},# rec A state is negative when read signed
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("dfb_result_ignored", lambda f: _chain(f, check_dfb=False)),
    ("recA_intro_any_nonzero", lambda f: _chain(f, intro_is_one=False)),
    ("recA_state_signed_loophole", lambda f: _chain(f, state_signed=True)),
]


def random_flags(rng):
    return {
        "have_a": rng.choice((True, False)),
        "data_flag": rng.randrange(0, 2),
        "rec_b_intro": rng.choice((0, 1, 1)),
        "rec_b_state": rng.choice((4, 5, rng.randrange(0, 6))),
        "dfb_ok": rng.choice((True, False)),
        "rec_a_intro": rng.choice((0, 1, 1, 2, 3)),
        "rec_a_state": rng.choice((0, 1, 2, 3, 255)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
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

    table_holder = {"table": {}}

    def lookup_hook(current):
        key = (current.mu.reg_read(UC_X86_REG_ECX), current.mu.reg_read(UC_X86_REG_EDX))
        record = table_holder["table"].get(key)
        return 0 if record is None else record

    machine.hook(LOOKUP, lookup_hook, 0)   # FUN_00543640 pops nothing extra (RET without ADD ESP)

    def run_case(flags):
        cx, table = build_world(machine, flags)
        table_holder["table"] = table
        want = 1 if model(flags) else 0
        got = machine.call(ADDR, ecx=cx, limit=10_000) & 0xFF
        if got != want:
            raise CaseFailure(f"answer {got}, model says {want}")

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_flags(rng))

    for case_index, flags in enumerate(cases):
        try:
            run_case(flags)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, mutant in MUTATIONS:
        caught_at = None
        for case_index, flags in enumerate(FIXED_CASES):
            want = 1 if mutant(flags) else 0
            cx, table = build_world(machine, flags)
            table_holder["table"] = table
            got = machine.call(ADDR, ecx=cx, limit=10_000) & 0xFF
            if got != want:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()