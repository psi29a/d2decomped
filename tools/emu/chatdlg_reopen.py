# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0043fb50 (chatdlg_reopen) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python chatdlg_reopen.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043fb50

FUN_0043fb50 reopens the battle.net chat screen: ECX a text and EDX a word to keep, no stack word of
its own, and it answers 1. It pushes ESI and EDI, keeps those two words in them, then calls
`chatdlg_close_all` (FUN_0043F8C0) with nothing set up for it.

A control at DAT_0077BC4C is asked about only when that slot is not 0: `control_set_hidden`
(FUN_004F9740, names.tsv:1691) runs on it with a word of 0, which clears bit 2 of its +8. Then the
four buttons at DAT_0077B074, DAT_0077B070, DAT_0077B078 and DAT_0077B07C — in that order, which is
not address order — each get FUN_005009A0 with a word of 0. `FUN_004F93C0` then makes a control from
the descriptor at 0x70D3C0, whose first word is the kind 4 and whose +0x1c points on (read with
`DumpBytes` on 2026-12-22), and that answer lands in DAT_0077BD9C before ECX becomes it: the text in
ECX goes to `FUN_004FD060` as its second word, so the new control is labelled with it. EDI comes back
from its push, DAT_0077BDA4 takes the word that came in EDX, EAX is set to 1 and ESI is popped.

Seven call sites in six functions reach it (unnamed-frontier.md); two of them hand ECX a resolved
string id and either 0 or a fixed address for the word they keep (`Disasm 0x4400ac..0x4400c2` and
`0x446003..0x446014`, both on 2026-12-22). d2d has no counterpart to this reopen yet.

The oracle writes the five slots itself before each call and hooks all five callees, recording what
each was given and answering a control of its own for the descriptor. Observables are that event
stream in order, the two slots it writes and the eight registers at the return; the four buttons are
planted as four different controls so an order that follows their addresses shows. Fixed cases cover
a full path, a DAT_0077BC4C of 0, both incoming words at 0 and each button holding a control of its
own; random cases re-roll all five slots and both words. Twelve bends of `--mutation-check` each move
one decision: `the_close_all_is_skipped`, `the_flag_word_is_not_the_one_zeroed`,
`a_control_that_is_not_there_is_still_asked_about`, `the_four_raises_take_the_slots_in_address_order`,
`the_descriptor_comes_from_another_address`, `the_new_control_is_not_stored_at_its_slot`,
`the_kept_word_lands_at_another_offset`, `the_label_is_given_the_other_incoming_word`,
`the_saved_word_is_the_text_rather_than_that_one`, `the_answer_is_zero`,
`esi_and_edi_come_back_with_the_words_it_used` and `the_close_all_comes_after_the_control_making`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43FB50

WORDS = 0                        # no stack word of its own; it ends on a bare RET

CLOSE_ALL = 0x43F8C0             # chatdlg_close_all, with nothing set up for it
SET_HIDDEN = 0x4F9740            # control_set_hidden(control, flag): names.tsv:1691
RAISE = 0x5009A0                 # what the four buttons get, with a word of 0
MAKE = 0x4F93C0                  # a control from a descriptor; one stack word
LABEL = 0x4FD060                 # the new control's text: this function's second word

SLOT_SHOWN = 0x77BC4C            # the control asked about, and only when it is not 0
RAISE_SLOTS = (0x77B074, 0x77B070, 0x77B078, 0x77B07C)   # in the order this function asks
DESCRIPTOR = 0x70D3C0            # the descriptor of the control it makes
SLOT_MADE = 0x77BD9C             # where that control is kept
SLOT_KEPT = 0x77BDA4             # and where the word that came in EDX goes
ALT_SLOT = 0x77BDA8              # the slot a bend would write instead of that one

OTHER_DESCRIPTOR = 0x70D3E0      # another descriptor, as a bend would take it
LIMIT = 4000                     # nothing here loops, so this is only a cap on a wrong read

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + WORDS)
FINAL_ESP = ENTRY_ESP + 4                   # and a bare RET pops nothing but that
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED,
        "ebp": 0xBB11BB11}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp")}
ECX = x86_const.UC_X86_REG_ECX        # every one of these callees is a fastcall: ECX and EDX
EDX = x86_const.UC_X86_REG_EDX


