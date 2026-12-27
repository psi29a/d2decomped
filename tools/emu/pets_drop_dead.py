# SPDX-License-Identifier: GPL-3.0-or-later
r"""pets_drop_dead against game.exe (FUN_00575590).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u pets_drop_dead.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00575590

FUN_00575590 (`pets_drop_dead`, player-frontier.md "The owner's pet lists":
"(player, lists): for each PetType row from 1 but 7, each node whose unit is
gone or dead (`FUN_005541b0`): `FUN_005750e0(id, 0)`. Only caller
FUN_00575630") is __fastcall on ECX/EBX a unit-lookup context with two stack
words - the player, which FUN_005750e0 later takes in EDX (its prologue
`MOV ESI,EDX`), and the pet-list struct whose first word points at the row
slots - and ends `RET 0x8`.

Flow from the disassembly (0x575590..0x57562d):

- The row count is signed: [[0x744304] + 0xbf0] (`tables`, pet-ai.md
  "pettype_row"); at or below 1 the body is skipped and the function returns.
- For each row i from 1 up to the count but not 7 (the slot word sits at
  `*struct + 12 * i`), it walks the node chain: +4 the pet id, +0x14 the next
  node. A null head simply moves on to the next row.
- unit lookup FUN_00552f60 (ECX the context, EDX 1, the id on the stack,
  nstack 1 as in pet_group_release.py) answers the pet's unit; a null answer
  means it is gone. A found unit goes to the dead test FUN_005541b0 (thiscall,
  no stack words); a nonzero answer means dead. Either way pet_remove_by_id
  FUN_005750e0 runs with (ECX the context, EDX the player word, the id and 0
  on the stack, `RET 0x8` measured at its epilogue).
- Every exit reloads the row count into EAX, so the final EAX is always the
  count itself - an observable of its own.

The three callees are replaced and record their call: the ECX/EDX registers
each site leaves plus the stack words. The fake tables block, the list struct,
the slot array and every node block are built per case and checked untouched
after the run; the slot array keeps zeros beyond its written heads, which is
what makes `row_stride_wrong` (a model reading at 0xe0 * i) diverge. Ten
mutants - `row_seven_not_skipped`, `row_stride_wrong`, `first_row_included`,
`count_gate_off_by_one`, `empty_head_stops_loop`, `remove_when_alive`,
`skip_remove_on_missing`, `dead_test_inverted`, `find_type_wrong` and
`remove_flag_word_wrong` - each diverge on a fixed case (the self-check proves
it) and are caught at the default count and at `--count 1`. Checks game.exe
only: d2d has no counterpart of this sweep yet.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x575590                  # pets_drop_dead: context in EBX, two stack words, RET 8
FIND = 0x552F60                  # unit lookup: ECX the context, EDX the type, id on the stack
DEAD = 0x5541B0                  # the dead test: thiscall on the unit, no stack words
REMOVE = 0x5750E0                # pet_remove_by_id: context in ECX, player in EDX, RET 8

DATA_TABLES_PTR = 0x744304       # `tables`; pet-ai.md "pettype_row"
COUNT_OFF = 0xBF0                # the signed PetType row count inside tables
SKIP_ROW = 7                     # the row pets_drop_dead never walks
ROW_STRIDE = 0xC                 # one slot word per row

TBL_SIZE = 0xC00                 # covers [tbl + 0xbf0]
NODE_BLOCK = 0x20                # a node block; only +4 (id) and +0x14 (next) are planted
ID_OFF = 0x4                     # node +4: the pet id
NEXT_OFF = 0x14                  # node +0x14: the next node of the chain

REMOVE_ANSWER = 0xF00DCAFE       # what the pet_remove_by_id stub answers (never read)

KEEP = 0xA5A5A5A5                # the preset of the blocks' other words
MASK = 0xFFFFFFFF

# call() writes RET_MAGIC below the two stack words, so the frame lands at a
# fixed place; RET 8 leaves ESP twelve bytes above the magic word.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4 - 8          # the two argument words under the return word


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks the three callees; each hook records its registers and stack words."""

    def __init__(self, machine):
        self.events = []
        self.finds = {}          # a node id's unit answer (the FIND stub answers from it)
        self.units = {}          # a unit value's dead flag (the DEAD stub answers from it)
        machine.hook(FIND, self.find, 1)
        machine.hook(DEAD, self.dead, 0)
        machine.hook(REMOVE, self.remove, 2)

    def find(self, machine):
        unit_id = machine.arg(0)
        self.events.append(("find", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), unit_id))
        return self.finds.get(unit_id, 0) & MASK

    def dead(self, machine):
        unit = machine.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("dead", unit))
        return self.units.get(unit, 0) & MASK

    def remove(self, machine):
        self.events.append(("remove", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1)))
        return REMOVE_ANSWER


