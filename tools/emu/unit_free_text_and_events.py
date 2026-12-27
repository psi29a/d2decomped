# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's unit_free_text_and_events FUN_00552a00 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python unit_free_text_and_events.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 00552a00

    00552a00  PUSH ESI
    00552a01  MOV ESI,EDX                    ; EDX a unit
    00552a03  TEST ESI,ESI
    00552a05  PUSH EDI
    00552a06  MOV EDI,ECX                    ; and ECX the game
    00552a08  JZ 0x00552a1e                  ; a null unit skips only the text
    00552a0a  MOV EAX,dword ptr [ESI + 0xa4] ; its overhead text
    00552a10  TEST EAX,EAX
    00552a12  JZ 0x00552a1e                  ; nothing there: still no free
    00552a14  PUSH EAX                       ; two stack words, the game's +0x1c first
    00552a15  MOV EAX,dword ptr [EDI + 0x1c]
    00552a18  PUSH EAX
    00552a19  CALL 0x006611a0                ; behind a RET 0x8 of its own
    00552a1e  MOV ECX,ESI
    00552a20  CALL 0x006234f0                ; the unit's +0x7c (unit_7c, Units.cpp 0x1513)
    00552a25  MOV EDX,EAX
    00552a27  MOV ECX,EDI
    00552a29  CALL 0x0054f580                ; fastcall game and that answer
    00552a2e  MOV ECX,EDI
    00552a30  POP EDI
    00552a31  MOV EDX,ESI
    00552a33  POP ESI
    00552a34  JMP 0x00540ee0                 ; owner_event_list_drop: game and the unit

(`Disasm 00552A00..00552A40`, 64 bytes, read on 2026-12-21; the entry ends in the tail jump at
0x552a34.) Fastcall ECX a game and EDX a unit. It frees the unit's overhead text when both that and the
unit are there, hands its two words to `FUN_006611a0` behind one callee-popped pair, reads the unit's
`+0x7c`, passes it with the game to `FUN_0054f580` (a plain `RET`, at 0x54f5c6) and ends in a tail call
to `FUN_00540ee0` (a bare `RET` at 0x540f27) with the game in ECX and the unit in EDX. ESI and EDI are
saved and put back either way.

All four callees are hooked: `FUN_006611a0` with the two words its own `RET 0x8` pops, the other three
with nothing to pop. The real `unit_7c` is `MOV EAX,[ECX + 0x7c]; RET` behind a line-0x1513 assert on a
null unit (`Disasm 006234F0..00623516`).

`XrefsTo 00552a00` lists one site, 0x5556d4 inside `FUN_00555600`, the unit removal that
unnamed-frontier.md:299 describes; names.tsv gains its row here.

