# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's unit path release at FUN_0064c450 against a model of it.

Run: cd tools/emu && ./.venv/bin/python unit_path_free.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0064c450

    0064c450  PUSH EBP                       ; a frame and one stack word (RET 0x4)
    0064c451  MOV EBP,ESP
    0064c453  MOV EAX,dword ptr [EBP + 0x8] ; the unit ...
    0064c456  TEST EAX,EAX
    0064c458  JNZ 0x0064c479
    0064c45a  PUSH 0xd2                      ; ... null runs the internal error at line 0xd2
    0064c45f  CALL 0x00408090                ; which hands back its own call site
    0064c464  PUSH EAX
    0064c465  PUSH 0x6cc837
    0064c46a  CALL 0x00408a60                ; ... reported, those three words the caller takes back
    0064c46f  ADD ESP,0xc
    0064c472  PUSH -0x1
    0064c474  CALL 0x00681e09                ; exit(-1)
    0064c479  MOV ECX,dword ptr [EAX]        ; the unit's type at +0x0 decides which of two paths
    0064c47b  CMP ECX,0x2
    0064c47e  JZ 0x0064c497                  ; type 2 is one of the dynamic ones ...
    0064c480  CMP ECX,0x3
    0064c483  JLE 0x0064c48a                 ; ... and so is anything under it under that signed compare
    0064c485  CMP ECX,0x5
    0064c488  JLE 0x0064c497                 ; as are 4 and 5
    0064c48a  MOV EAX,dword ptr [EAX + 0x2c] ; the other path: FUN_0064fc20 on the unit's own word
    0064c48d  PUSH EAX
    0064c48e  CALL 0x0064fc20                ; RET 0x4 (Disasm 0064FC20..0064FC80)
    0064c493  POP EBP
    0064c494  RET 0x4
    0064c497  PUSH ESI                       ; the dynamic path keeps one register and takes no word
    0064c498  MOV ESI,dword ptr [EAX + 0x2c] ; the unit's dynamic path record ...
    0064c49b  CMP dword ptr [ESI],0x0        ; ... only unlinks when its first word is set
    0064c49e  JZ 0x0064c4a6
    0064c4a0  PUSH EAX
    0064c4a1  CALL 0x0064c370                ; RET 0x4 as well (Disasm 0064C370..0064C3D0)
    0064c4a6  MOV dword ptr [ESI],0x0        ; and that first word goes either way
    0064c4ac  POP ESI
    0064c4ad  POP EBP
    0064c4ae  RET 0x4

(`Disasm 0064C450..0064C4F0`, `Disasm 0064FC20..0064FC80`, `Disasm 0064C370..0064C3D0`
and `XrefsTo 0064C450`, read on 2026-12-22. Four call sites, all unconditional:
`FUN_005431f0` at 0x5433c4, `FUN_0061a840` at 0x61a875, `FUN_004c1910` at 0x4c1947 and
`FUN_005433f0` at 0x5434f6. names.tsv:3759 and unnamed-frontier.md:462 described only the
dynamic half and left one caller unnamed.)

The claim is that `FUN_0064c450` takes one stack word — a unit — and runs the internal
error at line 0xd2 with the text at 0x6cc837 and exits with -1 when it is null. The type at
`+0x0` picks the path: 2, or anything over 3 up to 5 under those two compares, unlinks the
unit through FUN_0064c370 when its dynamic path record at `+0x2c` has a nonzero first word
and then clears that word; any other type — signed values under 2 and 3 alike — gives the
same word to FUN_0064fc20 instead. Both callees take their word back themselves, so the
three words of the error block are the caller's. EDX, EBX and EDI leave as they came in;
EAX comes back with the unit on a dynamic path that needed no unlink, with the unlink's
answer where one ran and with FUN_0064fc20's answer on the other path. ESI is kept only on
the dynamic path and comes back as it came in.

