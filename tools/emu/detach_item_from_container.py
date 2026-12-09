# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00557f50 (take one item out of its container: the stored walk, then the cursor slot) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python detach_item_from_container.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00557f50

`FUN_00557f50` (region 0x557f50..0x557f98, 71 bytes) takes the item to remove in EBX and the container unit's
inventory head (`[unit+0x60]`, a struct with magic 0x1020304) in EDI. It answers nothing (both exits are bare `ret`):

    node = FUN_0063b2c0(inv)                 ; the first stored item of the inventory (inv +0xc)
    while node != 0:
        item = FUN_0063dfd0(node)            ; the item this node carries
        if item == target:                   ; a match leaves at once, through the grid path
            FUN_0063ad90(inv, item)          ; "out of the grid": removes it only while type is 4
            return
        node = FUN_0063dfa0(node)            ; the next node, read before the body runs again
    cursor = FUN_0063c1e0(inv)               ; inv +0x20, the item on the cursor
    if cursor == target:                     ; and only then:
        d2d_inv_set_cursor_item(inv, 0)      ; detach whatever sits on the cursor

The six callees are hooked here with per-case values (node lists, the items each node carries, the cursor slot), so
this oracle checks which calls run in which order with which words and what stops the walk. The wrapper that feeds it
is FUN_00557fa0: it takes the item from its stack argument and the inventory from `[EDX+0x60]` (XrefsTo of both found,
measured 2026-12-09; the pointer references sit in FUN_00557fd0's pair-driver call and in d2d_ground_items_expire at
0x558c17).

