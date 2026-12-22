# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's graphics record init at FUN_004dc510 against a model of it.

Run: cd tools/emu && ./.venv/bin/python unit_gfx_record_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004dc510

    004dc510  PUSH ESI                       ; ESI kept over its own word ...
    004dc511  MOV ESI,ECX                    ; ... and ECX the unit copied into it
    004dc513  CALL 0x0046ebb0                ; gfx_record_new: the unit in ECX, nothing pushed
    004dc518  TEST EAX,EAX                   ; its answer goes to +0x54 first ...
    004dc51a  MOV dword ptr [ESI + 0x54],EAX ; ... even when it is the null that follows
    004dc51d  JNZ 0x004dc53b
    004dc51f  PUSH 0x16                      ; a null record: the internal error at line 0x16 ...
    004dc521  CALL 0x00408090                ; ... which hands back its own call site, 0x4dc526 here
    004dc526  PUSH EAX                       ; ... then the text at 0x6cc837 and that site ...
    004dc527  PUSH 0x6cc837
    004dc52c  CALL 0x00408a60                ; ... those three words off ...
    004dc531  ADD ESP,0xc
    004dc534  PUSH -0x1                      ; ... and the run ends at exit(-1)
    004dc536  CALL 0x00681e09
    004dc53b  MOV EAX,dword ptr [ESI]        ; the unit's own type word, then the table below
    004dc53d  CMP EAX,0x4
    004dc540  JA 0x004dc560                  ; a type above 4 asserts at line 0x28 ...
    004dc542  JMP dword ptr [EAX*0x4 + 0x4dc568]
    004dc549  MOV ECX,ESI                    ; entries 0 and 2: the unit in ECX and 0 in EDX ...
    004dc54b  XOR EDX,EDX
    004dc54d  POP ESI                        ; ... ESI back over its word ...
    004dc54e  JMP 0x00470610                 ; ... and a tail call to gfx_unit_mode_load
    004dc553  MOV ECX,ESI                    ; entry 1: the same with 1 in EDX
    004dc555  MOV EDX,0x1
    004dc55a  POP ESI
    004dc55b  JMP 0x00470610
    004dc560  PUSH 0x28                      ; the type above 4 pushes its own line ...
    004dc562  JMP 0x004dc521                 ; ... and lands in the same error block, so its site is 0x4dc526 too
    004dc564  POP ESI                        ; entries 3 and 4: nothing at all but ESI back
    004dc565  RET

(`Disasm 004DC510..004DC620` read on 2026-12-22, and `DumpBytes 004DC568..004DC57C`
gives the five table entries: 0x4dc549, 0x4dc553, 0x4dc549, 0x4dc564, 0x4dc564. The
two callees are names.tsv:821 and :860; the error block is the one
runtime-support.md:10 describes.)

The claim is that `FUN_004dc510` takes a unit in ECX with no stack word, keeps ESI
and hands the unit to `FUN_0046ebb0`, whose answer lands at `[unit+0x54]` whether it
is null or not. A null answer runs the internal error at line 0x16 and ends the run
at exit(-1); otherwise a type above 4 pushes line 0x28 and joins the same block, so
the site `FUN_00408090` hands back is `0x4dc526` on both paths. A type of 0 or 2
tail-calls `FUN_00470610` with the unit in ECX and 0 in EDX, a type of 1 does the
same with 1, and types 3 and 4 return with EAX still holding that type word. ESI is
back over its word on every path that gets out. What the three helpers do beyond
answering — and what `FUN_00470610` does with either register — is outside this
oracle. Observables are every call in order with the words each is given, the error
block's line, text pointer and site, the exit code, the seven registers where the run
stops, and `[unit+0x54]`. `--mutation-check` plants one defect at a time in the
model: `slot_written_only_when_not_null`, `null_record_not_fatal`,
`type_above_four_does_not_assert`, `line_is_always_the_first`, `site_is_the_call`,
`text_pointer_is_elsewhere`, `report_skipped`, `exit_code_is_not_minus_one`,
`type_one_gets_zero`, `types_three_and_four_load_too`, `mode_load_registers_swapped`,
`esi_left_as_the_unit` and `return_word_popped_twice`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x4DC510                             # a unit in ECX and no stack word
RECORD_NEW = 0x46EBB0                       # the unit in ECX; its answer goes to [unit + 0x54]
MODE_LOAD = 0x470610                        # (the unit in ECX, a number in EDX), tail-called
LINE_SITE = 0x408090                        # FUN_00408090: the line it is given, its own call site back
REPORT = 0x408A60                           # (the text, the site) and the caller takes those three words
EXIT = 0x681E09                             # exit(code)
ERROR_TEXT = 0x6CC837                       # PUSH 0x6cc837 at 0x4dc527
NULL_LINE = 0x16                            # the null record's line
WIDE_LINE = 0x28                            # a type above 4's line, jumped into the same block
ERROR_SITE = 0x4DC526                       # the return word of CALL 0x408090, on both paths
MODE_NUMBERS = {0: 0, 1: 1, 2: 0}           # the table at 0x4dc568 for the types that load
QUIET_TYPES = (3, 4)                        # the two entries that only restore ESI
SLOT = 0x54                                 # where the record lands on a unit
TYPE_WORD = 0                               # the unit's own type word
STACK_DEPTH = 0x10                          # nothing of this call's is below its entry, but it is checked
ARGUMENT_WORDS = 0
CALL_LIMIT = 40_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def mask(value):
    return value & 0xFFFF_FFFF


