# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's trade takeability walk at FUN_005672d0 against a model of it.

Run: cd tools/emu && ./.venv/bin/python trade_items_takeable.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005672d0

    005672d0  PUSH EBP                       ; the frame its own stack word sits in ...
    005672d1  MOV EBP,ESP                    ; ... so [EBP + 8] is that word
    005672d3  MOV ECX,dword ptr [EAX + 0x60] ; EAX the unit; its list pointer at +0x60
    005672d6  PUSH ESI                       ; two registers kept ...
    005672d7  PUSH EDI                       ; ... and that pointer pushed as its one word
    005672d8  PUSH ECX
    005672d9  CALL 0x0063b2c0                ; every helper of this walk ends in RET 4
    005672de  MOV ESI,EAX                    ; the first node, or none at all
    005672e0  TEST ESI,ESI
    005672e2  JZ 0x00567311                  ; a list with nothing in it answers 1
    005672e4  PUSH ESI
    005672e5  CALL 0x0063dfd0                ; that node's entry ...
    005672ea  PUSH ESI
    005672eb  MOV EDI,EAX
    005672ed  CALL 0x0063dfa0                ; ... and the node after it, which becomes the cursor
    005672f2  PUSH EDI
    005672f3  MOV ESI,EAX
    005672f5  CALL 0x00628250                ; that entry's page byte; anything but 2 is skipped
    005672fa  CMP AL,0x2
    005672fc  JNZ 0x0056730d
    005672fe  MOV ECX,dword ptr [EBP + 0x8]  ; its own stack word ...
    00567301  PUSH EDI                       ; ... the entry pushed after it and EBX in EDX ...
    00567302  MOV EDX,EBX
    00567304  CALL 0x0055cc90                ; ... whether the entry may be taken
    00567309  TEST EAX,EAX
    0056730b  JZ 0x0056731c                  ; a zero answer ends the walk at 0
    0056730d  TEST ESI,ESI                   ; the node after it, or the end of the walk
    0056730f  JNZ 0x005672e4
    00567311  POP EDI                        ; both registers back over their own words ...
    00567312  MOV EAX,0x1                    ; ... and 1 comes back
    00567317  POP ESI
    00567318  POP EBP
    00567319  RET 0x4
    0056731c  POP EDI
    0056731d  XOR EAX,EAX                    ; the same, but for 0

(`Disasm 005672D0..005672F8`, `Disasm 0063B2C0`, `0063DFD0`, `0063DFA0` and
`00628250` read on 2026-12-22; each of those five ends in `RET 0x4` with its word at
[EBP+8]. `Disasm 0055CC90..0055CCB0` and `0055CD5A..0055CDA0` show `FUN_0055cc90`
ending in `RET 0x4` with `EDI = EDX` and its own pointer read at `[EDI+0x60]`.
`Disasm 00567E80..00567EC0` shows both call sites: 0x567ea9 pushes the caller's own
[EBP+8] first, and 0x567e94 pushes nothing for it.)

