# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's items_write_at FUN_005697b0 against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python items_write_at.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005697b0

    005697b0  PUSH EBP
    005697b1  MOV EBP,ESP
    005697b3  MOV EAX,[EBP + 0x18]          ; the fifth stack word, read before anything else
    005697b6  PUSH ESI
    005697b7  PUSH EDI
    005697b8  MOV EDI,[EBP + 0x8]           ; the first argument: a record whose first word is a cursor
    005697bb  MOV ESI,[EDI]                 ; and that word is where it starts
    005697bd  PUSH EAX                      ; five words go to FUN_00531bb0, in this order ...
    005697be  MOV EAX,[EBP + 0x14]
    005697c1  PUSH EAX
    005697c2  MOV EAX,[EBP + 0x10]
    005697c5  PUSH EAX
    005697c6  MOV EAX,[EBP + 0xc]
    005697c9  SUB EAX,ESI                   ; ... the second one less that first word
    005697cb  PUSH EAX
    005697cc  PUSH ESI
    005697cd  CALL 0x00531bb0               ; its one exit is `RET 0x14` at 0x531c01
    005697d2  TEST EAX,EAX
    005697d4  JGE 0x005697e1                ; a negative answer: 3, the cursor left where it was
    005697d6  POP EDI
    005697d7  MOV EAX,0x3
    005697dc  POP ESI
    005697dd  POP EBP
    005697de  RET 0x14
    005697e1  ADD EAX,ESI                   ; otherwise that word takes the answer added to itself ...
    005697e3  MOV [EDI],EAX
    005697e5  POP EDI
    005697e6  XOR EAX,EAX                   ; ... and the answer is 0
    005697e8  POP ESI
    005697e9  POP EBP
    005697ea  RET 0x14

(`Disasm 005697B0..00569830`, 61 instructions, read on 2026-12-21; this entry ends at the `RET 0x14`
of 0x5697ea and FUN_005697f0 starts at 0x5697f0.) Five words in, five cleaned by its own `RET 0x14`,
and the compare of that callee's answer is signed. names.tsv:2629 and player-frontier.md:160 carry
this name; `XrefsTo 005697b0` on 2026-12-21 lists three call sites, two in FUN_00569ad0 (0x569be9,
0x569cb7) and one in FUN_005697f0 at 0x569976.

The writer is hooked with the five words its own `RET 0x14` pops, so each case claims what it was
given and what a run does with its answer: the argument log, the record's first word before and
after over a sentinel block, every byte of a buffer beside it, seven registers, `ESP` and the stack
around the entry `ESP`. Fixed cases walk a positive answer over a cursor at 0, a negative answer, an
answer of -1, an answer that reads negative only unsigned, a zero count with a positive
answer and three different words behind it, the cursor near the top of the word range and five
clear words; random cases draw those.
`--mutation-check` plants one defect at a time in the model: `writer_not_called`,
`first_word_is_not_the_cursor`, `second_word_is_not_a_difference`, `words_in_reverse_order`,
`third_and_fourth_swapped`, `fifth_word_dropped`, `cursor_read_one_word_up`,
`second_word_also_written`, `cursor_takes_the_answer_alone`, `cursor_update_skipped`,
`answer_test_drops_the_sign`, `answer_test_also_takes_zero`, `negative_returns_zero`,
`success_returns_three`, `result_is_one`, `eax_clobbered`, `ecx_clobbered`, `edx_clobbered`,
`ebx_clobbered`, `esi_not_restored`, `edi_not_restored`, `ebp_not_restored`, `saved_ebp_missing`,
`saved_esi_missing`, `saved_edi_missing`, `esp_off_by_four`, `below_written`, `above_written` and
`guard_written`.