Observables are every call in order with what it is given (its word and ECX, EDX at each),
the seven registers where the run stops — the exit call, or the function's own `RET` —
`ESP` on the way out, the dwords of the unit at `+0x0`, `+0x4`, `+0x2c` and `+0x30` (the
type word and the path pointer are only read) and of the path record at `+0x0`, `+0x4` and
`+0x8`, plus the twelve bytes below the entry: EBP's saved slot, then either ESI's saved
slot or the unit on that dead stack. `--mutation-check` plants one defect at a time in the
model: `error_line_is_not_that`, `report_text_is_another_string`,
`exit_code_is_not_minus_one`, `type_two_takes_the_other_path`, `three_is_not_a_boundary`,
`upper_bound_is_six`, `path_offset_is_one_word_lower`, `first_word_test_dropped`,
`clear_goes_missing`, `simple_path_clears_too`, `unlink_answer_is_ignored`,
`init_call_goes_missing`, `esi_leaves_with_the_path` and `return_pops_no_word`.

d2d has no counterpart of this function (no `unit_path_free` in components/, apps/ or
tests/), so there is nothing to diff against it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x64C450                             # one stack word, the unit; RET 0x4
INIT = 0x64FC20                             # (the path record), RET 0x4
UNLINK = 0x64C370                           # (the unit), RET 0x4
LINE = 0xD2                                 # PUSH 0xd2 at 0x64c45a
TEXT = 0x6CC837                             # PUSH 0x6cc837 at 0x64c465
SITE = 0x64C464                             # the word CALL 0x408090 pushes, and hands back
EXIT_CODE = -1                              # PUSH -0x1 at 0x64c472
LINE_SITE = 0x408090                        # hands back its own call site
REPORT = 0x408A60                           # (the text, the site), those three words the caller takes back
EXIT = 0x681E09                             # exit(code)
TYPE_WORD = 0x0                             # MOV ECX,dword ptr [EAX] at 0x64c479
UNIT_PATH = 0x2C                            # the path record both paths go through
UNIT_NEAR = 0x30                            # a witness above it and one below
UNIT_BELOW = 0x4
SIMPLE_SITE = 0x64C493                      # the word CALL 0x64c48e pushes on the other path
DYNAMIC_TYPES = (2, 4, 5)                   # the types the dynamic path answers for
SIMPLE_MAX = 3                              # JLE at 0x64c483 under a signed compare
DYNAMIC_MAX = 5                             # JLE at 0x64c488
ARGUMENT_WORDS = 1
CALLS_WORD = 1
STACK_DEPTH = 12                            # EBP's slot, then ESI's or the dead unit word
CALL_LIMIT = 60_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
WINDOW_BASE = ENTRY_ESP - STACK_DEPTH
UNITS = emu.HEAP + 0x2300_0000              # the records this oracle plants, at fixed addresses
PATHS = emu.HEAP + 0x2400_0000
NEAR_PATH = emu.HEAP + 0x2500_0000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def mask(value):
    return value & 0xFFFF_FFFF


def signed(value):
    """What game.exe's two JLEs compare against: 3 and 5 are compared signed."""
    return value - 0x1_0000_0000 if value & 0x8000_0000 else value


def pattern(size, seed):
    """Bytes with no zero in them, so a written byte shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def incoming_of(case):
    """The registers its caller leaves behind: the unit comes on the stack, not in one."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed), "ecx": mask(0x3300_0000 + seed),
            "edx": mask(0x5D00_0000 + seed), "esi": mask(0x6000_0000 + seed),
            "edi": mask(0x1200_0000 + seed), "ebp": mask(0x7FFE_0000 + seed)}


def is_dynamic(type_word, mutation=None):
    """Which of the two paths the type word takes: the dynamic one or the simple one."""
    value = signed(mask(type_word))
    if type_word == 2 and mutation != "type_two_takes_the_other_path":
        return True
    floor = SIMPLE_MAX - 1 if mutation == "three_is_not_a_boundary" else SIMPLE_MAX
    ceiling = DYNAMIC_MAX + 1 if mutation == "upper_bound_is_six" else DYNAMIC_MAX
    if value <= floor:
        return False
    return value <= ceiling


