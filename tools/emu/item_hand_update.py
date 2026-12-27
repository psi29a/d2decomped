#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c12f0 (item_hand_update) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_hand_update.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c12f0

FUN_004c12f0 takes the owner in ECX and the item in EAX plus two stack
words, RET 8 (95 bytes, 0x4c12f0..0x4c134c). weapon-switch.md names its
calls: FUN_0063d2b0 is the weapon-coming-off half and FUN_0063d1d0 keeps
the inventory's wielded id. Measured body:

1. A null owner or item ends it; otherwise it reads the inventory head at
   [owner + 0x60], which when null also ends it.
2. FUN_00627d40 (the item data byte +0x44 getter) answers; 0xb or 0xc ends
   it there, so no inventory call runs for those items.
3. Otherwise FUN_0063d2b0(inventory, item) clears the hand, FUN_0046f280
   (gfx_layer_flags_clear's sibling, ECX the owner EDX the second stack
   word) runs, and when the first stack word is 1, FUN_00625820(item, 0)
   gates a FUN_004c0d20(1) apply. It ends with FUN_0063d1d0(inventory,
   item), so that call always runs once step 2 passed.

## The oracle

Each case plants an owner block (the inventory word at +0x60, a decoy at
+0x64) and an item block, then runs game.exe's own body with the four
inputs; all six callees are hooked to record and answer. The observations
are EAX at the return and the recorded calls. Mutants
`data_byte_twelve_kept`, `stack_one_check_inverted`, `apply_ignores_answer`,
`gfx_takes_inventory_word`, `null_second_pointer_ok` and
`inventory_word_offset_plus_four` plant model faults; each is caught at the
default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4C12F0
NAME = "item_hand_update"
DATA_BYTE = 0x627D40               # (item), stdcall RET 4: the +0x44 getter
WEAPON_OFF = 0x63D2B0              # (inventory, item), stdcall RET 8
GFX_LAYER = 0x46F280               # ECX the owner, EDX the second stack word
WIELD_CHECK = 0x625820             # (item, 0), stdcall RET 8: gates the apply
APPLY_UPDATE = 0x4C0D20            # (1), stdcall RET ? -- hooked, one recorded word
WEAPON_KEEP = 0x63D1D0             # (inventory, item), stdcall RET 8
INV_WORD = 0x12345678              # the planted inventory head at owner +0x60
DECOY_WORD = 0x9ABCDEF0            # and what owner +0x64 holds, for one mutant
OWNER_WORDS = 0x40
ITEM_WORDS = 0x40
LIMIT = 20000
STOCK = ("55" "8b ec" "56" "57" "8b f9" "85 ff" "8b f0" "74 4c" "85 f6"
         "74 48" "53" "8b 5f 60" "85 db" "74 3f" "56" "e8 31 6a 16 00"
         "3c 0b" "74 35" "3c 0c" "74 31" "56" "53" "e8 92 bf 17 00"
         "8b 55 0c" "8b cf" "e8 58 df fa ff" "83 7d 08 01" "75 13"
         "6a 00" "56" "e8 ea 44 16 00" "85 c0" "75 07" "6a 01"
         "e8 df f9 ff ff" "56" "53" "e8 88 be 17 00" "5b" "5f" "5e" "5d"
         "c2 08 00")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with all six callees hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.owner = machine.alloc(OWNER_WORDS)
        self.item = machine.alloc(ITEM_WORDS)
        self.calls = []
        self.data_byte_answer = 0
        self.wield_answer = 0

        def on_data_byte(e):
            self.calls.append(("data_byte", e.arg(0)))
            return self.data_byte_answer & 0xFF

        def on_weapon_off(e):
            self.calls.append(("weapon_off", e.arg(0), e.arg(1)))
            return 0

        def on_gfx(e):
            self.calls.append(("gfx_layer", e.mu.reg_read(UC_X86_REG_ECX),
                               e.mu.reg_read(UC_X86_REG_EDX)))
            return 0

        def on_wield(e):
            self.calls.append(("wield_check", e.arg(0), e.arg(1)))
            return self.wield_answer & 0xFFFFFFFF

        def on_apply(e):
            self.calls.append(("apply_update", e.arg(0)))
            return 0

        def on_keep(e):
            self.calls.append(("weapon_keep", e.arg(0), e.arg(1)))
            return 0

        machine.hook(DATA_BYTE, on_data_byte, 1)
        machine.hook(WEAPON_OFF, on_weapon_off, 2)
        machine.hook(GFX_LAYER, on_gfx, 0)
        machine.hook(WIELD_CHECK, on_wield, 2)
        machine.hook(APPLY_UPDATE, on_apply, 1)
        machine.hook(WEAPON_KEEP, on_keep, 2)

    def run(self, case):
        (null_second, inv_word, stack_one, stack_two, data_byte_answer,
         wield_answer) = case
        machine = self.machine
        self.calls = []
        self.data_byte_answer = data_byte_answer & 0xFF
        self.wield_answer = wield_answer & 0xFFFFFFFF
        machine.w32(self.owner + 0x60, inv_word & 0xFFFFFFFF)
        machine.w32(self.owner + 0x64, DECOY_WORD)
        eax = 0 if null_second else self.item
        result = machine.call(ADDR, stack_one & 0xFFFFFFFF, stack_two & 0xFFFFFFFF,
                              ecx=self.owner, regs={"EAX": eax}, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF, "calls": tuple(self.calls),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def model(rig, case, mutation=None):
    """What FUN_004c12f0 should leave: the calls and the answer in EAX."""
    (null_second, inv_word, stack_one, stack_two, data_byte_answer,
     wield_answer) = case
    item = 0 if null_second else rig.item
    entry_eax = item & 0xFFFFFFFF
    calls = []
    if entry_eax == 0 and mutation != "null_second_pointer_ok":
        return {"eax": entry_eax, "calls": (), "eip": emu.RET_MAGIC,
                "esp": emu.STACK + emu.STACK_SIZE - 0x1000}
    inv = ((DECOY_WORD if mutation == "inventory_word_offset_plus_four"
            else inv_word) & 0xFFFFFFFF)
    if inv == 0:
        return {"eax": entry_eax, "calls": (), "eip": emu.RET_MAGIC,
                "esp": emu.STACK + emu.STACK_SIZE - 0x1000}
    calls.append(("data_byte", item))
    skip = (data_byte_answer == 0xB) or \
        (data_byte_answer == 0xC and mutation != "data_byte_twelve_kept")
    if skip:
        return {"eax": data_byte_answer & 0xFF, "calls": tuple(calls),
                "eip": emu.RET_MAGIC, "esp": emu.STACK + emu.STACK_SIZE - 0x1000}
    calls.append(("weapon_off", inv, item))
    gfx_word = inv if mutation == "gfx_takes_inventory_word" else stack_two & 0xFFFFFFFF
    calls.append(("gfx_layer", rig.owner, gfx_word))
    gate = (stack_one != 1) if mutation == "stack_one_check_inverted" else stack_one == 1
    if gate:
        calls.append(("wield_check", item, 0))
        if (wield_answer & 0xFFFFFFFF) == 0 or mutation == "apply_ignores_answer":
            calls.append(("apply_update", 1))
    calls.append(("weapon_keep", inv, item))
    return {"eax": 0, "calls": tuple(calls), "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000}


def fixed_cases():
    """(a null EAX?, [owner+0x60], stack word one, stack word two, the data byte,
    the wield answer)."""
    return [
        (False, INV_WORD, 0, 0x1234_0000, 4, 1),       # no gate: off, gfx and keep only
        (False, INV_WORD, 1, 0x2345_0000, 5, 0),       # the gate passes and the apply runs
        (False, INV_WORD, 0, 0x3456_0000, 0xB, 0),     # data byte 0xb ends it
        (False, INV_WORD, 1, 0x4567_0000, 0xC, 1),     # data byte 0xc ends it natively
        (True, INV_WORD, 1, 0x5678_0000, 4, 0),        # a null EAX ends it at once
        (False, 0, 1, 0x6789_0000, 4, 0),              # no inventory head: nothing runs
        (False, INV_WORD, 1, 0x789A_0000, 6, 3),       # the gate passes, no apply
        (False, DECOY_WORD, 2, 0x89AB_0000, 7, 0),     # a stack word other than one
    ]


def random_case(rng):
    return (rng.random() < 0.15, rng.choice((INV_WORD, DECOY_WORD, 0)),
            rng.choice((0, 1, 1, 2, rng.getrandbits(32))), rng.getrandbits(32),
            rng.choice((0, 4, 5, 0xB, 0xC, 6, rng.getrandbits(8))),
            rng.choice((0, 0, 1, 3, rng.getrandbits(32))))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "calls", "eip", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("data_byte_twelve_kept", "stack_one_check_inverted", "apply_ignores_answer",
             "gfx_takes_inventory_word", "null_second_pointer_ok",
             "inventory_word_offset_plus_four")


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