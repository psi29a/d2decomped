#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c0ec0 (detach_item_recalc_update) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python detach_item_recalc_update.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c0ec0

FUN_004c0ec0 takes the item in ECX, the owner in EDX and two stack flags,
recalc and update (83 bytes, 0x4c0ec0..0x4c0f12, RET 8). collision.md batch
25 describes it: a null owner does nothing. A player owner ([owner] is 0)
first sends its inventory (+0x60) through FUN_0063bef0 with the result
discarded. Then FUN_006280a0(item, 0x100, 0x96, the Item.cpp string) tests a
flag: when it is clear or recalc is nonzero, FUN_006277f0(owner, item)
detaches the item's stat list; a nonzero update then runs FUN_006275b0
(owner). Callers 00462f60 and 00466cb0.

## The oracle

Each case plants an owner block and calls with it or null, seeding the flag
test's answer and the two stack flags; every callee is hooked to record its
arguments and answer a fixed marker, so EAX at the RET identifies the last
call that ran. Mutants `null_owner_falls_through`, `detach_needs_recalc`,
`inv_clear_for_all_owners`, `update_unconditional`, `wrong_flag_line` and
`wrong_flag_mask` plant model faults; each is caught at the default count and
at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4C0EC0
NAME = "detach_item_recalc_update"
INV_CLEAR = 0x63BEF0          # one stack word (the inventory), result discarded
FLAG_TEST = 0x6280A0          # (item, mask, line, file): the flag's answer
DETACH = 0x6277F0             # (owner, item): detach the stat list
UPDATE = 0x6275B0             # (owner)
ITEM = 0xBADD1E               # a planted item value, never dereferenced here
INV_MARK = 0xBEEF0            # what the owner's +0x60 holds
FILE = 0x6DAB78               # the .\UNIT\Item.cpp string
FLAG_LINE = 0x96
FLAG_MASK = 0x100
INV_RET = 0x111               # markers each hook answers, so EAX names the last call
DETACH_RET = 0x222
UPDATE_RET = 0x333
LIMIT = 5000
STOCK = ("55" "8b ec" "56" "8b f2" "85 f6" "57" "8b f9" "74 40" "83 3e 00"
         "75 09" "8b 46 60" "50" "e8 15 b0 17 00" "68 78 ab 6d 00" "68 96 00"
         "00 00" "68 00 01 00 00" "57" "e8 b0 71 16 00" "85 c0" "74 06"
         "83 7d 08 00" "74 07" "57" "56" "e8 ef 68 16 00" "83 7d 0c 00"
         "74 06" "56" "e8 a3 66 16 00" "5f" "5e" "5d" "c2 08 00")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case plants an owner block and calls with it or null."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.owner = machine.alloc(0x80)
        self.calls = []
        self.flag_answer = [0]

        machine.hook(INV_CLEAR, lambda e: (self.calls.append(("inv_clear", e.arg(0))),
                                           INV_RET)[1], 1)
        machine.hook(FLAG_TEST, lambda e: (self.calls.append(
            ("flag", (e.arg(0), e.arg(1), e.arg(2), e.arg(3)))), self.flag_answer[0])[1], 4)
        machine.hook(DETACH, lambda e: (self.calls.append(
            ("detach", (e.arg(0), e.arg(1)))), DETACH_RET)[1], 2)
        machine.hook(UPDATE, lambda e: (self.calls.append(
            ("update", e.arg(0))), UPDATE_RET)[1], 1)

    def run(self, case):
        (kind, flag_answer, recalc, update) = case
        machine = self.machine
        self.calls = []
        self.flag_answer[0] = flag_answer & 0xFFFFFFFF
        if kind == "null":
            owner = 0
        else:
            machine.w32(self.owner, 0 if kind == "player" else 4)
            machine.w32(self.owner + 0x60, INV_MARK)
            owner = self.owner
        result = machine.call(ADDR, recalc & 0xFFFFFFFF, update & 0xFFFFFFFF,
                              ecx=ITEM, edx=owner, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                # The pushes and pops balance; ESP ends at the call base.
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_004c0ec0 should answer: the calls it makes and EAX's last marker."""
    (kind, flag_answer, recalc, update) = case
    calls = []
    eax = 0
    if kind != "null" or mutation == "null_owner_falls_through":
        # The mutant skips the null guard and runs on as for a monster.
        effective = "monster" if kind == "null" else kind
        player = effective == "player" \
            or (effective == "monster" and mutation == "inv_clear_for_all_owners")
        if player:
            calls.append(("inv_clear", INV_MARK))
            eax = INV_RET
        line = FLAG_LINE + 1 if mutation == "wrong_flag_line" else FLAG_LINE
        mask = 0x10 if mutation == "wrong_flag_mask" else FLAG_MASK
        calls.append(("flag", (ITEM, mask, line, FILE)))
        eax = flag_answer & 0xFFFFFFFF
        detach_needed = (flag_answer == 0) or (recalc != 0)
        if mutation == "detach_needs_recalc":
            detach_needed = recalc != 0 and flag_answer != 0
        if detach_needed:
            calls.append(("detach", (rig.owner, ITEM)))
            eax = DETACH_RET
        if update != 0 or mutation == "update_unconditional":
            calls.append(("update", rig.owner))
            eax = UPDATE_RET
    return {"eax": eax & 0xFFFFFFFF, "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "calls": tuple(calls)}


def fixed_cases():
    """(kind, flag answer, recalc, update): every branch at count 1."""
    return [
        ("null", 8, 0, 0),            # no owner: nothing runs, EAX stays the entry's
        ("player", 0, 0, 0),          # a player, flag clear: detach without update
        ("player", 5, 1, 1),          # flag set with recalc: still detaches, updates
        ("player", 3, 0, 1),          # flag set, no recalc: no detach, but updates
        ("monster", 0, 0, 0),         # a non-player skips the inventory clear
        ("monster", 2, 1, 0),         # recalc detaches; no update
    ]


def random_case(rng):
    kind = rng.choice(("null", "player", "monster", "player"))
    flag_answer = rng.choice((0, rng.getrandbits(32)))
    return (kind, flag_answer & 0xFFFFFFFF, rng.getrandbits(4), rng.getrandbits(4))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("null_owner_falls_through", "detach_needs_recalc",
             "inv_clear_for_all_owners", "update_unconditional",
             "wrong_flag_line", "wrong_flag_mask")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()