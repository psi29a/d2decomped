# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c10e0 (can_wear) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python can_wear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c10e0

FUN_004c10E0 is the can-wear check equipment_check gates its passes with
(equipment-check.md "Shape" 1-2, net-packets.md ids 0x47/0x48): fastcall ECX the
unit, EDX the item; it answers a nonzero record handle when the requirements
pass and 0 when they do not. equipment_check.py hooks it as "can_wear". The four
callees have no names.tsv rows and are cited by address (src-slot-panel.md does
the same for two of them):

    rec = FUN_0062eaf0(item, unit, 0, 0, 0, 0)   ; ret 0xc... six words, the item type tag gates
    if !rec: answer 0
    cls = FUN_0062e740(item); a signed requirement word, ret 4
    if !cls: answer rec                          ; no restriction on the item
    slot_item = FUN_0063bde0([unit+0x60], 4)     ; the inventory slot's item, ret 8
    if slot_item == item: slot_item = FUN_0063bde0(inv, 5)   ; the queried item sits there: take the other slot
    if !slot_item: answer 0
    cls2 = FUN_0062e740(item)                    ; the same word, read again
    answer = FUN_00629bb0(slot_item, cls2) ? rec : 0          ; ItemTypes test, ret 8

So a class-restricted item is checked against whatever its own inventory slot
holds (or the other of slots 4 and 5 when the item itself sits in one), while an
unrestricted one passes with its record. The callers run this per body slot with
the unit and that slot's item.

## The oracle

