# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's stat-parameter selector at FUN_0065c730 against a model of it.

Run: cd tools/emu && ./.venv/bin/python stat_param_rec.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0065c730

    0065c730  CMP ESI,0x7                    ; a kind in ESI ...
    0065c733  JA 0x0065c778                  ; ... above 7 goes to the last arm
    0065c735  JMP dword ptr [ESI*0x4 + 0x65c780]   ; and the eight below it take that table
    0065c73c  JMP 0x0065c660                 ; kind 0: a callee of its own
    0065c741  CMP EAX,0xc                    ; kind 1: an entry index under twelve ...
    0065c744  JNC 0x0065c74e                 ; ... or the report arm below
    0065c746  SHL EAX,0x4
    0065c749  LEA EAX,[EAX + ECX*0x1 + 0xc]  ; that entry's pointer, and a bare RET
    0065c74d  RET
    0065c74e  PUSH 0x81                      ; the report arm: line 0x81 ...
    0065c753  CALL 0x00408090                ; ... whose call renders this site's word, 0x65c758
    0065c758  PUSH EAX                       ; then the string at 0x6cc837 and that word ...
    0065c759  PUSH 0x6cc837
    0065c75e  CALL 0x00408a60
    0065c763  ADD ESP,0xc
    0065c766  PUSH -0x1                      ; ... and exit(-1)
    0065c768  CALL 0x00681e09
    0065c76d  JMP 0x0065c6d0                 ; kinds 2 and 5: another callee of its own
    0065c772  XOR EAX,EAX                    ; kinds 3 and 4 answer nothing at all
    0065c774  RET
    0065c775  MOV EAX,ECX                    ; kinds 6 and 7 answer the record itself
    0065c777  RET
    0065c778  PUSH 0xaf                      ; a kind above 7 pushes line 0xaf ...
    0065c77d  JMP 0x0065c753                 ; ... and lands on that same report arm

(`DumpBytes 0065C780..0065C7A0` at four bytes a record, read on 2026-12-22, gives the table's eight
entries: kind 0 -> 0x65c73c, kind 1 -> 0x65c741, kinds 2 and 5 -> 0x65c76d, kinds 3 and 4 -> 0x65c772
and kinds 6 and 7 -> 0x65c775.)

    0065c660  TEST ECX,ECX                   ; kind 0's callee: no record at all asserts ...
    0065c662  JNZ 0x0065c680
    0065c664  PUSH 0x79                      ; ... line 0x79 by the same trio, at site 0x65c66b
    0065c666  CALL 0x00408090
    0065c66b  PUSH EAX
    0065c66c  PUSH 0x6cc837
    0065c671  CALL 0x00408a60
    0065c676  ADD ESP,0xc
    0065c679  PUSH -0x1
    0065c67b  CALL 0x00681e09
    0065c680  CMP EAX,0x3                    ; and an index under three takes ...
    0065c683  JNC 0x0065c68d
    0065c685  SHL EAX,0x4
    0065c688  LEA EAX,[EAX + ECX*0x1 + 0x24] ; ... the entry at that record's +0x24 plus 16 a step
    0065c68c  RET                            ; a bare RET, so this tail call's answer is its own
    0065c68d  PUSH 0x7a                      ; an index of three or above reports line 0x7a ...
    0065c68f  JMP 0x0065c666                 ; ... at that same site

    0065c6d0  PUSH EBP                       ; kinds 2 and 5's callee builds three pointers ...
    0065c6d1  MOV EBP,ESP
    0065c6d3  SUB ESP,0xc
    0065c6d6  PUSH ESI
    0065c6d7  LEA ESI,[ECX + 0x30]
    0065c6da  MOV dword ptr [EBP + -0xc],ESI ; ... that record's +0x30, +0x60 and +0x90 in its frame
    0065c6dd  LEA ESI,[ECX + 0x60]
    0065c6e0  ADD ECX,0x90                   ; ... and leaves the record's +0x90 in ECX
    0065c6e6  CMP EDX,0x3                    ; a selector of three or above reports line 0x8f ...
    0065c6e9  MOV dword ptr [EBP + -0x8],ESI
    0065c6ec  MOV dword ptr [EBP + -0x4],ECX
    0065c6ef  POP ESI
    0065c6f0  JC 0x0065c711                  ; ... and one under three carries on
    0065c6f2  PUSH 0x8f
    0065c6f7  CALL 0x00408090                ; site 0x65c6fc for both of its arms
    0065c6fc  PUSH EAX
    0065c6fd  PUSH 0x6cc837
    0065c702  CALL 0x00408a60
    0065c707  ADD ESP,0xc
    0065c70a  PUSH -0x1
    0065c70c  CALL 0x00681e09
    0065c711  CMP EAX,0x3                    ; an index of three or above reports line 0x90 there
    0065c714  JNC 0x0065c721
    0065c716  SHL EAX,0x4
    0065c719  ADD EAX,dword ptr [EBP + EDX*0x4 + -0xc] ; else that entry of the selected sub-record
    0065c71d  MOV ESP,EBP
    0065c71f  POP EBP
    0065c720  RET
    0065c721  PUSH 0x90
    0065c726  JMP 0x0065c6f7

