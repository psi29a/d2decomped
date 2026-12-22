# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's unit mode send at FUN_005484b0 against a model of it.

Run: cd tools/emu && ./.venv/bin/python unit_mode_send.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005484b0

    005484b0  PUSH EBP                       ; a frame, four registers kept, one stack word
    005484b1  MOV EBP,ESP
    005484b3  PUSH ECX                       ; ECX the client is saved at [EBP-4] ...
    005484b4  PUSH EBX
    005484b5  MOV EBX,EDX                    ; ... and EDX the unit
    005484b7  TEST EBX,EBX
    005484b9  PUSH ESI
    005484ba  PUSH EDI
    005484bb  MOV dword ptr [EBP - 0x4],ECX
    005484be  JNZ 0x005484c4
    005484c0  XOR ESI,ESI                    ; a null unit means mode 0 ...
    005484c2  JMP 0x005484c7
    005484c4  MOV ESI,dword ptr [EBX + 0x10] ; ... otherwise the unit's mode at +0x10
    005484c7  LEA EAX,[ESI + ESI*0x2]        ; three per row, so 12 bytes each
    005484ca  MOV EDI,dword ptr [EAX*0x4 + 0x7319e8]
    005484d1  TEST EDI,EDI                   ; ... and an empty row sends nothing at all
    005484d3  JZ 0x0054850b
    005484d5  PUSH EDI
    005484d6  CALL dword ptr [0x006cc34c]    ; IsBadCodePtr (emu.w_IsBadCodePtr, one word)
    005484dc  TEST EAX,EAX
    005484de  JZ 0x005484ff                  ; a good pointer carries on ...
    005484e0  PUSH 0x148                     ; ... a bad one runs the internal error at line 0x148
    005484e5  CALL 0x00408090                ; which hands back its own call site
    005484ea  PUSH EAX
    005484eb  PUSH 0x6cc837
    005484f0  CALL 0x00408a60                ; ... reported, those three words the caller takes back
    005484f5  ADD ESP,0xc
    005484f8  PUSH -0x1
    005484fa  CALL 0x00681e09                ; exit(-1)
    005484ff  MOV ECX,dword ptr [EBP + 0x8]  ; the row's own stack word, then the mode ...
    00548502  PUSH ESI
    00548503  PUSH ECX
    00548504  MOV ECX,dword ptr [EBP - 0x4] ; the client and the unit back in their registers
    00548507  MOV EDX,EBX
    00548509  CALL EDI                       ; which takes both words itself (RET 0x8 at 0x548296)
    0054850b  POP EDI
    0054850c  POP ESI
    0054850d  POP EBX
    0054850e  MOV ESP,EBP
    00548510  POP EBP
    00548511  RET 0x4

(`Disasm 005484B0..00548530`, `Disasm 00548180..005481C0` and `Disasm 00548260..005482A0`
for a row function's frame and its `RET 0x8`, and `XrefsTo 005484B0`, read on 2026-12-22.
Both call sites are unconditional: `FUN_00580860` at 0x5808f3 and `FUN_00571f90` at
0x572283, which is names.tsv:2422's pair. player-frontier.md:111 said "called (client,
mode)" without the mode's source word, the null unit's mode 0 or what each register leaves.)

The claim is that `FUN_005484b0` takes the client in ECX, the unit in EDX and one stack
word (`RET 0x4`), reads the unit's mode at `+0x10` — a null unit means mode 0 — indexes the
12-byte row table at `0x7319e8` with it, and sends nothing when that row's function is
null. Otherwise IsBadCodePtr gets the row pointer: a nonzero answer there runs the internal
error at line 0x148 with the text at 0x6cc837 on the site `CALL FUN_00408090` hands back and
exits with -1. A good one calls it with the client in ECX, the unit in EDX and two stack
words, this function's own word first and the mode second; the row takes both back itself.
All four kept registers come back as they came in, EDX keeps the unit and EAX comes back
with the row's answer where one ran, with 3 times the mode on an empty row and with the
report's answer where the run stops at the exit call.

Observables are every call in order with what it is given (the words and ECX, EDX at each),
the seven registers where the run stops — the exit call, or the function's own `RET` —
`ESP` on the way out, the four dwords of the unit around `+0x10` (`+0x8`, `+0xc`, `+0x10`
and `+0x14`, all of them only read) and of the table row itself, plus the twenty bytes below the entry: the
saved EDI, ESI, EBX, ECX and EBP. `--mutation-check` plants one defect at a time in the model:
`null_unit_sends_nothing`, `mode_word_read_elsewhere`, `row_stride_is_a_dword`,
`null_row_still_sends`, `bad_code_check_dropped`, `bad_code_is_given_another_pointer`,
`error_line_is_not_that`, `report_text_is_another_string`, `exit_code_is_not_minus_one`,
`send_loses_the_mode_word`, `send_swaps_client_and_unit`, `row_answer_is_ignored`,
`esi_leaves_with_the_mode` and `return_pops_no_word`.

