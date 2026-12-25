#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004c6de0: pick a skill record for the unit after reading both of its hand slots.

    cd tools/emu && .venv/bin/python hand_skill_pick.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x004c6de0..0x004c6eaf, 208 bytes, the unit in EBX, one stack word):
- `[ebp+8]` is a word pointer. When `*[ebp+8]` reads nonzero nothing runs and the function
  answers with that pointer; only a zero word carries on.
- It reads the unit's inventory (`[ebx+0x60]`) through `FUN_0063bde0(inventory, slot)` for
  slot 4 then slot 5. An answer that passes `FUN_0062a4e0` and whose `FUN_0062b400` answers
  0x26 is dropped to zero; a null answer is not tested at all.
- Both answers then have to pass `FUN_00629bb0(item, 0x2d)`, in that order, or the function
  leaves with EAX 0.
- `FUN_006439b0(unit, 0, -1)` gives a skill record whose `+0x24` is read by `FUN_00644530`.
  Nonzero: `FUN_00644620(record, 0)` and that record becomes current (`FUN_00620210`). Zero:
  `*[ebp+8]` becomes 5, the same record takes 5, `FUN_006439b0(unit, 5, -1)` gives another
  record, and that one becomes current.

Every callee above is hooked with this case's answers; the oracle compares the whole call log
(name, arguments, answer) against a sequence built from the same answers, then the word
written back, EAX, the caller's registers and the final stack. What 0x26, 0x2d and the skill
ids stand for was not traced past this function.

# gaps-runs: 004c6de0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EDX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004C6DE0
INVENTORY_SLOT = 0x0063BDE0
ITEM_USABLE = 0x0062A4E0
CLASS_WORD = 0x0062B400
ITEM_TYPE = 0x00629BB0
SKILL_RECORD = 0x006439B0
RECORD_FIELD = 0x00644530
SET_RECORD_FIELD = 0x00644620
CURRENT_SKILL = 0x00620210

UNIT_MARKER = 0x7A0100
INVENTORY_OFFSET = 0x60                 # the unit's inventory pointer sits at +0x60
CLASS_MATCH = 0x26
TYPE_ROW = 0x2D
PICKED_ID = 5
CALL_LIMIT = 50000
MARKER_ESI = 0x1234
MARKER_EDI = 0x5678

CLAIMS = (
    "zero_word_gate_ignored",
    "hand_slots_read_in_the_other_order",
    "the_unit_passed_as_the_inventory",
    "class_match_keeps_the_item",
    "usable_answer_ignored",
    "null_slot_tested_anyway",
    "only_the_right_hand_type_checked",
    "type_row_off_by_one",
    "record_field_check_inverted",
    "id_zero_record_selected_in_both_branches",
    "caller_word_left_alone",
    "field_set_always_five",
    "current_skill_not_set",
    "record_lookup_second_word_is_zero",
    "hand_registers_keep_the_working_values",
)


class CaseFailure(Exception):
    pass


def model(case, claim=None):
    """The call sequence, the word left behind and EAX, from this case's answers."""
    log = []
    written = case["word"] & 0xFFFFFFFF

    def ask(name, *args, answer):
        """Record one call with the answer this case scripts for it."""
        entry = (name,) + args + (answer & 0xFFFFFFFF,)
        log.append(entry)
        return entry[-1]

    if (case["word"] & 0xFFFFFFFF) != 0 and claim != "zero_word_gate_ignored":
        return log, written, case["word_pointer"] & 0xFFFFFFFF

    inventory = case["unit"] if claim == "the_unit_passed_as_the_inventory" else case["inventory"]
    order = ((4, case["right"]), (5, case["left"]))
    if claim == "hand_slots_read_in_the_other_order":
        order = tuple(reversed(order))

    def read_hand(slot, item):
        """One slot lookup followed by the tests its answer gets."""
        ask("slot", inventory, slot, answer=case["items"].get((inventory, slot), 0))
        if not (item or claim == "null_slot_tested_anyway"):
            return item
        usable = ask("usable", item, answer=case["usable"].get(item, 0))
        if not usable and claim != "usable_answer_ignored":
            return 0
        class_word = ask("class", item, answer=case["class_word"].get(item, 0))
        matched = (class_word != CLASS_MATCH) if claim == "class_match_keeps_the_item" else (class_word == CLASS_MATCH)
        return 0 if (item and matched) else item

    right_hand, left_hand = order
    hands = [read_hand(*right_hand), read_hand(*left_hand)]

    tested = hands[:1] if claim == "only_the_right_hand_type_checked" else hands
    for item in tested:
        row = TYPE_ROW - 1 if claim == "type_row_off_by_one" else TYPE_ROW
        answer = ask("type", item, row, answer=case["type_ok"].get(item, 0))
        if not answer:
            return log, written, answer

    record_zero = case["records"].get(0, 0)
    second_word = 0 if claim == "record_lookup_second_word_is_zero" else 0xFFFFFFFF
    ask("find", case["unit"], 0, second_word, answer=record_zero)
    field = ask("field", record_zero, answer=case["field"].get(record_zero, 0))

    inverted = bool(field) != (claim == "record_field_check_inverted")
    if inverted:
        ask("set", record_zero, PICKED_ID if claim == "field_set_always_five" else 0, answer=case["set_answer"])
        chosen = record_zero
    else:
        written = (case["word"] & 0xFFFFFFFF) if claim == "caller_word_left_alone" else PICKED_ID
        ask("set", record_zero, PICKED_ID, answer=case["set_answer"])
        if claim == "id_zero_record_selected_in_both_branches":
            chosen = record_zero
        else:
            chosen = case["records"].get(PICKED_ID, 0)
            ask("find", case["unit"], PICKED_ID, second_word, answer=chosen)

    if claim != "current_skill_not_set":
        ask("current", case["unit"], chosen, answer=case["current_answer"])
    return log, written, (log[-1][-1] if log else case["word_pointer"] & 0xFFFFFFFF)


