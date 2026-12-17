# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00564fd0 (inv_cube_item_count) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inv_cube_item_count.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00564fd0

FUN_00564fd0 takes the player's inventory head in EAX ([unit+0x60], which
the caller loads at 0x566606) and returns how many stored inventory items sit
on page 3 — the Horadric Cube's storage page. The walk: FUN_0063b2c0 gives
the first stored node (a null answer leaves the count at 0), then per node
FUN_0063dfd0 turns the node into the item it carries, FUN_0063dfa0 fetches
the next node and FUN_00628250 answers the item's page; a page of 3 bumps
the count in EBX, which moves to EAX at the exit. Each of the four walkers
takes one stack word and cleans it up, so the frame balances across the
loop (measured 2026-12-16).

The single caller is the recipe search d2d_cube_cube_recipe (FUN_005665f0)
at 0x56660c, which compares the count against a cubemain row's numinputs
(cube.md). The sibling inv_has_cube_item (00566e20) answers the boolean
form of the same question, and trade_items_takeable (005672d0) uses the
page-2 form.

## The oracle

The four walkers are hooked (each nstack 1): the test builds a made-up
inventory — an inv pointer plus one node and one item pointer per page —
and the handlers answer those pointers and record the call trace. Each case
compares the returned count, the trace (first, then per node item/next/
page), the kept EDX/EBX/ESI/EDI sentinels, EIP and the stack pointer. Fixed
cases cover the empty inventory, one item on page 3, one item elsewhere and
mixed page lists; mutants `page_wrong` (counts page 2), `counts_every_item`,
`empty_returns_one`, `first_item_skipped`, `last_item_skipped`,
`count_off_by_one` and `page_on_next_item` (the trace's page query paired
with the following item) plant model faults; each is caught at the default
count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x564FD0
W_FIRST = 0x63B2C0          # inv -> the first stored node (0 when the list is empty)
W_ITEM = 0x63DFD0           # node -> the item it carries
W_NEXT = 0x63DFA0           # node -> the next node (0 at the end)
W_PAGE = 0x628250           # item -> its page (3: the Horadric Cube)
PAGE_CUBE = 3
CALL_LIMIT = 400
EDX_KEEP = 0xED5ED5ED
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
FIXED = ((), (3,), (0,), (3, 3, 2), (0, 1, 2, 3, 3), (3, 0, 3, 1, 3, 2, 3))


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.m = machine
        self.pages = []
        self.nodes = []
        self.items = []
        self.inv = 0
        self.trace = []
        self.by_node = {}
        self.by_item = {}

    def install(self):
        m = self.m

        def first(e):
            self.trace.append(("first", e.arg(0)))
            return self.nodes[0] if self.nodes else 0

        def item(e):
            self.trace.append(("item", e.arg(0)))
            return self.by_node.get(e.arg(0), 0)

        def nxt(e):
            self.trace.append(("next", e.arg(0)))
            i = self.nodes.index(e.arg(0)) if e.arg(0) in self.nodes else -1
            return self.nodes[i + 1] if 0 <= i + 1 < len(self.nodes) else 0

        def page(e):
            self.trace.append(("page", e.arg(0)))
            return self.by_item.get(e.arg(0), 0)

        m.hook(W_FIRST, first, 1)
        m.hook(W_ITEM, item, 1)
        m.hook(W_NEXT, nxt, 1)
        m.hook(W_PAGE, page, 1)

    def setup(self, pages):
        m = self.m
        self.pages = list(pages)
        self.nodes = []
        self.items = []
        self.by_node = {}
        self.by_item = {}
        self.trace = []
        self.inv = m.alloc(0x40)
        m.w32(self.inv, 0x01020304)     # the inventory magic; cosmetic, the walkers are hooked
        for p in self.pages:
            node = m.alloc(0x20)
            item = m.alloc(0x40)
            self.nodes.append(node)
            self.items.append(item)
            self.by_node[node] = item
            self.by_item[item] = p


def model_count(pages, claim=None):
    seq = pages
    if claim == "first_item_skipped":
        seq = pages[1:]
    elif claim == "last_item_skipped":
        seq = pages[:-1]
    if claim == "counts_every_item":
        n = len(pages)
    elif claim == "page_wrong":
        n = sum(1 for p in seq if p == 2)
    else:
        n = sum(1 for p in seq if p == PAGE_CUBE)
    if claim == "count_off_by_one":
        n += 1
    if claim == "empty_returns_one" and not pages:
        n = 1
    return n


def model_trace(rig, claim=None):
    tr = [("first", rig.inv)]
    n = len(rig.nodes)
    for i in range(n):
        tr.append(("item", rig.nodes[i]))
        tr.append(("next", rig.nodes[i]))
        if claim == "page_on_next_item":
            tr.append(("page", rig.items[i + 1] if i + 1 < n else 0))
        else:
            tr.append(("page", rig.items[i]))
    return tr


def verify(machine, rig, pages, claim=None):
    rig.setup(pages)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4    # no stack arguments
    got = machine.call(FUNC, limit=CALL_LIMIT,
                       regs={"eax": rig.inv, "edx": EDX_KEEP, "ebx": EBX_KEEP,
                             "esi": ESI_KEEP, "edi": EDI_KEEP})
    got &= 0xFFFFFFFF
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"eip=0x{machine.mu.reg_read(UC_X86_REG_EIP):08x} want RET_MAGIC")
    want_count = model_count(rig.pages, claim)
    if got != want_count:
        raise CaseFailure(f"count {got} want {want_count} (pages {rig.pages})")
    want_trace = model_trace(rig, claim)
    if rig.trace != want_trace:
        raise CaseFailure(f"trace differs: {rig.trace} want {want_trace}")
    for reg, keep in ((UC_X86_REG_EDX, EDX_KEEP), (UC_X86_REG_EBX, EBX_KEEP),
                      (UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP)):
        if machine.mu.reg_read(reg) != keep:
            raise CaseFailure(f"reg 0x{reg:x} clobbered: 0x{machine.mu.reg_read(reg):08x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != entry_sp + 4:
        raise CaseFailure("stack pointer moved")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261246)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    seed = args.seed
    while made < args.count:
        if made < len(FIXED):
            pages = FIXED[made]
        else:
            rng = random.Random(seed + made)
            pages = tuple(rng.randrange(6) for _ in range(rng.randrange(9)))
        try:
            verify(machine, rig, pages)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (pages {pages}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00564fd0 inv_cube_item_count")

    if args.mutation_check:
        claims = ("page_wrong", "counts_every_item", "empty_returns_one", "first_item_skipped",
                  "last_item_skipped", "count_off_by_one", "page_on_next_item")
        for claim in claims:
            caught = False
            for pages in FIXED:
                try:
                    verify(machine, rig, pages, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00564fd0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()