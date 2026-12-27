# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's footprint wrapper at FUN_0064ee70 against a model of it.

Run: cd tools/emu && ./.venv/bin/python grid_clear_test_then_stamp_shape.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0064ee70

    0064ee70  PUSH EBP                       ; a frame, so its seven words sit at [EBP + 8] .. [EBP + 0x20]
    0064ee71  MOV EBP,ESP                    ; ... and ECX and EDX come in registers
    0064ee73  TEST ECX,ECX                   ; a null ECX skips the first call altogether
    0064ee75  PUSH EBX                       ; four registers kept
    0064ee76  PUSH ESI
    0064ee77  MOV ESI,dword ptr [EBP + 0x18] ; its fifth word, read before anything writes it
    0064ee7a  PUSH EDI
    0064ee7b  JZ 0x0064ee8d
    0064ee7d  MOV EAX,dword ptr [EBP + 0x1c] ; its sixth word ...
    0064ee80  PUSH EAX                       ; ... the fifth, the first and then EDX and ECX: five words
    0064ee81  MOV EAX,dword ptr [EBP + 0x8]
    0064ee84  PUSH ESI
    0064ee85  PUSH EAX
    0064ee86  PUSH EDX
    0064ee87  PUSH ECX
    0064ee88  CALL 0x0064eba0                ; the clear by shape, RET 0x14 (Disasm 0064EBA0)
    0064ee8d  MOV ECX,dword ptr [EBP + 0x20] ; its seventh word ...
    0064ee90  MOV EDI,dword ptr [EBP + 0x14] ; ... and its fourth, third and second, into registers
    0064ee93  MOV EBX,dword ptr [EBP + 0x10]
    0064ee96  MOV EDX,dword ptr [EBP + 0xc]
    0064ee99  PUSH ECX                       ; pushed back in the other order: the second word first
    0064ee9a  PUSH ESI
    0064ee9b  PUSH EDI
    0064ee9c  PUSH EBX
    0064ee9d  PUSH EDX
    0064ee9e  CALL 0x0064d9b0                ; the collision test, RET 0x14 (missile-footprint-spawn.md:18)
    0064eea3  MOV ECX,dword ptr [EBP + 0x1c] ; its sixth word again ...
    0064eea6  MOV EDX,dword ptr [EBP + 0xc]  ; ... and its second, into registers
    0064eea9  PUSH ECX
    0064eeaa  PUSH ESI                       ; the fifth word it kept, then ...
    0064eeab  PUSH EDI
    0064eeac  MOVZX EAX,AX                   ; ... the test's answer cut to its low word
    0064eeaf  PUSH EBX
    0064eeb0  PUSH EDX
    0064eeb1  MOV dword ptr [EBP + 0x18],EAX ; written over its own fifth slot, which ESI already left
    0064eeb4  CALL 0x0064ea00                ; the set by shape, RET 0x14 (collision.md:1073)
    0064eeb9  MOV AX,word ptr [EBP + 0x18]   ; EAX's low word comes back from that slot, its high word is the set's answer
    0064eebd  POP EDI                        ; the four registers over their own words ...
    0064eebe  POP ESI
    0064eebf  POP EBX
    0064eec0  POP EBP
    0064eec1  RET 0x1c                       ; ... and seven words come off the stack

(`Disasm 0064EE70..0064EF40` read on 2026-12-22; `Disasm 0064EBA0..0064EBD0` shows
the clear helper's own frame and its `RET 0x14`. `XrefsTo 0064ee70` gives one site,
0x6509a0 in `FUN_00650910`; collision.md:1078 names this function only as a caller of
the set by shape. The two callee signatures are read there and in
missile-footprint-spawn.md:18, not here.)