def expectation_of(case, mutation=None):
    """The calls, the words this oracle reads and the seven registers, all from one reading."""
    incoming = dict(incoming_of(case))
    unit = mask(case["unit"])
    outgoing = dict(incoming)

    if not unit:
        outgoing["ebp"] = mask(ENTRY_ESP - 4)               # the frame EBP points at; no POP runs there
        line = 0xF2 if mutation == "error_line_is_not_that" else LINE
        text_word = mask(0x6CC838) if mutation == "report_text_is_another_string" else TEXT
        code = 0 if mutation == "exit_code_is_not_minus_one" else EXIT_CODE
        outgoing["eax"] = mask(case["report_answer"])       # the report's answer, nothing overwrites it
        return {"calls": [("line", (mask(line),)), ("report", (text_word, SITE)), ("exit", (mask(code),))],
                "registers": outgoing, "stopped": True, "dynamic": False, "linked": False,
                "words": {}, "path_words": {}}

    dynamic = is_dynamic(mask(case["type_word"]), mutation)
    slot = UNIT_PATH - 4 if mutation == "path_offset_is_one_word_lower" else UNIT_PATH
    near_slot = slot != UNIT_PATH                           # a mutant reads the word below it instead
    path = mask(case["near_path"] if near_slot else case["path"])
    first_word = mask(case["first_word"])
    tested_word = mask(case["near_first_word"]) if near_slot else first_word

    words = {TYPE_WORD: mask(case["type_word"]), UNIT_BELOW: mask(case["below"]),
             UNIT_PATH: mask(case["path"]), UNIT_NEAR: mask(case["above"])}
    linked = (tested_word != 0) or mutation == "first_word_test_dropped"
    cleared = dynamic and mutation != "clear_goes_missing"
    if not dynamic and mutation == "simple_path_clears_too":
        cleared = True

    type_word = mask(case["type_word"])               # MOV ECX,[EAX] at 0x64c479 and nothing after it
    outgoing["ecx"] = type_word                       # so that word is ECX both at the calls and on return
    calls = []
    if dynamic:
        if linked:
            calls.append(("unlink", (unit, type_word, incoming["edx"])))
        answer = mask(case["unlink_answer"]) if linked and mutation != "unlink_answer_is_ignored" else unit
        outgoing["eax"] = answer
        if mutation == "esi_leaves_with_the_path":
            outgoing["esi"] = path                         # what ESI holds until POP ESI at 0x64c4ac
    else:
        outgoing["eax"] = unit if mutation == "init_call_goes_missing" else mask(case["init_answer"])
        if mutation != "init_call_goes_missing":
            calls.append(("init", (path, type_word, incoming["edx"])))

    path_words = {0x0: 0 if cleared else first_word, 0x4: mask(case["path_witness"]),
                  0x8: mask(case["path_near"])}
    return {"calls": calls, "registers": outgoing, "stopped": False, "dynamic": dynamic,
            "linked": linked and dynamic, "words": words, "path_words": path_words}


def expected_window(case, want):
    """The twelve bytes below the entry, lowest address first: EBP's saved slot last."""
    incoming = incoming_of(case)
    if want["dynamic"]:
        below = mask(case["unit"]) if want["linked"] else None   # nothing is pushed without an unlink
        middle = mask(incoming["esi"])                           # its own PUSH ESI at 0x64c497
    else:
        below = SIMPLE_SITE                                      # the word CALL 0x64c48e pushed
        middle = mask(case["path"])                              # and the word FUN_0064fc20 was given
    blocks = [below, middle, mask(incoming["ebp"])]
    return b"".join(mask(value).to_bytes(4, "little") if value is not None else pattern(4, case["seed"])
                    for value in blocks)