d2d has no counterpart of this function (no `unit_mode_send` in components/, apps/ or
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

FUNC = 0x5484B0                             # ECX the client, EDX the unit, one stack word
ROW_TABLE = 0x7319E8                        # LEA EAX,[ESI+ESI*2] then [EAX*4 + 0x7319e8]: 12 bytes a row
ROW_A = 0x548180                            # unit_mode_send_move (player-frontier.md:107), RET 0x8
ROW_B = 0x548350                            # unit_mode_send_still (player-frontier.md:109)
BAD_CODE_SLOT = 0x6CC34C                    # CALL dword ptr [0x6cc34c]: IsBadCodePtr, one word
LINE = 0x148                                # PUSH 0x148 at 0x5484e0
TEXT = 0x6CC837                             # PUSH 0x6cc837 at 0x5484eb
SITE = 0x5484EA                             # the word CALL 0x408090 pushes, and hands back
EXIT_CODE = -1                              # PUSH -0x1 at 0x5484f8
LINE_SITE = 0x408090                        # hands back its own call site
REPORT = 0x408A60                           # (the text, the site), those three words the caller takes back
EXIT = 0x681E09                             # exit(code)
MODE_OFFSET = 0x10                          # MOV ESI,[EBX+0x10] at 0x5484c4
MODE_NEAR = 0xC                              # one word below it, and witnesses either side
MODE_BELOW = 0x8
MODE_ABOVE = 0x14
UNITS = emu.HEAP + 0x2600_0000               # the unit records this oracle plants
ROW_WORDS = 2                               # the row takes both words back (RET 0x8 at 0x548296)
ARGUMENT_WORDS = 1
CALLS_WORD = 1
STACK_DEPTH = 20                            # the four saved registers and nothing else
CALL_LIMIT = 60_000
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
    """The registers its caller leaves behind: ECX the client, EDX the unit."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed), "ecx": mask(case["client"]),
            "edx": mask(case["unit"]), "esi": mask(0x6000_0000 + seed),
            "edi": mask(0x1200_0000 + seed), "ebp": mask(0x7FFE_0000 + seed)}


def row_of(mode, mutation=None):
    """Which table slot the mode indexes: 12 bytes a row, or one word under that mutant."""
    stride = 4 if mutation == "row_stride_is_a_dword" else 12
    return mask(ROW_TABLE + stride * mask(mode))


def row_name(entry):
    """Which hooked row function a table entry is, so a call can name it."""
    return {mask(ROW_A): "row_a", mask(ROW_B): "row_b"}.get(mask(entry))


def expectation_of(case, mutation=None):
    """The calls, the words this oracle reads and the seven registers, all from one reading."""
    incoming = dict(incoming_of(case))
    unit, client = mask(case["unit"]), mask(case["client"])
    outgoing = dict(incoming)
    outgoing["edx"] = unit                               # MOV EDX,EBX at 0x548507 and nothing after

    if not unit:
        read_mode = 0                                   # a null unit means mode 0 (XOR ESI,ESI)
        if mutation == "null_unit_sends_nothing":
            return {"calls": [], "registers": outgoing, "stopped": False, "row_word": mask(case["entry"])}
    else:
        read_mode = mask(case["near"]) if mutation == "mode_word_read_elsewhere" else mask(case["mode"])

    planted = mask(case["entry"])                       # what that slot holds either way
    indexed = row_of(read_mode)                         # the slot reality indexes either way
    entry = planted if mask(indexed) == mask(row_of(read_mode, mutation)) else mask(case["other"])
    if not entry and mutation == "null_row_still_sends":
        entry = mask(ROW_A)                             # a defect that sends through an empty row
    if not entry:
        outgoing["eax"] = mask(3 * read_mode)           # LEA EAX,[ESI+ESI*2] is all it holds there
        return {"calls": [], "registers": outgoing, "stopped": False, "row_word": planted}

    calls = [("bad_code", (0 if mutation == "bad_code_is_given_another_pointer" else entry,))]
    bad = mask(case["bad"]) != 0 and mutation != "bad_code_check_dropped"
    if not bad:
        word = mask(case["word"])
        first, second = (unit, client) if mutation == "send_swaps_client_and_unit" else (client, unit)
        mode_word = 0 if mutation == "send_loses_the_mode_word" else read_mode
        calls.append((row_name(entry), (word, mode_word, first, second)))
        outgoing["eax"] = unit if mutation == "row_answer_is_ignored" else mask(case["row_answer"])
        if mutation == "esi_leaves_with_the_mode":
            outgoing["esi"] = read_mode
        return {"calls": calls, "registers": outgoing, "stopped": False, "row_word": planted}

    outgoing["ebp"] = mask(ENTRY_ESP - 4)               # the frame EBP points at; no POP runs there
    outgoing["ebx"] = unit                              # MOV EBX,EDX and nothing pops it yet
    outgoing["esi"] = read_mode                         # MOV ESI,[EBX+0x10] likewise
    outgoing["edi"] = entry                             # and the row pointer it loaded
    line = 0x1F3 if mutation == "error_line_is_not_that" else LINE
    text_word = mask(0x6CC838) if mutation == "report_text_is_another_string" else TEXT
    code = 0 if mutation == "exit_code_is_not_minus_one" else EXIT_CODE
    outgoing["eax"] = mask(case["report_answer"])       # the report's answer, nothing overwrites it
    calls += [("line", (mask(line),)), ("report", (text_word, SITE)), ("exit", (mask(code),))]
    return {"calls": calls, "registers": outgoing, "stopped": True, "row_word": planted}


def expected_window(case):
    """The twenty bytes below the entry: EDI's, ESI's, EBX's, ECX's and EBP's saved slots."""
    incoming = incoming_of(case)
    blocks = (incoming["edi"], incoming["esi"], incoming["ebx"], incoming["ecx"], incoming["ebp"])
    return b"".join(mask(value).to_bytes(4, "little") for value in blocks)


def fixed_cases():
    """A null unit, an empty row, a bad pointer and the sends that carry on."""
    def case(number, unit=True, mode=3, entry=ROW_A, bad=0):
        seed = mask(0x1F0 * number + 89)
        return {"seed": seed, "client": mask(0x4A00_0000 + number),
                "unit": mask(UNITS + 0x40 * (number + 1)) if unit else 0,
                "mode": mask(mode), "below": mask(0xA5A5_0000 + seed),
                "near": mask(0x0F00_0000 ^ seed),
                "word": mask(0x0C00_0000 + seed), "entry": mask(entry),
                "other": mask(ROW_B if entry != ROW_B else ROW_A), "bad": mask(bad),
                "row_answer": mask(0x7700_0000 + seed), "report_answer": mask(0x9000_0000 + seed)}

    return (case(0, unit=False),                 # a null unit means mode 0 and still sends row 0
            case(1),                             # a good pointer sends the row its two words
            case(2, entry=0),                    # an empty row sends nothing at all
            case(3, bad=1),                      # a bad pointer runs the internal error
            case(4, mode=6),                     # another mode of the same table
            case(5, mode=0x40),                  # and one far enough to tell the stride apart
            case(6, unit=False, entry=ROW_B, bad=0))


def random_case(rng):
    """Any client and unit, any mode up to a readable row and both scripted answers."""
    seed = mask(rng.getrandbits(24))
    return {"seed": seed, "client": rng.choice((mask(rng.getrandbits(32)), UNITS + 0x10)),
            "unit": rng.choice((0, mask(UNITS + 4 * rng.randrange(0x100)))),
            "mode": rng.choice((0, 1, 3, 6, 0x40, 0x100, mask(rng.getrandbits(15)))),
            "below": rng.getrandbits(32), "near": rng.getrandbits(32), "word": rng.getrandbits(32),
            "entry": rng.choice((ROW_A, ROW_B, 0)), "other": mask(ROW_A if rng.randrange(2) else ROW_B),
            "bad": rng.choice((0, 0, 1)), "row_answer": rng.getrandbits(32),
            "report_answer": rng.getrandbits(32)}


class Rig:
    """One emulator with the two row functions and the three error helpers hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.answers = {}
        self.stopped_at = None
        machine = self.machine
        for address in (ROW_A, ROW_B):
            machine.hook(address, lambda holder, at=address: self.on_call(holder, at), ROW_WORDS)
        for address in (LINE_SITE, REPORT):
            machine.hook(address, lambda holder, at=address: self.on_error(holder, at), 0)
        machine.hook(EXIT, self.on_exit, 0)
        stub = mask(machine.r32(BAD_CODE_SLOT))          # IsBadCodePtr's own import slot
        machine.slots[stub] = ("IsBadCodePtr", lambda holder: self.on_bad_code(holder))

    def on_call(self, machine, address):
        """Record the row it is given and answer from the case."""
        name = "row_a" if address == ROW_A else "row_b"
        self.calls.append((name, (mask(machine.arg(0)), mask(machine.arg(1)),
                                  mask(machine.mu.reg_read(UC_X86_REG_ECX)),
                                  mask(machine.mu.reg_read(UC_X86_REG_EDX)))))
        return mask(self.answers[name])

    def on_bad_code(self, machine):
        """IsBadCodePtr takes the row pointer and answers from the case; it pops one word."""
        self.calls.append(("bad_code", (mask(machine.arg(0)),)))
        return (mask(self.answers["bad"]), CALLS_WORD)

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
        rig.answers = {"row_a": mask(case["row_answer"]), "row_b": mask(case["row_answer"]),
                       "bad": mask(case["bad"]), "report": mask(case["report_answer"])}
        unit = mask(case["unit"])
        mode = 0 if not unit else mask(case["mode"])      # the row this case's mode indexes
        rig.machine.mu.mem_write(WINDOW_BASE, pattern(STACK_DEPTH, case["seed"]))
        if unit:
            rig.machine.w32(unit + MODE_BELOW, mask(case["below"]))
            rig.machine.w32(unit + MODE_NEAR, mask(case["near"]))
            rig.machine.w32(unit + MODE_OFFSET, mask(mode))
            rig.machine.w32(unit + MODE_ABOVE, mask(0x1357_9BDF ^ case["seed"]))
        slot = mask(ROW_TABLE + 12 * mode)
        rival = mask(ROW_TABLE + (4 if mutation == "row_stride_is_a_dword" else 12) * mode)
        rig.machine.w32(slot, mask(case["entry"]))
        if rival != slot:
            rig.machine.w32(rival, mask(case["other"]))

        incoming = incoming_of(case)
        rig.machine.call(FUNC, mask(case["word"]), limit=CALL_LIMIT, ecx=incoming["ecx"],
                         edx=incoming["edx"],
                         regs={name: incoming[name] for name in ("eax", "ebx", "esi", "edi", "ebp")})
        want = expectation_of(case, mutation)
        where = (f"case {number} FUN_{FUNC:08x} client={incoming['ecx']:#x} unit={unit:#x} "
                 f"mode={mode:#x}")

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
            continue                                     # it never returns, so no frame or ESP to read

        found_slot = mask(rig.machine.r32(slot))
        if found_slot != mask(want["row_word"]):
            return (f"{where} [table row]: got={found_slot:#x} want={mask(want['row_word']):#x}")
        if unit:
            witnesses = {MODE_BELOW: mask(case["below"]), MODE_NEAR: mask(case["near"]),
                         MODE_OFFSET: mask(mode), MODE_ABOVE: mask(0x1357_9BDF ^ case["seed"])}
            for offset, expected in witnesses.items():
                found = mask(rig.machine.r32(unit + offset))
                if found != expected:
                    return (f"{where} [unit+{offset:#x}]: got={found:#x} want={expected:#x} witness")

        want_esp = ENTRY_ESP if mutation == "return_pops_no_word" else ENTRY_ESP + 4 * (1 + ARGUMENT_WORDS)
        found_esp = mask(rig.machine.mu.reg_read(UC_X86_REG_ESP))
        if found_esp != mask(want_esp):
            return f"{where} esp: got={found_esp:#x} want={mask(want_esp):#x}"

        want_window = expected_window(case)
        found_window = bytes(rig.machine.mu.mem_read(WINDOW_BASE, STACK_DEPTH))
        if found_window != want_window:
            position = next(offset for offset in range(STACK_DEPTH) if found_window[offset] != want_window[offset])
            return (f"{where} frame at 0x{WINDOW_BASE + position:x}: got={found_window[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("null_unit_sends_nothing", "mode_word_read_elsewhere", "row_stride_is_a_dword",
             "null_row_still_sends", "bad_code_check_dropped", "bad_code_is_given_another_pointer",
             "error_line_is_not_that", "report_text_is_another_string", "exit_code_is_not_minus_one",
             "send_loses_the_mode_word", "send_swaps_client_and_unit", "row_answer_is_ignored",
             "esi_leaves_with_the_mode", "return_pops_no_word")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_mode_send ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()