def install(machine, state):
    """Answer each callee from the running case and record what it was asked."""

    def note(name, args, answer):
        """Append one recorded call with its answer."""
        entry = (name,) + tuple(args) + (answer & 0xFFFFFFFF,)
        state["log"].append(entry)
        return entry[-1]

    def slot(callee):
        """FUN_0063bde0(inventory, slot)."""
        inventory, index = callee.arg(0), callee.arg(1)
        return note("slot", (inventory, index), state["case"]["items"].get((inventory, index), 0))

    def usable(callee):
        """FUN_0062a4e0(item)."""
        item = callee.arg(0)
        return note("usable", (item,), state["case"]["usable"].get(item, 0))

    def class_word(callee):
        """FUN_0062b400(item)."""
        item = callee.arg(0)
        return note("class", (item,), state["case"]["class_word"].get(item, 0))

    def item_type(callee):
        """FUN_00629bb0(item, row)."""
        item, row = callee.arg(0), callee.arg(1)
        return note("type", (item, row), state["case"]["type_ok"].get(item, 0))

    def find(callee):
        """FUN_006439b0(unit in ECX, id in EDX, one stack word)."""
        unit = callee.mu.reg_read(UC_X86_REG_ECX)
        index = callee.mu.reg_read(UC_X86_REG_EDX)
        return note("find", (unit, index, callee.arg(0)), state["case"]["records"].get(index, 0))

    def field(callee):
        """FUN_00644530(record)."""
        record = callee.arg(0)
        return note("field", (record,), state["case"]["field"].get(record, 0))

    def set_field(callee):
        """FUN_00644620(record, value)."""
        record, value = callee.arg(0), callee.arg(1)
        return note("set", (record, value), state["case"]["set_answer"])

    def current(callee):
        """FUN_00620210(unit, record)."""
        unit, record = callee.arg(0), callee.arg(1)
        return note("current", (unit, record), state["case"]["current_answer"])

    for address, handler, depth in ((INVENTORY_SLOT, slot, 2), (ITEM_USABLE, usable, 1), (CLASS_WORD, class_word, 1),
                                    (ITEM_TYPE, item_type, 2), (SKILL_RECORD, find, 1), (RECORD_FIELD, field, 1),
                                    (SET_RECORD_FIELD, set_field, 2), (CURRENT_SKILL, current, 2)):
        machine.hook(address, handler, depth)


def fixed_cases(word_pointer):
    """Hand-picked cases: a busy word, empty hands, a matched class, both record branches."""
    right, left = 0x100, 0x200
    inventory, unit = 0x300, UNIT_MARKER
    base = {"word_pointer": word_pointer, "unit": unit, "inventory": inventory}
    return [
        dict(base, word=0, right=right, left=left, items={(inventory, 4): right, (inventory, 5): left},
             usable={right: 1, left: 1}, class_word={right: CLASS_MATCH, left: 0}, type_ok={right: 1, left: 1},
             records={0: 0x400, PICKED_ID: 0x500}, field={0x400: 7}, set_answer=3, current_answer=9),
        dict(base, word=0, right=right, left=left, items={(inventory, 4): right, (inventory, 5): left},
             usable={right: 1, left: 1}, class_word={right: CLASS_MATCH, left: CLASS_MATCH}, type_ok={0: 1},
             records={0: 0x400, PICKED_ID: 0x500}, field={0x400: 0}, set_answer=3, current_answer=9),
        dict(base, word=2, right=right, left=left, items={(inventory, 4): right, (inventory, 5): left},
             usable={}, class_word={}, type_ok={}, records={}, field={}, set_answer=3, current_answer=9),
        dict(base, word=0, right=0, left=left, items={(inventory, 4): 0, (inventory, 5): left}, usable={left: 1},
             class_word={left: CLASS_MATCH}, type_ok={0: 1, left: 0}, records={}, field={}, set_answer=3, current_answer=9),
        dict(base, word=0, right=right, left=left, items={(inventory, 4): right, (inventory, 5): left},
             usable={right: 0, left: 1}, class_word={right: CLASS_MATCH, left: CLASS_MATCH}, type_ok={right: 1, left: 1},
             records={0: 0x400, PICKED_ID: 0x500}, field={0x400: 0}, set_answer=3, current_answer=9),
        dict(base, word=0, right=right, left=0, items={(inventory, 4): right}, usable={right: 1},
             class_word={right: CLASS_MATCH}, type_ok={right: 1}, records={}, field={}, set_answer=3, current_answer=9),
        dict(base, word=0, right=right, left=left, items={(inventory, 4): right, (inventory, 5): left},
             usable={right: 1, left: 1}, class_word={right: 0x26 - 1, left: 0}, type_ok={right: 1, left: 1},
             records={0: 0x400, PICKED_ID: 0x500}, field={0x400: 3}, set_answer=3, current_answer=9),
    ]