The oracle fills both blocks with sentinels and calls with a game in ECX and a unit in EDX. The text
word and the game's field are read out of those blocks, so what the free is given comes from what was
planted. Observables: the log of the four calls with their arguments, every byte of both blocks before
and after, EAX (the tail call's answer), ECX and EDX (the game and the unit at that point) and
EBX/ESI/EDI/EBP/ESP/EIP. `--mutation-check` plants one defect at a time in the model: `text_null_test_dropped`,
`free_text_skipped`, `free_text_arguments_swapped`, `unit_7c_not_called`, `unit_7c_argument_is_the_game`,
`drop_not_called`, `drop_arguments_swapped`, `drop_second_word_zeroed`, `tail_call_skipped`,
`tail_arguments_swapped`, `game_block_touched`, `unit_block_touched`, `answer_left_as_it_came`,
`ecx_clobbered`, `edx_clobbered`, `esi_not_restored`, `edi_not_restored`, `ebx_clobbered` and
`stack_imbalanced`.

d2d has no counterpart of this teardown compared here (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x552A00                     # unit_free_text_and_events: fastcall ECX a game, EDX a unit
FREE_TEXT = 0x6611A0                # two stack words its own RET 0x8 pops
UNIT_7C = 0x6234F0                  # the unit's +0x7c; nothing to pop
DROP = 0x54F580                     # fastcall game and a word; a plain RET
TAIL = 0x540EE0                     # owner_event_list_drop, reached by a jump
GAME_FIELD_OFF = 0x1C               # the game's word handed to the free first
TEXT_OFF = 0xA4                     # the unit's overhead text

# The registers a caller leaves behind. ESI and EDI are saved and put back by this function.
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x5A5A00
INCOMING_EDI = 0x17EB00D1
INCOMING_EBP = 0x7FFE0000
FREE_TEXT_ANSWER = 0xC0FFEE11       # what a hooked FUN_006611a0 leaves in EAX
UNIT_7C_ANSWER = 0xD15E7C0D         # and what the unit's +0x7c reads as here
DROP_ANSWER = 0xB0BABE00            # and what FUN_0054f580 answers
TAIL_ANSWER = 0xABCD1234            # and what the tail call leaves in EAX

MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
BLOCK_SIZE = 0xC0                   # covers +0xa4 with slack past it
CLOBBERED = 0xC1ABE7                # what a defect claims these registers hold at the end


def mask(value):
    return value & MASK32


class Case:
    """The words in the two blocks and what each hooked callee answers."""

    def __init__(self, unit_null=False, text=0xD00D5A, game_field=0x6AB0EB00, unit_7c=UNIT_7C_ANSWER,
                 free_text_answer=FREE_TEXT_ANSWER, drop_answer=DROP_ANSWER, tail_answer=TAIL_ANSWER):
        self.unit_null = unit_null
        self.text = mask(text)
        self.game_field = mask(game_field)
        self.unit_7c = mask(unit_7c)
        self.free_text_answer = mask(free_text_answer)
        self.drop_answer = mask(drop_answer)
        self.tail_answer = mask(tail_answer)

    def __repr__(self):
        unit = "null" if self.unit_null else f"text {self.text:#x}"
        return f"{unit} game field={self.game_field:#x}"


class Rig:
    """One emulator; all four callees are hooked and both blocks are filled before every call."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        self.answers = (FREE_TEXT_ANSWER, UNIT_7C_ANSWER, DROP_ANSWER, TAIL_ANSWER)
        machine = self.machine
        # Two words for the free and nothing for the other three.
        machine.hook(FREE_TEXT, lambda current: self.on_free_text(current), 2)
        machine.hook(UNIT_7C, lambda current: self.on_unit_7c(current), 0)
        machine.hook(DROP, lambda current: self.on_drop(current), 0)
        machine.hook(TAIL, lambda current: self.on_tail(current), 0)

    def on_free_text(self, machine):
        self.events += (("free_text", machine.arg(0), machine.arg(1)),)
        return self.answers[0]

    def on_unit_7c(self, machine):
        self.events += (("unit_7c", machine.mu.reg_read(UC_X86_REG_ECX)),)
        return self.answers[1]

    def on_drop(self, machine):
        read = machine.mu.reg_read
        self.events += (("drop", read(UC_X86_REG_ECX), read(UC_X86_REG_EDX)),)
        return self.answers[2]

    def on_tail(self, machine):
        read = machine.mu.reg_read
        self.events += (("tail", read(UC_X86_REG_ECX), read(UC_X86_REG_EDX)),)
        return self.answers[3]

    def run(self, case):
        """Fill both blocks and call with the game in ECX and the unit in EDX."""
        machine = self.machine
        self.events = ()
        self.answers = (case.free_text_answer, case.unit_7c, case.drop_answer, case.tail_answer)
        game = machine.alloc(BLOCK_SIZE)
        unit = 0 if case.unit_null else machine.alloc(BLOCK_SIZE)
        unit_before = block_bytes(case.text, TEXT_OFF)
        game_before = block_bytes(case.game_field, GAME_FIELD_OFF)
        machine.mu.mem_write(game, game_before)
        if not case.unit_null:
            machine.mu.mem_write(unit, unit_before)

        eax = machine.call(FUNC, ecx=game, edx=unit, limit=CALL_LIMIT,
                           regs={"ebx": INCOMING_EBX, "esi": INCOMING_ESI, "edi": INCOMING_EDI,
                                 "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "events": self.events,
            "game": game,
            "unit": unit,
            "before": game_before,
            "unit_before": unit_before,
            "after": bytes(machine.read(game, BLOCK_SIZE)),
            "unit_after": bytes(machine.read(unit, BLOCK_SIZE)) if not case.unit_null else b"",
            "eax": eax,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


# No stack words of its own, and the tail callee pops none: the stack ends where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000
RET_MAGIC_EIP = emu.RET_MAGIC


def block_bytes(word, offset):
    """Sentinels over a whole block with that one word planted at its offset."""
    data = bytearray((0x5B + 0x1F * position) & 0xFF for position in range(BLOCK_SIZE))
    # Planted whether it reads as nothing or not: a word of zero has to be there to be read.
    data[offset: offset + 4] = mask(word).to_bytes(4, "little")
    return bytes(data)


def expected_blocks(got, case, mutation=None):
    """Both blocks as they are left: nothing here writes into either."""
    after = bytearray(got["before"])
    if mutation == "game_block_touched":
        after[GAME_FIELD_OFF + 4: GAME_FIELD_OFF + 8] = (0x7A).to_bytes(4, "little")
    unit_after = bytearray(got["unit_before"]) if not case.unit_null else bytearray()
    if mutation == "unit_block_touched" and unit_after:
        unit_after[TEXT_OFF - 4: TEXT_OFF] = (0x7A).to_bytes(4, "little")
    return bytes(after), bytes(unit_after)


def events_for(got, case, mutation=None):
    """What runs, in order: the free when both words are there, then the three calls after it."""
    unit_there = not case.unit_null
    text_there = bool(case.text) and mutation != "text_null_test_dropped"
    events = ()
    if unit_there and text_there and mutation != "free_text_skipped":
        first, second = mask(case.game_field), mask(case.text)
        if mutation == "free_text_arguments_swapped":
            first, second = second, first
        events += (("free_text", first, second),)

    if mutation != "unit_7c_not_called":
        argument = got["game"] if mutation == "unit_7c_argument_is_the_game" else got["unit"]
        events += (("unit_7c", mask(argument)),)

    if mutation != "drop_not_called":
        answer = 0 if mutation == "drop_second_word_zeroed" else case.unit_7c
        first, second = mask(got["game"]), mask(answer)
        if mutation == "drop_arguments_swapped":
            first, second = second, mask(got["game"])
        events += (("drop", first, second),)

    if not (mutation == "tail_call_skipped"):
        first, second = got["game"], got["unit"]
        if mutation == "tail_arguments_swapped":
            first, second = second, first
        events += (("tail", mask(first), mask(second)),)
    return events


def outcome(got, case, mutation=None):
    """What it does and what is left: the log above, both blocks untouched and the registers a caller
    put in."""
    answer = case.tail_answer if mutation != "answer_left_as_it_came" else INCOMING_EBX
    after, unit_after = expected_blocks(got, case, mutation)
    return {
        "events": events_for(got, case, mutation),
        "before": got["before"],
        "after": after,
        "unit_before": got["unit_before"],
        "unit_after": unit_after,
        "eax": mask(answer),
        # ECX and EDX hold the game and the unit at the tail call, which is where this ends.
        "ecx": CLOBBERED if mutation == "ecx_clobbered" else got["game"],
        "edx": CLOBBERED if mutation == "edx_clobbered" else got["unit"],
        "ebx": CLOBBERED if mutation == "ebx_clobbered" else INCOMING_EBX,
        "esi": CLOBBERED if mutation == "esi_not_restored" else INCOMING_ESI,
        "edi": CLOBBERED if mutation == "edi_not_restored" else INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
        "eip": RET_MAGIC_EIP,
    }


MUTATIONS = (
    "text_null_test_dropped", "free_text_skipped", "free_text_arguments_swapped", "unit_7c_not_called",
    "unit_7c_argument_is_the_game", "drop_not_called", "drop_arguments_swapped",
    "drop_second_word_zeroed", "tail_call_skipped", "tail_arguments_swapped", "game_block_touched",
    "unit_block_touched", "answer_left_as_it_came", "ecx_clobbered", "edx_clobbered",
    "esi_not_restored", "edi_not_restored", "ebx_clobbered", "stack_imbalanced",
)

KEYS = ("events", "before", "after", "unit_before", "unit_after", "eax", "ecx", "edx", "ebx", "esi",
        "edi", "ebp", "esp", "eip")


def model(got, case, mutation=None):
    """The expected observables for those two blocks."""
    want = outcome(got, case, mutation)
    return {key: want[key] for key in KEYS}


def differs(got, want):
    """A one-line report of the first observable that is not what the model expects."""
    for key, expected_value in want.items():
        found = got.get(key)
        if isinstance(expected_value, bytes):
            length = min(len(found or b""), len(expected_value))
            position = next((offset for offset in range(length)
                             if found[offset] != expected_value[offset]), -1)
            if position < 0 and len(found or b"") != len(expected_value):
                position = length
            if position >= 0:
                return f"{key} differs at byte {position:#x}"
        elif found != expected_value:
            return f"{key}: got={found!r} want={expected_value!r}"
    return None


def fixed_cases():
    """Both words in place, a null unit, no text, a game field of nothing and answers equal to what
    came in."""
    return (
        Case(False, 0xD00D5A, 0x6AB0EB00),                   # a unit with text and a game word
        Case(True, 0xD00D5A, 0x6AB0EB00),                  # no unit at all
        Case(False, 0, 0x6AB0EB00),                         # a unit whose text is nothing
        Case(False, 0xD00D5A, 0),                           # and a game with nothing in that field
        Case(False, 0xD00D5A, 0x6AB0EB00, unit_7c=0, drop_answer=0, tail_answer=0),
                                                            # answers of nothing anywhere
        Case(False, MASK32, MASK32),                        # words that read as negative
    )


def random_case(rng):
    """A unit that is there nearly always, text and game words of any value and four answers."""

    def word():
        return rng.choice((0, 1, MASK32, rng.getrandbits(32)))

    return Case(rng.random() < 0.15, word(), word(), word(), word(), word(), word())


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        difference = differs(got, model(got, case, mutation))
        if difference:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} {difference}"
    return None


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} unit_free_text_and_events")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()