The claim is that `FUN_005672d0` takes a unit in EAX with one stack word at
[EBP+8], keeps EBP, ESI and EDI, reads the pointer at [unit+0x60] and asks
`FUN_0063b2c0` for that list's first node, then walks it: per node its entry from
`FUN_0063dfd0`, the node after it from `FUN_0063dfa0` (which becomes the cursor),
that entry's page byte from `FUN_00628250`, and for a low byte of 2 only whether the
entry may be taken through `FUN_0055cc90` with [EBP+8] in ECX, EBX in EDX and the
entry pushed. A zero answer ends the walk at 0; an empty list, or a walk that never
meets one, answers 1. Both exits pop EDI, ESI and EBP over their own words, so
ESI, EDI, EBP and EBX come back as they went in while ECX and EDX leave with what
0x5672d3 and the takeability branch put there. What a hooked helper does to those
registers is outside this oracle: only each one's answer is modelled. Observables
are every helper call
in order with each argument it is given, the answer, the seven registers, `ESP`,
the unit's own word left where it was and the frame's four words below the entry,
whose lowest one carries what this call pushed there most recently.
`--mutation-check` plants one defect at a time in the model: `head_call_skipped`,
`entry_and_next_swapped`, `page_argument_is_the_cursor`,
`take_argument_is_the_cursor`, `page_test_ignores_value`, `page_test_uses_the_whole_word`,
`zero_answer_not_fatal`, `nonzero_answer_stops_it`, `cursor_never_moves`,
`empty_list_returns_zero`, `registers_not_restored`, `frame_word_missing` and
`last_pushed_word_unmodelled`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x5672D0                            # EAX the unit; [EBP+8] its own stack word
LIST_FROM_UNIT = 0x63B2C0                  # the list's first node from the pointer at [unit + 0x60]
ENTRY_OF_NODE = 0x63DFD0                   # that node's entry
NEXT_OF_NODE = 0x63DFA0                    # and the node after it, which becomes the cursor
PAGE_OF_ENTRY = 0x628250                   # the entry's page byte, compared with 2
MAYBE_TAKEN = 0x55CC90                     # (ECX [EBP+8], EDX EBX, the entry pushed)
TESTED_PAGE = 0x2                          # the only byte that asks the last question
UNIT_WORD = 0x60                           # where a unit keeps its list pointer
STACK_DEPTH = 0x10                         # the frame's words below this call's entry
ARGUMENT_WORDS = 1                         # [EBP+8], nothing else
CALL_LIMIT = 40_000
# Its own return word sits below that argument, so the entry ESP is that much further down.
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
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
    """The registers its caller leaves behind; EBX goes on to the takeability check."""
    seed = case["seed"]
    return {"eax": mask(case["unit"]), "ebx": mask(0x2B00_0000 + seed), "ecx": mask(0x3100_0000 + seed),
            "edx": mask(0x5500_0000 + seed), "esi": mask(0x6000_0000 + seed), "edi": mask(0x1200_0000 + seed),
            "ebp": mask(0x7FFE_0000 + seed)}


def head_of(case):
    """The first node of that list pointer, or none at all."""
    return case["nodes"][0]["node"] if case["nodes"] else 0


def walk_of(case, mutation=None):
    """The helper calls in order, the answer this walk gives and the entries it pushed there."""
    entry_of = {node["node"]: node["entry"] for node in case["nodes"]}
    next_of = {node["node"]: node["next"] for node in case["nodes"]}
    page_of = {node["entry"]: node["page"] for node in case["nodes"]}
    take_of = {node["entry"]: node["take"] for node in case["nodes"]}
    calls = [] if mutation == "head_call_skipped" else [("list", (case["container"],))]
    visited, cursor = [], head_of(case)
    answer, cursor = (0 if mutation == "empty_list_returns_zero" and not case["nodes"] else 1), head_of(case)
    for _round in range(len(case["nodes"]) + 2):
        if not cursor:
            break
        entry, following = entry_of.get(cursor), next_of.get(cursor)
        visited.append(entry)                                            # PUSH EDI at 0x5672f2
        first, second = ("entry", (cursor,)), ("next", (cursor,))
        if mutation == "entry_and_next_swapped":
            first, second = second, first
        calls += [first, second]
        page_target = cursor if mutation == "page_argument_is_the_cursor" else entry
        calls.append(("page", (page_target,)))
        take_target = cursor if mutation == "take_argument_is_the_cursor" else entry
        # CMP AL,0x2 compares the low byte only; page_test_uses_the_whole_word reads the whole word.
        tested = (page_of.get(page_target, 0) & 0xFF) == TESTED_PAGE
        if mutation == "page_test_ignores_value":
            tested = True
        elif mutation == "page_test_uses_the_whole_word":
            tested = page_of.get(page_target, 0) == TESTED_PAGE
        if tested:
            calls.append(("taken", (case["argument"], incoming_of(case)["ebx"], take_target)))
            taken = bool(take_of.get(take_target, 0))
            stops_on_zero = mutation != "zero_answer_not_fatal" and not mutation == "nonzero_answer_stops_it"
            if (stops_on_zero and not taken) or (mutation == "nonzero_answer_stops_it" and taken):
                answer = 0
                break
        cursor = following if mutation != "cursor_never_moves" else entry_of.get(cursor, 0)
    return calls, answer, visited