def fixed_cases():
    """A null unit and one case per type word on either side of both compares."""
    def case(number, type_word, first_word=0x1234_5678):
        place = number if number is not None else -1        # the null unit's own record is unused
        seed = mask(0x1F0 * place + 83)
        return {"seed": seed, "unit": mask(UNITS + 0x40 * (place + 1)) if type_word is not None else 0,
                "type_word": mask(type_word or 0), "below": mask(0xA5A5_0000 + seed),
                "near_path": NEAR_PATH, "above": mask(0x1357_9BDF ^ seed),
                "path": mask(PATHS + 0x40 * (place + 1)), "first_word": mask(first_word),
                "near_first_word": mask(0x5A5A_0000 ^ seed), "path_witness": mask(0xC0FF_0000 + seed),
                "path_near": mask(0x0BADC0DE ^ seed), "unlink_answer": mask(0x7700_0000 + seed),
                "init_answer": mask(0x4D00_0000 + seed), "report_answer": mask(0x9000_0000 + seed)}

    return (case(None, None),                        # a null unit runs the internal error
            case(0, 2),                              # type 2 takes the dynamic path
            case(1, 2, first_word=0),                # and one whose first word is clear still clears it
            case(2, 4),                              # as do 4 ...
            case(3, 5),                              # ... and 5
            case(4, 6),                              # 6 is past the second compare
            case(5, 3),                              # and 3 is under the first
            case(6, 1),                              # as are 0 and 1
            case(7, 0),
            case(8, mask(0xFFFF_FFFF)))             # a negative type word stays under that compare)


def random_case(rng):
    """Any type word, any path record and both scripted answers."""
    seed = mask(rng.getrandbits(24))
    return {"seed": seed, "unit": mask(UNITS + 4 * rng.randrange(0x100)),
            "type_word": rng.choice((*DYNAMIC_TYPES, 0, 1, 3, 6, 7, mask(rng.getrandbits(32)))),
            "below": rng.getrandbits(32), "near_path": NEAR_PATH, "above": rng.getrandbits(32),
            "path": mask(PATHS + 4 * rng.randrange(0x100)),
            "first_word": rng.choice((0, 1, mask(rng.getrandbits(32)))),
            "near_first_word": rng.getrandbits(32), "path_witness": rng.getrandbits(32),
            "path_near": rng.getrandbits(32), "unlink_answer": rng.getrandbits(32),
            "init_answer": rng.getrandbits(32), "report_answer": rng.getrandbits(32)}


