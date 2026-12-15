# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's pending stat-byte message, FUN_005718c0.

Run: cd tools/emu; .venv/bin/python -u unit_stat_byte_pending.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 005718c0

Read from the disassembly (160 bytes, 0x5718c0..0x571960) and from the two
helpers it calls. names.tsv row 0046bc70 gives unit `+0xc` as the unit id, or
0xffffffff for a null pointer, and row 0053bee0 gives 0x9e as the S->C opcode
of a stat byte; frontier-ring.md:35 names `FUN_00408a60` / `FUN_00681e09` as
the assert-and-exit pair and names.tsv row 00408090 as the caller-address
helper. Run by `tools/emu/unit_stat_byte_pending.py` (`--mutation-check`),
which hooks the allocation, the three error helpers and the unit refresh, and
reads the node the body fills, the two list words of the unit and the registers
back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x5718c0 0x571960`.

Fastcall ECX the unit, DX a code byte and one stack dword (`RET 4`). The low
word of DX has to be under 0xff, else the internal error raises on line 0x2ad
with the empty string at 0x6cc837 and the exit follows. The body allocates
0x14 bytes through `FUN_0040b430(".\\UNIT\\SUnitMsg.cpp", 0x2af, 0)` and fills
the node: `+0` = 0, `+4` = the opcode byte 0x9e, `+8` = the unit id at unit
`+0xc` or -1, `+0xc` = the code byte and `+0x10` = the stack dword. The unit's
`+0xec` takes the node when it reads 0, an existing tail at `+0xf0` links the
node through its own `+0`, and `+0xf0` ends at the node. The body pushes the unit
and calls `FUN_0064c040` last, and its answer is what the function hands back in EAX.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

FUNC = 0x5718C0
NAME = "unit_stat_byte_pending"
ALLOC = 0x40B430                                # FUN_0040b430, the checked alloc
CALLER = 0x408090                               # FUN_00408090, the caller address
ASSERT = 0x408A60                               # FUN_00408a60, the internal error
EXIT = 0x681E09                                 # FUN_00681e09, the fatal exit
REFRESH = 0x64C040                              # FUN_0064c040, the unit refresh
MSG_FILE = 0x6E1534                             # ".\UNIT\SUnitMsg.cpp"
OTHER_FILE = 0x6DD070                           # another file string
EMPTY_FILE = 0x6CC837                           # the empty string
MSG_LINE = 0x2AF                                # the line of the allocation
FATAL_LINE = 0x2AD                              # the line the internal error reports
NODE_SIZE = 0x14                                # the bytes of a message node
NODE_BLOCK = 0x20                               # the bytes the rig gives a node
UNIT_SIZE = 0x100                               # the bytes of the unit block
UNIT_ALT = 0x8                                  # the word the body loads before the alloc
UNIT_ID = 0xC                                   # the unit id
LIST_HEAD = 0xEC                                # the unit's first message word
LIST_TAIL = 0xF0                                # the unit's last message word
NODE_NEXT = 0x0
NODE_OPCODE = 0x4
NODE_UNIT_ID = 0x8
NODE_CODE = 0xC
NODE_VALUE = 0x10
OPCODE = 0x9E                                   # the stat-byte opcode
CODE_LIMIT = 0xFF                               # the code the low word is rejected at
CALLER_STRING = 0x5C5C5C5C                      # what the caller-address hook hands back
REFRESH_ANSWER = 0x3D3D3D3D                     # what the refresh hook hands back
SENTINEL = 0x5151                               # a value the body has to overwrite
KEEP_EBX = 0x40000011                           # a register the run must restore
KEEP_ESI = 0x60000033                           # a register the run must restore
MASK = 0xFFFFFFFF
STACK_WORDS = 2                                 # the return word and the one RET 4 pops
ENTRY_BYTES = 4
CALL_LIMIT = 200000


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "size_wrong",
    "alloc_line_wrong",
    "alloc_file_wrong",
    "alloc_flag_wrong",
    "alloc_dropped",
    "node_next_not_zeroed",
    "opcode_wrong",
    "opcode_slot_wrong",
    "unit_id_offset_wrong",
    "unit_id_dropped",
    "code_high_byte",
    "code_dropped",
    "value_low_word",
    "value_dropped",
    "head_not_set",
    "head_set_when_listed",
    "tail_not_set",
    "old_tail_next_not_linked",
    "refresh_dropped",
    "refresh_argument_wrong",
    "refresh_before_link",
    "fatal_line_wrong",
    "fatal_not_taken",
    "code_limit_off_by_one",
    "code_full_word_limit",
    "exit_value_wrong",
    "ret_word_wrong",
    "eax_is_the_node",
    "ebx_not_restored",
)

class CaseFailure(Exception):
    pass


class FatalExit(Exception):
    """Raised inside the exit hook: the run stops where game.exe would exit."""


def pattern(size):
    return bytes(((i * 11 + 5) & 0xFF) for i in range(size))


class Case:
    """One call: a unit, a code byte and a stack dword."""

    def __init__(self, machine, code=0x5, value=0x11223344, unit_id=0x1234,
                 unit_alt=0x77, listed=False):
        self.code = code
        self.value = value
        self.unit_id = unit_id
        self.unit_alt = unit_alt
        self.listed = listed
        self.unit = machine.alloc(UNIT_SIZE)
        self.node = machine.alloc(NODE_BLOCK)
        self.old = machine.alloc(NODE_BLOCK) if listed else 0

    def arm(self, machine):
        """Write the unit and the list it already carries."""
        machine.mu.mem_write(self.unit, pattern(UNIT_SIZE))
        machine.w32(self.unit + UNIT_ALT, self.unit_alt)
        machine.w32(self.unit + UNIT_ID, self.unit_id)
        if self.listed:
            machine.mu.mem_write(self.old, pattern(NODE_BLOCK))
            machine.w32(self.old + NODE_NEXT, SENTINEL)
            machine.w32(self.unit + LIST_HEAD, self.old)
            machine.w32(self.unit + LIST_TAIL, self.old)
        else:
            machine.w32(self.unit + LIST_HEAD, 0)
            machine.w32(self.unit + LIST_TAIL, 0)
        machine.mu.mem_write(self.node, b"\0" * NODE_BLOCK)
        machine.w32(self.node + NODE_NEXT, SENTINEL)


def entry_stack():
    """The ESP machine.call starts FUN_005718c0 at: a return word and one dword."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES * STACK_WORDS


def simulate(case, claim=None):
    """What one call leaves: the hook calls, the node words and the list words."""
    code = case.code if claim == "code_full_word_limit" else case.code & 0xFFFF
    fatal = code >= CODE_LIMIT
    if claim == "code_limit_off_by_one":
        fatal = code > CODE_LIMIT
    if claim == "fatal_not_taken":
        fatal = False
    if fatal:
        line = FATAL_LINE if claim != "fatal_line_wrong" else FATAL_LINE - 1
        answer = -1 if claim != "exit_value_wrong" else 0
        return [("caller", line), ("assert", EMPTY_FILE, CALLER_STRING), ("exit", answer & MASK)], \
            {}, None, True

    size = NODE_SIZE if claim != "size_wrong" else NODE_SIZE - 4
    line = MSG_LINE if claim != "alloc_line_wrong" else MSG_LINE - 1
    file_string = MSG_FILE if claim != "alloc_file_wrong" else OTHER_FILE
    flag = 0 if claim != "alloc_flag_wrong" else 1
    events = [] if claim == "alloc_dropped" else \
        [("alloc", size, file_string, line, flag)]
    unit_id = case.unit_id
    if claim == "unit_id_offset_wrong":
        unit_id = case.unit_alt
    elif claim == "unit_id_dropped":
        unit_id = 0
    if claim == "opcode_wrong":
        opcode = OPCODE - 1
    else:
        opcode = OPCODE
    code_byte = case.code & 0xFF
    if claim == "code_high_byte":
        code_byte = (case.code >> 8) & 0xFF
    elif claim == "code_dropped":
        code_byte = 0
    value = case.value
    if claim == "value_low_word":
        value &= 0xFFFF
    elif claim == "value_dropped":
        value = 0
    fields = {
        NODE_NEXT: SENTINEL if claim == "node_next_not_zeroed" else 0,
        NODE_OPCODE: opcode if claim != "opcode_slot_wrong" else 0,
        NODE_UNIT_ID: unit_id & MASK,
        NODE_CODE: code_byte if claim != "opcode_slot_wrong" else opcode,
        NODE_VALUE: value & MASK,
    }
    head = case.old if case.listed else case.node
    tail = case.node
    old_next = case.node if case.listed else 0
    if claim == "head_not_set":
        head = case.old if case.listed else case.unit_alt
    elif claim == "head_set_when_listed":
        head = case.node
    if claim == "tail_not_set":
        tail = case.old if case.listed else 0
    if claim == "old_tail_next_not_linked":
        old_next = SENTINEL
    refresh = case.unit if claim != "refresh_argument_wrong" else 0
    if claim == "refresh_before_link":
        seen_head = case.old if case.listed else 0
        seen_tail = case.old if case.listed else 0
        seen_old_next = SENTINEL
    else:
        seen_head = head
        seen_tail = tail
        seen_old_next = old_next
    if claim != "refresh_dropped":
        events.append(("refresh", refresh, seen_head & MASK, seen_tail & MASK,
                       seen_old_next & MASK))
    return events, fields, (head & MASK, tail & MASK, old_next & MASK), False


class World:
    """The rig: the four helpers hooked, each call recorded with its arguments."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(ALLOC, self.on_alloc, 3)
        machine.hook(CALLER, self.on_caller, 1)
        machine.hook(ASSERT, self.on_assert, 2)
        machine.hook(EXIT, self.on_exit, 1)
        machine.hook(REFRESH, self.on_refresh, 1)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_alloc(self, machine):
        """FUN_0040b430(size in EDX, file, line, flag): hand back the node block."""
        self.events.append(("alloc", machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.case.node

    def on_caller(self, machine):
        """FUN_00408090: the caller address, with the line word the body pushed."""
        self.events.append(("caller", machine.arg(0)))
        return CALLER_STRING

    def on_assert(self, machine):
        """FUN_00408a60(text, file): the internal error."""
        self.events.append(("assert", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        """FUN_00681e09(code): the run stops here."""
        self.events.append(("exit", machine.arg(0)))
        raise FatalExit

    def on_refresh(self, machine):
        """FUN_0064c040(unit on the stack): the refresh, with the list words it sees."""
        case = self.case
        seen_old_next = (self.machine.r32(case.old + NODE_NEXT)
                         if case.listed else 0)
        self.events.append(("refresh", machine.arg(0),
                            self.machine.r32(case.unit + LIST_HEAD),
                            self.machine.r32(case.unit + LIST_TAIL),
                            seen_old_next))
        return REFRESH_ANSWER


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & MASK:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_fields, want_list, want_fatal = simulate(case, claim)
    diffs = []
    stopped = False
    try:
        machine.call(FUNC, case.value, ecx=case.unit, edx=case.code,
                     limit=CALL_LIMIT, regs={"ebx": KEEP_EBX, "esi": KEEP_ESI})
    except FatalExit:
        stopped = True
    if stopped != want_fatal:
        diffs.append("the run" + (" stopped at the exit" if stopped
                                  else " ran to its RET while the model stops at the exit"))
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if stopped:
        if diffs:
            raise CaseFailure("; ".join(diffs))
        return
    mu = machine.mu
    for offset, value in sorted(want_fields.items()):
        got = machine.r32(case.node + offset)
        if got != value:
            diffs.append(f"the word at node +{offset:#x} left at {got:#x}, "
                         f"the model wants {value:#x}")
    if want_list:
        head, tail, old_next = want_list
        for name, address, value in (("head", case.unit + LIST_HEAD, head),
                                     ("tail", case.unit + LIST_TAIL, tail)):
            got = machine.r32(address)
            if got != value:
                diffs.append(f"the unit {name} left at {got:#x}, the model wants {value:#x}")
        if case.listed:
            got = machine.r32(case.old + NODE_NEXT)
            if got != old_next:
                diffs.append(f"the old node's next left at {got:#x}, the model wants {old_next:#x}")
    want_answer = case.node if claim == "eax_is_the_node" else REFRESH_ANSWER
    got = mu.reg_read(UC_X86_REG_EAX)
    if got != want_answer:
        diffs.append(f"EAX left at {got:#x}, the model wants {want_answer:#x}")
    for name, register, wanted in (("EBX", UC_X86_REG_EBX, KEEP_EBX),
                                   ("ESI", UC_X86_REG_ESI, KEEP_ESI)):
        got = mu.reg_read(register)
        if claim == name.lower() + "_not_restored":
            wanted = 0
        if got != wanted:
            diffs.append(f"{name} left at {got:#x}, the model wants {wanted:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (ENTRY_BYTES if claim == "ret_word_wrong" else ENTRY_BYTES * 2)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                       # an empty list, a code of 5
        Case(machine, code=0x9E, value=0, unit_id=0x9, listed=True),          # a node already on the list
        Case(machine, code=0xFE, value=0xFFFFFFFF),                           # the largest code the body takes
        Case(machine, code=0xFF),                                            # the first code the check rejects
        Case(machine, code=0x10005),                                          # a high word the check ignores
        Case(machine, code=0, value=0, unit_id=0, listed=True),                # code 0 on a listed unit
        Case(machine, code=0x1FF, value=0x80000000, unit_alt=0x2B),            # a rejected code with a high word
    ]


def random_cases(rng, machine, count):
    """Calls of other codes, values and list states."""
    cases = []
    for _ in range(count):
        cases.append(Case(machine,
                          code=rng.choice((rng.randrange(0, 0x100), rng.randrange(0, 0x120),
                                           rng.randrange(0, 0x10000))),
                          value=rng.getrandbits(32),
                          unit_id=rng.getrandbits(32),
                          unit_alt=rng.getrandbits(16),
                          listed=rng.randrange(2) == 0))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"code {case.code:#x}, value {case.value:#x}, unit {case.unit:#x}, "
            f"id {case.unit_id:#x}, {'listed' if case.listed else 'empty'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")



if __name__ == "__main__":
    main()
