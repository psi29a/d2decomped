# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's per-mode flag test at FUN_005a6b10 against a model of it.

Run: cd tools/emu && ./.venv/bin/python monster_mode_flag.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005a6b10

    005a6b10  TEST ECX,ECX                    ; a null monster ...
    005a6b12  PUSH ESI                        ; ... and one register kept, no stack word at all
    005a6b13  MOV ESI,EAX                     ; EAX the mode, ECX the monster
    005a6b15  JZ 0x005a6b68                   ; and a mode of its own below: both answer 0
    005a6b17  CMP ESI,0x10
    005a6b1a  JGE 0x005a6b68                  ; that compare is signed, so a negative mode reaches on
    005a6b1c  LEA EAX,[ESI + ESI*0x2]         ; three dwords per row of the table at 0x6e23d0 ...
    005a6b1f  CMP dword ptr [EAX*0x4 + 0x6e23d0],0x0
    005a6b27  LEA EAX,[EAX*0x4 + 0x6e23d0]
    005a6b2e  JZ 0x005a6b37                   ; ... whose first word is set answers 1 at once
    005a6b30  MOV EAX,0x1
    005a6b35  POP ESI
    005a6b36  RET
    005a6b37  CMP dword ptr [EAX + 0x4],0x0   ; otherwise the second word must be clear ...
    005a6b3b  JNZ 0x005a6b68
    005a6b3d  CMP dword ptr [EAX + 0x8],0x0   ; ... and the third set
    005a6b41  JZ 0x005a6b68
    005a6b43  MOV ECX,dword ptr [ECX + 0x4]   ; the monster's own word, into the MonStats2 row fetch
    005a6b46  CALL 0x00451fe0                 ; fastcall, no stack word (`RET` at 0x45201b)
    005a6b4b  TEST EAX,EAX                    ; no row, and 0 again
    005a6b4d  JZ 0x005a6b68
    005a6b4f  MOV ECX,ESI                     ; ... else the byte at [row + 0x104 + mode >> 3] ...
    005a6b51  SAR ECX,0x3
    005a6b54  MOVZX EAX,byte ptr [ECX + EAX*0x1 + 0x104]
    005a6b5c  AND ESI,0x7                     ; ... masked by the table dword at 0x6ce268[mode & 7]
    005a6b5f  AND EAX,dword ptr [ESI*0x4 + 0x6ce268]
    005a6b66  POP ESI
    005a6b67  RET
    005a6b68  XOR EAX,EAX                     ; and 0 on every path that answers nothing
    005a6b6a  POP ESI
    005a6b6b  RET

(`Disasm 005A6B10..005A6BB0` and `Disasm 00451FE0..00452030` read on 2026-12-22. The
mask table is bit-ops.md:55's (`0x6ce268[i]` is `1 << i`) and the fetch is the
MonStats2 row lookup of compcode.md:176; unnamed-frontier.md:327 carries this row and
called four callers three.)

