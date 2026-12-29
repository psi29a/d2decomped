# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's monster skill reset at FUN_005a7b30 against a model of it.

Run: cd tools/emu && ./.venv/bin/python monster_skill_reset.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005a7b30

    005a7b30  PUSH EBP                       ; a frame, one stack word and nothing saved
10→    005a7b31  MOV EBP,ESP
    005a7b33  SUB ESP,0x20                   ; the eight-word record below it
    005a7b36  PUSH 0x0                       ; ... its current skill: FUN_00620210(unit, 0)
20→    005a7b38  PUSH ESI                       ; the unit in ESI, an argument this body never sets
    005a7b39  CALL 0x00620210                ; which runs for real: collision.md:1284
    005a7b3e  TEST EDI,EDI                   ; ... and the mode in EDI says whether death counts
30→    005a7b40  JZ 0x005a7b5d
    005a7b42  CMP EDI,0xc
    005a7b45  JZ 0x005a7b5d                  ; modes 0 and 0xc file whatever the unit is doing
40→    005a7b47  MOV ECX,ESI
    005a7b49  CALL 0x005541b0                ; the dead test (combat.md:126), ECX the unit
    005a7b4e  TEST EAX,EAX
    005a7b50  JZ 0x005a7b5d                  ; any other mode files a living unit only
50→    005a7b52  MOV EAX,0x1                    ; a dead unit under another mode blocks it
    005a7b57  MOV ESP,EBP
60→    005a7b59  POP EBP
    005a7b5a  RET 0x4
70→    005a7b5d  MOV ECX,dword ptr [EBP + 0x8]  ; the stack word comes back for this call ...
    005a7b60  XOR EAX,EAX                    ; ... and fills the record's eight words
    005a7b62  MOV dword ptr [EBP - 0x20],EAX
    005a7b65  MOV dword ptr [EBP - 0x1c],EAX
80→    005a7b68  LEA EDX,[EBP - 0x20]
    005a7b6b  MOV dword ptr [EBP - 0x18],EAX
    005a7b6e  MOV dword ptr [EBP - 0x14],EAX
    005a7b71  MOV dword ptr [EBP - 0x10],EAX
90→    005a7b74  MOV dword ptr [EBP - 0xc],EAX
    005a7b77  MOV dword ptr [EBP - 0x8],EAX
    005a7b7a  MOV dword ptr [EBP - 0x4],EAX
100→    005a7b7d  MOV dword ptr [EBP - 0x1c],ESI ; the record: a kind of 1 and then the unit
    005a7b80  MOV dword ptr [EBP - 0x20],0x1
    005a7b87  CALL 0x005a73e0                ; the NU start, which reads its record's +4 as a unit
                                             ; (0x5a7521) and returns with no word of its own
    005a7b8c  XOR EAX,EAX                    ; so filing answers 0
110→    005a7b8e  MOV ESP,EBP
    005a7b90  POP EBP
    005a7b91  RET 0x4

(`Disasm 005A7B30..005A7BD0`, `Disasm 00620210..00620260`, `Disasm 00643990..00643A10`,
`Disasm 005A7520..005A7560` and `XrefsTo 005A7B30`, read on 2026-12-22. FUN_00620210 is
collision.md:1284's `(unit, node)`, which stores its word at the skill-list header's +0x10
(names.tsv `skill_list_set_current` at 0x643990) and takes a null unit as fatal at line 0x653.)

The claim is that `FUN_005a7b30` takes its unit in ESI, a mode word in EDI and one stack
word, clears the unit's current skill through `FUN_00620210(unit, 0)`, files the NU start on
the record `{1, unit}` unless the mode is neither 0 nor 0xc and the dead test answers nonzero,
and answers 1 for that blocked case and 0 otherwise. Three callers reach it by an
unconditional call: `FUN_005a7ba0` at 0x5a7bc0 and `FUN_005a7be0` at 0x5a7c00, each having
just computed its unit's mode in EDI, and `FUN_005a7c20` at 0x5a7dfd. None reads its answer.