The claim is that `FUN_0064ee70` takes seven stack words with ECX and EDX in
registers, keeps EBP, EBX, ESI and EDI and reads its fifth word into ESI at once.
With a nonzero ECX it clears first through `FUN_0064eba0`, giving that helper ECX,
EDX, the first word, the fifth and the sixth. Either way it then asks
`FUN_0064d9b0` about the second, third, fourth, fifth and seventh words, writes the
low word of that answer over its own fifth slot — a slot ESI has already left, so
no callee sees it there — and sets through `FUN_0064ea00` with the second to the
sixth words in order. Both exits restore EBX, ESI, EDI and EBP; ECX and EDX leave
with the last word each was given (the sixth and the second), and EAX leaves with
the set's answer under a low word of its own that came back out of that slot. What
a hooked helper does beyond answering is outside this oracle. Observables are every
helper call in order with each argument it is given, the seven registers, `ESP`, the
frame's four words below the entry and the caller's own seven words, whose fifth
comes back as that low word instead of what went in. `--mutation-check` plants one
defect at a time in the model: `clear_never_runs`, `clear_room_test_dropped`,
`clear_first_word_is_the_second`, `clear_fourth_slot_is_the_seventh`,
`set_fourth_word_is_the_shape`, `test_fourth_slot_is_the_sixth`, `set_words_shifted`,
`set_fifth_is_the_seventh`, `caller_fifth_word_left_alone`, `eax_high_word_dropped`,
`eax_low_word_is_w5`, `registers_not_restored`, `frame_word_missing` and
`ret_is_short_by_one_word`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x64EE70                             # ECX and EDX in registers; seven stack words
CLEAR_BY_SHAPE = 0x64EBA0                   # (ECX, EDX, word 1, word 5, word 7), RET 0x14
COLLISION_TEST = 0x64D9B0                   # (word 2, word 3, word 4, word 5, word 7), RET 0x14
SET_BY_SHAPE = 0x64EA00                     # (word 2, word 3, word 4, the shape, word 6), RET 0x14
HELPER_WORDS = 5                            # every helper of this wrapper takes five
WORDS = 7                                   # its own stack words
CLEAR_SHAPE_SLOT = 4                        # which of its words each call's fourth slot holds
FIFTH_WORD = 4                              # [EBP + 0x18], read into ESI then written over
SIXTH_WORD = 5                              # [EBP + 0x1c]
SEVENTH_WORD = 6                            # [EBP + 0x20]
STACK_DEPTH = 0x10                          # the frame's four words below this call's entry
CALL_LIMIT = 40_000
# Its own return word sits below those seven, so the entry ESP is that much further down.
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (WORDS + 1)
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
    """The registers its caller leaves behind; ECX gates the clear and EDX goes into it."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed),
            "ecx": mask(case["room"]), "edx": mask(0x5500_0000 + seed), "esi": mask(0x6000_0000 + seed),
            "edi": mask(0x1200_0000 + seed), "ebp": mask(0x7FFE_0000 + seed)}


def shape_of(case):
    """The test's answer cut to its low word: what EAX's low word ends up holding."""
    return mask(case["test_answer"]) & 0xFFFF


def calls_of(case, mutation=None):
    """The helper calls in order and each one's five words."""
    words = case["words"]
    incoming = incoming_of(case)
    mask_word, second = words[SEVENTH_WORD], words[1]       # the test's last word and its room
    fifth, sixth = words[FIFTH_WORD], words[SIXTH_WORD]
    shape = shape_of(case)
    calls = []
    if mutation != "clear_never_runs" and (case["room"] or mutation == "clear_room_test_dropped"):
        first = second if mutation == "clear_first_word_is_the_second" else incoming["edx"]
        fourth = mask_word if mutation == "clear_fourth_slot_is_the_seventh" else fifth
        calls.append(("clear", tuple(mask(word) for word in (incoming["ecx"], first, words[0], fourth, sixth))))
    test_fourth = sixth if mutation == "test_fourth_slot_is_the_sixth" else fifth
    calls.append(("test", tuple(mask(word) for word in (second, words[2], words[3], test_fourth, mask_word))))
    shifted = (words[2], words[3], words[4]) if mutation == "set_words_shifted" \
        else (second, words[2], words[3])
    fourth = shape if mutation == "set_fourth_word_is_the_shape" else fifth
    last = mask_word if mutation == "set_fifth_is_the_seventh" else sixth
    calls.append(("set", tuple(mask(word) for word in (*shifted, fourth, last))))
    return calls


def registers_of(case, mutation=None):
    """Its answer and every register: two leave with a word each, four come back as they came."""
    words = case["words"]
    outgoing = dict(incoming_of(case))
    if mutation == "registers_not_restored":
        return {**outgoing, "eax": mask(0), "ebx": mask(0), "esi": mask(0), "edi": mask(0)}
    low_word = words[FIFTH_WORD] if mutation == "eax_low_word_is_w5" else shape_of(case)
    answer = (mask(case["set_answer"]) & 0xFFFF_0000) | low_word
    if mutation == "eax_high_word_dropped":
        answer = low_word
    outgoing["eax"] = mask(answer)
    # 0x64eea3 and 0x64eea6 are the last writes to either register, and nothing reads them again.
    outgoing["ecx"] = mask(words[SIXTH_WORD])
    outgoing["edx"] = mask(words[1])
    return outgoing


def expected_frame(case, mutation=None):
    """The four words below the entry: EDI, ESI, EBX over EBP, in push order."""
    image = bytearray(pattern(STACK_DEPTH, case["seed"]))
    incoming = incoming_of(case)
    def word(name):
        return mask(incoming[name]).to_bytes(4, "little")
    for offset, name in ((0, "edi"), (4, "esi"), (8, "ebx"), (12, "ebp")):
        if mutation != "frame_word_missing" or name != "edi":
            image[offset:offset + 4] = word(name)
    return bytes(image)


def expected_caller_words(case, mutation=None):
    """The caller's own seven words; the fifth comes back as the shape unless it is left alone."""
    words = [mask(word) for word in case["words"]]
    if mutation != "caller_fifth_word_left_alone":
        words[FIFTH_WORD] = shape_of(case)
    return tuple(words)


