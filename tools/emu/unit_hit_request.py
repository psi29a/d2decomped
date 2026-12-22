# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's hit request at FUN_005a5490 against a model of it.

Run: cd tools/emu && ./.venv/bin/python unit_hit_request.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005a5490

    005a5490  PUSH EBP                       ; a frame, then 0x70 bytes of its own below it
    005a5491  MOV EBP,ESP
    005a5493  SUB ESP,0x70                   ; the hit record lives in [EBP - 0x70] .. [EBP - 1]
    005a5496  PUSH EBX                       ; three registers kept under that block
    005a5497  PUSH ESI
    005a5498  PUSH EDI
    005a5499  MOV EDI,ECX                    ; the two units are copied out of their registers ...
    005a549b  MOV ESI,EDX
    005a549d  PUSH EDI                       ; ... and pushed in the other order: EDX's first
    005a549e  PUSH ESI
    005a549f  CALL 0x00553540                ; the unit cast at, two words (act1-end.md:384)
    005a54a4  MOV EBX,EAX                    ; its answer is the hit's owner here
    005a54a6  TEST EBX,EBX                   ; none at all skips everything below
    005a54a8  JZ 0x005a54df
    005a54aa  PUSH 0x70                      ; memset(block, 0, 0x70): the caller takes those words back
    005a54ac  LEA EAX,[EBP + -0x70]
    005a54af  PUSH 0x0
    005a54b1  PUSH EAX
    005a54b2  CALL 0x00681ef0                ; the CRT memset (cel-descriptor-draw.md:66)
    005a54b7  ADD ESP,0xc
    005a54ba  PUSH 0x0                       ; two constant zeros ...
    005a54bc  PUSH 0x0
    005a54be  PUSH EBX                       ; ... and the hit itself: the to-hit roll, three words
    005a54bf  MOV EDX,EDI                    ; (attack_roll_zero_extra.py hooks it with three)
    005a54c1  MOV ECX,ESI
    005a54c3  CALL 0x0057ec10                ; combat.md:303 "To hit"
    005a54c8  PUSH 0x80                      ; the flags ...
    005a54cd  LEA ECX,[EBP + -0x70]          ; ... the block and the hit, in that order: three words
    005a54d0  PUSH ECX                       ; (the caller at 0x5c8ab3 pushes exactly these three too)
    005a54d1  PUSH EBX
    005a54d2  MOV EDX,EDI
    005a54d4  MOV ECX,ESI
    005a54d6  MOV word ptr [EBP + -0x6c],AX  ; the roll's low word goes to the record's +4 ...
    005a54da  CALL 0x0057dbf0                ; ... and the hit is applied with those flags (combat.md:1287)
    005a54df  POP EDI                        ; the three registers back over their own words ...
    005a54e0  POP ESI
    005a54e1  POP EBX
    005a54e2  MOV ESP,EBP                    ; ... the block abandoned ...
    005a54e4  POP EBP
    005a54e5  RET

(`Disasm 005A5490..005A5580` and `Disasm 005C8A80..005C8AC8` read on 2026-12-22; the
second is another caller of `FUN_0057dbf0`, which pushes the same three words and
takes no account of them afterwards, so that call has three too. names.tsv:2805 has
this row and unnamed-frontier.md:326 the frontier one.)

The claim is that `FUN_005a5490` takes two units in ECX and EDX with no stack word,
keeps EBP, EBX, ESI and EDI, and asks `FUN_00553540` for the unit cast at, pushing
EDX's unit first and ECX's after it. A null answer skips everything: the record is
never filled and nothing else runs. Otherwise its own 0x70-byte block is zeroed by
`FUN_00681ef0`, the to-hit roll `FUN_0057ec10` runs on the hit with two constant
zeros behind it, the roll's low word lands at the record's +4 and `FUN_0057dbf0`
applies the hit with the flags 0x80. Every helper here gets ECX the EDX unit and EDX
the ECX unit, and `MOV EDX,EDI`/`MOV ECX,ESI` before each call leaves those two units
swapped in ECX and EDX at the exit; the null path never runs them, so there ECX and
EDX leave as they came. EAX leaves with the apply's answer, or with the null where
nothing ran. What a hooked helper does beyond answering — and what it
does to the record, which only this function writes — is outside this oracle.
Observables are every call in order with each argument it is given, the seven
registers, `ESP` and the whole 0x80 bytes below the entry: the three saved registers,
the record itself and EBP's own slot. `--mutation-check` plants one defect at a time
in the model: `cast_at_words_swapped`, `null_target_still_fills`,
`zero_fill_skipped`, `zero_size_is_not_the_block`, `zero_value_is_not_zero`,
`to_hit_extra_word_not_zero`, `apply_flags_is_not_that`, `apply_record_word_repeated`,
`result_word_at_another_offset`, `result_word_not_truncated`, `registers_not_restored`,
`frame_word_missing`, `ebp_slot_modelled_wrong` and `return_word_popped_twice`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x5A5490                             # two units in ECX and EDX, no stack word
CAST_AT = 0x553540                          # the unit cast at: (the EDX unit, then the ECX unit)
ZERO_FILL = 0x681EF0                        # memset(block, 0, 0x70), those three words the caller takes back
TO_HIT = 0x57EC10                           # (the hit, 0, 0), three words
APPLY = 0x57DBF0                            # (the hit, the block, the flags), three words
BLOCK_SIZE = 0x70                           # SUB ESP,0x70 at 0x5a5493
RESULT_OFFSET = 4                           # MOV word ptr [EBP - 0x6c],AX, combat.md:1287's "+4"
APPLY_FLAGS = 0x80                          # PUSH 0x80 at 0x5a54c8
# The three saved registers sit below the block and EBP's slot above it, so the whole
# frame is this deep: EDI, ESI, EBX, the record, then EBP.
BLOCK_START = 12                            # the three saved registers sit in offsets 0, 4 and 8
STACK_DEPTH = BLOCK_SIZE + 4 * 4
ARGUMENT_WORDS = 0
CALL_LIMIT = 40_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
WINDOW_BASE = ENTRY_ESP - STACK_DEPTH
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def mask(value):
    return value & 0xFFFF_FFFF


