# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's state send at FUN_005715a0 against a model of it.

Run: cd tools/emu && ./.venv/bin/python unit_state_send_b2.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005715a0

    005715a0  PUSH ESI                        ; two registers kept and no stack word at all
    005715a1  PUSH EDI
    005715a2  MOV ESI,ECX                     ; the unit and the other unit come out of their registers
    005715a4  PUSH 0x80                       ; ... and into a stdcall: (the unit, those flags)
    005715a9  PUSH ESI
    005715aa  MOV EDI,EDX
    005715ac  CALL 0x00625760                 ; unit_stat_sublist_by_flag (names.tsv:3394, `ret 8`)
    005715b1  TEST EAX,EAX                    ; no list at all skips the rest
    005715b3  JZ 0x005715f6
    005715b5  PUSH 0xb2                       ; that stat's value on the list, two words
    005715ba  PUSH EAX
    005715bb  CALL 0x00625a50                 ; `ret 8` at 0x625a63 (stats.md:437)
    005715c0  TEST EAX,EAX
    005715c2  JL 0x005715f6                   ; a negative value skips the send
    005715c4  MOV ECX,dword ptr [0x00744304]  ; the tables holder ...
    005715ca  CMP EAX,dword ptr [ECX + 0xbc0] ; ... against the Overlay.txt count (+0xbc0)
    005715d0  JG 0x005715f6                   ; past it, no send (frontier-ring.md:190)
    005715d2  TEST ESI,ESI                    ; a null unit sends -1 and the byte 6 ...
    005715d4  JNZ 0x005715e8
    005715d6  OR ECX,0xffffffff
    005715d9  PUSH EAX                        ; ... with that value behind it (unit-state-burst.md step 8)
    005715da  PUSH ECX
    005715db  LEA EDX,[ESI + 0x6]
    005715de  MOV ECX,EDI
    005715e0  CALL 0x0053d850                 ; scmd_0x11 (net-packets.md:1531), `ret 8` at 0x53d87d
    005715e5  POP EDI                         ; and the same three words for a unit of its own:
    005715e6  POP ESI                         ; [unit+0xc] as the count word, low byte of [unit] as the id
    005715e7  RET
    005715e8  MOV ECX,dword ptr [ESI + 0xc]
    005715eb  MOV EDX,dword ptr [ESI]
    005715ed  PUSH EAX
    005715ee  PUSH ECX
    005715ef  MOV ECX,EDI
    005715f1  CALL 0x0053d850
    005715f6  POP EDI                         ; both registers back over their own words and out
    005715f7  POP ESI
    005715f8  RET

(`Disasm 005715A0..00571640` together with `Disasm 00625A40..00625AC0`,
`0053D850..0053D8B0` and the two caller sites read on 2026-12-22. Both helpers end
with `RET 0x8`, so each call leaves two words its callee takes back, which is how they
are hooked here. The callers are 0x58096d in `FUN_00580860` and 0x5983ad in
`FUN_00598220`, each passing ECX the unit and EDX another unit with no stack word;
names.tsv:2668 and unnamed-frontier.md:315 said a single caller.)

The claim is that `FUN_005715a0` takes the unit in ECX and another unit in EDX with no
stack word, keeps ESI and EDI, and asks `FUN_00625760` for the stat sublist flagged
0x80. A null answer skips everything below it. Otherwise the value of stat 0xb2 on
that list (`FUN_00625a50`) is read: negative, or above the count at
`[PTR_DAT_00744304 + 0xbc0]`, and there is no send. A unit of its own sends
`scmd_0x11` with ECX the other unit, the low byte of `[unit]` in EDX, `[unit+0xc]` as
the count word and that value behind it; a null unit sends -1 and 6 instead. EAX leaves
with the last answer it reached: the sublist's when there is none, the stat's when
nothing is sent, or the send's own. ECX and EDX leave as whatever set them last, which
on a sending path is the other unit and that id byte; the two kept registers come back
as they came in on every path. What a hooked helper does beyond answering is outside
this oracle, and nothing here writes memory of its own. Observables are every call in
order with ECX, EDX and both stack words it is given, the seven registers, `ESP` and
the eight bytes below the entry: those two saved registers and no more, since call
traffic goes further down. `--mutation-check` plants one defect at a time in the
model: `sublist_words_swapped`, `sublist_flags_not_that`, `null_sublist_still_sends`,
`stat_id_not_that`, `negative_answer_not_rejected`, `bound_test_is_greater_or_equal`,
`bound_read_at_another_offset`, `id_word_masked_to_a_byte`, `null_unit_sends_real_words`,
`a0_is_the_unit_itself`, `ecx_left_as_the_unit`, `registers_not_restored`,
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