d2d has no counterpart of this writer compared here (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

FUNC = 0x5697B0                          # items_write_at: five stack words
WRITER = 0x531BB0                        # FUN_00531bb0, five words its own RET 0x14 pops
NEGATIVE_ANSWER = 0xFFFFFFFF             # what the writer answers when it takes nothing
FIRST_INDEX = 4                          # the first argument, above the return word

RECORD = emu.HEAP + 0x50000              # the record whose first word is the cursor
RECORD_TWO = emu.HEAP + 0x60000          # a second one for the fixed cases
GUARD = emu.HEAP + 0x70000               # a buffer this entry must not touch
RECORD_SIZE = 0x20
GUARD_SIZE = 0x40
STACK_WINDOW = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_LEN = 60                           # the body up to and including that RET 0x14
STOCK_SHA256 = "4fb00e84a91ca95870953b46bea37f204221997024dfcd22703885150ba15704"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 24                 # the return word and five arguments
ESP_AFTER_RET = ENTRY_ESP + 24           # RET 0x14 pops all five
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def dword(value):
    return struct.pack("<I", value & MASK32)


def word_at(block, offset):
    """The dword at that offset inside the block."""
    words = block[offset: offset + 4]
    assert len(words) == 4, f"the read at {offset:#x} runs past +{len(block):#x}"
    return int.from_bytes(words, "little")


def mask(value):
    return value & MASK32


def incoming_of(seed):
    """The registers a caller leaves behind; this function carries none of them."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


class Case:
    """A record and its cursor word, the other four words and the answer of that writer."""

    def __init__(self, address=RECORD, cursor=0, second=4, third=0, fourth=0, fifth=0,
                 answer=2, seed=1):
        self.address = address
        self.cursor = mask(cursor)
        self.second = mask(second)
        self.third = mask(third)
        self.fourth = mask(fourth)
        self.fifth = mask(fifth)
        self.answer = mask(answer)
        self.seed = seed

    def __repr__(self):
        return (f"record {self.address:#x} cursor {self.cursor:#x} words "
                f"{self.second:#x}/{self.third:#x}/{self.fourth:#x}/{self.fifth:#x} "
                f"answer {self.answer:#x}")


def record_of(case):
    """That record: sentinels with its first word planted, whether it reads as nothing or not."""
    block = bytearray(pattern(RECORD_SIZE, case.seed))
    block[0:4] = dword(case.cursor)
    return bytes(block)


def fixed_cases():
    """A positive answer over a cursor at 0, a negative one, -1 itself, an answer that reads
    negative only unsigned, a zero count with a positive answer and three different words behind it,
    the record near the top of the word range and five clear words."""
    return (Case(seed=1),
            Case(cursor=3, second=9, answer=NEGATIVE_ANSWER, seed=2),
            Case(cursor=8, second=8, answer=0xFFFFFFFF - 1, seed=3),
            Case(cursor=1, second=0x80000001, answer=0xC0FFEE00, seed=4),
            Case(cursor=0x10, second=0x10, third=0x11111111, fourth=0x22222222,
                 fifth=0x33333333, answer=1, seed=5),
            Case(address=RECORD_TWO, cursor=0xFFFFFF00, second=0xFFFFFFFF, answer=0x7FFFFFFF, seed=6),
            Case(cursor=0, second=0, third=0, fourth=0, fifth=0, answer=0, seed=7))


def random_case(rng):
    """A record (often the first one), words near zero and an answer on either side of it."""

    def word():
        return rng.choice((0, 1, 2, MASK32, 0x80000000, rng.getrandbits(32)))

    return Case(rng.choice((RECORD, RECORD_TWO)), word(), word(), word(), word(), word(), word(),
                rng.getrandbits(24))


def arguments_of(case, mutation=None):
    """The five words the writer is given: the record's word and the count below it, then three."""
    first = case.cursor if mutation != "first_word_is_not_the_cursor" else case.second
    second = (case.second - first) & MASK32
    third, fourth, fifth = case.third, case.fourth, case.fifth
    if mutation == "words_in_reverse_order":
        return (fifth, fourth, third, second, first)
    if mutation == "third_and_fourth_swapped":
        third, fourth = fourth, third
    if mutation == "second_word_is_not_a_difference":
        second = case.second
    if mutation == "fifth_word_dropped":
        fifth = 0
    return (first & MASK32, second & MASK32, third & MASK32, fourth & MASK32, fifth & MASK32)


def answer_of(case):
    """The word the hooked writer gives back."""
    return case.answer


def as_signed(value):
    """That word read signed, which is how the compare of the answer reads it."""
    value &= MASK32
    return value - 0x100000000 if value >= 0x80000000 else value


def takes_nothing(case, mutation=None):
    """Whether this case's run ends in the failure path rather than advancing the record."""
    answer = answer_of(case)
    signed = as_signed(answer)
    if mutation == "answer_test_drops_the_sign":
        return answer == 0                        # a compare against nothing at all
    if mutation == "answer_test_also_takes_zero":
        return signed <= 0                        # a JLE reading of that test
    return signed < 0


def record_after(case, mutation=None):
    """The record after the run: its cursor word takes that answer added to itself on success."""
    block = bytearray(record_of(case))
    if not (takes_nothing(case, mutation) or mutation == "cursor_update_skipped"):
        position = 4 if mutation == "cursor_read_one_word_up" else 0
        written = word_at(block, position) + case.answer
        written = case.answer & MASK32 if mutation == "cursor_takes_the_answer_alone" else mask(written)
        block[position: position + 4] = dword(written)
    if mutation == "second_word_also_written":
        block[4: 8] = dword(0)
    return bytes(block)


def outcome_of(case, mutation=None):
    """What the entry answers: 0 on success and 3 when that writer takes nothing."""
    fails = takes_nothing(case, mutation)
    if mutation == "negative_returns_zero":
        return 0
    if mutation == "result_is_one":
        return 1
    if not fails and mutation == "success_returns_three":
        return 3
    return 3 if fails else 0


def model(case, mutation=None):
    """The observables for that record, those words and that answer."""
    seed = case.seed
    incoming = incoming_of(seed)
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]

    registers = dict(incoming)
    if mutation == "writer_not_called":
        registers["eax"] = case.fifth           # what an implementation that skipped it leaves there
    elif mutation != "eax_clobbered":
        registers["eax"] = outcome_of(case, mutation)
    for name in ("ebx", "ecx", "edx"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    elif mutation == "edi_not_restored":
        registers["edi"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = ENTRY_ESP - 4

    # Eight words are stacked below the entry ESP on the way in: EBP, then ESI and EDI, then the
    # five words pushed for that writer with the record's own word lowest of them.
    below = bytearray(pattern(STACK_WINDOW, seed))
    saved = (("ebp", 4), ("esi", 8), ("edi", 12))
    for name, depth in saved:
        if mutation != f"saved_{name}_missing":
            below[STACK_WINDOW - depth: STACK_WINDOW - depth + 4] = dword(incoming[name])
    first, count_word, third, fourth, fifth = arguments_of(case, mutation)
    pushed = ((0, first), (4, count_word), (8, third), (12, fourth), (16, fifth))
    for offset, value in pushed:
        below[offset: offset + 4] = dword(value)
    if mutation == "below_written":
        below[0:4] = dword(0)
    above = bytearray(dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:])
    words = (case.address, case.second, case.third, case.fourth, case.fifth)
    for index, value in enumerate(words):
        above[FIRST_INDEX + 4 * index: FIRST_INDEX + 4 * index + 4] = dword(value)
    if mutation == "above_written":
        above[0:4] = dword(0)

    return {"events": () if mutation == "writer_not_called" else
                    (("items_write", *arguments_of(case, mutation)),),
            "record_before": record_of(case), "record_after": record_after(case, mutation),
            "guard": guard, "outcome": registers["eax"], "registers": registers,
            "esp": ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0),
            "below": bytes(below), "above": bytes(above)}


