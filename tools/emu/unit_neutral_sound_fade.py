# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's neutral-sound fade, FUN_004cb220.

Run: cd tools/emu; .venv/bin/python -u unit_neutral_sound_fade.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004cb220

unit-sounds.md:503 reads it: "Dying stops its own playing sounds
(FUN_004cb2c0); attacking fades its neutral (FUN_004cb220)." collision.md:2577
names the two helpers the walk uses: `FUN_004b9ca0` resolves a node's data
through the global playing-sound list and `FUN_004ba790` is the stop-sound
entry point, and collision.md:2594 records the unit `+0x78` node list as the
head of the unit's own active-sound nodes. This row adds the reading from the
disassembly and the oracle run. Read from the disassembly (153 bytes,
0x4cb220..0x4cb2b8), from `FUN_00481890` (`sound_group_first_row`, names.tsv
row 00481890) and from `FUN_004b9be0` (`sound_handle_voiced`, names.tsv row
004b9be0). Run by `tools/emu/unit_neutral_sound_fade.py` (`--mutation-check`),
which hooks the six helpers the body calls, seeds a unit, its sound-set record
and a chain of active-sound nodes with scripted answers, and reads the call
sequence and the registers back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4cb220 0x4cb2c0`.

Two stack words, the unit and a mode, and the body ends on `RET 8`. A null unit
takes the assert path (line 0xc2c). With a unit, `[unit+0x78]` is the head of
its active-sound node list: data at node `+0`, next at node `+4`. For each node
the body asks `FUN_004ca410` for the unit's sound set, reads the set's word at
`+0x68` (zero when the unit has no set), resolves the node's data with
`FUN_004b9ca0`, and reads `sound_group_first_row` of that index. A node whose
row equals the set's word is the unit's current group. In mode 0 each such node
goes to `FUN_004ba790(node_data, unit, 1)`. In the other mode a voiced node
(`FUN_004b9be0`) takes the same stop, and an unvoiced one goes to
`FUN_004b9ef0(node_data, 0, 0, 6)`, the fade. EBX, ESI and EDI are pushed and
popped once the list is non-empty, and the call returns 0. Re-check with the
same command and the branch at 0x4cb281.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EBP)

import emu

FUNC = 0x4CB220                                # the neutral-sound fade
NAME = "unit_neutral_sound_fade"
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
SET_GET = 0x4CA410                             # the unit's sound set
RESOLVE = 0x4B9CA0                             # a node's data to a sound index
FIRST_ROW = 0x481890                           # sound_group_first_row
VOICED = 0x4B9BE0                              # sound_handle_voiced
FADE = 0x4B9EF0                                # the fade entry point
STOP = 0x4BA790                                # the stop-sound entry point
LIST_SLOT = 0x78                               # the unit's node-list head
ALT_SLOT = 0x74                                # the slot a wrong offset would read
UNIT_WORD = 0x0                                # the slot a wrong mode read would take
SET_ROW = 0x68                                 # the sound set's group word
ALT_SET_ROW = 0x64                             # the slot a wrong offset would read
NODE_DATA = 0x0                                # the node's sound handle
NODE_NEXT = 0x4                                # the node's successor
KEEP_EBX = 0x40000011                          # a register the run must restore
KEEP_ESI = 0x60000033                          # a register the run must restore
KEEP_EDI = 0x50000022                          # a register the run must restore
KEEP_EBP = 0x70000044                          # a register the run must restore
UNIT_SIZE = 0x100                              # the bytes of the unit block
SET_SIZE = 0x100                               # the bytes of the sound-set record
NODE_SIZE = 0x40                               # the bytes of a node block
DECOY_SIZE = 0x40                              # the bytes of the decoy node
MASK = 0xFFFFFFFF
ENTRY_BYTES = 12                               # a return word and two words
CALL_LIMIT = 200000
LOOP_CAP = 4096


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 7 + 3) & 0xFF) for i in range(size))


class Case:
    """One fade: a unit, its sound set and a chain of active-sound nodes."""

    def __init__(self, machine, rows=(7, 8, 7), voiced=(0, 0, 0), mode=0, has_set=True,
                 head=0, decoy=0):
        self.unit = machine.alloc(UNIT_SIZE)
        self.set_record = machine.alloc(SET_SIZE) if has_set else 0
        self.decoy = machine.alloc(DECOY_SIZE)
        self.nodes = [machine.alloc(NODE_SIZE) for _ in rows]
        self.rows = list(rows)
        self.voiced = list(voiced)
        self.mode = mode
        self.has_set = has_set
        self.set_row = 7
        self.head = 0 if head else (self.nodes[0] if self.nodes else 0)
        self.decoy_node = self.decoy if decoy else 0
        self.handle = {node: 0x1000 + i for i, node in enumerate(self.nodes)}
        self.index = {node: 0x2000 + i for i, node in enumerate(self.nodes)}
        self.next = {node: (self.nodes[i + 1] if i + 1 < len(self.nodes) else 0)
                     for i, node in enumerate(self.nodes)}
        self.resolved = {self.handle[node]: self.index[node] for node in self.nodes}
        self.row_of = {self.index[node]: self.rows[i] & MASK for i, node in enumerate(self.nodes)}
        self.voiced_of = {self.handle[node]: self.voiced[i] & MASK for i, node in enumerate(self.nodes)}

    def arm(self, machine):
        """Write the unit, its set and the node chain the way a fade starts."""
        machine.mu.mem_write(self.unit, pattern(UNIT_SIZE))
        machine.mu.mem_write(self.decoy, pattern(DECOY_SIZE))
        machine.w32(self.decoy + NODE_DATA, 0x5151)
        machine.w32(self.decoy + NODE_NEXT, 0)
        machine.w32(self.unit + LIST_SLOT, self.head)
        machine.w32(self.unit + ALT_SLOT, self.decoy_node)
        machine.w32(self.unit + UNIT_WORD, 1 if self.mode == 0 else 0)
        if self.set_record:
            machine.mu.mem_write(self.set_record, pattern(SET_SIZE))
            machine.w32(self.set_record + SET_ROW, self.set_row)
            machine.w32(self.set_record + ALT_SET_ROW, 9)
        for node in self.nodes:
            machine.mu.mem_write(node, pattern(NODE_SIZE))
            machine.w32(node + NODE_DATA, self.handle[node])
            machine.w32(node + NODE_NEXT, self.next[node])


def simulate(case, claim=None):
    """The calls a fade should make, in order."""
    events = []
    head = case.decoy_node if claim == "list_slot_wrong" else case.head
    mode = case.mode
    if claim == "arg1_test_flipped":
        mode = 0 if mode else 1
    elif claim == "arg1_read_from_first_word":
        mode = 0 if case.mode else 1
    if head == 0:
        return events, 0, 0
    node = head
    steps = 0
    while node:
        steps += 1
        if steps > LOOP_CAP:
            raise CaseFailure("the model walked past its cap")
        if claim == "set_call_dropped":
            want_set = 0
        else:
            events.append(("set", case.handle[node] if claim == "set_arg_wrong" else case.unit))
            want_set = case.set_record
        if want_set == 0:
            want_row = case.set_row if claim == "set_null_row_kept" else 0
        else:
            want_row = (9 if claim == "set_row_offset_wrong" else case.set_row) & MASK
        data = case.handle[node]
        if claim == "resolve_call_dropped":
            want_index = data
        else:
            events.append(("resolve", case.unit if claim == "resolve_arg_wrong" else data))
            want_index = case.resolved.get(data, 0)
        if claim == "row_call_dropped":
            want_value = want_index
        else:
            events.append(("row", data if claim == "row_arg_wrong" else want_index))
            want_value = case.row_of.get(want_index, 0)
        same = want_value != want_row if claim == "match_inverted" else want_value == want_row
        if same:
            stop_word = 0 if claim == "stop_stack_word_wrong" else 1
            stop_event = ("stop", case.unit if claim == "stop_arg_order_wrong" else data,
                          data if claim == "stop_arg_order_wrong" else case.unit, stop_word)
            if mode == 0:
                if claim != "stop_call_dropped":
                    events.append(stop_event)
            else:
                if claim == "voiced_call_dropped":
                    is_voiced = 0
                else:
                    events.append(("voiced", want_index if claim == "voiced_arg_wrong" else data))
                    is_voiced = case.voiced_of.get(data, 0)
                if claim == "voiced_test_flipped":
                    is_voiced = 0 if is_voiced else 1
                if is_voiced:
                    if claim != "stop_call_dropped":
                        events.append(stop_event)
                elif claim != "fade_call_dropped":
                    if claim == "fade_args_swapped":
                        events.append(("fade", data, 0, 6, 0))
                    elif claim == "fade_edx_wrong":
                        events.append(("fade", data, case.unit, 0, 6))
                    else:
                        events.append(("fade", data, 0, 0, 6))
        node = case.next.get(node, 0)
        if claim == "walk_stops_at_first":
            break
    answer = head if claim == "eax_left_as_head" else 0
    tail = 0
    for event in events:
        if event[0] == "stop":
            tail = case.unit
        elif event[0] == "fade":
            tail = 0
    if claim == "edx_left_as_unit":
        tail = case.unit
    return events, answer, tail


def entry_stack():
    """The ESP machine.call starts FUN_004cb220 at: a return word and two words."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


CLAIMS = (
    "list_slot_wrong",
    "set_call_dropped",
    "set_arg_wrong",
    "set_row_offset_wrong",
    "set_null_row_kept",
    "resolve_call_dropped",
    "resolve_arg_wrong",
    "row_call_dropped",
    "row_arg_wrong",
    "match_inverted",
    "walk_stops_at_first",
    "arg1_test_flipped",
    "arg1_read_from_first_word",
    "voiced_call_dropped",
    "voiced_arg_wrong",
    "voiced_test_flipped",
    "stop_stack_word_wrong",
    "stop_arg_order_wrong",
    "stop_call_dropped",
    "fade_call_dropped",
    "fade_args_swapped",
    "fade_edx_wrong",
    "eax_left_as_head",
    "edx_left_as_unit",
    "ebx_not_restored",
    "esi_not_restored",
    "edi_not_restored",
    "stack_word_wrong",
)


class World:
    """The rig: the six helpers hooked, each call recorded with its arguments."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(SET_GET, self.on_set, 0)
        machine.hook(RESOLVE, self.on_resolve, 0)
        machine.hook(FIRST_ROW, self.on_row, 0)
        machine.hook(VOICED, self.on_voiced, 0)
        machine.hook(FADE, self.on_fade, 2)
        machine.hook(STOP, self.on_stop, 1)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_set(self, machine):
        """FUN_004ca410(unit): the unit's sound-set record."""
        self.events.append(("set", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.case.set_record

    def on_resolve(self, machine):
        """FUN_004b9ca0(handle): the playing-sound index of that handle."""
        self.events.append(("resolve", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.case.resolved.get(machine.mu.reg_read(UC_X86_REG_ECX), 0)

    def on_row(self, machine):
        """FUN_00481890(index): the group's first row."""
        self.events.append(("row", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.case.row_of.get(machine.mu.reg_read(UC_X86_REG_ECX), 0)

    def on_voiced(self, machine):
        """FUN_004b9be0(handle): whether that sound speaks."""
        self.events.append(("voiced", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.case.voiced_of.get(machine.mu.reg_read(UC_X86_REG_ECX), 0)

    def on_fade(self, machine):
        """FUN_004b9ef0(handle, 0, 0, 6): fade that sound out."""
        self.events.append(("fade", machine.mu.reg_read(UC_X86_REG_ECX), machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1)))
        return 0

    def on_stop(self, machine):
        """FUN_004ba790(handle, unit, word): stop that sound."""
        self.events.append(("stop", machine.mu.reg_read(UC_X86_REG_ECX), machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return 0


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & MASK:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real fade against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer, want_edx = simulate(case, claim)
    answer = machine.call(FUNC, case.unit, case.mode, ecx=case.unit, limit=CALL_LIMIT,
                          regs={"ebx": KEEP_EBX, "esi": KEEP_ESI, "edi": KEEP_EDI,
                                "ebp": KEEP_EBP})
    mu = machine.mu
    diffs = []
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    for name, register, wanted in (("EAX", UC_X86_REG_EAX, want_answer),
                                   ("EBX", UC_X86_REG_EBX, KEEP_EBX),
                                   ("EDX", UC_X86_REG_EDX, want_edx),
                                   ("ESI", UC_X86_REG_ESI, KEEP_ESI),
                                   ("EDI", UC_X86_REG_EDI, KEEP_EDI),
                                   ("EBP", UC_X86_REG_EBP, KEEP_EBP)):
        got = mu.reg_read(register)
        if claim == name.lower() + "_not_restored":
            wanted = 0
        if got != wanted:
            diffs.append(f"{name} left at {got:#x}, the model wants {wanted:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (ENTRY_BYTES - 4 if claim == "stack_word_wrong" else ENTRY_BYTES)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if answer != want_answer:
        diffs.append(f"the call returned {answer:#x}, the model wants {want_answer:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                             # mode 0, two of three match
        Case(machine, mode=1),                                     # the fade mode, nothing voiced
        Case(machine, voiced=(1, 0, 1)),                           # the fade mode, mixed voices
        Case(machine, rows=(8, 9, 10)),                            # no node in the current group
        Case(machine, has_set=False),                              # a unit with no sound set
        Case(machine, rows=(7,)),                                  # a single matching node
        Case(machine, head=1),                                     # an empty node list
        Case(machine, rows=(7, 7, 7, 7, 7), voiced=(1, 1, 0, 0, 1), mode=1),   # a longer chain
        Case(machine, mode=1, decoy=1),                            # the slot the wrong offset reads
        Case(machine, rows=()),                                    # an empty chain
    ]


def random_cases(rng, machine, count):
    """Fades of other chain lengths, row values, voices and modes."""
    cases = []
    for _ in range(count):
        size = rng.randrange(0, 6)
        cases.append(Case(machine, rows=tuple(rng.randrange(6, 11) for _ in range(size)),
                          voiced=tuple(rng.randrange(2) for _ in range(size)),
                          mode=rng.randrange(2), has_set=rng.randrange(4) != 0,
                          head=1 if size and rng.randrange(4) == 0 else 0,
                          decoy=1 if rng.randrange(3) == 0 else 0))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"unit {case.unit:#x}, set {case.set_record:#x}, head {case.head:#x}, "
            f"{len(case.nodes)} nodes, rows {case.rows}, mode {case.mode}")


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