def registers_of(case, mutation=None):
    """Its answer, the two registers it hands on and the rest as they went in."""
    incoming = incoming_of(case)
    _calls, answer, _visited = walk_of(case, mutation)
    handed_on = any(name == "taken" for name, _ in _calls)  # 0x5672fe MOV ECX,[EBP + 8]; 0x567302 MOV EDX,EBX
    outgoing = dict(incoming)
    outgoing["eax"] = mask(answer)
    # Nothing writes either of those after the branch that fills them, so both leave as it left them.
    outgoing["ecx"] = mask(case["argument"] if handed_on else case["container"])
    outgoing["edx"] = mask(incoming["ebx"] if handed_on else incoming["edx"])
    if mutation == "registers_not_restored":                           # its own pushes never popped
        outgoing["esi"] = 0
        outgoing["edi"] = 0
    return outgoing


def expected_window(case, mutation=None):
    """The frame below the entry: the two kept registers and what it pushed there last."""
    image = bytearray(pattern(STACK_DEPTH, case["seed"]))
    def word(value):
        return mask(value).to_bytes(4, "little")
    if mutation != "frame_word_missing":                               # PUSH EDI over its own word
        image[STACK_DEPTH - 12:STACK_DEPTH - 8] = word(incoming_of(case)["edi"])
    image[STACK_DEPTH - 8:STACK_DEPTH - 4] = word(incoming_of(case)["esi"])     # and PUSH ESI
    image[STACK_DEPTH - 4:STACK_DEPTH] = word(incoming_of(case)["ebp"])         # PUSH EBP itself
    visited = walk_of(case, mutation)[2]
    last = visited[-1] if visited else case["container"]               # the last word it pushed
    image[0:4] = word(0 if mutation == "last_pushed_word_unmodelled" else last)
    return bytes(image)


def chain(rows, heap, offset):
    """A walk's nodes: each one's next is the node after it and the last points nowhere."""
    nodes = []
    for index, (page, take) in enumerate(rows):
        base = heap + 0x40 * (2 * index + 2)
        nodes.append({"node": base, "entry": base + 0x20, "next": 0, "page": page, "take": take})
    for node, following in zip(nodes, nodes[1:]):
        node["next"] = following["node"]
    return nodes


def fixed_cases():
    """An empty list, a walk with a zero answer in it and three that never meet one."""
    def case(number, rows):
        seed = mask(0xD00 * number + 37)
        heap = emu.HEAP + 0x1000_0000
        return {"seed": seed, "unit": heap, "container": mask(heap + 0x60), "argument": mask(seed * 7 + 3),
                "nodes": chain(rows, heap, 2)}

    return (case(0, ()),                                                # a list with nothing in it
            case(1, ((0, 1), (TESTED_PAGE, 1), (TESTED_PAGE, 0))),      # a zero answer ends it
            case(2, ((0x0200, 1), (0x0102, 0))),                        # only the low byte is compared
            case(3, ((TESTED_PAGE, 5), (TESTED_PAGE, 6), (TESTED_PAGE, 7))),
            case(4, ((9, 1), (0, 2))))                                  # no tested page at all


def random_case(rng):
    """Any length of walk, its pages mostly untested and its answers both ways."""
    seed = mask(rng.getrandbits(24))
    heap = emu.HEAP + 0x1000_0000
    rows = tuple((rng.choice((TESTED_PAGE, 0, 9, 0x0102, rng.getrandbits(32))), rng.choice((0, 1, 7)))
                 for _index in range(rng.randrange(4)))
    return {"seed": seed, "unit": mask(heap + 4), "container": mask(heap + 0x64),
            "argument": mask(rng.getrandbits(32)), "nodes": chain(rows, heap, 8)}