FUNC = 0x5715A0                             # ECX the unit, EDX another unit, no stack word
SUBLIST = 0x625760                          # (unit, flags), `ret 8`
STAT_VALUE = 0x625A50                       # (list, stat), `ret 8`
PACKET = 0x53D850                           # scmd_0x11: ECX the record, EDX the id, two words (`ret 8`)
STACK_FLAGS = 0x80                          # PUSH 0x80 at 0x5715a4
STAT_ID = 0xB2                              # PUSH 0xb2 at 0x5715b5
TABLES_SLOT = 0x744304                      # PTR_DAT_00744304, holding the tables holder
BOUND_OFFSET = 0xBC0                        # the Overlay.txt count (frontier-ring.md:190)
COST_OFFSET = 0xBCC                         # the ItemStatCost table, planted apart to tell the two offsets up
UNIT_ID_OFFSET = 0x0                        # MOV EDX,[ESI]: the packet's id is its low byte
UNIT_COUNT_OFFSET = 0xC                     # MOV ECX,[ESI + 0xc]: the packet's count word
NULL_UNIT_ID = 6                            # LEA EDX,[ESI + 6] with ESI 0, and -1 as its count word
# Two registers kept below the entry and nothing else; call traffic goes further down.
STACK_DEPTH = 8
ARGUMENT_WORDS = 0
CALL_LIMIT = 40_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
WINDOW_BASE = ENTRY_ESP - STACK_DEPTH
UNIT_BASE = emu.HEAP + 0x3000_0000          # the fake units this oracle plants
TABLES = emu.HEAP + 0x3400_0000             # and the fake tables holder
HELPER_NAMES = {SUBLIST: "sublist", STAT_VALUE: "stat", PACKET: "packet"}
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
    """The registers its caller leaves behind: ECX the unit and EDX the other unit."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed),
            "ecx": mask(case["unit"]), "edx": mask(case["other"]), "esi": mask(0x6000_0000 + seed),
            "edi": mask(0x1200_0000 + seed), "ebp": mask(0x7FFE_0000 + seed)}


def outcome_of(case, mutation=None):
    """Every call in order with the two registers and both words it is given, plus what EAX ends up holding."""
    unit = mask(case["unit"])
    other = mask(case["other"])
    events = []
    words = [mask(unit), mask(0x100 if mutation == "sublist_flags_not_that" else STACK_FLAGS)]
    if mutation == "sublist_words_swapped":
        words.reverse()
    events.append(("sublist", unit, other, *words))

    first = mask(case["sublist_answer"])
    if not first and mutation != "null_sublist_still_sends":
        return {"events": events, "eax": first}
    events.append(("stat", unit, other, first, mask(0xC0 if mutation == "stat_id_not_that" else STAT_ID)))

    value = mask(case["stat_answer"])
    signed = value - 0x1_0000_0000 if value & 0x8000_0000 else value
    bound = case["cost_count"] if mutation == "bound_read_at_another_offset" else case["bound"]
    past_bound = value >= mask(bound) if mutation == "bound_test_is_greater_or_equal" else signed > mask(bound)
    if signed < 0 and mutation != "negative_answer_not_rejected":
        return {"events": events, "eax": value}
    if past_bound:
        return {"events": events, "eax": value, "ecx": mask(TABLES)}     # 0x5715c4 leaves the tables there

    if unit == 0 and mutation != "null_unit_sends_real_words":
        id_word, count_word = NULL_UNIT_ID, mask(-1)
    else:
        id_word = mask(case["unit_id"])
        count_word = unit if mutation == "a0_is_the_unit_itself" else mask(case["unit_count"])
    if mutation == "id_word_masked_to_a_byte":
        id_word &= 0xFF
    target = mask(unit) if mutation == "ecx_left_as_the_unit" else other
    events.append(("packet", target, mask(id_word), count_word, value))
    return {"events": events, "eax": mask(case["send_answer"]), "ecx": target, "edx": mask(id_word)}


def registers_of(case, outcome, mutation=None):
    """The seven registers at the exit; EAX is whatever the last thing it reached answered."""
    outgoing = dict(incoming_of(case))
    if mutation == "registers_not_restored":
        outgoing["esi"] = mask(case["unit"])      # what ESI and EDI held between 0x5715a2 and the pops
        outgoing["edi"] = mask(case["other"])
    for name in ("ecx", "edx"):
        if name in outcome:
            outgoing[name] = mask(outcome[name])
    outgoing["eax"] = mask(outcome["eax"])
    return outgoing


def expected_window(case, outcome, mutation=None):
    """The eight bytes below the entry: the two saved registers and nothing else."""
    image = bytearray(pattern(STACK_DEPTH, case["seed"]))
    incoming = incoming_of(case)

    def word(value):
        return mask(value).to_bytes(4, "little")

    for offset, name in ((0, "edi"), (4, "esi")):              # EDI is pushed first, so it sits lower
        if mutation == "frame_word_missing" and name == "edi":
            continue
        image[offset:offset + 4] = word(incoming[name])
    return bytes(image)


def fixed_cases():
    """A null unit twice over, a negative value, one past the count, on it, and a wide id word."""
    def case(number, unit_at, sublist, value, bound):
        seed = mask(0x2C0 * number + 97)
        return {"seed": seed, "unit": mask(unit_at), "other": mask(emu.HEAP + 0x3100_0000 + seed),
                "sublist_answer": mask(sublist), "stat_answer": mask(value), "bound": mask(bound),
                "cost_count": mask(0x99), "send_answer": mask(0x5A00_0000 + number),
                "unit_id": mask(0x1000_0000 + seed + 0xCD), "unit_count": mask(0x8000_0000 + seed * 7)}

    heap = UNIT_BASE
    lists_at = heap + 0x800
    return (case(0, 0, 0, 0x1234_5678, 5),                      # no unit and no list: nothing runs
            case(1, heap, 0, 0xABCD_EF01, 5),                   # a unit with no list at all
            case(2, 0, lists_at, 3, 5),                         # a null unit past the two tests
            case(3, heap + 0x40, lists_at + 4, -1, 5),          # a negative value
            case(4, heap + 0x80, lists_at + 8, 6, 5),           # one past the count
            case(5, heap + 0xC0, lists_at + 0xC, 5, 5),         # on the count, so it sends
            case(6, heap + 0x100, lists_at + 0x10, 4, 5))       # a unit whose id word is wide


def random_case(rng):
    """A planted unit or none, any of the four answers and any count to bound it by."""
    seed = mask(rng.getrandbits(24))
    heap = UNIT_BASE
    return {"seed": seed, "unit": rng.choice((0, mask(heap + 4 * rng.randrange(64)))),
            "other": rng.choice((0, mask(heap + 0x1000 + rng.randrange(0x40)))),
            "sublist_answer": rng.choice((0, mask(heap + 8), rng.getrandbits(32))),
            "stat_answer": rng.choice((-1, 0, 1, 4, 5, 6, rng.getrandbits(32))),
            "bound": rng.randrange(16), "cost_count": rng.getrandbits(32),
            "send_answer": rng.getrandbits(32), "unit_id": rng.getrandbits(32),
            "unit_count": rng.getrandbits(32)}


class Rig:
    """One emulator with the three helpers hooked; nothing here writes memory of its own."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {SUBLIST: 0, STAT_VALUE: 0, PACKET: 0}
        for address in (SUBLIST, STAT_VALUE, PACKET):
            self.machine.hook(address, lambda machine, helper=address: self.on_helper(machine, helper), 2)

    def on_helper(self, machine, address):
        """Each records its two registers and both words, then answers from the case."""
        given = tuple(mask(machine.arg(index)) for index in range(2))
        registers = (mask(machine.mu.reg_read(UC_X86_REG_ECX)), mask(machine.mu.reg_read(UC_X86_REG_EDX)))
        self.events.append((HELPER_NAMES[address], *registers, *given))
        return self.answers[address]

    def plant(self, case):
        """A fresh frame under this call's entry, the fake tables and the three answers."""
        machine = self.machine
        for address in (SUBLIST, STAT_VALUE, PACKET):
            self.answers[address] = 0
        self.answers[SUBLIST] = mask(case["sublist_answer"])
        self.answers[STAT_VALUE] = mask(case["stat_answer"])
        self.answers[PACKET] = mask(case["send_answer"])
        self.events = []
        machine.mu.mem_write(WINDOW_BASE, pattern(STACK_DEPTH, case["seed"]))
        machine.w32(TABLES + BOUND_OFFSET, mask(case["bound"]))
        machine.w32(TABLES + COST_OFFSET, mask(case["cost_count"]))
        machine.w32(TABLES_SLOT, TABLES)
        unit = mask(case["unit"])
        if unit:
            machine.w32(unit + UNIT_ID_OFFSET, mask(case["unit_id"]))
            machine.w32(unit + UNIT_COUNT_OFFSET, mask(case["unit_count"]))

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
        where = (f"case {number} FUN_{FUNC:08x} unit={'null' if not case['unit'] else hex(case['unit'])} "
                 f"list={'null' if not case['sublist_answer'] else 'set'} value={case['stat_answer']}")
        if got["events"] != want["events"]:
            return f"{where} calls: got={got['events']} want={want['events']}"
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


MUTATIONS = ("sublist_words_swapped", "sublist_flags_not_that", "null_sublist_still_sends",
             "stat_id_not_that", "negative_answer_not_rejected", "bound_test_is_greater_or_equal",
             "bound_read_at_another_offset", "id_word_masked_to_a_byte", "null_unit_sends_real_words",
             "a0_is_the_unit_itself", "ecx_left_as_the_unit", "registers_not_restored",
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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_state_send_b2 ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()