class Rig:
    """Hooks the five callees; each records what it was given and answers a control of its own."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.made = 0
        machine.hook(CLOSE_ALL, self.on_close_all, 0)
        machine.hook(SET_HIDDEN, self.on_set_hidden, 0)
        machine.hook(RAISE, self.on_raise, 0)
        machine.hook(MAKE, self.on_make, 1)
        machine.hook(LABEL, self.on_label, 0)

    def begin(self, case):
        """Plant the five slots and this call's answer, then start recording."""
        for slot, control in zip((SLOT_SHOWN,) + RAISE_SLOTS, case["controls"]):
            self.machine.w32(slot, control & 0xFFFFFFFF)
        self.machine.w32(SLOT_MADE, case["slot_made_before"] & 0xFFFFFFFF)
        self.machine.w32(SLOT_KEPT, case["kept_before"] & 0xFFFFFFFF)
        self.machine.w32(ALT_SLOT, case["alt_before"] & 0xFFFFFFFF)
        self.made = case["made"]
        self.events = []

    def on_close_all(self, machine):
        self.events.append(("close_all",))
        return 0

    def on_set_hidden(self, machine):
        self.events.append(("hidden", (machine.mu.reg_read(ECX), machine.mu.reg_read(EDX))))
        return 0

    def on_raise(self, machine):
        self.events.append(("raise", (machine.mu.reg_read(ECX), machine.mu.reg_read(EDX))))
        return 0

    def on_make(self, machine):
        self.events.append(("make", (machine.arg(0),)))
        return self.made

    def on_label(self, machine):
        self.events.append(("label", (machine.mu.reg_read(ECX), machine.mu.reg_read(EDX))))
        return 0


