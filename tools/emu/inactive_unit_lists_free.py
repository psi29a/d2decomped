# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_00543080 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python inactive_unit_lists_free.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00543080

`FUN_00543080` (`FreeAllInactiveLists` per collision.md batch 20;
0x543080..0x543137, 0xb8 bytes, fastcall the game in **ECX**, bare `RET`;
its one call site is `FUN_0052c7f0`):

    EBX = ECX                                  ; the game
    [EBP-4] = EBX+0xd8                         ; the slot cursor, pInactiveUnitList[0]
    [EBP-0xc] = 5                              ; the act counter
  act loop (0x5430a0):
    EDI = [cursor]                             ; the act's list head
    JZ next act                                ; a null head skips the act
  node loop (0x5430b3):
    ESI = [EDI+0x10]                           ; the item chain head
    EDX = [EDI+0x14] ; [EBP-8] = EDX           ; the next node, held
    JZ past items
  item loop (0x5430c0): ECX = [EBX+0x1c]       ; the pool
    PUSH 0 ; PUSH 0x29a ; EDX = ESI ; ESI = [ESI+0x30]   ; the record's next link
    PUSH 0x6e0bc8 ; CALL 0x40b480              ; the free wrapper: pool in ECX,
                                       ;   the record in EDX, ".\UNIT\SUnitInactive.cpp",
                                       ;   line 0x29a, 0; it saves EDX and hands its
                                       ;   address to the freer at 0x409ab0
    JNZ item loop while ESI                  ; the chain runs through record +0x30
  past items (0x5430dd): EDX = [EDI+8]         ; the unit chain head
    JZ past units
  unit loop (0x5430e4): ECX = [EBX+0x1c] ; ESI = [EDX]   ; the unit's next link at +0
    PUSH 0 ; PUSH 0x2a4 ; PUSH 0x6e0bc8 ; CALL 0x40b480  ; line 0x2a4
    EDX = ESI ; JNZ unit loop                 ; the chain runs through unit +0
  past units (0x543100): EAX = EDI ; CALL 0x541cd0       ; the monster-list walker,
                                       ;   the node in EAX, bare RET (it walks the
                                       ;   list at node +0xc and frees each record
                                       ;   itself, line 0x8c, through the same pool)
    ECX = [EBX+0x1c] ; PUSH 0 ; PUSH 0x2ab ; PUSH 0x6e0bc8 ; EDX = EDI
    CALL 0x40b480                             ; the node itself, line 0x2ab
    CMP [EBP-8],0 ; JNZ node loop             ; the held next node
  next act (0x543123): cursor += 4 ; counter -= 1 ; JNZ act loop
    POP EDI ; POP ESI ; POP EBX ; MOV ESP,EBP ; POP EBP ; RET

EAX at the exit is the free wrapper's answer of the last node processed, or
the cursor start `game+0xd8` the entry computes with `LEA EAX,[EBX+0xd8]`,
which stands when no node ran.
Nothing here writes the list slots or the nodes: the freeing happens inside
the hooked callees.

Oracle: hook the free wrapper (records the ECX pool, the EDX target and the
three stack words, answers a sentinel) and the monster-list walker (records
the EAX node, answers a sentinel), dirty-fill the game block, put the pool
sentinel at game+0x1c, build the five act lists from the case (nodes chain
through +0x14, item records through +0x30, units through +0), run
FUN_00543080 with the game in ECX, then compare the answer and the call
trace against a model built from the inputs alone. Twelve planted model
faults must each be caught.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

FUNC = 0x543080
WRAPPER = 0x40B480                # the free wrapper: ECX pool, EDX target, file, line, flags (ret 0xc)
MONSTER = 0x541CD0                # the monster-list walker: the node in EAX, bare RET
FILE_PTR = 0x6E0BC8               # ".\UNIT\SUnitInactive.cpp"
LINE_ITEM = 0x29A
LINE_UNIT = 0x2A4
LINE_NODE = 0x2AB
GAME_SIZE = 0x100
GAME_LIST = 0xD8                 # pInactiveUnitList[5] starts here
GAME_FIELD_1C = 0x1C             # the pool handed to the wrapper in ECX
NODE_SIZE = 0x18
UNIT_SIZE = 8
REC_SIZE = 0x38
ACTS = 5
FILL = 0xEE
POOL = 0x51515151                # the pool sentinel at game+0x1c
FREE_ANSWER = 0x33               # what the free wrapper stand-in answers
MONSTER_ANSWER = 0x77            # what the monster-list walker stand-in answers
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK = 0xFFFFFFFF
LIMIT = 200_000


