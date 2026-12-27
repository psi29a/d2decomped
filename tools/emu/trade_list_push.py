# SPDX-License-Identifier: GPL-3.0-or-later
r"""Pushing a node onto a trade list, on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python trade_list_push.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00567350

FUN_00567350 (`0x567350..0x567397`, 74 bytes, hidden EAX a unit, three
stack words, `RET 0xc`) is called once, from `FUN_00568770` at
`0x568925`:

- `FUN_006221a0` (`player_data`, one stack word) resolves the unit to
  its player data; a null answer returns. The pointer at
  `player_data + 0x5c` is then read; a null answer returns too.
- `alloc_checked` (`FUN_0040b430`, ECX the pool, EDX the size, stack
  `".\PLAYER\PlrTrade.cpp"`, line `0xc5b`, `0`) makes a 12-byte node
  from the pool at `[[first stack word] + 0x1c]` (size `0xc`).
- The node gets the second stack word, the third stack word, and the
  list head at `trade + 0x8`; the new node becomes that head.

## The oracle

`FUN_00567350` runs as game.exe wrote it. Its two callees are hooked
and logged: `FUN_006221a0` returns a scripted player-data pointer and
`FUN_0040b430` returns a scripted node address, recording ECX, EDX
and the three stack words. After each case the node fields and the
list head are read back. Fixed cases cover a null player-data answer,
a null trade pointer, an empty and a non-empty head; random cases
re-roll the pointers and the two stored words.
`--mutation-check` plants defects in the model: `player_data_gate_dropped`,
`trade_gate_dropped`, `node_fields_swapped`, `next_link_wrong`,
`head_not_updated`, `alloc_size_wrong`, `alloc_pool_wrong` and
`alloc_line_wrong`.

No MPQs are read. `trade_swap.py` only hooked `FUN_00567350`; this
oracle runs it for real.
"""
import argparse
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import checked_emu
import emu

FUNC = 0x567350                  # the trade list push
PLAYER_DATA = 0x6221A0           # unit -> player data (one stack word)
ALLOC = 0x40B430                 # alloc_checked (ECX pool, EDX size, 3 stack words)
FILE_ADDR = 0x6E11D8             # ".\PLAYER\PlrTrade.cpp"


def _u32(value):
    return value & 0xFFFFFFFF


def expected(case, mutation=None):
    """The (events, node fields, head) the model predicts."""
    events = [("player_data", case["unit"])]
    if case["player_data"] == 0 and mutation != "player_data_gate_dropped":
        return events, None, case["old_head"]
    if case["trade"] == 0 and mutation != "trade_gate_dropped":
        return events, None, case["old_head"]
    size = 0x10 if mutation == "alloc_size_wrong" else 0xC
    pool = case["holder"] if mutation == "alloc_pool_wrong" else case["pool"]
    line = 0xC5C if mutation == "alloc_line_wrong" else 0xC5B
    events.append(("alloc", pool, size, FILE_ADDR, line, 0))
    second, third = (case["third"], case["second"]) if mutation == "node_fields_swapped" else (case["second"], case["third"])
    nxt = 0 if mutation == "next_link_wrong" else case["old_head"]
    node = (second, third, nxt)
    head = case["old_head"] if mutation == "head_not_updated" else case["node"]
    return events, node, head


class Rig:
    """One emulated game.exe with the two callees hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.unit = self.machine.alloc(0x100)
        self.pcdata = self.machine.alloc(0x200)
        self.trade = self.machine.alloc(0x100)
        self.holder = self.machine.alloc(0x40)
        self.pool = self.machine.alloc(0x1000)
        self.node = self.machine.alloc(0x10)
        self.machine.w32(self.holder + 0x1C, self.pool)
        self.events = []
        self.player_data_result = 0
        self.alloc_result = self.node

        def player_data(current):
            self.events.append(("player_data", current.arg(0)))
            return self.player_data_result

        def alloc(current):
            self.events.append(("alloc", current.mu.reg_read(UC_X86_REG_ECX),
                                current.mu.reg_read(UC_X86_REG_EDX),
                                current.arg(0), current.arg(1), current.arg(2)))
            return self.alloc_result

        self.machine.hook(PLAYER_DATA, player_data, 1)
        self.machine.hook(ALLOC, alloc, 3)


def fixed_cases():
    """Null player data, null trade, empty and non-empty heads."""
    return [
        {"player_data": 0, "trade": 0x4000, "old_head": 0x1111,
         "second": 0x2222, "third": 0x3333},
        {"player_data": 0x5000, "trade": 0, "old_head": 0x1111,
         "second": 0x2222, "third": 0x3333},
        {"player_data": 0x5000, "trade": 0x4000, "old_head": 0,
         "second": 0x2222, "third": 0x3333},
        {"player_data": 0x5000, "trade": 0x4000, "old_head": 0x1111,
         "second": 0x2222, "third": 0x3333},
        {"player_data": 0x5000, "trade": 0x4000, "old_head": 0x4444,
         "second": 0xFFFFFFFF, "third": 0x80000000},
    ]


def random_case(rng):
    return {"player_data": rng.choice((0, 0x5000, 0x6000, rng.randrange(1, 0x10000))),
            "trade": rng.choice((0, 0x4000, 0x7000, rng.randrange(1, 0x10000))),
            "old_head": rng.choice((0, 0x1111, 0x4444, rng.randrange(0, 0x10000))),
            "second": rng.getrandbits(32), "third": rng.getrandbits(32)}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        one = dict(one, unit=rig.unit, holder=rig.holder, pool=rig.pool, node=rig.node)
        machine = rig.machine
        machine.w32(rig.pcdata + 0x5C, rig.trade if one["trade"] else 0)
        machine.w32(rig.trade + 8, _u32(one["old_head"]))
        for slot in range(3):
            machine.w32(rig.node + slot * 4, 0xDEAD0000 + slot)
        rig.player_data_result = rig.pcdata if one["player_data"] else 0
        rig.alloc_result = rig.node
        rig.events.clear()
        machine.call(FUNC, rig.holder, _u32(one["second"]), _u32(one["third"]),
                     regs={"eax": rig.unit})
        got_node = tuple(machine.r32(rig.node + slot * 4) for slot in range(3))
        got = (rig.events, got_node, machine.r32(rig.trade + 8))
        want = expected(one, mutation)
        if want[1] is None:
            got = (rig.events, None, machine.r32(rig.trade + 8))
        if got != want:
            return (f"case {number}: {one} gives {got}, "
                    f"the model says {want}")
    return None


MUTATIONS = [
    "player_data_gate_dropped",  # allocate even when player_data answers null
    "trade_gate_dropped",        # allocate even when the +0x5c pointer is null
    "node_fields_swapped",       # the third word goes first, the second second
    "next_link_wrong",           # the new node's link is 0, not the old head
    "head_not_updated",          # the list head keeps the old node
    "alloc_size_wrong",          # a 0x10 node instead of 0xc
    "alloc_pool_wrong",          # the pool is the holder, not holder + 0x1c
    "alloc_line_wrong",          # line 0xc5c instead of 0xc5b
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} trade list push cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
