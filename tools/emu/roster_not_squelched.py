# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0047a170 (roster_not_squelched) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python roster_not_squelched.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047a170

FUN_0047a170 asks whether one unit id is squelched for the local player. ECX the id, no stack
arguments. It calls roster_find (FUN_004792e0, EDX the id), and a null record answers 1 at once.
Otherwise FUN_00463dd0 (client_player) supplies the local unit: its +0xc id when there is one, -1
when the slot is empty. That id in ECX, the record's +0x10 id in EDX and the flag 4 on the stack go
to FUN_004dc440 (the relation mask: party.md names bit 1 loot, 2 not heard, 4 squelched and 8
hostile), and the answer is 1 when that mask is zero, 0 when any bit is set. ESI is the only
callee-saved register, pushed and popped on both returns.

The oracle hooks the two callees whose work it does not claim — roster_find hands back a scripted
record block, the relation query a scripted mask — and lets client_player run stock by writing
DAT_007a6a70, which is the whole of its body (`MOV EAX,[0x7a6a70] / RET`). The record and the local
unit are allocated blocks whose +0x10 / +0x38 and +0x8 / +0xc differ, so a wrong offset shows up in
the logged arguments. Observations are the returned EAX, the ordered call log (the id handed to
roster_find, then the relation query's ECX, EDX and flag) and ESI after the return, with ESI seeded
to a sentinel. Fixed cases walk the absent record, the missing local player, a set squelch bit and a
clear one; each planted defect diverges on at least one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x47A170
FIND = 0x4792E0                            # roster_find(EDX id): the record block or 0
RELATION = 0x4DC440                        # FUN_004dc440(ECX, EDX, flag): the relation mask
PLAYER_SLOT = 0x7A6A70                     # DAT_007a6a70, the local player unit (FUN_00463dd0's body)
PLAYER_ID = 0xC                            # the unit's id field
PLAYER_DECOY = 0x8                         # a field beside it, for a wrong-offset mutant
RECORD_ID = 0x10                           # the record's id field
RECORD_DECOY = 0x38                        # the record's second id list, for a wrong-offset mutant
SQUELCH = 4                                # the flag this function asks for
HOSTILE = 8                                # FUN_004dc440's hostile bit, a mutant flag
NO_PLAYER = 0xFFFFFFFF                     # what ECX takes when the local slot is empty
ESI_SEED = 0x1234ABCD                      # a callee-saved value the return must give back
LIMIT = 200


class CaseFailure(Exception):
    pass


class World:
    def __init__(self, machine):
        self.machine = machine
        self.events = []                    # ("find", id) / ("relation", ecx, edx, flag)
        self.record = None                  # the block roster_find hands back, None for the absent case
        self.mask = 0                       # the answer the relation query gives
        machine.hook(FIND, self._find, 0)
        machine.hook(RELATION, self._relation, 1)
        self.blocks = {name: machine.alloc(0x80) for name in ("R", "S", "P", "Q")}

    def _find(self, e):
        self.events.append(("find", e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF))
        return self.record or 0

    def _relation(self, e):
        self.events.append(("relation", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF, e.arg(0) & 0xFFFFFFFF))
        return self.mask & 0xFFFFFFFF


def build_ctx(world, spec):
    """A case: the roster record, the local unit and the relation answer, written fresh."""
    record = None if spec.get("record") is None else world.blocks[spec["record"]]
    player = None if spec.get("player") is None else world.blocks[spec["player"]]
    ctx = {"id": spec["id"] & 0xFFFFFFFF,
           "has_record": record is not None,
           "has_player": player is not None,
           "record_id": spec.get("record_id", spec["id"]) & 0xFFFFFFFF,
           "decoy": spec.get("decoy", 0x99) & 0xFFFFFFFF,
           "player_id": spec.get("player_id", 42) & 0xFFFFFFFF,
           "player_decoy": spec.get("player_decoy", 7) & 0xFFFFFFFF,
           "mask": spec.get("mask", 0) & 0xFFFFFFFF}
    machine = world.machine
    machine.w32(PLAYER_SLOT, player or 0)
    if player is not None:
        machine.w32(player + PLAYER_ID, ctx["player_id"])
        machine.w32(player + PLAYER_DECOY, ctx["player_decoy"])
    if record is not None:
        machine.w32(record + RECORD_ID, ctx["record_id"])
        machine.w32(record + RECORD_DECOY, ctx["decoy"])
    world.record = record
    world.mask = ctx["mask"]
    return ctx


def predict(ctx, mutation):
    """What a model of this function emits for one case; `mutation` bends the logic and must
    diverge on some fixed case."""
    esi = 0 if mutation == "esi_clobbered" else ESI_SEED
    events = [("find", ctx["id"])]
    if not ctx["has_record"]:
        return (0 if mutation == "absent_returns_zero" else 1), events, esi
    other = ctx["decoy"] if mutation == "record_id_offset_0x38" else ctx["record_id"]
    if not ctx["has_player"]:
        local = 0 if mutation == "no_player_is_zero" else NO_PLAYER
    else:
        local = ctx["player_decoy"] if mutation == "player_id_offset_0x8" else ctx["player_id"]
    flag = HOSTILE if mutation == "flag_bit_8" else SQUELCH
    events.append(("relation", local, other, flag))
    masked = ctx["mask"] != 0
    if mutation == "mask_test_inverted":
        masked = not masked
    return (0 if masked else 1), events, esi


def check_case(world, ctx, mutation=None):
    want = predict(ctx, mutation)
    machine = world.machine
    world.events = []
    eax = machine.call(ADDR, ecx=ctx["id"], regs={"esi": ESI_SEED}, limit=LIMIT)
    got = (eax & 0xFFFFFFFF, list(world.events), machine.mu.reg_read(UC_X86_REG_ESI) & 0xFFFFFFFF)
    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")
    if got != want:
        diffs.append(f"(eax, calls, esi): got {got}, model says {want}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: an absent record, no local player, a set squelch bit and a clear one.
FIXED_CASES = [
    {"id": 7, "record": None},
    {"id": 12, "record": "R", "record_id": 12, "decoy": 99, "player": None, "mask": 0},
    {"id": 12, "record": "R", "record_id": 12, "decoy": 99, "player": "P",
     "player_id": 42, "player_decoy": 7, "mask": 4},
    {"id": 12, "record": "S", "record_id": 5, "decoy": 0x11, "player": "Q",
     "player_id": 42, "player_decoy": 7, "mask": 0},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("absent_returns_zero", "a record roster_find does not have answers 0"),
    ("no_player_is_zero", "the missing local player queries the relation with 0 instead of -1"),
    ("player_id_offset_0x8", "the local unit's id is read at +0x8"),
    ("record_id_offset_0x38", "the record's id is read at +0x38"),
    ("flag_bit_8", "the relation query asks for the hostile bit 8"),
    ("mask_test_inverted", "any relation bit answers squelched"),
    ("esi_clobbered", "the return leaves ESI holding the stack value"),
]


def random_case(rng):
    spec = {"id": rng.randrange(0, 0x10000)}
    if rng.random() < 0.75:
        spec["record"] = rng.choice(("R", "S"))
        spec["record_id"] = rng.randrange(0, 0x10000)
        spec["decoy"] = rng.randrange(0, 0x10000)
        if rng.random() < 0.75:
            spec["player"] = rng.choice(("P", "Q"))
            spec["player_id"] = rng.randrange(0, 0x10000)
            spec["player_decoy"] = rng.randrange(0, 0x10000)
            spec["mask"] = rng.choice((0, 0, 4, 4, 8, 1, 2, 0xF))
        else:
            spec["mask"] = rng.choice((0, 4, 8))
    else:
        spec["record"] = None
    return spec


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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, spec in enumerate(cases):
        ctx = build_ctx(world, spec)
        try:
            check_case(world, ctx)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            ctx = build_ctx(world, spec)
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