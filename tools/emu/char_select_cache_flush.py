#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00437b90 (char_select_cache_flush) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python char_select_cache_flush.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00437b90

FUN_00437b90 takes nothing (81 bytes, 0x437b90..0x437be1). char-select.md
cites it: the name cache at DAT_00779de8 holds 0x10-byte entries (hash,
packet pointer, expiry, next), and a refused character "runs FUN_00437b90
and stops the caching". Measured body:

1. The head DAT_00779de8 walks its chain; per entry it frees the packet at
   +4 through FUN_00412650 (CharSel.cpp line 0x10c, flag 0) and then the
   entry itself with the next line 0x10d, following the link at +0xc.
2. On every path — an empty chain included — DAT_00779de8 is zeroed and a
   tail jump reaches `realm_list_free` (FUN_00430a20), whose answer EAX
   carries out (frontend-mainmenus.md: it returns 1).

## The oracle

Each case plants a chain of fake entries with distinct payload markers, then
calls; the observations are the recorded frees' pointers and lines, the head
afterwards and EAX. Mutants `swap_free_lines`, `entry_for_payload`,
`drop_second_free`, `head_not_cleared`, `null_chain_skips_tail` and
`wrong_return_value` plant model faults; each is caught at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x437B90
NAME = "char_select_cache_flush"
MEM_FREE = 0x412650           # the debug free: (ptr, tag file, line, flags)
REALM_FREE = 0x430A20         # realm_list_free's entry, reached by tail jump
HEAD = 0x779DE8               # DAT_00779de8, the cache head
TAG = 0x6D4DBC                # the CharSel.cpp string this file passes
PAYLOAD_LINE = 0x10C          # the packet's line in that file
ENTRY_LINE = 0x10D            # the entry's own line
REALM_RET = 0x1               # what the hooked realm_list_free answers
LIMIT = 5000
STOCK = ("56" "8b 35 e8 9d 77 00" "85 f6" "74 36" "57" "8d 64 24 00"
         "8b 46 04" "8b 7e 0c" "6a 00" "68 0c 01 00 00" "68 bc 4d 6d 00"
         "50" "e8 98 aa fd ff" "6a 00" "68 0d 01 00 00" "68 bc 4d 6d 00"
         "56" "e8 86 aa fd ff" "85 ff" "8b f7" "75 d0" "5f"
         "c7 05 e8 9d 77 00 00 00 00 00" "5e" "e9 3f 8e ff ff")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case plants a chain under DAT_00779de8 and calls."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.frees = []

        def on_free(e):
            self.frees.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
            return 0

        def on_realm_free(e):
            return REALM_RET

        machine.hook(MEM_FREE, on_free, 4)
        machine.hook(REALM_FREE, on_realm_free, 0)

    def plant(self, length):
        """Fake entries: +4 a payload marker, +0xc the next entry."""
        nodes = []
        for index in range(length):
            node = self.machine.alloc(0x20)
            self.machine.w32(node + 0x04, 0x5A5A0000 + index)
            self.machine.w32(node + 0x0C, 0)
            nodes.append(node)
        for node, following in zip(nodes, nodes[1:]):
            self.machine.w32(node + 0x0C, following)
        return nodes

    def run(self, case):
        (length,) = case
        machine = self.machine
        self.frees = []
        nodes = self.plant(length)
        self.last_nodes = nodes
        self.planted_head = nodes[0] if nodes else 0
        machine.w32(HEAD, self.planted_head)
        result = machine.call(ADDR, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "frees": tuple(self.frees),
                "head_after": machine.r32(HEAD)}


def model(rig, case, mutation=None):
    """What FUN_00437b90 should answer: the frees it makes and the head's end."""
    (length,) = case
    nodes = rig.last_nodes
    first_line = ENTRY_LINE if mutation == "swap_free_lines" else PAYLOAD_LINE
    second_line = PAYLOAD_LINE if mutation == "swap_free_lines" else ENTRY_LINE
    frees = []
    for index, node in enumerate(nodes):
        payload = 0x5A5A0000 + index
        if mutation == "entry_for_payload":
            payload = node
        frees.append((payload, TAG, first_line, 0))
        if not (mutation == "drop_second_free" and index == len(nodes) - 1):
            frees.append((node, TAG, second_line, 0))
    answer = REALM_RET
    if mutation == "wrong_return_value":
        answer = 0
    if case[0] == 0 and mutation == "null_chain_skips_tail":
        # An empty chain never reaches the tail jump, so nothing answers.
        answer = 0
    head_after = rig.planted_head if mutation == "head_not_cleared" else 0
    return {"eax": answer & 0xFFFFFFFF,
            "eip": emu.RET_MAGIC,
            # The pushes and pops balance; ESP ends at the call base.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            "frees": tuple(frees),
            "head_after": head_after}


def fixed_cases():
    """(chain length,): no chain, one entry and a short chain."""
    return [(0,), (1,), (3,)]


def random_case(rng):
    return (rng.choice((0, 1, rng.getrandbits(3), rng.getrandbits(6))),)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "frees", "head_after"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("swap_free_lines", "entry_for_payload", "drop_second_free",
             "head_not_cleared", "null_chain_skips_tail", "wrong_return_value")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()