(`Disasm 0065C730..0065C840` and `Disasm 0065C660..0065C730`, read on 2026-12-22. Both callees run
for real here: each only reads its record and asserts through that trio, which is hooked with nothing
popped, and `FUN_00408090` really answers the word its own call pushed (`MOV EAX,[ESP]; RET`,
`Disasm 00408090..004080B0` on that date). `XrefsTo 0065c730` lists one site, a call at 0x660043 in
FUN_0065fec0 that takes ESI from `[EBP+0x8]`, ECX from `[EBP+0x14]`, EDX the value it also keeps in
EDI and EAX a counter, then tests its answer's first word; names.tsv:3864 is the row this rewrites.)

The claim is that this fastcall selector answers a pointer to one 16-byte entry of a unit's stat
parameters: kinds 6 and 7 give the record itself (ECX), kinds 3 and 4 give 0, kind 1 gives `ECX +
EAX*16 + 0xc` for an index under twelve, kind 0 tail-jumps to a callee answering `ECX + EAX*16 +
0x24` for an index under three, and kinds 2 and 5 tail-jump to one that picks between the record's
+0x30, +0x60 and +0x90 by EDX and takes entry EAX of it. Four arms answer: nothing but EAX changes
except on the last kind, where that callee leaves `ECX` at the record's +0x90, and `ESP` comes back
where its own bare `RET` left it. The other four report and exit(-1). Observables: a report's string,
site word, line and exit code, or else the answer and seven registers, `ESP`, the record block left
as it was planted and a window around this call's entry holding the return word and, for kinds 2 and
5, that callee's frame word, its three pointers and the register it saves. Fixed cases walk every
kind under eight, both sides of each index test, all three selectors, a null record with and without
the missing null test kind 1 has, and two kinds above seven. `--mutation-check` plants one defect at
a time in the model: `high_kind_takes_the_last_arm`, `none_kinds_answer_the_record`,
`record_kinds_answer_zero`, `kind_five_goes_to_kind_zero`, `entry_offset_dropped`,
`entry_stride_eight_bytes`, `entry_index_test_signed`, `entry_limit_inclusive`,
`sub_pointer_offsets_shifted`, `sub_selector_reversed`, `sub_selector_limit_inclusive`,
`sub_index_limit_inclusive`, `kind_zero_offset_0xc`, `kind_zero_null_test_dropped`,
`kind_zero_index_limit_inclusive`, `ecx_left_at_the_record`, `edx_clobbered`, `ebp_not_restored`,
`answer_entry_off_by_one`, `report_string_wrong`, `site_word_not_passed_on`,
`exit_code_not_negative_one` and `entry_window_unmodelled`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_PROT_ALL
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x65C730                            # no stack word: ESI a kind, EAX an index, ECX a record
KIND_LIMIT = 0x7                           # a kind above this reports at line 0xAF
ENTRY_OFFSET = 0xC                         # kind 1's entries start there, twelve of them
ENTRY_COUNT = 0xC
SUB_OFFSETS = (0x30, 0x60, 0x90)           # the three sub-records kinds 2 and 5 pick between
KIND_ZERO_OFFSET = 0x24                    # kind 0's callee starts there, three entries deep
ENTRY_BYTES = 16                           # every entry of this family is that wide
REPORT = 0x408A60                          # FUN_00408a60: takes the string and site word, pops nothing
EXIT = 0x681E09                            # FUN_00681e09: exit(-1), which does not come back here
REPORT_TEXT = 0x6CC837                     # the empty string this report hands it
SITE_MAIN = 0x65C758                       # what FUN_00408090 answers for both of its own arms
SITE_KIND_ZERO = 0x65C66B                  # and for kind 0's callee, at both of its arms
SITE_SUB = 0x65C6FC                        # and for kinds 2 and 5's callee, at both of its arms
LINE_HIGH_KIND = 0xAF                      # a kind above seven
LINE_KIND_ONE = 0x81                       # kind 1: an entry index of twelve or above
LINE_NULL_RECORD = 0x79                    # no record at all for kind 0
LINE_KIND_ZERO_INDEX = 0x7A                # its index of three or above
LINE_SUB_SELECTOR = 0x8F                   # kinds 2 and 5: a selector of three or above
LINE_SUB_INDEX = 0x90                      # and an index of three or above
EXIT_CODE = 0xFFFFFFFF                     # the -1 pushed before that exit
NULL_RECORD = 0x0                          # a null record reads its own page, mapped for that case
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
BLOCK_SIZE = 0x300                         # one block holds any record this family picks from
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # this call's own return word, no argument above it
ESP_AFTER_RET = ENTRY_ESP + 4              # its bare RET lifts that word and nothing else
STACK_DEPTH = 0x18                         # a window around the entry: five words below at most
CALL_LIMIT = 2000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & 0xFFFFFFFF


def signed(value):
    """That word read as the index a caller counts with."""
    value = mask(value)
    return value - 0x100000000 if value & 0x80000000 else value


def dword(value):
    return mask(value).to_bytes(4, "little")


def put(image, offset, value):
    """One word at that offset of a planted image."""
    image[offset:offset + 4] = value


def incoming_of(case):
    """The registers its caller leaves behind: the kind, an index, a record and a selector."""
    seed = case["seed"]
    return {"eax": mask(case["index"]), "ebx": mask(0x2B000000 + seed), "ecx": mask(case["record"]),
            "edx": mask(case["selector"]), "esi": mask(case["kind"]), "edi": mask(0x12000000 + seed),
            "ebp": mask(0x7FFE0000 + seed)}


def arm_of(case, mutation=None):
    """Which arm that kind takes: the two callees, this function's own entries, or neither."""
    kind = mask(case["kind"])
    if kind > KIND_LIMIT and mutation != "high_kind_takes_the_last_arm":
        return "high"
    if kind == 0 or (mutation == "kind_five_goes_to_kind_zero" and kind == 5):
        return "zero"
    if kind == 1:
        return "entry"
    if kind in (2, 5):
        return "sub"
    if kind in (3, 4):
        return "record" if mutation == "none_kinds_answer_the_record" else "none"
    return "none" if mutation == "record_kinds_answer_zero" else "record"


def shifted(answer, mutation):
    """One entry past what that arm answers, when this mutant is planted."""
    return mask(answer + ENTRY_BYTES) if mutation == "answer_entry_off_by_one" else answer


def outcome_of(case, mutation=None):
    """("report", line, site) or ("answer", pointer, ECX) for that kind; each mutant bends a test."""
    arm = arm_of(case, mutation)
    index = mask(case["index"])
    record = mask(case["record"])
    selector = mask(case["selector"])
    step = 8 if mutation == "entry_stride_eight_bytes" else ENTRY_BYTES

    if arm == "high":
        return ("report", LINE_HIGH_KIND, SITE_MAIN)
    if arm == "zero":
        if record == NULL_RECORD and mutation != "kind_zero_null_test_dropped":
            return ("report", LINE_NULL_RECORD, SITE_KIND_ZERO)
        under = index < 3 or (mutation == "kind_zero_index_limit_inclusive" and index <= 3)
        if not under:
            return ("report", LINE_KIND_ZERO_INDEX, SITE_KIND_ZERO)
        offset = 0xC if mutation == "kind_zero_offset_0xc" else KIND_ZERO_OFFSET
        return ("answer", shifted(mask(record + mask(index * step) + offset), mutation), record)
    if arm == "entry":
        under = (signed(index) < ENTRY_COUNT if mutation == "entry_index_test_signed"
                 else index < ENTRY_COUNT) or (mutation == "entry_limit_inclusive" and index <= 0xC)
        if not under:
            return ("report", LINE_KIND_ONE, SITE_MAIN)
        offset = 0 if mutation == "entry_offset_dropped" else ENTRY_OFFSET
        return ("answer", shifted(mask(record + mask(index * step) + offset), mutation), record)
    if arm == "sub":
        offsets = (tuple(offset - 4 for offset in SUB_OFFSETS) if mutation == "sub_pointer_offsets_shifted"
                   else SUB_OFFSETS)
        passes = selector < 3 or (mutation == "sub_selector_limit_inclusive" and selector == 3)
        if not passes:
            return ("report", LINE_SUB_SELECTOR, SITE_SUB)
        under = index < 3 or (mutation == "sub_index_limit_inclusive" and index <= 3)
        if not under:
            return ("report", LINE_SUB_INDEX, SITE_SUB)
        chosen = (2 - selector) % len(SUB_OFFSETS) if mutation == "sub_selector_reversed" else selector
        slot = mask(record + offsets[chosen]) if chosen < len(offsets) else incoming_of(case)["ebp"]
        answer = mask(slot + mask(index * step))
        return ("answer", shifted(answer, mutation), mask(record + SUB_OFFSETS[2]))  # ECX at +0x90
    if arm == "none":
        return ("answer", 0, record)                                # kinds 3 and 4 answer nothing
    return ("answer", mask(record), record)                         # kinds 6 and 7 give the record


def expected_window(case, mutation=None):
    """The window around this call's entry: its pattern and what that callee's frame leaves."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    if mutation == "entry_window_unmodelled":
        return bytes(image)
    record = mask(case["record"])
    put(image, STACK_DEPTH, dword(emu.RET_MAGIC))                   # this call's own return word ...
    if arm_of(case, mutation) == "sub":
        put(image, STACK_DEPTH - 4, dword(incoming_of(case)["ebp"]))          # the callee's frame ...
        put(image, STACK_DEPTH - 8, dword(mask(record + SUB_OFFSETS[2])))     # its third pointer ...
        put(image, STACK_DEPTH - 0xC, dword(mask(record + SUB_OFFSETS[1])))   # ... second ...
        put(image, STACK_DEPTH - 0x10, dword(mask(record + SUB_OFFSETS[0])))  # ... and its first
        put(image, STACK_DEPTH - 0x14, dword(incoming_of(case)["esi"]))       # the register it saves
    return bytes(image)


MUTATIONS = ("high_kind_takes_the_last_arm", "none_kinds_answer_the_record", "record_kinds_answer_zero",
             "kind_five_goes_to_kind_zero", "entry_offset_dropped", "entry_stride_eight_bytes",
             "entry_index_test_signed", "entry_limit_inclusive", "sub_pointer_offsets_shifted",
             "sub_selector_reversed", "sub_selector_limit_inclusive", "sub_index_limit_inclusive",
             "kind_zero_offset_0xc", "kind_zero_null_test_dropped", "kind_zero_index_limit_inclusive",
             "ecx_left_at_the_record", "edx_clobbered", "ebp_not_restored", "answer_entry_off_by_one",
             "report_string_wrong", "site_word_not_passed_on", "exit_code_not_negative_one",
             "entry_window_unmodelled")


class FatalAbort(Exception):
    """The exit(-1) ran: game.exe does not come back from that call."""


class Rig:
    """One emulator with the reporter and the exit hooked; each case plants its own record block."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.mu.mem_map(NULL_RECORD, 0x1000, UC_PROT_ALL)   # a null unit reads its own page
        self.calls = []
        self.machine.hook(REPORT, self.on_report, 0)
        self.machine.hook(EXIT, self.on_exit, 1)

    def on_report(self, machine):
        """FUN_00408a60(string, site, line): record all three and pop nothing."""
        self.calls.append(("report", mask(machine.arg(0)), mask(machine.arg(1)), mask(machine.arg(2))))
        return 0

    def on_exit(self, machine):
        self.calls.append(("exit", mask(machine.arg(0))))
        raise FatalAbort()

    def plant(self, case):
        """That record block and the pattern around this call's entry."""
        machine = self.machine
        machine.mu.mem_write(case["block"], bytes(pattern(BLOCK_SIZE, mask(case["seed"]))))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(2 * STACK_DEPTH, mask(case["seed"])))
        self.calls = []

    def run(self, case):
        """Plant the case, call and gather what this function leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        try:
            machine.call(FUNC, limit=CALL_LIMIT, regs=incoming_of(case))
        except FatalAbort:
            pass                                             # the report arm is all this case checks
        return {"calls": list(self.calls),
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "block": bytes(mu.mem_read(case["block"], BLOCK_SIZE)),
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def case_of(seed, kind=1, index=0, selector=0, shift=0, null_record=False):
    """One call: that kind, an index and a selector against a record at that block plus a shift."""
    block = emu.HEAP + 0x400000 + (mask(seed) % 128) * BLOCK_SIZE
    return {"seed": mask(seed), "kind": mask(kind), "index": mask(index), "selector": mask(selector),
            "block": block, "record": NULL_RECORD if null_record else mask(block + shift)}


def fixed_cases():
    """Every kind under eight, both sides of each index test, all three selectors and two high ones."""
    return (case_of(1, kind=0, index=2),                       # kind 0's own entries
            case_of(2, kind=0, index=3),                       # its index of three reports 0x7a
            case_of(3, kind=0, index=1, null_record=True),     # and no record at all reports 0x79
            case_of(4, kind=1, index=0xB),                     # kind 1's last entry under twelve
            case_of(5, kind=1, index=0xC),                     # its twelfth reports 0x81
            case_of(6, kind=1, index=0x80000000),              # that test is unsigned
            case_of(7, kind=1, index=0, null_record=True),     # with no record it still answers +0xc
            case_of(8, kind=2, index=2, selector=1),           # the sub-records' entries
            case_of(9, kind=5, index=0, selector=2),
            case_of(10, kind=2, index=0, selector=3),          # a selector of three reports 0x8f
            case_of(11, kind=2, index=3, selector=0),          # and an index of three 0x90
            case_of(12, kind=5, index=0, selector=0xFFFFFFFF),  # that selector test is unsigned too
            case_of(13, kind=3),                               # kinds 3 and 4 answer nothing
            case_of(14, kind=4, shift=0x40),
            case_of(15, kind=6, shift=0x40),                   # kinds 6 and 7 give the record itself
            case_of(16, kind=7),
            case_of(17, kind=8),                               # a kind above seven reports 0xaf
            case_of(18, kind=0xFF))


def random_case(rng):
    """Any kind around that eight and any index, selector or record those arms read."""
    return case_of(rng.getrandbits(24), kind=rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0x80, rng.randrange(16))),
                   index=rng.choice((0, 1, 2, 3, 0xB, 0xC, 0xD, rng.getrandbits(8), rng.getrandbits(32))),
                   selector=rng.choice((0, 1, 2, 3, 4, 0xFFFFFFFF, rng.getrandbits(32))),
                   shift=0 if rng.randrange(4) == 0 else rng.choice((0, 0x10, 0x40)),
                   null_record=rng.randrange(8) == 0)


def describe_case(case):
    """One line naming the case's own inputs."""
    record = "null" if case["record"] == NULL_RECORD else f"{case['block']:#x}"
    return (f"kind={case['kind']} index={signed(case['index'])} "
            f"selector={signed(case['selector'])} record={record}")