MUTATIONS = ("writer_not_called", "first_word_is_not_the_cursor", "second_word_is_not_a_difference",
             "words_in_reverse_order", "third_and_fourth_swapped", "fifth_word_dropped",
             "cursor_read_one_word_up", "second_word_also_written", "cursor_takes_the_answer_alone",
             "cursor_update_skipped", "answer_test_drops_the_sign", "answer_test_also_takes_zero",
             "negative_returns_zero",
             "success_returns_three", "result_is_one", "eax_clobbered", "ecx_clobbered",
             "edx_clobbered", "ebx_clobbered", "esi_not_restored", "edi_not_restored",
             "ebp_not_restored", "saved_ebp_missing", "saved_esi_missing", "saved_edi_missing",
             "esp_off_by_four", "below_written",
             "above_written", "guard_written")

KEYS = ("events", "record_before", "record_after", "guard", "outcome", "registers", "esp", "below",
        "above")


class Rig:
    """One emulator; that writer is hooked so every case says what it was given and what it answered."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        body = bytes(machine.read(FUNC, STOCK_LEN))
        if hashlib.sha256(body).hexdigest() != STOCK_SHA256:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {STOCK_LEN} body bytes expected")
        self.events = ()
        self.answer = NEGATIVE_ANSWER
        machine.hook(WRITER, lambda current: self.on_writer(current), 5)

    def on_writer(self, machine):
        """FUN_00531bb0's five words, then the answer this case asks for."""
        self.events += (("items_write", *(mask(machine.arg(index)) for index in range(5))),)
        return self.answer

    def run(self, case):
        """Plant the record and its neighbours for that case, then call."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.answer = answer_of(case)
        block = record_of(case)
        mu.mem_write(RECORD, block)
        mu.mem_write(RECORD_TWO, record_of(Case(address=RECORD_TWO, cursor=case.cursor, seed=case.seed)))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, case.seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case.seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, case.seed))

        eax = machine.call(FUNC, case.address, case.second, case.third, case.fourth, case.fifth,
                           limit=CALL_LIMIT, regs=incoming_of(case.seed))
        return {"events": self.events, "record_before": block,
                "record_after": bytes(mu.mem_read(case.address, RECORD_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)), "outcome": eax,
                "registers": {name: mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
                              for name in REGISTERS},
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}


def describe(key, found, want):
    """One line naming the first difference of that observable."""
    if key == "registers":
        for name in want:
            if found[name] != want[name]:
                return f"{name}: got={found[name]:#x} want={want[name]:#x}"
        return "registers differ with no field naming it"
    if not isinstance(found, bytes):
        return f"got={found!r} want={want!r}"          # an event log or a single word
    length = min(len(found), len(want))
    position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
    if position < 0 and len(found) != len(want):
        return f"length got={len(found)} want={len(want)}"
    return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x} "
            f"(length {len(found)}/{len(want)})")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        assert eip == emu.RET_MAGIC, f"case {number} did not return: eip={eip:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    arguments = parser.parse_args()
    if arguments.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = arguments.exe
    if exe is None:
        environment = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(environment) if environment else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    difference = check(rig, arguments.seed, arguments.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} items_write_at "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()