The claim is that `FUN_005a6b10` takes the mode in EAX and the monster in ECX with no
stack word, keeps ESI, and answers 0 for a null monster or a mode at or past 16 under
that signed compare. For a mode below it the row is `0x6e23d0 + 12 * mode`: its first
word set answers 1 at once, and otherwise the second must be clear and the third set
before `[monster+4]` goes to `FUN_00451fe0`; a null answer there answers 0. A row then
gives one byte of the fetch's answer — at +0x104 plus `mode >> 3`, which is the second
byte for modes 8 to 15 — masked by the table dword at `0x6ce268[mode & 7]`. ECX leaves
as whatever set it last: the mode shifted for a mask, the monster's word on the paths
past 0x5a6b43, and the monster itself otherwise; ESI comes back as it came in. What a
hooked helper does beyond answering is outside this oracle, and this function writes no
memory of its own beyond that one stack word. Observables are the call with ECX it is
given, the seven registers, `ESP` and the four bytes below the entry: ESI's saved slot.
`--mutation-check` plants one defect at a time in the model: `null_monster_not_tested`,
`mode_bound_is_not_sixteen`, `mode_bound_compare_is_unsigned`, `row_first_word_test_inverted`,
`row_second_word_must_be_set`, `row_third_word_not_tested`,
`monster_word_is_the_monster`, `getter_answer_not_tested`, `byte_offset_is_not_that_shift`,
`mask_index_is_the_row_byte`, `result_not_masked`, `registers_not_restored`,
`frame_word_missing` and `return_word_popped_twice`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x5A6B10                             # EAX the mode, ECX the monster, no stack word
ROW_FETCH = 0x451FE0                        # fastcall on the monster's own word, no stack word
MODE_TABLE = 0x6E23D0                       # three dwords a row, addressed by 12 * mode
MASK_TABLE = 0x6CE268                       # bit-ops.md:55, one dword per bit index
ROW_STRIDE = 12                             # LEA EAX,[ESI + ESI*0x2] then [EAX * 4 + ...]
MODE_BOUND = 16                             # CMP ESI,0x10 / JGE at 0x5a6b17, signed
MONSTER_WORD_OFFSET = 4                     # MOV ECX,[ECX + 0x4] at 0x5a6b43
STATS_OFFSET = 0x104                        # the byte inside the fetch's answer is read from here
# One register kept below the entry and nothing else; call traffic goes further down.
STACK_DEPTH = 4
ARGUMENT_WORDS = 0
CALL_LIMIT = 40_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
WINDOW_BASE = ENTRY_ESP - STACK_DEPTH
MONSTER_BASE = emu.HEAP + 0x3000_0000       # the fake monsters this oracle plants
ROW_BASE = emu.HEAP + 0x3200_0000           # and the fake MonStats2 rows
MASKS = tuple(1 << index for index in range(8))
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


def signed(value):
    return value - 0x1_0000_0000 if value & 0x8000_0000 else value


def incoming_of(case):
    """The registers its caller leaves behind: EAX the mode and ECX the monster."""
    seed = case["seed"]
    return {"eax": mask(case["mode"]), "ebx": mask(0x2B00_0000 + seed), "ecx": mask(case["monster"]),
            "edx": mask(0x5D00_0000 + seed), "esi": mask(0x6000_0000 + seed),
            "edi": mask(0x1200_0000 + seed), "ebp": mask(0x7FFE_0000 + seed)}


def row_at(mode):
    """Where a mode's row sits: three dwords apart, from LEA EAX,[ESI + ESI*0x2] then [EAX * 4]."""
    return mask(MODE_TABLE + mask(mode) * ROW_STRIDE)


def outcome_of(case, mutation=None):
    """What the mode's row says, the one call it can make and what EAX ends up holding."""
    mode = mask(case["mode"])
    monster = mask(case["monster"])
    events = []
    if not monster and mutation != "null_monster_not_tested":
        return {"events": events, "eax": 0}
    bound = 0x20 if mutation == "mode_bound_is_not_sixteen" else MODE_BOUND
    reached_on = mode < bound if mutation == "mode_bound_compare_is_unsigned" else signed(mode) < bound
    if not reached_on:
        return {"events": events, "eax": 0}

    first, second, third = (mask(case["row_first"]), mask(case["row_second"]), mask(case["row_third"]))
    set_first = first != 0
    if mutation == "row_first_word_test_inverted":
        set_first = first == 0
    if set_first:
        return {"events": events, "eax": 1}
    wanted = second != 0 if mutation == "row_second_word_must_be_set" else second == 0
    if not wanted or (third == 0 and mutation != "row_third_word_not_tested"):
        return {"events": events, "eax": 0}

    target = monster if mutation == "monster_word_is_the_monster" else mask(case["monster_word"])
    # Nothing touches EDX between the entry and this call, so it goes as it came in.
    events.append(("fetch", target, mask(incoming_of(case)["edx"])))
    answer = mask(case["fetch_answer"])
    if not answer and mutation != "getter_answer_not_tested":
        return {"events": events, "eax": 0}

    # The planted window starts four bytes before +0x104, so that byte is stats[4 + mode >> shift].
    shift = 4 if mutation == "byte_offset_is_not_that_shift" else 3
    raw = case["stats"][(4 + (signed(mode) >> shift)) % len(case["stats"])]
    index = signed(mode) >> 3 if mutation == "mask_index_is_the_row_byte" else mode & 7
    table_word = mask(case["masks"][index % len(case["masks"])])
    value = raw & table_word if mutation != "result_not_masked" else raw
    # SAR is arithmetic on the register, so a negative mode leaves its sign in ECX as well.
    return {"events": events, "eax": value, "ecx": mask(signed(mode) >> 3)}