def incoming_of(case):
    """The registers its caller leaves behind; ECX is the unit."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed),
            "ecx": mask(case["unit"]), "edx": mask(0x5500_0000 + seed), "esi": mask(0x6000_0000 + seed),
            "edi": mask(0x1200_0000 + seed), "ebp": mask(0x7FFE_0000 + seed)}


def error_block(calls, line, mutation=None):
    """The three words of the internal error block and the exit that ends the run."""
    site = 0x4DC521 if mutation == "site_is_the_call" else ERROR_SITE       # PUSH EAX of what came back
    text = 0x6CC840 if mutation == "text_pointer_is_elsewhere" else ERROR_TEXT
    used_line = NULL_LINE if mutation == "line_is_always_the_first" else line
    # The site is what FUN_00408090 hands back, so it shows as the report's second word.
    calls.append(("line", (mask(used_line),)))
    if mutation != "report_skipped":
        calls.append(("report", (mask(text), mask(site))))
    code = 0 if mutation == "exit_code_is_not_minus_one" else 0xFFFF_FFFF
    calls.append(("exit", (mask(code),)))
    return code


def outcome_of(case, mutation=None):
    """Every call in order, how the run ends and what +0x54 holds."""
    unit = mask(case["unit"])
    record, kind = mask(case["record_answer"]), case["kind"]
    calls, stopped, code = [("record_new", ())], None, None
    if record or mutation == "null_record_not_fatal":
        if kind > 4 and mutation != "type_above_four_does_not_assert":
            error_block(calls, WIDE_LINE, mutation)                      # 0x4dc560 jumps into the same block
            stopped = True
        elif kind in MODE_NUMBERS:
            number = 0 if (kind == 1 and mutation == "type_one_gets_zero") else MODE_NUMBERS[kind]
            given = (unit, mask(number)) if mutation != "mode_load_registers_swapped" else (mask(number), unit)
            calls.append(("mode_load", tuple(mask(word) for word in given)))
        elif kind in QUIET_TYPES and mutation == "types_three_and_four_load_too":
            calls.append(("mode_load", (unit, 0)))
    else:
        error_block(calls, NULL_LINE, mutation)                          # a null record's own block
        stopped = True
    # 0x4dc51a writes the answer before the null test, so a null one lands there too.
    slot = case["slot"] if (not record and mutation == "slot_written_only_when_not_null") else record
    return {"calls": calls, "stopped": stopped, "code": code, "slot": mask(slot)}


def registers_of(case, outcome, mutation=None):
    """The seven registers where the run stops; ESI is back on every path that gets out."""
    incoming = incoming_of(case)
    unit, kind = mask(case["unit"]), case["kind"]
    outgoing = dict(incoming)
    if outcome["stopped"]:
        outgoing["esi"] = unit                                            # never popped on the error paths
        outgoing["eax"] = mask(case["report_answer"])                    # the report's answer, the last one
        return outgoing
    if mutation == "esi_left_as_the_unit":
        outgoing["esi"] = unit
    if any(name == "mode_load" for name, _ in outcome["calls"]):
        given = next(words for name, words in outcome["calls"] if name == "mode_load")
        outgoing["ecx"], outgoing["edx"] = given
        outgoing["eax"] = mask(case["load_answer"])                       # whatever that helper answers
    else:
        outgoing["eax"] = kind                                            # 0x4dc53b leaves the type word in it
    return outgoing


def fixed_cases():
    """Each of the five table entries, the null record and a type above four."""
    def case(number, kind, unit_at, record, load):
        seed = mask(0x2A0 * number + 71)
        return {"seed": seed, "unit": mask(unit_at), "kind": kind, "record_answer": mask(record),
                "load_answer": mask(load), "report_answer": mask(0x9000_0000 + seed),
                "slot": mask(0xC0FF_EE00 + seed)}

    heap = emu.HEAP + 0x2400_0000
    return (case(0, 0, heap, 0xAA55_0001, 0x1111_0000),
            case(1, 1, heap + 0x40, 0xAA55_0002, 0x2222_0000),
            case(2, 2, heap + 0x80, 0xAA55_0003, 0x3333_0000),
            case(3, 3, heap + 0xC0, 0xAA55_0004, 0x4444_0000),
            case(4, 4, heap + 0x100, 0xAA55_0005, 0x5555_0000),
            case(5, 1, heap + 0x140, 0, 0x6666_0000),                     # a null record with a type that loads
            case(6, 9, heap + 0x180, 0xAA55_0007, 0x7777_0000))           # a type above four


def random_case(rng):
    """Any type word up to fifteen and either answer from the record helper.

    A null unit is left out: writing +0x54 of one faults on the harness's unmapped zero.
    """
    seed = mask(rng.getrandbits(24))
    heap = emu.HEAP + 0x2400_0000
    return {"seed": seed, "unit": mask(heap + rng.randrange(0x80)),
            "kind": rng.randrange(16), "record_answer": rng.choice((0, rng.getrandbits(32))),
            "load_answer": rng.getrandbits(32), "report_answer": rng.getrandbits(32),
            "slot": rng.getrandbits(32)}


class Rig:
    """One emulator with the five helpers hooked; each answers or reports what its case says."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.record_answer = 0
        self.load_answer = 0
        self.report_answer = 0
        self.stopped_at = None
        for address, name in ((RECORD_NEW, "record_new"), (MODE_LOAD, "mode_load")):
            self.machine.hook(address, lambda machine, label=name: self.on_helper(machine, label), 0)
        self.machine.hook(LINE_SITE, self.on_line, 0)
        self.machine.hook(REPORT, self.on_report, 0)
        self.machine.hook(EXIT, self.on_exit, 0)

    def on_helper(self, machine, name):
        """The record's answer and the mode load's; both are read back or left in EAX."""
        if name == "record_new":
            self.calls.append(("record_new", ()))
            return self.record_answer
        self.calls.append(("mode_load", (mask(machine.mu.reg_read(UC_X86_REG_ECX)),
                                         mask(machine.mu.reg_read(UC_X86_REG_EDX)))))
        return self.load_answer

    def on_line(self, machine):
        """The line it was given; the site back is the return word of this very call."""
        self.calls.append(("line", (mask(machine.arg(0)),)))
        return mask(int.from_bytes(machine.mu.mem_read(machine.mu.reg_read(UC_X86_REG_ESP), 4), "little"))

    def on_report(self, machine):
        self.calls.append(("report", (mask(machine.arg(0)), mask(machine.arg(1)))))
        return self.report_answer

    def on_exit(self, machine):
        self.calls.append(("exit", (mask(machine.arg(0)),)))
        self.stopped_at = {name: mask(machine.mu.reg_read(CONSTANTS[name])) for name in REGISTERS}
        raise _Halt()

    def plant(self, case):
        """A unit whose type word and record slot both say something."""
        machine = self.machine
        self.record_answer = mask(case["record_answer"])
        self.load_answer = mask(case["load_answer"])
        self.report_answer = mask(case["report_answer"])
        self.calls = []
        self.stopped_at = None
        machine.w32(mask(case["unit"]) + TYPE_WORD, mask(case["kind"]))
        machine.w32(mask(case["unit"]) + SLOT, mask(case["slot"]))

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        try:
            machine.call(FUNC, limit=CALL_LIMIT, regs={name: incoming[name] for name in REGISTERS})
        except _Halt:
            pass                                                            # the exit call ended the run here
        slot_address = mask(case["unit"]) + SLOT
        return {"calls": list(self.calls), "stopped_at": self.stopped_at,
                "slot": mask(int.from_bytes(mu.mem_read(slot_address, 4), "little")),
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


class _Halt(Exception):
    """The exit call ran, so the model's register snapshot is what stops."""


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = outcome_of(case, mutation)
        where = (f"case {number} FUN_{FUNC:08x} unit={case['unit']:#x} type={case['kind']} "
                 f"record={'null' if not case['record_answer'] else 'set'}")
        if got["calls"] != want["calls"]:
            return f"{where} calls: got={got['calls']} want={want['calls']}"
        want_slot = want["slot"]
        if got["slot"] != mask(want_slot):
            return f"{where} [unit+0x54]: got={got['slot']:#x} want={mask(want_slot):#x}"
        if not want["stopped"]:
            for name, expected_word in registers_of(case, want, mutation).items():
                if got["registers"][name] != mask(expected_word):
                    return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                            f"want={mask(expected_word):#x}")
            want_esp = mask(ENTRY_ESP + 4) if mutation != "return_word_popped_twice" else mask(ENTRY_ESP)
            if got["esp"] != want_esp:
                return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        else:
            for name, expected_word in registers_of(case, want, mutation).items():
                if got["stopped_at"][name] != mask(expected_word):
                    return (f"{where} {name.upper()} at the exit call: got={got['stopped_at'][name]:#x} "
                            f"want={mask(expected_word):#x}")
    return None


MUTATIONS = ("slot_written_only_when_not_null", "null_record_not_fatal", "type_above_four_does_not_assert",
             "line_is_always_the_first", "site_is_the_call", "text_pointer_is_elsewhere", "report_skipped",
             "exit_code_is_not_minus_one", "type_one_gets_zero", "types_three_and_four_load_too",
             "mode_load_registers_swapped", "esi_left_as_the_unit", "return_word_popped_twice")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_gfx_record_init ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()