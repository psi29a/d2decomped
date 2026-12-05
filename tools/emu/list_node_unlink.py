# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005642e0 (list_node_unlink) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python list_node_unlink.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005642e0

FUN_005642e0 removes node p (ECX) from the doubly linked list whose nodes
carry backward at +0 and forward at +4: it writes p's forward into the
backward node's forward slot, then p's backward into the forward node's
backward slot — the standard two-pointer splice-out. A null p raises
d2d_assert_caller_address(0x87) before any store. Callers are FUN_005645e0
(twice) and FUN_00564b20; the complementary insert is link_node_after
(FUN_00564250, frontier-ring.md). Because a single-node or two-node list
makes one of p.backward/p.forward zero in real code (the stores then hit
address 0 or 4), the oracle only exercises mid-list nodes with both
neighbors present.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5642E0

POISON = 0xA5
NODES = 5              # fake nodes in the playground, linked head to tail
NODE = 8               # bytes per node: backward at +0, forward at +4
GUARD = 32             # poisoned bytes around the block


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """The real code reached the assert/fatal path instead of returning."""

    def __init__(self, code):
        self.code = code


def fresh_block(machine):
    """Poison-surrounded block holding NODES linked nodes; returns the node
    pointer list. Every interior node has both neighbors present so neither
    store targets address 0/4."""
    block_len = NODES * NODE
    base = machine.alloc(GUARD + block_len + GUARD)
    machine.mu.mem_write(base, bytes((POISON,) * (GUARD + block_len + GUARD)))
    first = base + GUARD
    nodes = [first + i * NODE for i in range(NODES)]
    for i in range(NODES):
        machine.w32(nodes[i], nodes[i - 1] if i else 0)                   # backward at +0
        machine.w32(nodes[i] + 4, nodes[i + 1] if i < NODES - 1 else 0)   # forward at +4
    return nodes


def run(machine, p):
    """Call the real code; returns ("return", None) or ("fatal", code)."""
    try:
        machine.call(ADDR, ecx=p, limit=10_000)
    except Fatal as err:
        return "fatal", err.code
    return "return", None


def block_of(machine, nodes):
    return b"".join(machine.read(n, NODE) for n in nodes)


def compare(machine, nodes, p, mutation):
    """Unlink p (or take the null-guard path) and diff the whole block against
    the (possibly bent) model prediction."""
    before = block_of(machine, nodes)
    backward = int.from_bytes(machine.read(p, 4), "little") if p else 0
    forward = int.from_bytes(machine.read(p + 4, 4), "little") if p else 0

    if mutation == "swapped_slots":
        stores = {backward: forward, forward + 4: backward}
    elif mutation == "one_sided":
        stores = {backward + 4: forward}
    else:
        stores = {backward + 4: forward, forward: backward}

    expect = ("stores", stores) if p or mutation == "no_guard" else ("fatal", 0x87)
    outcome, got_code = run(machine, p)
    after = block_of(machine, nodes)

    kind, payload = expect
    if kind == "fatal":
        if outcome != "fatal" or got_code != payload:
            raise CaseFailure(f"guard predicted {payload:#x} but real gave {outcome}/{got_code}")
        if after != before:
            raise CaseFailure("guard path still touched a node")
        return

    if outcome == "fatal":
        raise CaseFailure(f"call should succeed but hit fatal {got_code:#x}")
    want = bytearray(before)
    for addr, value in payload.items():
        rel = addr - nodes[0]
        if 0 <= rel and rel + 4 <= len(want):
            want[rel:rel + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
    if bytes(want) != after:
        diff = [i for i in range(len(want)) if want[i] != after[i]]
        raise CaseFailure(f"block differs at offsets {diff[:8]}")


# Scenarios: interior node indices to unlink; plus one null-pointer case.
FIXED_CASES = [1, NODES - 2, None]

MUTATIONS = [
    "no_guard",      # null node predicted to unlink (real code asserts)
    "swapped_slots", # backward's own slot and forward+4 written instead
    "one_sided",     # only the backward node's forward gets updated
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

    machine.hook(0x681E09, fatal_exit, 0)

    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append((len(cases) % (NODES - 2)) + 1)
    for case_index, spec in enumerate(cases):
        nodes = fresh_block(machine)
        p = nodes[spec] if isinstance(spec, int) else 0
        try:
            compare(machine, nodes, p, None)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for mutation in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            nodes = fresh_block(machine)
            p = nodes[spec] if isinstance(spec, int) else 0
            try:
                compare(machine, nodes, p, mutation)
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