def registers_of(case, outcome, mutation=None):
    """The seven registers at the exit: EAX is the answer and ECX whatever set it last."""
    outgoing = dict(incoming_of(case))
    if mutation == "registers_not_restored":
        outgoing["esi"] = mask(case["mode"])      # what ESI held between 0x5a6b13 and the pops
    outgoing["eax"] = mask(outcome["eax"])
    if "ecx" in outcome:
        outgoing["ecx"] = mask(outcome["ecx"])
    elif not outcome["events"]:
        outgoing["ecx"] = mask(case["monster"])   # nothing past 0x5a6b43 touched it
    else:
        outgoing["ecx"] = outcome["events"][0][1]  # the monster's own word, from 0x5a6b43
    return outgoing


def expected_window(case, mutation=None):
    """The four bytes below the entry: ESI's saved slot and nothing else."""
    image = bytearray(pattern(STACK_DEPTH, case["seed"]))
    if mutation != "frame_word_missing":
        image[0:4] = mask(incoming_of(case)["esi"]).to_bytes(4, "little")
    return bytes(image)


def fixed_cases():
    """A null monster, each of the row's three ways out, both byte offsets and a mode past 16."""
    def case(number, mode, monster_at, first, second, third, fetch, stats):
        seed = mask(0x210 * number + 59)
        return {"seed": seed, "mode": mask(mode), "monster": mask(monster_at),
                "monster_word": mask(MONSTER_BASE + 0x4000 + seed), "row_first": mask(first),
                "row_second": mask(second), "row_third": mask(third), "fetch_answer": mask(fetch),
                "stats": bytes(stats), "masks": list(MASKS)}

    monster = MONSTER_BASE + 0x40
    wide = bytes((0xF0, 0x0F, 0xFF, 0x00, 0x1F, 0xE0, 0x07, 0xC0,
                  0x3F, 0x81, 0xFE, 0x01, 0x7C, 0x83, 0xF8, 0x07))
    return (case(0, 3, 0, 0x99, 0, 0x99, ROW_BASE, wide),                     # a null monster
            case(1, 2, monster, 0x8000_0000, 0, 0x11, ROW_BASE, wide),    # the row's first word set
            case(2, 4, monster, 0, 7, 9, ROW_BASE, wide),                 # its second word not clear
            case(3, 5, monster, 0, 0, 0, ROW_BASE, wide),               # its third word clear
            case(4, 6, monster, 0, 0, 3, 0, wide),                            # no MonStats2 row at all
            case(5, 3, monster, 0, 0, 5, ROW_BASE, wide),              # a mode below eight
            case(6, 10, monster, 0, 0, 9, ROW_BASE, wide),             # the same at eight and above
            case(7, -2, monster, 0, 0, 7, ROW_BASE, wide),             # a negative mode reaches on
            case(8, 20, monster, 0, 0, 3, ROW_BASE, wide))             # a mode past sixteen answers 0


