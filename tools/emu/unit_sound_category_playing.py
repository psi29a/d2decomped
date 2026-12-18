#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004CA900 (unit_sound_category_playing): the category check of a unit's sound list.

    cd tools/emu && .venv/bin/python unit_sound_category_playing.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x4ca900 0x4ca990`, 2026-12-17) is: the batch-8
function collision.md "The unit's own list of playing sounds" names — the
ambient-sound sequencer `FUN_004cb460` calls it twice to decide whether to
re-trigger, the state remfunc `FUN_004d90f0` calls it to find a loop still on
the unit, and nine call sites in eight callers answer to it. ECX is the unit,
EDX the sound-category index; plain `RET`, no stack words. A null unit is
fatal (message id `0xc47`), which this oracle does not exercise. With a unit,
the sound-enabled getter `FUN_004df880` (`DAT_007c8c78`, the flag
`sound_state_enabled` also reads) runs first and a zero answer ends the call
with 0 — sound off, nothing already playing. Otherwise
`sound_group_first_row` (`FUN_00481890`) reads the group's first row for the
index, `table_8e_byte_61` (`FUN_004818c0`) reads the channel-count byte of
that row, and the unit's list head at `[unit+0x78]` is walked (node data at
`+0`, next at `+4`): each node's data is resolved through `FUN_004b9ca0` and
the first node whose resolved value falls in `[first_row, first_row + count)`
— signed compares, the sum wrapping — wins, and the call answers that node's
data. An empty or exhausted list answers 0. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4ca900 0x4ca990 /tmp/d.txt

# gaps-runs: 004ca900

The oracle hooks `sound_group_first_row`, the count-byte table read and the
resolver as recorders — the resolver answers a per-case value for each node
data — and runs the sound-enabled getter as game.exe's own code with the
global set per case. The unit block and the node chain are allocated per case.
Each case checks the ordered events, EAX, ECX (the unit on the disabled path,
`first_row` on the empty-list path, the range's high bound on a find, and on
an exhausted walk the high bound or the last node's data, whichever compare
the last node failed), the kept registers at the `RET`
(EBX/ESI/EDI/EBP are the entry values), ESP and EIP == RET_MAGIC. Fixed cases
cover an empty list, sound disabled, one matching node, the low and high
range bounds, a count above one byte, an index differing from the first row
and two matching nodes; random cases add other enabled values, indices, first
rows, counts, node counts and resolved values around the bounds.
Twenty-one planted bugs are checked:
the enabled gate dropped, the empty list answering 1, the first-row and
count-byte calls unlogged, the count taken as a whole word, the range bounds
made exclusive or inclusive, the bounds taken from the index, the resolved
value off by one, the walk reversed or stopped after the first node, the find
answering the node's position or 0, ECX left 0 or the unit on the paths that
leave other values, EBX/ESI/EDI/EBP left clobbered and the `RET` word off.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "enabled_gate_dropped",
    "empty_list_returns_one",
    "first_row_call_dropped",
    "count_call_dropped",
    "count_full_word_not_byte",
    "range_low_exclusive",
    "range_high_inclusive",
    "resolved_off_by_one",
    "low_bound_uses_id",
    "high_bound_uses_id",
    "walk_order_reversed",
    "next_offset_0x8",
    "found_returns_index",
    "eax_zero_on_found",
    "ecx_at_ret_wrong",
    "ecx_is_unit_at_ret",
    "ebx_not_restored",
    "esi_not_restored",
    "edi_not_restored",
    "ebp_not_restored",
    "ret_word_wrong",
)

FUNC = 0x4CA900
NAME = "unit_sound_category_playing"
SOUND_ENABLED = 0x4DF880                 # MOV EAX,[0x7c8c78]; RET — runs as-is
ENABLED_GLOBAL = 0x7C8C78                # the sound-enabled flag
FIRST_ROW = 0x481890                     # sound_group_first_row (hooked)
COUNT_BYTE = 0x4818C0                    # table_8e_byte_61 (hooked, only AL counts)
RESOLVE = 0x4B9CA0                       # FUN_004b9ca0: node data -> resolved value (hooked)
LIST_HEAD = 0x78                         # the unit's sound-node list head
NODE_DATA = 0x0                          # a node's data
NODE_NEXT = 0x4                          # a node's next pointer
UNIT_BLOCK = 0x80
NODE_BLOCK = 0x10
FATAL_ID = 0xC47                         # the null-unit message id, not exercised
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & MASK


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def entry_stack():
    """The ESP machine.call starts the function at (before its argument words)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def incoming_of(seed):
    """The registers the entry sees beyond the convention's, distinctive per seed."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def simulate(world, case, claim=None):
    """The ordered events, EAX and ECX a run should leave; a claim bends the
    model, the hooks keep recording reality."""
    events = []
    if case.enabled == 0 and claim != "enabled_gate_dropped":
        return [], 0, world.unit_addr

    if claim != "first_row_call_dropped":
        events.append(("first_row", case.id))
    if claim != "count_call_dropped":
        events.append(("count_byte", case.first_row))

    count = case.count & 0xFF
    if claim == "count_full_word_not_byte":
        count = case.count
    low, high = case.first_row, _u32(case.first_row + count)
    if claim == "low_bound_uses_id":
        low = case.id
    if claim == "high_bound_uses_id":
        high = _u32(case.id + count)
    low, high = _s32(low), _s32(high)

    nodes = case.nodes
    if claim == "walk_order_reversed":
        nodes = nodes[::-1]
    if claim == "next_offset_0x8":
        nodes = nodes[:1]

    # ECX at the RET follows the compares of the last node visited: below the
    # low bound it holds that node's data, past it the range's high bound.
    last_ecx = case.first_row
    for index, (data, resolved) in enumerate(nodes):
        events.append(("resolve", data, resolved))
        r = _s32(resolved) + (1 if claim == "resolved_off_by_one" else 0)
        if r < low:
            last_ecx = data
            continue
        last_ecx = high
        if claim == "range_low_exclusive":
            inside = low < r < high
        elif claim == "range_high_inclusive":
            inside = low <= r <= high
        else:
            inside = low <= r < high
        if inside:
            if claim == "eax_zero_on_found":
                return events, 0, high
            if claim == "found_returns_index":
                return events, index, high
            return events, data, high

    if not nodes and claim == "empty_list_returns_one":
        return events, 1, case.first_row
    return events, 0, last_ecx


class World:
    """The rig: the three table/resolver calls hooked as recorders; the
    sound-enabled global, the unit block and the node chain set per case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        self.unit_addr = 0
        self.resolve_map = {}
        machine.hook(FIRST_ROW, self.on_first_row, 0)
        machine.hook(COUNT_BYTE, self.on_count_byte, 0)
        machine.hook(RESOLVE, self.on_resolve, 0)

    def reset(self, case):
        self.events = []
        self.case = case
        self.resolve_map = {data: resolved for data, resolved in case.nodes}
        m = self.machine
        m.w32(ENABLED_GLOBAL, case.enabled)
        unit = m.alloc(UNIT_BLOCK)
        m.mu.mem_write(unit, bytes(UNIT_BLOCK))
        head, prev = 0, None
        for data, _ in case.nodes:
            node = m.alloc(NODE_BLOCK)
            m.mu.mem_write(node, bytes(NODE_BLOCK))
            m.w32(node + NODE_DATA, data)
            if prev is None:
                head = node
            else:
                m.w32(prev + NODE_NEXT, node)
            prev = node
        m.w32(unit + LIST_HEAD, head)
        self.unit_addr = unit

    def on_first_row(self, m):
        id_word = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        self.events.append(("first_row", id_word))
        return self.case.first_row

    def on_count_byte(self, m):
        index = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        self.events.append(("count_byte", index))
        return self.case.count

    def on_resolve(self, m):
        data = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        resolved = _u32(self.resolve_map[data])
        self.events.append(("resolve", data, resolved))
        return resolved


class Case:
    """One call: the enabled global's value, the category index, the first
    row and count the table hooks answer, the node chain as (data, resolved)
    pairs and the seed of the entry registers."""

    def __init__(self, enabled, id_word, first_row, count, nodes, seed):
        self.enabled = _u32(enabled)
        self.id = _u32(id_word)
        self.first_row = _u32(first_row)
        self.count = _u32(count)
        self.nodes = tuple((_u32(d), _u32(r)) for d, r in nodes)
        self.seed = seed


def show(events):
    return "[" + ", ".join("(" + ", ".join(v if isinstance(v, str) else f"{v:#x}"
                                           for v in event) + ")"
                           for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_eax, want_ecx = simulate(world, case, claim)
    diffs = []
    reg = incoming_of(case.seed)
    answer = machine.call(FUNC, ecx=world.unit_addr, edx=case.id,
                          regs={"eax": reg["eax"], "ebx": reg["ebx"],
                                "esi": reg["esi"], "edi": reg["edi"],
                                "ebp": reg["ebp"]},
                          limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != _u32(want_eax):
        diffs.append(f"EAX left at {answer:#x}, the model wants {_u32(want_eax):#x}")
    got_ecx = _u32(mu.reg_read(UC_X86_REG_ECX))
    want_ecx = 0 if claim == "ecx_at_ret_wrong" else \
        world.unit_addr if claim == "ecx_is_unit_at_ret" else _u32(want_ecx)
    if got_ecx != want_ecx:
        diffs.append(f"ECX left at {got_ecx:#x}, the model wants {want_ecx:#x}")
    for name, register, key in (("EBX", UC_X86_REG_EBX, "ebx"),
                                ("ESI", UC_X86_REG_ESI, "esi"),
                                ("EDI", UC_X86_REG_EDI, "edi"),
                                ("EBP", UC_X86_REG_EBP, "ebp")):
        got = mu.reg_read(register)
        want = 0 if claim == f"{key}_not_restored" else reg[key]
        if got != want:
            diffs.append(f"{name} left at {got:#x}, the model wants {want:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(1, 0x9E3, 0x50, 5, (), 11),                                   # an empty list
        Case(0, 0x9E3, 0x50, 5, ((0xDA01, 0x50),), 12),                   # sound disabled
        Case(1, 7, 100, 5, ((0xDA02, 102),), 13),                         # one matching node
        Case(1, 0, 10, 5, ((0xDA03, 10),), 14),                           # resolved at the low bound
        Case(1, 0, 10, 5, ((0xDA04, 15), (0xDA05, 14)), 15),             # a node at the high bound, then one below it
        Case(1, 0, 0, 0x1234, ((0xDA06, 0x100), (0xDA07, 5)), 16),       # a count above one byte
        Case(1, 7, 100, 5, ((0xDA08, 50), (0xDA09, 102)), 17),           # the index differs from the first row
        Case(1, 0, 0, 100, ((0xDAAA, 1), (0xDAAB, 2)), 18),              # two matching nodes
        Case(1, 0x1234, 0xFFFFFFF0, 0x100, ((0xDA0C, -0x20),), 19),      # a negative first row, the count over a byte
    ]


def random_cases(rng, count):
    """Other enabled values, indices, first rows, counts, chains and seeds."""
    cases = []
    for _ in range(count):
        first_row = rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFF0,
                                rng.getrandbits(32)))
        cnt = rng.choice((0, 1, 5, 0xFF, 0x100, 0x1234, rng.getrandbits(32)))
        high = _u32(first_row + (cnt & 0xFF))
        nodes, seen = [], set()
        for _ in range(rng.choice((0, 1, 1, 2, 3, 4))):
            data = rng.getrandbits(32)
            while data in seen:
                data = rng.getrandbits(32)
            seen.add(data)
            resolved = rng.choice((first_row, _u32(first_row - 1), high,
                                   _u32(high - 1), _s32(first_row) + rng.randint(-2, 2),
                                   rng.getrandbits(32)))
            nodes.append((data, resolved))
        cases.append(Case(rng.choice((0, 1, rng.getrandbits(32))),
                          rng.choice((0, 7, 0x9E3, rng.getrandbits(32))),
                          first_row, cnt, nodes, rng.getrandbits(24)))
    return cases[:count]


def describe(case):
    return (f"enabled {case.enabled:#x}, id {case.id:#x}, first row {case.first_row:#x}, "
            f"count {case.count:#x}, nodes " +
            ", ".join(f"(data {d:#x}, resolved {_s32(r)})" for d, r in case.nodes))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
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
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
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