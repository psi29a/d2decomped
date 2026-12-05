# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00564250 (link_node_after) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python link_node_after.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00564250

FUN_00564250 splices a doubly linked node into a list (each node holds its
backward pointer at +0 and forward pointer at +4). ECX is the anchor node a,
EDX the element b to link in. When both are non-null it sets b's backward to a,
copies a's forward into b, points that old forward node's backward at b, and
finally makes a point forward at b — insert b after a. A null argument raises
d2d_assert_caller_address with 0x77 (anchor) or 0x78 (element) before any
store. The single caller is FUN_005645e0 (unnamed-frontier.md); the same +0/+4
layout and the complementary unlink appear in FUN_005642e0, traced next.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x564250

POISON = 0xA5
NODES = 4              # fake nodes in the playground, linked head to tail
NODE = 8               # bytes per node: backward at +0, forward at +4
GUARD = 32             # poisoned bytes around the block


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """The real code reached the assert/fatal path instead of returning."""

    def __init__(self, code):
        self.code = code


def guard_code(a, b):
    """Assert line for this call: None when both pointers are usable."""
    if a == 0:
        return 0x77
    if b == 0:
        return 0x78
    return None


def model(a, b, old_forward):
    """Predicted stores of the splice as {address: value}; None when the guard
    rejects (no store happens at all)."""
    if guard_code(a, b) is not None:
        return None
    return {b: a, b + 4: old_forward, old_forward: b, a + 4: b}


def fresh_block(machine):
    """Poison-surrounded block holding NODES linked nodes plus one spare node;
    returns (base_of_first_node, node_ptrs, spare_ptr)."""
    block_len = (NODES + 1) * NODE
    base = machine.alloc(GUARD + block_len + GUARD)
    machine.mu.mem_write(base, bytes((POISON,) * (GUARD + block_len + GUARD)))
    first = base + GUARD
    nodes = [first + i * NODE for i in range(NODES)]
    for i in range(NODES):
        machine.w32(nodes[i], nodes[i - 1] if i else 0)          # backward at +0
        machine.w32(nodes[i] + 4, nodes[i + 1] if i < NODES - 1 else 0)  # forward at +4
    return first, nodes, first + NODES * NODE


def run(machine, a, b):
    """Call the real code; returns ("return", None) or ("fatal", code)."""
    try:
        machine.call(ADDR, ecx=a, edx=b, limit=10_000)
    except Fatal as err:
        return "fatal", err.code
    return "return", None


def fixed_or_random(count):
    """Fixed scenarios first, then random splices. Anchors stay away from the
    tail so the old forward pointer is always a real node (splicing after the
    tail would store into address 0, which real code faults on)."""
    rng = random.Random(20261205)
    cases = list(FIXED_CASES)
    while len(cases) < count:
        anchor = rng.randrange(NODES - 1)
        cases.append((anchor, rng.choice([True, False])))
    return cases


def compare(machine, before, nodes, spare, a, b, mutation):
    """Run one scenario; `mutation` bends only the prediction. Raises
    CaseFailure on any divergence between real behavior and the (defected)
    model."""
    old_forward = int.from_bytes(machine.read(a + 4, 4), "little") if a else 0
    stores = model(a, b, old_forward)
    code = guard_code(a, b)
    if mutation == "no_guard":
        stores = stores or {a or 0xDEADBEEF: b or 0xDEADBEEF}
        code = None
    elif mutation == "stale_forward_link" and old_forward:
        stores.pop(old_forward, None)
    elif mutation == "stale_anchor_forward" and a:
        stores.pop(a + 4, None)

    outcome, got_code = run(machine, a, b)
    after = b"".join(machine.read(n, NODE) for n in nodes + [spare])

    if stores is None:
        if outcome != "fatal" or got_code != code:
            raise CaseFailure(f"guard predicted {code:#x} but real gave {outcome}/{got_code}")
        if after != before:
            raise CaseFailure("guard path still touched a node")
        return

    if outcome == "fatal":
        raise CaseFailure(f"splice should succeed but hit fatal {got_code:#x}")
    want = bytearray(before)
    for addr, value in stores.items():
        rel = addr - nodes[0]
        if 0 <= rel and rel + 4 <= len(want):
            want[rel:rel + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
    if bytes(want) != after:
        diff = [i for i in range(len(want)) if want[i] != after[i]]
        raise CaseFailure(f"block differs at offsets {diff[:8]}")


# Scenarios as (anchor index or None, use spare node or None).
FIXED_CASES = [
    (0, True),              # splice the spare in after the head
    (NODES - 2, True),      # near the tail: old forward is still a real node
    (None, True),           # null anchor: assert 0x77 before any store
    (0, False),             # null element: assert 0x78
]

MUTATIONS = [
    "no_guard",                  # null arguments predicted to splice anyway
    "stale_forward_link",        # old forward node's backward left stale
    "stale_anchor_forward",      # the anchor never learns about the new node
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))

    errors = []

    def note_error(current):            # d2d_assert_caller_address records the code
        errors.append(current.arg(0))
        return 0

    machine.hook(0x408090, note_error, 0)
    machine.hook(0x408a60, lambda current: 0, 0)  # error print, inert here

    def fatal_exit(current):            # FUN_00681e09 never returns in the oracle
        raise Fatal(errors[-1] if errors else -1)

    machine.hook(0x681e09, fatal_exit, 0)

    for case_index, (anchor_index, use_spare) in enumerate(fixed_or_random(args.count)):
        first, nodes, spare = fresh_block(machine)
        a = nodes[anchor_index] if anchor_index is not None else 0
        b = spare if use_spare else 0
        before = b"".join(machine.read(n, NODE) for n in nodes + [spare])
        try:
            compare(machine, before, nodes, spare, a, b, None)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{args.count} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for mutation in MUTATIONS:
        caught_at = None
        for case_index, (anchor_index, use_spare) in enumerate(FIXED_CASES):
            first, nodes, spare = fresh_block(machine)
            a = nodes[anchor_index] if anchor_index is not None else 0
            b = spare if use_spare else 0
            before = b"".join(machine.read(n, NODE) for n in nodes + [spare])
            try:
                compare(machine, before, nodes, spare, a, b, mutation)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {mutation}: NOT CAUGHT")
            uncaught.append(mutation)
        else:
            print(f"mutant {mutation}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()