def expected(case, mutation=None):
    """Every observable that case should leave: a report's three words, or the answers it leaves."""
    outcome = outcome_of(case, mutation)
    if outcome[0] == "report":
        text = 0 if mutation == "report_string_wrong" else REPORT_TEXT
        site = 0 if mutation == "site_word_not_passed_on" else outcome[2]
        code = 0 if mutation == "exit_code_not_negative_one" else EXIT_CODE
        return {"calls": [("report", text, site, mask(outcome[1])), ("exit", code)],
                "registers": None, "block": case["block"], "window": None, "esp": None}
    registers = {name: incoming_of(case)[name] for name in REGISTERS}
    registers["eax"] = outcome[1]
    registers["ecx"] = outcome[2]                     # that callee leaves the record's +0x90 there
    if mutation == "ecx_left_at_the_record" and arm_of(case, mutation) == "sub":
        registers["ecx"] = mask(case["record"])                  # without that callee's +0x90 add
    if mutation == "edx_clobbered":
        registers["edx"] = 0
    if mutation == "ebp_not_restored" and arm_of(case, mutation) == "sub":
        registers["ebp"] = 0                                     # that callee saves it on its frame
    return {"calls": [], "registers": registers, "block": case["block"],
            "window": expected_window(case, mutation),
            "esp": ESP_AFTER_RET}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = expected(case, mutation)
        where = f"case {number} FUN_{FUNC:08x} {describe_case(case)}"
        if got["calls"] != want["calls"]:
            return f"{where} calls: got={got['calls']} want={want['calls']}"
        for name, expected_word in (want["registers"] or {}).items():
            if got["registers"][name] != expected_word:
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        planted = pattern(BLOCK_SIZE, mask(case["seed"]))
        if got["block"] != planted:
            return f"{where} the record block changed under that arm"
        if want.get("window") is not None and got["window"] != want["window"]:
            found, wanted = got["window"], want["window"]
            position = next((offset for offset in range(len(wanted)) if found[offset] != wanted[offset]), -1)
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={wanted[position]:#02x}")
        if want.get("esp") is not None and got["esp"] != want["esp"]:
            return f"{where} esp: got={got['esp']:#x} want={want['esp']:#x}"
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} stat_param_rec "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()