def pattern(size, seed):
    """Bytes with no zero in them, so a written byte shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def incoming_of(case):
    """The registers its caller leaves behind; the two units go to the cast-at call either way."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed),
            "ecx": mask(case["first"]), "edx": mask(case["second"]), "esi": mask(0x6000_0000 + seed),
            "edi": mask(0x1200_0000 + seed), "ebp": mask(0x7FFE_0000 + seed)}


def outcome_of(case, mutation=None):
    """Every call in order with its words and the answer EAX ends up holding."""
    unit_a, unit_b = mask(case["first"]), mask(case["second"])
    calls = []
    swapped = (unit_a, unit_b) if mutation == "cast_at_words_swapped" else (unit_b, unit_a)
    calls.append(("cast_at", tuple(mask(word) for word in swapped)))
    answer = case["target"]
    if not answer and mutation != "null_target_still_fills":
        return {"calls": calls, "eax": mask(answer)}
    block = WINDOW_BASE + BLOCK_START                                  # [EBP - 0x70]
    size = BLOCK_SIZE - 4 if mutation == "zero_size_is_not_the_block" else BLOCK_SIZE
    value = 1 if mutation == "zero_value_is_not_zero" else 0
    calls.append(("zero", (mask(block), mask(value), mask(size))))
    extra = 1 if mutation == "to_hit_extra_word_not_zero" else 0
    calls.append(("to_hit", tuple(mask(word) for word in (mask(answer), extra, extra))))
    roll = mask(case["roll_answer"])
    record_word = roll if mutation == "result_word_not_truncated" else roll & 0xFFFF
    flags = 0x100 if mutation == "apply_flags_is_not_that" else APPLY_FLAGS
    second = mask(answer) if mutation == "apply_record_word_repeated" else mask(block)
    calls.append(("apply", (mask(answer), second, mask(flags))))
    return {"calls": calls, "eax": mask(case["apply_answer"]), "record_word": record_word}


def registers_of(case, outcome, mutation=None):
    """The seven registers at the exit; EAX is whatever the last thing it reached answered."""
    outgoing = dict(incoming_of(case))
    if any(name == "apply" for name, _ in outcome["calls"]):
        outgoing["ecx"] = mask(case["second"])       # 0x5a54d2 and 0x5a54d4 leave them swapped
        outgoing["edx"] = mask(case["first"])
    if mutation == "registers_not_restored":
        outgoing["edi"] = mask(case["first"])          # what EDI held between 0x5a5499 and the pops
    outgoing["eax"] = mask(outcome["eax"])
    return outgoing


def expected_window(case, outcome, mutation=None):
    """The frame: three saved registers, the record with its one word, then EBP's slot."""
    image = bytearray(pattern(STACK_DEPTH, case["seed"]))
    incoming = incoming_of(case)

    def word(value):
        return mask(value).to_bytes(4, "little")

    for offset, name in ((0, "edi"), (4, "esi"), (8, "ebx")):
        if mutation != "frame_word_missing" or name != "ebx":
            image[offset:offset + 4] = word(incoming[name])
    slot = 0 if mutation == "ebp_slot_modelled_wrong" else incoming["ebp"]
    image[STACK_DEPTH - 4:STACK_DEPTH] = word(slot)
    written = outcome.get("record_word")
    if written is not None and mutation != "zero_fill_skipped":
        for offset in range(BLOCK_START, BLOCK_START + BLOCK_SIZE):
            image[offset] = 0
        at = BLOCK_START + (8 if mutation == "result_word_at_another_offset" else RESULT_OFFSET)
        image[at:at + 4] = word(written)
    return bytes(image)