Each case plants the unit (its +0x60 inventory pointer) and the item in emu
memory; the four callees are hooked: the lookup answers a planted record handle
or 0, FUN_0062e740 answers the scripted class word for the item on both of its
calls, FUN_0063bde0 answers per (inventory, slot) and FUN_00629bb0 answers the
planted test result. Six fixed cases cover a null lookup answer, the class word
zero, a passing test on another item's slot, a failing test through the slot-5
substitution, an empty slot 5 behind the substitution and an empty slot 4; random
padding brings the total to 60. The comparison is the ordered log — with the
lookup's two arguments and the test's (slot item, class) pair — the answer EAX,
ESP after the plain RET and EBX/ESI/EDI restored as sent (the saved ECX slot is
dropped by the tail). Six planted defects: the null lookup answering 1, a zero
class word walking on instead of answering the record, the slot-5 substitution
skipped, the test run with the wrong item word, the second class read missing
from the log and the failing test still answering the record. Each diverges on a
fixed case. No counterpart in d2d: this check is not ported (deviations.md line 18
names the player's `can_wear`).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ESI, \
    UC_X86_REG_EDI, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C10E0
LOOKUP = 0x62EAF0              # (item, unit, 0, 0, 0, 0) -> record handle or 0, ret 0x18
CLASS_OF = 0x62E740            # the item's signed class word, ret 4
SLOT_ITEM = 0x63BDE0           # the inventory slot's item (inventory, slot), ret 8
TYPES_TEST = 0x629BB0          # ItemTypes test (item, row), ret 8
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
EBX_IN = 0x5A5AA5B1            # the three saved-register sentinels to send and get back
ESI_IN = 0x5A5AA597
EDI_IN = 0x5A5AA582

# the six shapes: a null lookup answer, the class word zero, a passing test on
# another item's slot, a failing test through the slot-5 substitution, an empty
# slot 5 behind the substitution and an empty slot 4.
FIXED = ("null_lookup", "zero_class", "pass_other_slot", "fail_slot5",
         "empty_slot5", "empty_slot4")

MUTATIONS = ("null_lookup_answers_one", "zero_class_walks_on", "substitution_skipped",
             "test_wrong_word", "second_class_missing", "failing_test_still_passes")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_specs():
    return [
        {"shape": "null_lookup"},
        {"shape": "zero_class"},
        {"shape": "pass_other_slot"},
        {"shape": "fail_slot5"},
        {"shape": "empty_slot5"},
        {"shape": "empty_slot4"},
    ]


def random_spec(rnd):
    """Random shapes; most cases carry a record and a class word to exercise the walk."""
    shape = rnd.choice(["pass_other_slot", "fail_slot5", "empty_slot5", "empty_slot4",
                        "zero_class", "pass_other_slot", "null_lookup"])
    return {"shape": shape}


def build(machine, spec):
    """Plant the unit and the item; returns their pointers."""
    unit = machine.alloc(0x80)
    inv = machine.alloc(16)
    item = machine.alloc(16)
    other = machine.alloc(16)
    rec = machine.alloc(8)
    machine.w32(unit + 0x60, inv)
    return {"unit": unit, "inv": inv, "item": item, "other": other, "rec": rec}


class Rig:
    """One emulator with the four callees hooked; each case re-scripts the answers."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.lookup_answer = 0
        self.class_words = {}
        self.slot_answers = {}
        self.test_answer = 0
        machine.hook(LOOKUP, self.lookup, 6)
        machine.hook(CLASS_OF, self.class_of, 1)
        machine.hook(SLOT_ITEM, self.slot_item, 2)
        machine.hook(TYPES_TEST, self.types_test, 2)

    def lookup(self, machine):
        self.log.append(("lookup", machine.arg(0), machine.arg(1)))
        return self.lookup_answer

    def class_of(self, machine):
        item = machine.arg(0)
        if item not in self.class_words:
            raise CaseFailure(f"unexpected class read of {item:#x}")
        self.log.append(("class", item))
        return self.class_words[item]

    def slot_item(self, machine):
        inv, slot = machine.arg(0), machine.arg(1)
        if (inv, slot) not in self.slot_answers:
            raise CaseFailure(f"unexpected slot read {inv:#x}/{slot}")
        self.log.append(("slot", inv, slot))
        return self.slot_answers[(inv, slot)]

    def types_test(self, machine):
        self.log.append(("test", machine.arg(0), machine.arg(1)))
        return self.test_answer


def check_one(machine, state, spec):
    """Run one case and compare the log, the answer EAX, ESP and the registers.

    The mutants sit in the predictions only: what the rig scripts and the real
    function do stays at the baseline of the shape."""
    rig = state["rig"]
    mu = machine.mu
    case = build(machine, spec)
    unit, inv, item, other, rec = (case["unit"], case["inv"], case["item"],
                                   case["other"], case["rec"])
    shape = spec["shape"]
    cls = 3 if shape == "fail_slot5" else 7                 # a nonzero class word where one is read
    log = [("lookup", item, unit)]
    expected = 0
    if shape == "null_lookup":
        rig.lookup_answer = 0
        if mutation == "null_lookup_answers_one":
            expected = 1                                    # the defect answers 1 on a null lookup
    else:
        rig.lookup_answer = rec
        log.append(("class", item))
        if shape == "zero_class":
            rig.class_words = {item: 0}
            expected = rec                                  # no class word: the record answers
            if mutation == "zero_class_walks_on":
                log.append(("slot", inv, 4))                # a zero word predicted to walk on
        else:
            rig.class_words = {item: cls}
            slotx = other
            if shape in ("fail_slot5", "empty_slot5"):      # the item sits in slot 4
                rig.slot_answers = {(inv, 4): item}
                log.append(("slot", inv, 4))
                slot5 = other if shape == "fail_slot5" else 0
                rig.slot_answers[(inv, 5)] = slot5
                if mutation != "substitution_skipped":
                    log.append(("slot", inv, 5))            # the substitution predicted to skip
                slotx = slot5
            elif shape == "empty_slot4":
                rig.slot_answers = {(inv, 4): 0}
                log.append(("slot", inv, 4))
                slotx = 0
            else:                                           # pass_other_slot
                rig.slot_answers = {(inv, 4): other}
                log.append(("slot", inv, 4))
            if slotx != 0:
                if mutation != "second_class_missing":
                    log.append(("class", item))             # the class word read a second time
                rig.test_answer = 0 if shape == "fail_slot5" else rec
                word = item if mutation == "test_wrong_word" else slotx
                log.append(("test", word, cls))
                expected = rec if rig.test_answer else 0
                if mutation == "failing_test_still_passes" and shape == "fail_slot5":
                    expected = rec                          # the defect lets a failure answer
    rig.log = []
    machine.call(FUNC, limit=CALL_LIMIT, ecx=unit, edx=item,
                 regs={"EBX": EBX_IN, "ESI": ESI_IN, "EDI": EDI_IN})
    if tuple(rig.log) != tuple(log):
        raise CaseFailure(f"case {shape!r}: log {rig.log}, expected {log}")
    got = mu.reg_read(UC_X86_REG_EAX)
    if got != (expected & 0xFFFFFFFF):
        raise CaseFailure(f"case {shape!r}: EAX {got:#x}, expected {expected & 0xFFFFFFFF:#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != SP_INIT:
        raise CaseFailure(f"case {shape!r}: post-call ESP {esp:#x}")
    for name, reg, sent in (("EBX", UC_X86_REG_EBX, EBX_IN), ("ESI", UC_X86_REG_ESI, ESI_IN),
                            ("EDI", UC_X86_REG_EDI, EDI_IN)):
        got = mu.reg_read(reg)
        if got != sent:
            raise CaseFailure(f"case {shape!r}: {name} came back as {got:#x}, expected {sent:#x}")


def check(machine, count):
    """Run the fixed specs and random padding up to count on one rig."""
    state = {"rig": Rig(machine), "rnd": random.Random(20261217)}
    specs = fixed_specs()
    while len(specs) < count:
        specs.append(random_spec(state["rnd"]))
    for spec in specs:
        check_one(machine, state, spec)
    return len(specs)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_specs()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_004c10e0 can_wear")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()