class Rig:
    """One emulator with the two callees and the three error helpers hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.answers = {}
        self.stopped_at = None
        machine = self.machine
        for address in (INIT, UNLINK):
            machine.hook(address, lambda holder, at=address: self.on_call(holder, at), CALLS_WORD)
        for address in (LINE_SITE, REPORT):
            machine.hook(address, lambda holder, at=address: self.on_error(holder, at), 0)
        machine.hook(EXIT, self.on_exit, 0)

    def on_call(self, machine, address):
        """Record what it is given and answer from the case."""
        name = "unlink" if address == UNLINK else "init"
        self.calls.append((name, (mask(machine.arg(0)), mask(machine.mu.reg_read(UC_X86_REG_ECX)),
                                  mask(machine.mu.reg_read(UC_X86_REG_EDX)))))
        return mask(self.answers[name])

    def on_error(self, machine, address):
        """The line it was given and the report's two words; the site back is this call's own."""
        if address == LINE_SITE:
            self.calls.append(("line", (mask(machine.arg(0)),)))
            return machine.r32(mask(machine.mu.reg_read(UC_X86_REG_ESP)))   # the CALL pushed that here
        self.calls.append(("report", (mask(machine.arg(0)), mask(machine.arg(1)))))
        return mask(self.answers["report"])

    def on_exit(self, machine):
        """It stops the run and takes a snapshot of the registers at that point."""
        self.calls.append(("exit", (mask(machine.arg(0)),)))
        self.stopped_at = {name: mask(machine.mu.reg_read(CONSTANTS[name])) for name in REGISTERS}
        machine.mu.emu_stop()


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        rig.calls = []
        rig.stopped_at = None
        rig.answers = {"init": mask(case["init_answer"]), "unlink": mask(case["unlink_answer"]),
                       "report": mask(case["report_answer"])}
        unit, path = mask(case["unit"]), mask(case["path"])
        near = mask(case["near_path"])
        rig.machine.mu.mem_write(WINDOW_BASE, pattern(STACK_DEPTH, case["seed"]))
        if unit:
            rig.machine.w32(unit + TYPE_WORD, mask(case["type_word"]))
            rig.machine.w32(unit + UNIT_BELOW, mask(case["below"]))
            rig.machine.w32(unit + UNIT_PATH, path)
            rig.machine.w32(unit + UNIT_NEAR, mask(case["above"]))
            rig.machine.w32(path, mask(case["first_word"]))
            rig.machine.w32(path + 0x4, mask(case["path_witness"]))
            rig.machine.w32(path + 0x8, mask(case["path_near"]))
        if near:
            rig.machine.w32(near, mask(case["near_first_word"]))

        incoming = incoming_of(case)
        rig.machine.call(FUNC, unit, limit=CALL_LIMIT, ecx=incoming["ecx"], edx=incoming["edx"],
                         regs={name: incoming[name] for name in ("eax", "ebx", "esi", "edi", "ebp")})
        want = expectation_of(case, mutation)
        where = (f"case {number} FUN_{FUNC:08x} unit={unit:#x} type={case['type_word']:#x} path={path:#x}")

        if rig.calls != want["calls"]:
            return f"{where} calls: got={rig.calls} want={want['calls']}"

        outgoing = {name: mask(want["registers"][name]) for name in REGISTERS}
        found_registers = ({name: mask(rig.machine.mu.reg_read(CONSTANTS[name])) for name in REGISTERS}
                           if not want["stopped"] else dict(rig.stopped_at))
        for name in REGISTERS:
            if found_registers[name] != outgoing[name]:
                place = " at the exit call" if want["stopped"] else ""
                return (f"{where} {name.upper()}{place}: got={found_registers[name]:#x} "
                        f"want={outgoing[name]:#x}")
        if want["stopped"]:
            continue                                       # it never returns, so no frame or ESP to read

        for offset, expected in want["words"].items():
            found = mask(rig.machine.r32(unit + offset))
            if found != mask(expected):
                return (f"{where} [unit+{offset:#x}]: got={found:#x} want={mask(expected):#x}"
                        f" {'type word' if offset == TYPE_WORD else 'witness'}")
        for offset, expected in want["path_words"].items():
            found = mask(rig.machine.r32(path + offset))
            if found != mask(expected):
                return (f"{where} [path+{offset:#x}]: got={found:#x} want={mask(expected):#x}"
                        f" {'first word' if offset == 0 else 'witness'}")

        want_esp = ENTRY_ESP if mutation == "return_pops_no_word" else ENTRY_ESP + 4 * (1 + ARGUMENT_WORDS)
        found_esp = mask(rig.machine.mu.reg_read(UC_X86_REG_ESP))
        if found_esp != mask(want_esp):
            return f"{where} esp: got={found_esp:#x} want={mask(want_esp):#x}"

        want_window = expected_window(case, want)
        found_window = bytes(rig.machine.mu.mem_read(WINDOW_BASE, STACK_DEPTH))
        if found_window != want_window:
            position = next(offset for offset in range(STACK_DEPTH) if found_window[offset] != want_window[offset])
            return (f"{where} frame at 0x{WINDOW_BASE + position:x}: got={found_window[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("error_line_is_not_that", "report_text_is_another_string", "exit_code_is_not_minus_one",
             "type_two_takes_the_other_path", "three_is_not_a_boundary", "upper_bound_is_six",
             "path_offset_is_one_word_lower", "first_word_test_dropped", "clear_goes_missing",
             "simple_path_clears_too", "unlink_answer_is_ignored", "init_call_goes_missing",
             "esi_leaves_with_the_path", "return_pops_no_word")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_path_free ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()