def expected_of(case, bend=None):
    """What the call leaves: its calls in order and what each register and slot holds after it."""
    shown, buttons = case["controls"][0], list(case["controls"][1:])
    events = []

    if bend == "the_close_all_is_skipped":
        pass
    elif bend == "the_close_all_comes_after_the_control_making":
        pass                                  # the close's event goes in below, after the make
    else:
        events.append(("close_all",))

    if shown or bend == "a_control_that_is_not_there_is_still_asked_about":
        flag = shown if bend == "the_flag_word_is_not_the_one_zeroed" else 0
        events.append(("hidden", (shown, flag)))

    order = buttons if bend != "the_four_raises_take_the_slots_in_address_order" \
        else sorted(buttons)
    for control in order:
        events.append(("raise", (control, 0)))

    descriptor = OTHER_DESCRIPTOR if bend == "the_descriptor_comes_from_another_address" else DESCRIPTOR
    events.append(("make", (descriptor,)))
    if bend == "the_close_all_comes_after_the_control_making":
        events.append(("close_all",))

    label_word = case["kept"] if bend == "the_label_is_given_the_other_incoming_word" else case["text"]
    events.append(("label", (case["made"], label_word)))

    registers = dict(KEEP)
    if bend == "esi_and_edi_come_back_with_the_words_it_used":
        registers.update({"esi": case["kept"], "edi": case["text"]})
    else:
        registers.update({"esi": case["esi_in"], "edi": case["edi_in"]})
    answer = 0 if bend == "the_answer_is_zero" else 1
    registers.update({"eax": answer, "ecx": case["made"], "edx": case["text"], "esp": FINAL_ESP})

    # Where that word goes, and which of the two words it is.
    kept_at = ALT_SLOT if bend == "the_kept_word_lands_at_another_offset" else SLOT_KEPT
    other = SLOT_KEPT if kept_at == ALT_SLOT else ALT_SLOT
    stored = case["text"] if bend == "the_saved_word_is_the_text_rather_than_that_one" else case["kept"]
    slots = {SLOT_MADE: case["slot_made_before"] if bend == "the_new_control_is_not_stored_at_its_slot"
             else case["made"],
             kept_at: stored, other: case["alt_before"]}
    return (events, registers, slots)


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls, the two slots and the registers."""
    events, registers, slots = expectation
    diffs = []
    for index, (got_event, want_event) in enumerate(zip(rig.events, events, strict=False)):
        if tuple(got_event) != tuple(want_event):
            diffs.append(f"call {index + 1} is {describe(got_event)}, want {describe(want_event)}")
    if len(rig.events) != len(events):
        diffs.append(f"{len(rig.events)} calls recorded, {len(events)} expected")
    for address, value in slots.items():
        if value is None:
            continue
        read_back = rig.machine.mu.mem_read(address, 4)
        read_back = int.from_bytes(bytes(read_back), "little")
        if read_back != value & 0xFFFFFFFF:
            diffs.append(f"the word at {address:#x} came back {read_back:#010x}, want {value:#010x}")
    for name, value in registers.items():
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def describe(event):
    """One recorded call as words a reader can compare."""
    label = event[0]
    given = event[1] if len(event) > 1 else ()
    if not given:
        return label
    return f"{label} with {', '.join(f'{word:#x}' for word in given)}"


def run(machine, case):
    """One call over its five slots; what the registers hold afterwards."""
    machine.call(FUNC, limit=LIMIT, ecx=case["text"], edx=case["kept"],
                 regs={**KEEP, "esi": case["esi_in"], "edi": case["edi_in"]})
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    return got


def attempt(rig, machine, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = case_of(spec)
    events, registers, slots = expected_of(case, bend)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, (events, registers, slots), got)


def mutated_check(rig, machine, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(rig, machine, spec, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "the_close_all_is_skipped": "the close of every control does not happen",
    "the_flag_word_is_not_the_one_zeroed": "the hidden setter is given a word other than 0",
    "a_control_that_is_not_there_is_still_asked_about": "the empty slot at DAT_0077BC4C is asked anyway",
    "the_four_raises_take_the_slots_in_address_order": "the four buttons are asked in address order",
    "the_descriptor_comes_from_another_address": "another descriptor is what the control is made from",
    "the_new_control_is_not_stored_at_its_slot": "DAT_0077BD9C keeps what was there",
    "the_kept_word_lands_at_another_offset": "the word from EDX lands at DAT_0077BDA8",
    "the_label_is_given_the_other_incoming_word": "the control is labelled with the word from EDX",
    "the_saved_word_is_the_text_rather_than_that_one": "DAT_0077BDA4 keeps the text rather than that word",
    "the_answer_is_zero": "the call answers 0 rather than 1",
    "esi_and_edi_come_back_with_the_words_it_used": "ESI and EDI come back holding what it used",
    "the_close_all_comes_after_the_control_making": "the close runs after the control is made",
}


def case_of(spec):
    """One case: the five slots, both incoming words and a control to answer with.

    The spec is that seventh word's worth of plant data: the slot at DAT_0077BC4C, the four buttons
    behind it in this function's order, the text in ECX, the word kept from EDX, what DAT_0077BD9C
    holds before the call, and what DAT_0077BDA8 holds before it.
    """
    shown, buttons, text, kept, slot_before, alt_before = spec
    rng = random.Random((shown ^ sum(buttons) ^ text ^ kept) & 0xFFFFFFFF)
    return {"controls": [shown] + list(buttons), "text": text, "kept": kept,
            "kept_before": (slot_before ^ 0x5A5A_A5A5) & 0xFFFFFFFF,
            "alt_before": alt_before,
            "esi_in": rng.randrange(0x1000_0000, 0x7F00_0000) | 1,
            "edi_in": rng.randrange(0x1000_0000, 0x7F00_0000) | 1,
            "made": rng.randrange(0x1000_0000, 0x7F00_0000),
            "slot_made_before": slot_before}


def make_case(rng):
    """Five slots and two words, any of them 0 now and then."""
    def word():
        return rng.choice([0, rng.randrange(0x1000_0000, 0x7F00_0000)])

    return [word(), [word() for _ in range(4)], rng.randrange(0x1000, 0xF000_0000),
            rng.choice([0, rng.randrange(0x1000, 0xF000_0000)]), word(), word()]


def fixed_cases():
    """One case per path.

    Each is a plant spec: the control at DAT_0077BC4C, the four buttons behind it in this function's
    order, the text in ECX, the word kept from EDX, and what DAT_0077BD9C and DAT_0077BDA8 hold
    before the call.
    """
    return [
        (0x1111_0001, [0x2222_0002, 0x3333_0003, 0x4444_0004, 0x5555_0005],
         0x6666_0006, 0x7777_0007, 0x8888_0008, 0x1357_9BDF),     # all five slots set
        (0, [0x2222_0002, 0x3333_0003, 0x4444_0004, 0x5555_0005],
         0x6666_0006, 0x7777_0007, 0, 0x2468_ACE0),               # and one empty
        (0x1111_0001, [0, 0, 0, 0], 0, 0, 0, 0),                  # nothing set at all
        (0x9999_0009, [0xAAAA_000A, 0xBBBB_000B, 0xCCCC_000C, 0xDDDD_000D],
         0xEEEE_000E, 0xF0F0_000F, 0x1234_5678, 0x9EBC_DFA0),     # four buttons of their own
        (0x1111_0001, [0xAAAA_000A, 0xDDDD_000D, 0xBBBB_000B, 0xCCCC_000C],
         0xEEEE_000E, 0xF0F0_000F, 0, 0x1111_3333),               # the buttons out of address order
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    empty_slots = 0
    for index, spec in enumerate(cases):
        try:
            diffs = attempt(rig, machine, spec)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        empty_slots += int(spec[0] == 0)
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} chatdlg_reopen "
          f"({len(fixed)} of them fixed, {empty_slots} with DAT_0077bc4c empty)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, spec in enumerate(cases[:len(fixed)]):
            problem = mutated_check(rig, machine, spec, name)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at[:200]}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()