def random_case(rng):
    """Any mode signed or not, a planted monster or none, and any of the row's words.

    A mode stays within a couple of pages of the table so its own row is always mapped;
    a large one would put that row outside the image entirely.
    """
    seed = mask(rng.getrandbits(24))
    return {"seed": seed, "mode": rng.choice((-2, -1, *range(34))),
            "monster": rng.choice((0, mask(MONSTER_BASE + 4 * rng.randrange(64)))),
            "monster_word": mask(MONSTER_BASE + 0x4000 + rng.randrange(0x400)),
            "row_first": rng.choice((0, 0, rng.getrandbits(32))),
            "row_second": rng.choice((0, 0, rng.getrandbits(32))),
            "row_third": rng.choice((0, rng.getrandbits(32))),
            # The row fetch has to answer with the planted window for the model to know the byte.
            "fetch_answer": rng.choice((0, mask(ROW_BASE), mask(ROW_BASE))),
            "stats": bytes(rng.getrandbits(8) for _ in range(16)),
            "masks": [rng.getrandbits(32) for _ in range(8)]}


class Rig:
    """One emulator with the row fetch hooked; this function writes nothing of its own."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.fetch_answer = 0
        self.machine.hook(ROW_FETCH, self.on_fetch, 0)

    def on_fetch(self, machine):
        """It records the word it is given and answers from the case."""
        self.events.append(("fetch", mask(machine.mu.reg_read(UC_X86_REG_ECX)),
                            mask(machine.mu.reg_read(UC_X86_REG_EDX))))
        return self.fetch_answer

    def plant(self, case):
        """A fresh frame under this call's entry, the mode's row and the fetch's answer."""
        machine = self.machine
        self.events = []
        self.fetch_answer = mask(case["fetch_answer"])
        machine.mu.mem_write(WINDOW_BASE, pattern(STACK_DEPTH, case["seed"]))
        monster = mask(case["monster"])
        if monster:
            machine.w32(monster + MONSTER_WORD_OFFSET, mask(case["monster_word"]))
        row = row_at(mask(case["mode"]))
        machine.w32(row, mask(case["row_first"]))
        machine.w32(row + 4, mask(case["row_second"]))
        machine.w32(row + 8, mask(case["row_third"]))
        machine.mu.mem_write(ROW_BASE + STATS_OFFSET - 4, case["stats"])   # four bytes before +0x104
        for index, value in enumerate(case["masks"]):
            machine.w32(MASK_TABLE + 4 * index, mask(value))

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        incoming = incoming_of(case)
        machine.call(FUNC, limit=CALL_LIMIT, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={name: incoming[name] for name in ("eax", "ebx", "esi", "edi", "ebp")})
        mu = machine.mu
        return {"events": list(self.events),
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP)),
                "window": bytes(mu.mem_read(WINDOW_BASE, STACK_DEPTH))}


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = outcome_of(case, mutation)
        where = (f"case {number} FUN_{FUNC:08x} mode={signed(case['mode'])} "
                 f"monster={'null' if not case['monster'] else hex(case['monster'])}")
        if got["events"] != want["events"]:
            return f"{where} calls: got={got['events']} want={want['events']}"
        for name, expected_word in registers_of(case, want, mutation).items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        want_esp = mask(ENTRY_ESP) if mutation == "return_word_popped_twice" else mask(ENTRY_ESP + 4)
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        want_window = expected_window(case, mutation)
        if got["window"] != want_window:
            found = got["window"]
            position = next(offset for offset in range(len(want_window))
                            if found[offset] != want_window[offset])
            return (f"{where} frame at 0x{WINDOW_BASE + position:x}: got={found[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("null_monster_not_tested", "mode_bound_is_not_sixteen", "mode_bound_compare_is_unsigned",
             "row_first_word_test_inverted",
             "row_second_word_must_be_set", "row_third_word_not_tested",
             "monster_word_is_the_monster", "getter_answer_not_tested", "byte_offset_is_not_that_shift",
             "mask_index_is_the_row_byte", "result_not_masked", "registers_not_restored",
             "frame_word_missing", "return_word_popped_twice")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} monster_mode_flag ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()