def random_cases(count, seed, word_pointer):
    """Random hands, classes and record fields, each with its own answer sets."""
    rng = random.Random(seed)
    cases = fixed_cases(word_pointer)
    while len(cases) < count:
        right = rng.choice([0, rng.randrange(0x100, 0x900)])
        left = rng.choice([0, rng.randrange(0x100, 0x900)])
        inventory = rng.choice([UNIT_MARKER, rng.randrange(0x200, 0x400)])
        items = {(inventory, 4): right, (inventory, 5): left}
        usable = {item: rng.choice((0, 1)) for item in (right, left) if item}
        class_word = {item: rng.choice([0, CLASS_MATCH, CLASS_MATCH - 1, CLASS_MATCH + 1, rng.randrange(0x100)])
                      for item in (right, left) if item}
        type_ok = {item: rng.choice((0, 1)) for item in (right, left)}
        type_ok[0] = rng.choice((0, 1))
        records = {0: rng.randrange(0x400, 0x600), PICKED_ID: rng.randrange(0x600, 0x800)}
        cases.append(dict(word_pointer=word_pointer, word=rng.choice((0, 0, 0, rng.randrange(1, 10))), unit=UNIT_MARKER,
                          inventory=inventory, right=right, left=left, items=items, usable=usable, class_word=class_word,
                          type_ok=type_ok, records=records, field={records[0]: rng.choice((0, 1, 5, rng.randrange(0x20)))},
                          set_answer=rng.randrange(0x20), current_answer=rng.randrange(0x20)))
    return cases


def verify(machine, state, case, claim=None):
    """Run one case and diff its call log, the written word, EAX and the registers."""
    word_pointer = case["word_pointer"]
    machine.w32(word_pointer, case["word"] & 0xFFFFFFFF)
    machine.w32(UNIT_MARKER + INVENTORY_OFFSET, case["inventory"])
    state["log"].clear()
    state["case"] = case

    eax = machine.call(FUNC, word_pointer, limit=CALL_LIMIT,
                       regs={"ebx": case["unit"], "esi": MARKER_ESI, "edi": MARKER_EDI})

    want_log, want_word, want_eax = model(case, claim)
    diffs = []
    if state["log"] != want_log:
        for index, (got, want) in enumerate(zip(state["log"], want_log)):
            if got != want:
                diffs.append(f"call {index}: {got} want {want}")
                break
        else:
            diffs.append(f"log has {len(state['log'])} calls, the model wants {len(want_log)}")

    written = machine.r32(word_pointer)
    if written != want_word:
        diffs.append(f"word={written:#x} want {want_word:#x}")
    if eax != want_eax:
        diffs.append(f"eax={eax:#x} want {want_eax:#x}")

    mu = machine.mu
    end = [(UC_X86_REG_ESI, MARKER_ESI), (UC_X86_REG_EDI, MARKER_EDI), (UC_X86_REG_EBX, case["unit"])]
    if claim == "hand_registers_keep_the_working_values":
        end = [(UC_X86_REG_ESI, want_log[-1][-1] if want_log else MARKER_ESI),
               (UC_X86_REG_EDI, word_pointer), (UC_X86_REG_EBX, case["unit"])]
    for register, want in end:
        got = mu.reg_read(register)
        if got != want:
            diffs.append(f"register {register}={got:#x} want {want:#x}")

    expected_end = emu.STACK + emu.STACK_SIZE - 0x1000
    if mu.reg_read(UC_X86_REG_ESP) != expected_end:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {expected_end:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, cases, claim=None):
    for case in cases:
        verify(machine, state, case, claim)


def main():
    """Install the hooks, run the cases and the planted-defect check."""
    parser = argparse.ArgumentParser(description="Oracle for FUN_004c6de0 (hand_skill_pick)")
    parser.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    parser.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    parser.add_argument("--seed", type=int, default=20261223, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = parser.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"log": [], "case": None}
    word_pointer = machine.alloc(4)
    install(machine, state)
    cases = random_cases(args.count, args.seed, word_pointer)
    run_suite(machine, state, cases)
    print(f"FUN_004c6de0 (hand_skill_pick): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())