```sh
cd tools/emu
.venv/bin/python detach_item_from_container.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as U

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x557F50

FIRST = 0x63B2C0                # the inventory's first node (one stack word, ret 4)
NODE_ITEM = 0x63DFD0            # a node's carried item (ret 4)
NEXT = 0x63DFA0                 # a node's next (ret 4)
CURSOR_GET = 0x63C1E0           # the inventory's cursor slot at +0x20 (ret 4)
GRID_REMOVE = 0x63AD90          # out of the grid: two stack words, ret 8
SET_CURSOR = 0x63C180           # d2d_inv_set_cursor_item: two stack words, ret 8

WATCH_BYTES = 16                 # a block watched for writes; nothing here should touch memory


def pattern(seed):
    """The watched block: words with no zero in them, so a written 0 shows anywhere."""
    return bytes((((i * 13 + (seed & 0x3F)) & 0x7E) | 0x81) for i in range(WATCH_BYTES))


class Rig:
    """One emulator per case; the six callees replay a scripted walk and record every call."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.watch = self.machine.alloc(WATCH_BYTES)
        self.events = []
        self.script = {}
        self.machine.hook(FIRST, self.on_first, 1)
        self.machine.hook(NODE_ITEM, self.on_node_item, 1)
        self.machine.hook(NEXT, self.on_next, 1)
        self.machine.hook(CURSOR_GET, self.on_cursor_get, 1)
        self.machine.hook(GRID_REMOVE, self.on_grid_remove, 2)
        self.machine.hook(SET_CURSOR, self.on_set_cursor, 2)

    def on_first(self, e):
        self.events.append(("first", e.arg(0) & 0xFFFF_FFFF))
        return self.script["first"] & 0xFFFF_FFFF

    def on_node_item(self, e):
        node = e.arg(0) & 0xFFFF_FFFF
        item = self.script["items"].get(node, 0) & 0xFFFF_FFFF
        self.events.append(("item", node, item))
        return item

    def on_next(self, e):
        node = e.arg(0) & 0xFFFF_FFFF
        self.events.append(("next", node))
        return self.script["next"].get(node, 0) & 0xFFFF_FFFF

    def on_cursor_get(self, e):
        self.events.append(("cursor_get", e.arg(0) & 0xFFFF_FFFF))
        return self.script["cursor"] & 0xFFFF_FFFF

    def on_grid_remove(self, e):
        self.events.append(("grid_remove", e.arg(0) & 0xFFFF_FFFF, e.arg(1) & 0xFFFF_FFFF))
        return 0x1234_5678

    def on_set_cursor(self, e):
        self.events.append(("set_cursor", e.arg(0) & 0xFFFF_FFFF, e.arg(1) & 0xFFFF_FFFF))
        return 0

    def run(self, case):
        (inv_word, target, first_node, node_items, next_map, cursor, seed) = case
        machine = self.machine
        machine.mu.mem_write(self.watch, pattern(seed))
        self.script = {"first": first_node, "items": node_items, "next": next_map, "cursor": cursor}
        self.events = []
        machine.call(FUNC, regs={"EBX": target & 0xFFFF_FFFF, "EDI": inv_word & 0xFFFF_FFFF}, limit=2000)
        return {"events": tuple(self.events),
                "watch": bytes(machine.mu.mem_read(self.watch, WATCH_BYTES)),
                "esp": machine.mu.reg_read(U.UC_X86_REG_ESP), "ebp": machine.mu.reg_read(U.UC_X86_REG_EBP)}


def expected_events(case, mutation=None):
    """The scripted walk the real function performs; each mutant is a model that differs on some case."""
    (inv_word, target, first_node, node_items, next_map, cursor, _) = case
    inv_word &= 0xFFFF_FFFF
    target &= 0xFFFF_FFFF
    cursor &= 0xFFFF_FFFF
    events = [("first", inv_word)]
    node = first_node & 0xFFFF_FFFF
    matched = False
    while node != 0:
        item = node_items.get(node, 0) & 0xFFFF_FFFF
        events.append(("item", node, item))
        if item == target and mutation != "match_on_any_item":          # the inverted-compare model matches any item
            matched = True
            break
        if mutation == "step_uses_the_item_not_the_node":               # a model that steps on the item instead
            events.append(("next", item))
            node = next_map.get(item, 0) & 0xFFFF_FFFF
        else:
            events.append(("next", node))
            node = next_map.get(node, 0) & 0xFFFF_FFFF
    if matched:
        if mutation == "grid_remove_skipped_on_match":                  # a model that drops the grid call
            return tuple(events)
        events.append(("grid_remove", inv_word, target))
        if mutation in ("cursor_checked_after_match", "match_path_keeps_walking"):
            tail = next_map.get(node, 0) & 0xFFFF_FFFF
            while mutation == "match_path_keeps_walking" and tail != 0:
                later = node_items.get(tail, 0) & 0xFFFF_FFFF
                events.append(("item", tail, later))
                if later == target:
                    events.append(("grid_remove", inv_word, later))
                tail = next_map.get(tail, 0) & 0xFFFF_FFFF
            if mutation == "cursor_checked_after_match":
                events.append(("cursor_get", inv_word))
                if cursor == target:
                    events.append(("set_cursor", inv_word, 0))
        return tuple(events)
    events.append(("cursor_get", inv_word))                               # the slot is read whenever the walk ends without a match
    if mutation == "clear_cursor_without_the_test":                        # a model that clears the slot unconditionally
        events.append(("set_cursor", inv_word, 0))
    elif cursor == target:
        events.append(("set_cursor", inv_word, 0))
    return tuple(events)


MUTATIONS = ("grid_remove_skipped_on_match", "cursor_checked_after_match", "match_path_keeps_walking",
             "step_uses_the_item_not_the_node", "clear_cursor_without_the_test", "match_on_any_item")


def cases(count, seed):
    """Matches at each depth of a chain beside empty walks; the cursor matching and not; an item never made."""
    rng = random.Random(seed)
    inv = 0x7000_2000
    n1, n2, n3 = 0x1111_0001, 0x2222_0002, 0x3333_0003
    other, match, far = 0x4444_0004, 0x5555_0005, 0x6666_0006
    ahead = {n1: other, n2: other}
    fixed = [
        (inv, match, n1, {n1: other, n2: other, n3: match}, {n1: n2, n2: n3, n3: 0}, far, 1),    # match at depth 3
        (inv, match, n1, {n1: match}, {n1: 0}, far, 2),                                          # match at the first node
        (inv, match, 0, {}, {}, far, 3),                                                         # empty inventory, cursor away
        (inv, match, 0, {}, {}, match, 4),                                                       # empty walk, cursor holds it
        (inv, match, n1, ahead, {n1: 0}, far, 5),                                                # one node, no match
        (inv, other, n1, ahead, {n1: n2, n2: 0}, match, 6),                                      # target never made
        (inv, match, n1, {n1: match, n2: other}, {n1: n2, n2: 0}, far, 7),                       # match with nodes after it
    ]
    extra = []
    for _ in range(max(0, count - len(fixed))):
        cursor = rng.choice([match, far, 0])
        items = {n1: other, n2: match} if rng.randrange(2) else dict(ahead)
        extra.append((inv, match, n1, items, {n1: n2, n2: 0}, cursor, rng.getrandbits(6)))
    return fixed + extra


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    expected_esp = emu.STACK + emu.STACK_SIZE - 0x1000               # bare rets over the frame's two pushes
    for number, case in enumerate(cases_to_run):
        rig = Rig(exe)
        got = rig.run(case)
        expected = expected_events(case, mutation)
        problems = []
        if got["events"] != expected:
            for index in range(max(len(got["events"]), len(expected))):
                left = got["events"][index] if index < len(got["events"]) else None
                right = expected[index] if index < len(expected) else None
                if left != right:
                    problems.append(f"events[{index}]: got={left!r} want={right!r}")
                    break
        if got["watch"] != pattern(case[6]):                          # this function writes no memory of its own
            problems.append("the watched block changed")
        if got["esp"] != expected_esp:
            problems.append(f"esp=0x{got['esp']:08x} want=0x{expected_esp:08x}")
        if got["ebp"] != 0:                                           # the caller's EBP, untouched by this frame
            problems.append(f"ebp=0x{got['ebp']:08x} want the caller's (0 here)")
        if problems:
            return f"case {number} inv={case[0]:#x} target={case[1]:#x}: " + "; ".join(problems[:2])
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    sweep = cases(args.count, args.seed)
    difference = check(exe, sweep)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} detach_item_from_container")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()