def parse(case, mutation=None):
    """The event list; the final EAX is always the row count."""
    count = case["n"]
    events = []
    first_row = 0 if mutation == "first_row_included" else 1
    rows = range(first_row, count)
    if mutation == "count_gate_off_by_one" and count == 1:
        rows = [1]                # the bent gate still walks row 1 at a count of one
    for row in rows:
        if row == SKIP_ROW and mutation != "row_seven_not_skipped":
            continue
        nodes = [] if mutation == "row_stride_wrong" else (case["rows"][row]
                                                           if row < len(case["rows"]) else [])
        if not nodes and mutation == "empty_head_stops_loop":
            break                 # the real sweep only skips the empty row
        for node in nodes:
            unit_type = 2 if mutation == "find_type_wrong" else 1
            events.append(("find", case["ctx"], unit_type, node["id"]))
            unit = node["find"]
            removed = False
            if unit == 0:
                removed = mutation != "skip_remove_on_missing"
            else:
                events.append(("dead", unit))
                dead_flag = case["units"][unit]
                removed = (dead_flag == 0) if mutation == "dead_test_inverted" else dead_flag != 0
            if mutation == "remove_when_alive":
                removed = True
            if removed:
                flag_word = 1 if mutation == "remove_flag_word_wrong" else 0
                events.append(("remove", case["ctx"], case["word1"], node["id"], flag_word))
    return events, count & MASK


def fixed_cases():
    """(n, rows): a live found pet and a missing one, a nine-row sweep with an empty
    first row and dead pets on the skipped row 7, a count of one, and a negative
    count. Row 0 always holds a node so `first_row_included` has something to find."""
    ctx = 0x50455453              # "PET S": the context value the cases pass in EBX
    units_a = {0x1DEA0001: 0, 0x1DEA0002: 1}
    units_b = {0x1DEB0007: 1, 0x1DEB0008: 0}
    return [
        {"n": 3, "ctx": ctx, "word1": 0x400010, "units": units_a, "rows": [
            [{"id": 0xC3, "find": 0x1DEA0002}],                       # row 0: never walked
            [{"id": 0xA1, "find": 0x1DEA0001}],                       # found and alive: no removal
            [{"id": 0xB2, "find": 0}],                                # gone: removed
        ]},
        {"n": 9, "ctx": ctx, "word1": 0x400020, "units": units_b, "rows": [
            [{"id": 0xC4, "find": 0}],
            [],                                                       # row 1: empty, the sweep goes on
            [{"id": 0xA2, "find": 0x1DEB0008}],
            [{"id": 0xA3, "find": 0x1DEB0008}, {"id": 0xA4, "find": 0x1DEB0008}],
            [{"id": 0xA5, "find": 0x1DEB0008}],
            [{"id": 0xA6, "find": 0x1DEB0008}],
            [{"id": 0xA7, "find": 0x1DEB0007}],                       # row 7: dead, never walked
            [{"id": 0xA8, "find": 0x1DEB0007}],
        ]},
        {"n": 1, "ctx": ctx, "word1": 0x400030, "units": units_a, "rows": [
            [{"id": 0xC5, "find": 0x1DEA0001}],                       # row 0: never walked
            [{"id": 0xA9, "find": 0x1DEA0002}],                       # row 1 exists but the gate skips it
        ]},
        {"n": -5, "ctx": ctx, "word1": 0x400040, "units": units_a, "rows": [
            [{"id": 0xC6, "find": 0x1DEA0002}],
            [{"id": 0xAA, "find": 0}],
        ]},
    ]