def fixed_cases():
    """A null ECX, a wrapper that clears, three coincidences and all-zero words."""
    def case(number, room, words, test_answer, set_answer):
        seed = mask(0x4C0 * number + 91)
        return {"seed": seed, "room": room, "words": [mask(word) for word in words],
                "test_answer": mask(test_answer), "set_answer": mask(set_answer)}

    heap = emu.HEAP + 0x1800_0000
    return (case(0, 0, (heap + 1, heap + 2, heap + 3, 5, 6, 7, heap + 8), 0xABCD_EF01, 0x1234_5678),
            case(1, heap + 0x10, (1, 2, 3, 4, 5, 6, 7), 0x0000_BEEF, 0xFFFF_0000),
            case(2, heap + 0x20, (9, 9, 9, 9, 3, 3, 3), 0x0001_0003, 0xDEAD_BEEF),
            case(3, heap + 0x30, (0, 0, 0, 2, 0, 0, 0), 0x0000_0002, 0x0000_0000),
            case(4, heap + 0x40, (0xFFFF_FFFF, 1, 0, 0x8000, 0x8000, 2, 0), 0xFFFF_0002, 0x7FFF_0000))


def random_case(rng):
    """Any room value or none, any words and any two answers."""
    seed = mask(rng.getrandbits(24))
    heap = emu.HEAP + 0x1800_0000
    words = tuple(rng.choice((0, 1, rng.getrandbits(32), mask(heap + rng.randrange(0x40))))
                  for _index in range(WORDS))
    room = rng.choice((0, mask(heap + 4), rng.getrandbits(32)))
    return {"seed": seed, "room": room, "words": list(words),
            "test_answer": rng.getrandbits(32), "set_answer": rng.getrandbits(32)}


class Rig:
    """One emulator with the three helpers hooked; each answers what its case says."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.test_answer = 0
        self.set_answer = 0
        for address, name in ((CLEAR_BY_SHAPE, "clear"), (COLLISION_TEST, "test"), (SET_BY_SHAPE, "set")):
            self.machine.hook(address, lambda machine, label=name: self.on_helper(machine, label), HELPER_WORDS)

    def on_helper(self, machine, name):
        """Each takes five words; only the last two answers are ever read back."""
        given = tuple(machine.arg(index) for index in range(HELPER_WORDS))
        if name == "clear":
            answer = 0x1111_0000 + len(self.calls)          # nothing in this function reads it
        elif name == "test":
            answer = self.test_answer
        else:
            answer = self.set_answer
        self.calls.append((name, tuple(mask(word) for word in given)))
        return answer

    def plant(self, case):
        """A fresh window under this call's entry and the two answers."""
        machine = self.machine
        self.test_answer = mask(case["test_answer"])
        self.set_answer = mask(case["set_answer"])
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(STACK_DEPTH, case["seed"]))

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        self.calls = []
        machine.call(FUNC, *case["words"], limit=CALL_LIMIT,
                     regs={name: incoming[name] for name in REGISTERS})
        caller_words = tuple(mask(int.from_bytes(mu.mem_read(ENTRY_ESP + 4 + 4 * index, 4), "little"))
                             for index in range(WORDS))
        return {"calls": list(self.calls), "caller_words": caller_words,
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP)),
                "frame": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, STACK_DEPTH))}


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        where = (f"case {number} FUN_{FUNC:08x} room={'null' if not case['room'] else 'set'} "
                 f"{[hex(word) for word in case['words']]}")
        want_calls = calls_of(case, mutation)
        if got["calls"] != want_calls:
            return f"{where} calls: got={got['calls']} want={want_calls}"
        if got["caller_words"] != expected_caller_words(case, mutation):
            return f"{where} caller words: got={got['caller_words']} want={expected_caller_words(case, mutation)}"
        for name, expected_word in registers_of(case, mutation).items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        # Its own return word comes off with the seven, so ESP ends where this call started from.
        want_esp = mask(ENTRY_ESP + 4 * (WORDS + 1))
        if mutation == "ret_is_short_by_one_word":
            want_esp -= 4
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        want_frame = expected_frame(case, mutation)
        if got["frame"] != want_frame:
            found = got["frame"]
            position = next(offset for offset in range(len(want_frame))
                            if found[offset] != want_frame[offset])
            return (f"{where} frame: byte {position:#x}: got={found[position]:#02x} "
                    f"want={want_frame[position]:#02x}")
    return None


MUTATIONS = ("clear_never_runs", "clear_room_test_dropped", "clear_first_word_is_the_second",
             "clear_fourth_slot_is_the_seventh", "set_fourth_word_is_the_shape",
             "test_fourth_slot_is_the_sixth", "set_words_shifted", "set_fifth_is_the_seventh",
             "caller_fifth_word_left_alone", "eax_high_word_dropped", "eax_low_word_is_w5",
             "registers_not_restored", "frame_word_missing", "ret_is_short_by_one_word")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} grid_clear_test_then_stamp_shape ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()