def model(case, world, mutation=None):
    """What the disassembly says the case produces. case = the five act
    specs, each None or a tuple of (unit count, record count) nodes; world
    carries the rig's game pointer and the built node records."""
    pool = 0 if mutation == "pool_wrong" else POOL
    calls = []
    processed = 0
    acts = range(ACTS)
    if mutation == "acts_four":
        acts = range(ACTS - 1)
    elif mutation == "acts_skip_first":
        acts = range(1, ACTS)
    item_line = 0x299 if mutation == "item_line_wrong" else LINE_ITEM
    unit_line = 0x2A5 if mutation == "unit_line_wrong" else LINE_UNIT
    node_line = 0x2AA if mutation == "node_line_wrong" else LINE_NODE
    for act in acts:
        for node in world["acts"][act] or ():
            processed += 1
            units = list(node["units"])
            records = list(node["records"])
            if mutation == "units_reversed":
                units.reverse()
            if mutation == "items_reversed":
                records.reverse()
            if mutation == "monster_call_first":
                calls.append(("monster", node["addr"]))

            def emit_free(target, line):
                calls.append(("free", pool, target, FILE_PTR, line, 0))

            if mutation != "chains_order_swapped":
                for record in records:
                    emit_free(record, item_line)
                for unit in units:
                    emit_free(unit, unit_line)
            else:
                for unit in units:
                    emit_free(unit, unit_line)
                for record in records:
                    emit_free(record, item_line)
            if mutation not in ("monster_call_skipped", "monster_call_first"):
                calls.append(("monster", node["addr"]))
            if mutation != "node_free_skipped":
                emit_free(node["addr"], node_line)
    return {"eax": FREE_ANSWER if processed
            else (world["game"] + GAME_LIST) & MASK, "calls": calls}


MUTATIONS = (
    "item_line_wrong",
    "unit_line_wrong",
    "node_line_wrong",
    "items_reversed",
    "units_reversed",
    "monster_call_skipped",
    "monster_call_first",
    "node_free_skipped",
    "acts_four",
    "acts_skip_first",
    "pool_wrong",
    "chains_order_swapped",
)


def fixed_cases():
    """The six hand-picked cases: the single node with one unit and one
    record, the nodes in acts 2 and 4 with act 0 empty, the multi-chain act
    (empty chains, three units with one record, two units with three
    records), the three-node act 1, the five empty acts and the mixed
    shapes across acts 0, 1 and 3."""
    return [
        (((1, 1),), None, None, None, None),
        (None, None, ((1, 1),), None, ((2, 2),)),
        (((0, 0), (3, 1), (2, 3)), None, None, None, None),
        (None, ((1, 0), (0, 1), (1, 1)), None, None, None),
        (None, None, None, None, None),
        (((2, 0), (0, 2)), ((1, 1),), None, ((0, 0),), None),
    ]


def random_case(rng):
    acts = []
    for _ in range(ACTS):
        if rng.random() < 0.5:
            acts.append(tuple((rng.randint(0, 3), rng.randint(0, 3))
                              for _ in range(rng.randint(1, 3))))
        else:
            acts.append(None)
    return tuple(acts)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.world, mutation)
        for key in ("eax", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


class Rig:
    """Dirty-fill the game block, put the pool sentinel at game+0x1c, build
    the five act lists from the case (nodes chain through +0x14, item
    records through +0x30, units through +0), hook the two callees and call
    FUN_00543080 with the game in ECX."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(WRAPPER, self.on_wrapper, 3)
        self.machine.hook(MONSTER, self.on_monster, 0)
        self.calls = []
        self.world = {}

    def on_wrapper(self, e):
        self.calls.append(("free", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           e.arg(0), e.arg(1), e.arg(2)))
        return FREE_ANSWER

    def on_monster(self, e):
        self.calls.append(("monster", e.mu.reg_read(UC_X86_REG_EAX)))
        return MONSTER_ANSWER

    def run(self, case):
        m = self.machine
        self.calls = []
        g = m.alloc(GAME_SIZE, zero=False)
        m.mu.mem_write(g, bytes([FILL]) * GAME_SIZE)
        m.w32(g + GAME_FIELD_1C, POOL)
        built = []
        heads = [0] * ACTS
        for ai in range(ACTS):
            nodes = []
            prev = 0
            for (unit_count, rec_count) in (case[ai] or ()):
                n = m.alloc(NODE_SIZE, zero=False)
                m.mu.mem_write(n, bytes([FILL]) * NODE_SIZE)
                units = []
                for _ in range(unit_count):
                    u = m.alloc(UNIT_SIZE, zero=False)
                    m.mu.mem_write(u, bytes([FILL]) * UNIT_SIZE)
                    units.append(u)
                for k in range(unit_count - 1):
                    m.w32(units[k], units[k + 1])
                if units:
                    m.w32(units[-1], 0)
                records = []
                for _ in range(rec_count):
                    r = m.alloc(REC_SIZE, zero=False)
                    m.mu.mem_write(r, bytes([FILL]) * REC_SIZE)
                    records.append(r)
                for k in range(rec_count - 1):
                    m.w32(records[k] + 0x30, records[k + 1])
                if records:
                    m.w32(records[-1] + 0x30, 0)
                m.w32(n + 8, units[0] if units else 0)
                m.w32(n + 0x10, records[0] if records else 0)
                if prev:
                    m.w32(prev + 0x14, n)
                prev = n
                nodes.append({"addr": n, "units": units, "records": records})
            if nodes:
                heads[ai] = nodes[0]["addr"]
                m.w32(prev + 0x14, 0)
            built.append(nodes)
        for ai in range(ACTS):
            m.w32(g + GAME_LIST + ai * 4, heads[ai])
        self.world = {"game": g, "acts": built}
        answer = m.call(FUNC, ecx=g, limit=LIMIT)
        eip = m.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        answer &= MASK
        return {"eax": answer, "calls": list(self.calls)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} "
          f"inactive_unit_lists_free")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()