def fixed_cases():
    """A unit nobody casts at, then the way through with answers that would show."""
    def case(number, first, second, target, roll, applied):
        seed = mask(0x1B0 * number + 83)
        return {"seed": seed, "first": mask(first), "second": mask(second), "target": mask(target),
                "roll_answer": mask(roll), "apply_answer": mask(applied)}

    heap = emu.HEAP + 0x2800_0000
    return (case(0, 0, 0, 0, 0xABCD_EF01, 0x1111_0000),                   # no unit cast at: nothing runs
            case(1, heap, heap + 4, heap + 8, 0x0000_BEEF, 0x2222_0000),
            case(2, heap + 0x40, heap + 0x44, heap + 0x48, 0xFFFF_0003, 0x3333_0000),
            case(3, heap + 0x80, heap + 0x84, heap + 0x88, 0x1234_5678, 0xDEAD_BEEF))


def random_case(rng):
    """Any two units or none, and any three answers."""
    seed = mask(rng.getrandbits(24))
    heap = emu.HEAP + 0x2800_0000
    return {"seed": seed, "first": rng.choice((0, mask(heap + rng.randrange(0x40)), rng.getrandbits(32))),
            "second": rng.choice((0, mask(heap + rng.randrange(0x40)), rng.getrandbits(32))),
            "target": rng.choice((0, mask(heap + 0x8), rng.getrandbits(32))),
            "roll_answer": rng.getrandbits(32), "apply_answer": rng.getrandbits(32)}


class Rig:
    """One emulator with the four helpers hooked; the memset one really zeroes."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.target = 0
        self.roll_answer = 0
        self.apply_answer = 0
        for address, name, words in ((CAST_AT, "cast_at", 2), (TO_HIT, "to_hit", 3), (APPLY, "apply", 3)):
            self.machine.hook(address, lambda machine, label=name: self.on_helper(machine, label), words)
        self.machine.hook(ZERO_FILL, self.on_zero, 0)

    def on_helper(self, machine, name):
        """Each records its words and answers from the case."""
        given = tuple(mask(machine.arg(index)) for index in range(3 if name != "cast_at" else 2))
        self.calls.append((name, given))
        if name == "cast_at":
            return self.target
        return self.roll_answer if name == "to_hit" else self.apply_answer

    def on_zero(self, machine):
        """The memset stand-in: it writes the zeros its own arguments name."""
        destination, value, size = (mask(machine.arg(index)) for index in range(3))
        self.calls.append(("zero", (destination, value, size)))
        self.machine.mu.mem_write(destination, bytes([value & 0xFF]) * size)
        return destination

    def plant(self, case):
        """A fresh frame under this call's entry and the three answers."""
        machine = self.machine
        self.target = mask(case["target"])
        self.roll_answer = mask(case["roll_answer"])
        self.apply_answer = mask(case["apply_answer"])
        self.calls = []
        machine.mu.mem_write(WINDOW_BASE, pattern(STACK_DEPTH, case["seed"]))

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        machine.call(FUNC, limit=CALL_LIMIT, regs={name: incoming[name] for name in REGISTERS})
        return {"calls": list(self.calls),
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP)),
                "window": bytes(mu.mem_read(WINDOW_BASE, STACK_DEPTH))}


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = outcome_of(case, mutation)
        where = (f"case {number} FUN_{FUNC:08x} cast-at={'null' if not case['target'] else 'set'} "
                 f"units={case['first']:#x}/{case['second']:#x}")
        if got["calls"] != want["calls"]:
            return f"{where} calls: got={got['calls']} want={want['calls']}"
        for name, expected_word in registers_of(case, want, mutation).items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        want_esp = mask(ENTRY_ESP) if mutation == "return_word_popped_twice" else mask(ENTRY_ESP + 4)
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        want_window = expected_window(case, want, mutation)
        if got["window"] != want_window:
            found = got["window"]
            position = next(offset for offset in range(len(want_window))
                            if found[offset] != want_window[offset])
            return (f"{where} frame at 0x{WINDOW_BASE + position:x}: got={found[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("cast_at_words_swapped", "null_target_still_fills", "zero_fill_skipped",
             "zero_size_is_not_the_block", "zero_value_is_not_zero", "to_hit_extra_word_not_zero",
             "apply_flags_is_not_that", "apply_record_word_repeated", "result_word_at_another_offset",
             "result_word_not_truncated", "registers_not_restored", "frame_word_missing",
             "ebp_slot_modelled_wrong", "return_word_popped_twice")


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

    rng = random.Random(arguments.seed)
    rig = Rig(str(exe))
    fixed = fixed_cases()
    cases = list(fixed)
    while len(cases) < arguments.count:
        cases.append(random_case(rng))
    difference = check(rig, cases)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_hit_request ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()