Observables are every call in order with what it is given (the dead test's ECX and EDX, the
NU start's ECX and the eight dwords of the record it points at), the seven registers where
the run stops — `exit`, which only a null unit reaches — or returns, the current-skill word
of the skill list the unit's +0xa8 names (and its neighbour at +0x14 as a witness), plus the
fifty-six bytes of its own frame below the entry: what each call left where it pushed a return
address, the two words it pushes itself, those eight record words and its saved EBP. `--mutation-check` plants one defect at a
time in the model: `null_unit_still_files`, `error_line_is_not_that`,
`exit_code_is_not_minus_one`, `skill_list_is_not_cleared`, `mode_gate_is_never_asked`,
`free_modes_are_gated_too`, `dead_answer_comes_from_the_other_script`,
`blocked_answer_is_not_one`, `filed_answer_is_not_zero`, `record_type_word_is_not_one`,
`record_carries_the_mode_not_the_unit`, `record_tail_keeps_what_was_there`,
`second_call_takes_the_unit_not_the_word` and `registers_keep_what_they_came_with`.

d2d has no counterpart of this function (no `monster_skill_reset` in components/, apps/ or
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

FUNC = 0x5A7B30                             # ESI the unit, EDI the mode, one stack word
DEAD_TEST = 0x5541B0                        # FUN_005541b0, ECX the unit, a plain RET
MODE_START = 0x5A73E0                       # the NU start; its record's +4 is a unit (0x5a7521)
LINE_SITE = 0x408090                        # hands back its own call site
REPORT = 0x408A60                           # (the text, the site)
EXIT = 0x681E09                             # exit(code), reached by a null unit only
ERROR_LINE = 0x653                          # PUSH 0x653 at 0x62021a inside FUN_00620210
TEXT = 0x6CC837                             # PUSH 0x6cc837 at 0x62022a
SITE = 0x620224                             # the word CALL 0x408090 hands back there
CALL_SITE = 0x5A7B3E                        # where our CALL 0x620210 comes back to
AFTER_GATE_CALL = 0x5A7B4E                  # and the two the calls it makes later leave there
AFTER_START_CALL = 0x5A7B8C
INNER_SITE = 0x620247                       # FUN_00620210's CALL 0x643990 comes back there
FREE_MODES = (0x0, 0xC)                     # TEST EDI,EDI at 0x5a7b3e and CMP EDI,0xc at 0x5a7b42
SKILL_LIST_OFFSET = 0xA8                    # MOV ECX,[EAX+0xa8] at 0x62023c: the unit's skill list
CURRENT_SKILL = 0x10                        # the header word FUN_00643990 stores (names.tsv)
LIST_NEIGHBOUR = 0x14                       # one word above it, as a witness
RECORD_WORDS = 8                            # [EBP-0x20] up to [EBP-0x4]
ARGUMENT_WORDS = 1
STACK_DEPTH = 56                            # the frame's fifty-six bytes below the entry
CALL_LIMIT = 60_000
UNITS = emu.HEAP + 0x2600_0000              # the unit records this oracle plants
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
WINDOW_BASE = ENTRY_ESP - STACK_DEPTH
RECORD_WORD = 5                             # where those eight words start in the window's dwords
CALLEE_EBP_SLOT = ENTRY_ESP - 0x34          # where FUN_00620210 pushes EBP, and its own frame
RECORD_ADDRESS = ENTRY_ESP - 0x24           # LEA EDX,[EBP-0x20] at 0x5a7b68: the record it hands over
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
    """The registers its caller leaves behind: ESI the unit, EDI the mode, ECX a word of its own."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed), "ecx": mask(0x5C00_0000 + seed),
            "edx": mask(0x3C00_0000 + seed), "esi": mask(case["unit"]), "edi": mask(case["mode"]),
            "ebp": mask(0x7FFE_0000 + seed)}


def record_words(case, unit):
    """The eight dwords the frame holds for the NU start: a kind of 1, the unit and six zeros."""
    words = [mask(1), unit] + [mask(0)] * (RECORD_WORDS - 2)
    if case.get("tail_kept"):
        at = 4 * RECORD_WORD
        found = pattern(STACK_DEPTH, case["seed"])[at:at + 4 * RECORD_WORDS]
        words[2:] = [int.from_bytes(found[index:index + 4], "little") for index in range(0, 24, 4)]
    if case.get("kind_zeroed"):
        words[0] = mask(0)
    if case.get("mode_carried"):
        words[1] = mask(case["mode"])
    return tuple(words)


def expectation_of(case, mutation=None):
    """The calls, the frame and the seven registers, all from one reading."""
    incoming = dict(incoming_of(case))
    unit, mode, word = mask(case["unit"]), mask(case["mode"]), mask(case["word"])
    outgoing = dict(incoming)

    if not unit:
        if mutation == "null_unit_still_files":
            outgoing["ecx"] = word                                   # and it files without the clear
            outgoing["edx"] = mask(RECORD_ADDRESS)
            calls = [("mode_start", (word, record_words({}, 0)))]
            return {"calls": calls, "registers": outgoing, "stopped": False}
        code = 0 if mutation == "exit_code_is_not_minus_one" else -1
        line = 0x654 if mutation == "error_line_is_not_that" else ERROR_LINE
        outgoing["eax"] = mask(case["report_answer"])               # nothing writes it after the report
        outgoing["ebp"] = mask(CALLEE_EBP_SLOT)                     # FUN_00620210's own frame pointer
        calls = [("line", (mask(line),)), ("report", (TEXT, SITE)), ("exit", (mask(code),))]
        return {"calls": calls, "registers": outgoing, "stopped": True}

    free = () if mutation == "free_modes_are_gated_too" else FREE_MODES
    asked = mutation != "mode_gate_is_never_asked" and mask(mode) not in free
    answer = mask(case["report_answer"]) if mutation == "dead_answer_comes_from_the_other_script" \
        else mask(case["dead"])
    calls = [("dead", (unit, 0)),] if asked else []                  # EDX keeps the word it left there

    if asked and answer != 0:
        outgoing["eax"] = 0 if mutation == "blocked_answer_is_not_one" else 1
        outgoing["ecx"] = unit                                      # MOV ECX,ESI at 0x5a7b47
        outgoing["edx"] = mask(0)                                   # the word the clear left in EDX
        return {"calls": calls, "registers": outgoing, "stopped": False}

    record = record_words(dict(case, **{"mode_carried": mutation == "record_carries_the_mode_not_the_unit",
                                         "kind_zeroed": mutation == "record_type_word_is_not_one",
                                         "tail_kept": mutation == "record_tail_keeps_what_was_there"}), unit)
    outgoing["eax"] = 1 if mutation == "filed_answer_is_not_zero" else 0
    outgoing["edx"] = mask(RECORD_ADDRESS)                   # LEA EDX,[EBP-0x20], and nothing after it
    outgoing["ecx"] = unit if mutation == "second_call_takes_the_unit_not_the_word" else word
    if mutation == "registers_keep_what_they_came_with":
        outgoing["ecx"] = incoming["ecx"]                           # a defect that reads no ECX at all
    calls.append(("mode_start", (outgoing["ecx"], record)))
    return {"calls": calls, "registers": outgoing, "stopped": False}


def expected_window(case, calls):
    """The fifty-six bytes below the entry, which holds two pushes' homes, the record and call sites."""
    incoming = incoming_of(case)
    found = pattern(STACK_DEPTH, case["seed"])
    names = [name for name, _ in calls]
    words = calls[-1][1][1] if "mode_start" in names else None      # that call's record, not its ECX
    if mask(case["unit"]):
        blocks = [INNER_SITE.to_bytes(4, "little")]                 # its inner call's own return site
    else:
        blocks = [mask(-1).to_bytes(4, "little")]                   # PUSH -1 covers the line word
    blocks += [mask(CALLEE_EBP_SLOT + 0x30).to_bytes(4, "little"), CALL_SITE.to_bytes(4, "little"),
               mask(case["unit"]).to_bytes(4, "little")]
    if words is None:
        blocks.append(mask(AFTER_GATE_CALL if "dead" in names else 0).to_bytes(4, "little"))
    else:
        blocks.append(AFTER_START_CALL.to_bytes(4, "little"))      # a call's own return address there
    for index in range(RECORD_WORD, RECORD_WORD + RECORD_WORDS):
        held = words[index - RECORD_WORD] if words is not None else int.from_bytes(found[4 * index:], "little")
        blocks.append(mask(held).to_bytes(4, "little"))
    blocks.append(mask(incoming["ebp"]).to_bytes(4, "little"))      # the frame's own saved EBP
    return b"".join(blocks)


def fixed_cases():
    """A null unit, the two modes that file whatever the unit is doing, and both answers of a gate."""
    def case(number, unit=True, mode=3, dead=0, listed=True, word=None):
        seed = mask(0x1F0 * number + 89)
        return {"seed": seed, "unit": mask(UNITS + 0x800 * (number + 1)) if unit else 0,
                "mode": mask(mode), "word": mask(0x4A00_0000 + seed) if word is None else mask(word),
                "dead": mask(dead), "report_answer": mask(0x9000_0000 + seed),
                "listed": listed, "list_word": mask(0x1234_0000 + seed),
                "neighbour": mask(0x0F00_0000 ^ seed)}

    return (case(0, unit=False),                 # a null unit is fatal inside the clear
            case(1),                             # another mode on a living unit files
            case(2, mode=0, dead=1),             # mode 0 files whatever the unit is doing
            case(3, mode=0xC, dead=1, listed=False),   # and so does mode 0xc, list or no list
            case(4, mode=5, dead=1),             # another mode on a dead unit blocks it
            case(5, mode=5),                     # and files when the same test answers 0
            case(6, mode=0xC, dead=1),           # mode 0xc again, this time with a list
            case(7, mode=9, word=0))             # and a stack word that names nothing


def random_case(rng):
    """Any unit with or without a skill list, any mode and both scripted answers."""
    seed = mask(rng.getrandbits(24))
    return {"seed": seed, "unit": rng.choice((0, mask(UNITS + 0x800 * (1 + rng.randrange(64))))),
            "mode": rng.choice((0, 0xC, 1, 3, 5, 9, 0x40, mask(rng.getrandbits(15)))),
            "word": rng.choice((0, mask(rng.getrandbits(32)), mask(UNITS + 8))),
            "dead": rng.choice((0, 1)), "report_answer": rng.getrandbits(32),
            "listed": rng.randrange(4) != 0, "list_word": rng.getrandbits(32),
            "neighbour": rng.getrandbits(32)}


class Rig:
    """One emulator with the dead test and the NU start hooked; the clear runs for real."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.answers = {}
        self.stopped_at = None
        machine = self.machine
        machine.hook(DEAD_TEST, self.on_dead_test, 0)
        machine.hook(MODE_START, self.on_mode_start, 0)
        for address in (LINE_SITE, REPORT):
            machine.hook(address, lambda holder, at=address: self.on_error(holder, at), 0)
        machine.hook(EXIT, self.on_exit, 0)

    def on_dead_test(self, machine):
        """The unit it was given and the word EDX still held; the answer comes from the case."""
        self.calls.append(("dead", (mask(machine.mu.reg_read(UC_X86_REG_ECX)),
                                    mask(machine.mu.reg_read(UC_X86_REG_EDX)))))
        return mask(self.answers["dead"])

    def on_mode_start(self, machine):
        """The word ECX and the record EDX points at, copied out where the hook can read it."""
        at = mask(machine.mu.reg_read(UC_X86_REG_EDX))
        record = tuple(mask(machine.r32(at + 4 * index)) for index in range(RECORD_WORDS))
        self.calls.append(("mode_start", (mask(machine.mu.reg_read(UC_X86_REG_ECX)), record)))
        return mask(self.answers["start"])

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


def plant(rig, case):
    """The frame pattern, the unit's skill list pointer and what sits around both."""
    unit = mask(case["unit"])
    rig.machine.mu.mem_write(WINDOW_BASE, pattern(STACK_DEPTH, case["seed"]))
    if not unit:
        return 0
    header = mask(unit + 0x400)
    rig.machine.w32(unit + SKILL_LIST_OFFSET - 4, mask(0xDEAD_0000 ^ case["seed"]))
    rig.machine.w32(unit + SKILL_LIST_OFFSET, header if case["listed"] else 0)
    rig.machine.w32(unit + SKILL_LIST_OFFSET + 4, mask(0xBEEF_0000 ^ case["seed"]))
    rig.machine.w32(header + CURRENT_SKILL, mask(case["list_word"]))
    rig.machine.w32(header + LIST_NEIGHBOUR, mask(case["neighbour"]))
    return header


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        rig.calls = []
        rig.stopped_at = None
        rig.answers = {"dead": mask(case["dead"]), "report": mask(case["report_answer"]),
                       "start": mask(0x7700_0000 ^ case["seed"])}
        header = plant(rig, case)
        incoming = incoming_of(case)

        rig.machine.call(FUNC, mask(case["word"]), limit=CALL_LIMIT, ecx=incoming["ecx"],
                         edx=incoming["edx"],
                         regs={name: incoming[name] for name in ("eax", "ebx", "esi", "edi", "ebp")})
        want = expectation_of(case, mutation)
        where = (f"case {number} FUN_{FUNC:08x} unit={mask(case['unit']):#x} "
                 f"mode={mask(case['mode']):#x} word={mask(case['word']):#x}")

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

        found_window = bytes(rig.machine.mu.mem_read(WINDOW_BASE, STACK_DEPTH))
        want_window = expected_window(case, want["calls"])
        if found_window != want_window:
            position = next(offset for offset in range(STACK_DEPTH)
                            if found_window[offset] != want_window[offset])
            return (f"{where} frame at 0x{WINDOW_BASE + position:x}: got={found_window[position]:#02x} "
                    f"want={want_window[position]:#02x}")
        if want["stopped"]:
            continue                                     # it never returns, so no ESP to read

        if header:
            found_skill = mask(rig.machine.r32(header + CURRENT_SKILL))
            cleared = case["listed"] and mutation != "skill_list_is_not_cleared"
            expected_skill = mask(0) if cleared else mask(case["list_word"])   # a null list keeps its own
            if found_skill != expected_skill:
                return (f"{where} [skill list+{CURRENT_SKILL:#x}]: got={found_skill:#x} "
                        f"want={expected_skill:#x}")
            found_neighbour = mask(rig.machine.r32(header + LIST_NEIGHBOUR))
            if found_neighbour != mask(case["neighbour"]):
                return (f"{where} [skill list+{LIST_NEIGHBOUR:#x}]: got={found_neighbour:#x} "
                        f"want={mask(case['neighbour']):#x} witness")

        want_esp = ENTRY_ESP if mutation == "return_pops_no_word" else ENTRY_ESP + 4 * (1 + ARGUMENT_WORDS)
        found_esp = mask(rig.machine.mu.reg_read(UC_X86_REG_ESP))
        if found_esp != mask(want_esp):
            return f"{where} esp: got={found_esp:#x} want={mask(want_esp):#x}"
    return None


MUTATIONS = ("null_unit_still_files", "error_line_is_not_that", "exit_code_is_not_minus_one",
             "skill_list_is_not_cleared", "mode_gate_is_never_asked", "free_modes_are_gated_too",
             "dead_answer_comes_from_the_other_script", "blocked_answer_is_not_one",
             "filed_answer_is_not_zero", "record_type_word_is_not_one",
             "record_carries_the_mode_not_the_unit", "record_tail_keeps_what_was_there",
             "second_call_takes_the_unit_not_the_word", "registers_keep_what_they_came_with")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} monster_skill_reset ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()