def random_case(rng):
    n = rng.choice([rng.getrandbits(3) - 4, 0, 1, 2, rng.randint(2, 14)])
    depth = max(n, 1) + 1
    units = {}
    rows = []
    used_ids = set()
    for _row in range(depth):
        nodes = []
        for _node in range(rng.choice([0, 0, 1, 1, 2])):
            unit_id = rng.getrandbits(24)
            while unit_id in used_ids:
                unit_id = rng.getrandbits(24)
            used_ids.add(unit_id)
            unit = rng.choice([0, 0] + [rng.getrandbits(31) | 0x10000 for _ in range(3)])
            if unit:
                units[unit] = rng.choice([0, 1])
            nodes.append({"id": unit_id, "find": unit})
        rows.append(nodes)
    return {
        "n": n,
        "ctx": rng.choice([0x50455453, rng.getrandbits(32)]),
        "word1": rng.choice([rng.getrandbits(32), 0, 1]),
        "units": units,
        "rows": rows,
    }


def describe(case):
    return f"n={case['n']} word1={case['word1'] & MASK:#x} rows={[len(r) for r in case['rows']]}"


def build(machine, case):
    """The tables block, the list struct over a zeroed slot array and every node
    block; each built region comes back as baseline bytes for the keep check."""
    tbl = machine.alloc(TBL_SIZE)
    machine.w32(DATA_TABLES_PTR, tbl)
    machine.w32(tbl + COUNT_OFF, case["n"] & MASK)
    slot_rows = max(len(case["rows"]), 2)
    # The extra room past the written heads stays zero: that is what a model
    # reading at 0xe0 * i instead of 12 * i would find there.
    slots = machine.alloc((slot_rows + 1) * ROW_STRIDE + 0xE0)
    l_struct = machine.alloc(4)
    machine.w32(l_struct, slots)
    node_blocks = []
    for row, nodes in enumerate(case["rows"]):
        head = 0
        for node in reversed(nodes):
            block = machine.alloc(NODE_BLOCK)
            machine.mu.mem_write(block, KEEP.to_bytes(4, "little") * (NODE_BLOCK // 4))
            machine.w32(block + ID_OFF, node["id"] & MASK)
            machine.w32(block + NEXT_OFF, head)
            node_blocks.append(block)
            head = block
        if row < slot_rows:
            machine.w32(slots + ROW_STRIDE * row, head)
    baselines = [(slots, machine.read(slots, slot_rows * ROW_STRIDE))]
    baselines += [(block, machine.read(block, NODE_BLOCK)) for block in node_blocks]
    return baselines, l_struct


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    rig.events = []
    rig.units = dict(case["units"])
    rig.finds = {node["id"]: node["find"] for row in case["rows"] for node in row}
    baselines, l_struct = build(machine, case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want = parse(case, mutation)
    eax = machine.call(FUNC, case["word1"], l_struct, ecx=case["ctx"],
                       regs={"EBX": case["ctx"]}, limit=100000)
    if rig.events != want[0]:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want[0]}")
    if eax != want[1]:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want[1]:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != ENTRY_SP + 4 + 8:
        raise CaseFailure(f"{label}: ESP {sp:#x}, RET 8 wants {ENTRY_SP + 12:#x}")
    for address, before in baselines:
        if machine.read(address, len(before)) != before:
            raise CaseFailure(f"{label}: a built block changed")


CLAIMS = (
    "row_seven_not_skipped",
    "row_stride_wrong",
    "first_row_included",
    "count_gate_off_by_one",
    "empty_head_stops_loop",
    "remove_when_alive",
    "skip_remove_on_missing",
    "dead_test_inverted",
    "find_type_wrong",
    "remove_flag_word_wrong",
)


def main():
    parser = argparse.ArgumentParser(description="the dead-pet sweep over the pet lists")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} pets_drop_dead")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()