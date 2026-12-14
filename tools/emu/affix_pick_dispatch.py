# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's affix pick dispatch, FUN_005c18e0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u affix_pick_dispatch.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 005c18e0

drops.md:525 reads it as the magic pass's pick: `FUN_005c18e0` ->
`FUN_005c1560` for one kind of item and `FUN_005c12f0` for the other. The body
takes the item in ECX and a selector in EDX with four stack words (`RET 0x10`),
reads the item's quality word through `item_data_30` (`FUN_0062a670`, the
getter names.tsv puts at item +0x30, one stack word, `RET 4`) and compares AX
with 1: zero takes the classic picker `FUN_005c12f0` with the six words
(item, selector, the four arguments), anything else takes
`FUN_005c1560` with those six plus a trailing 0 — the seven words its
`RET 0x1c` takes. The picker's answer is the function's answer.

The oracle hooks the getter as the source of the quality word and both pickers
as recorders, so both legs run. It checks which picker ran and the words it saw,
the answer, the stack the `RET 0x10` leaves and the preserved EBX/ESI/EDI/EBP.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5C18E0
QUALITY = 0x62A670                        # item_data_30, the item's quality word, RET 4
PICKER_NEW = 0x5C1560                     # the picker with the trailing zero, RET 0x1c
PICKER_OLD = 0x5C12F0                     # the picker without it, RET 0x18
QUALITY_STACK = 1
NEW_ARGS = 7
OLD_ARGS = 6
ARGS_CLEAN = 0x10                         # the `ret 0x10` drops the four arguments
QUALITY_MASK = 0xFFFF                     # CMP AX,0x1 reads the word, not the dword
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Case:
    """One call: the item, the selector, the four arguments and the quality word."""

    def __init__(self, item, selector, first, second, third, fourth, quality, row):
        self.item = item
        self.selector = selector
        self.first = first
        self.second = second
        self.third = third
        self.fourth = fourth
        self.quality = quality
        self.row = row


class World:
    """The rig: the getter scripts the quality word, both pickers record."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(QUALITY, self._quality, QUALITY_STACK)
        machine.hook(PICKER_NEW, self._pick_new, NEW_ARGS)
        machine.hook(PICKER_OLD, self._pick_old, OLD_ARGS)

    def _quality(self, machine):
        self.events.append(("quality", machine.arg(0) & 0xFFFFFFFF))
        return self.case.quality

    def _words(self, machine, count):
        return tuple(machine.arg(i) & 0xFFFFFFFF for i in range(count))

    def _pick_new(self, machine):
        self.events.append(("pick_new",) + self._words(machine, NEW_ARGS))
        return self.case.row

    def _pick_old(self, machine):
        self.events.append(("pick_old",) + self._words(machine, OLD_ARGS))
        return self.case.row


def entry_stack():
    """The ESP machine.call starts FUN_005c18e0 at: the return word and four arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 - 4 * 4


def model(case, claim=None):
    """(events, the answer) from the case alone."""
    item = case.item
    selector = case.selector
    if claim == "selector_dropped":
        selector = 0
    if claim == "first_argument_is_the_selector":
        item = case.selector
    args = [case.first, case.second, case.third, case.fourth]
    if claim == "stack_args_rotated":
        args = args[1:] + args[:1]
    elif claim == "stack_args_reversed":
        args = list(reversed(args))
    elif claim == "third_stack_word_from_the_second":
        args[2] = case.second
    if claim == "fourth_stack_word_dropped":
        args = args[:3]

    quality = case.quality
    if claim == "quality_test_dropped":
        quality = 1
    if claim == "quality_test_inverted":
        quality = 0
    if claim == "quality_word_not_masked":
        new = quality != 0
    else:
        new = (quality & QUALITY_MASK) != 0

    words = [item, selector] + args
    if new:
        if claim == "trailing_zero_not_zero":
            words.append(1)
        elif claim != "trailing_zero_dropped":
            words.append(0)
        event = ("pick_new", *words)
    else:
        if claim == "classic_picker_gets_the_zero":
            words.append(0)
        event = ("pick_old", *words)
    answer = 0 if claim == "answer_not_returned" else case.row
    return [("quality", item)] + [event], answer


CLAIMS = (
    "quality_test_dropped",
    "quality_test_inverted",
    "quality_word_not_masked",
    "selector_dropped",
    "first_argument_is_the_selector",
    "stack_args_rotated",
    "stack_args_reversed",
    "third_stack_word_from_the_second",
    "fourth_stack_word_dropped",
    "trailing_zero_dropped",
    "trailing_zero_not_zero",
    "classic_picker_gets_the_zero",
    "answer_not_returned",
    "stack_not_cleaned",
)


def fixed_cases():
    """(name, Case): the shapes FUN_005565e0 passes, then the quality legs."""
    return [
        ("classic_quality_zero", Case(0x2000, 1, 1, 1, 1, 0x68, 0, 0x300)),
        ("expansion_quality_one", Case(0x2000, 1, 1, 1, 1, 0x74, 1, 0x301)),
        ("quality_high_half_only", Case(0x2000, 1, 1, 0, 1, 0x74, 0x10000, 0x302)),
        ("suffix_shape", Case(0x2100, 1, 0, 0, 1, 0x74, 1, 0)),
        ("selector_zero", Case(0x2200, 0, 1, 1, 1, 0x68, 0, 0x303)),
        ("no_row_found", Case(0x2300, 1, 1, 1, 1, 0x68, 1, 0)),
        ("wide_words", Case(0xFFFFFFFF, 0xFFFFFFFE, 0x80000000, 0x7FFFFFFF,
                              0x12345678, 0xDEADBEEF, 2, 0x7FA0)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        quality = rng.getrandbits(32) if rng.randrange(3) == 0 else rng.getrandbits(16)
        cases.append(("random", Case(rng.getrandbits(31) | 0x1000, rng.getrandbits(32),
                                     rng.getrandbits(32), rng.getrandbits(32),
                                     rng.getrandbits(32), rng.getrandbits(32),
                                     quality, rng.getrandbits(16))))
    return cases


def describe(case):
    return (f"item={case.item:#x} selector={case.selector:#x} "
            f"({case.first:#x}, {case.second:#x}, {case.third:#x}, {case.fourth:#x}) "
            f"quality={case.quality:#x} row={case.row:#x}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.case = case
    world.events = []
    sp = entry_stack()
    want_events, want_answer = model(case, claim)
    pop = 0 if claim == "stack_not_cleaned" else ARGS_CLEAN
    answer = machine.call(ADDR, case.first, case.second, case.third, case.fourth,
                          ecx=case.item, edx=case.selector, limit=CALL_LIMIT,
                          regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN})
    diffs = []
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the pickers saw {got}, the model wants "
                          f"{want_events}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"the call answered {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4 + pop:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4 + pop:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN),
                           (UC_X86_REG_EDI, EDI_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want:
            diffs.append(f"register moved (wanted {want:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the affix pick dispatch of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_005c18e0 affix_pick_dispatch")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_005c18e0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()