class Rig:
    """One emulator with the five helpers of the walk hooked; each answers what its case says."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.head = 0
        self.entry_of = {}
        self.next_of = {}
        self.page_of = {}
        self.take_of = {}
        for address, name in ((LIST_FROM_UNIT, "list"), (ENTRY_OF_NODE, "entry"),
                              (NEXT_OF_NODE, "next"), (PAGE_OF_ENTRY, "page"), (MAYBE_TAKEN, "taken")):
            self.machine.hook(address, lambda machine, label=name: self.on_helper(machine, label), 1)

    def record(self, name, argument, answer):
        self.calls.append((name, tuple(mask(word) for word in argument)))
        return answer

    def on_helper(self, machine, name):
        """Each of them takes one word and answers from the case's own tables."""
        word = machine.arg(0)
        if name == "list":
            return self.record(name, (word,), self.head)
        if name == "entry":
            return self.record(name, (word,), self.entry_of.get(word, 0))
        if name == "next":
            return self.record(name, (word,), self.next_of.get(word, 0))
        if name == "page":
            return self.record(name, (word,), self.page_of.get(word, 0) & 0xFF)
        ecx = mask(machine.mu.reg_read(CONSTANTS["ecx"]))               # [EBP+8] of the call itself
        edx = mask(machine.mu.reg_read(CONSTANTS["edx"]))               # and the EBX it carries
        return self.record(name, (ecx, edx, word), self.take_of.get(word, 1))

    def plant(self, case):
        """That unit's word and a fresh window under this call's entry."""
        machine = self.machine
        self.head = case["nodes"][0]["node"] if case["nodes"] else 0
        self.entry_of = {node["node"]: node["entry"] for node in case["nodes"]}
        self.next_of = {node["node"]: node["next"] for node in case["nodes"]}
        self.page_of = {node["entry"]: node["page"] for node in case["nodes"]}
        self.take_of = {node["entry"]: node["take"] for node in case["nodes"]}
        machine.w32(mask(case["unit"]) + UNIT_WORD, mask(case["container"]))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(STACK_DEPTH, case["seed"]))

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        self.calls = []
        machine.call(FUNC, case["argument"], limit=CALL_LIMIT,
                     regs={name: incoming[name] for name in REGISTERS})
        return {"calls": list(self.calls),
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP)),
                "unit_word": mask(int.from_bytes(mu.mem_read(mask(case["unit"]) + UNIT_WORD, 4), "little")),
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, STACK_DEPTH))}


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        where = (f"case {number} FUN_{FUNC:08x} head={'null' if not case['nodes'] else 'set'} "
                 f"{len(case['nodes'])} node(s)")
        want_calls = walk_of(case, mutation)[0]
        if got["calls"] != want_calls:
            return f"{where} calls: got={got['calls']} want={want_calls}"
        for name, expected_word in registers_of(case, mutation).items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        want_esp = mask(ENTRY_ESP + 4 * (ARGUMENT_WORDS + 1))
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        if got["unit_word"] != mask(case["container"]):
            return (f"{where} [unit+0x60]: got={got['unit_word']:#x} "
                    f"want={mask(case['container']):#x}")
        want_window = expected_window(case, mutation)
        if got["window"] != want_window:
            found = got["window"]
            position = next(offset for offset in range(len(want_window))
                            if found[offset] != want_window[offset])
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("head_call_skipped", "entry_and_next_swapped", "page_argument_is_the_cursor",
             "take_argument_is_the_cursor", "page_test_ignores_value", "page_test_uses_the_whole_word",
             "zero_answer_not_fatal", "nonzero_answer_stops_it", "cursor_never_moves",
             "empty_list_returns_zero", "registers_not_restored", "frame_word_missing",
             "last_pushed_word_unmodelled")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} trade_items_takeable ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, cases, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()