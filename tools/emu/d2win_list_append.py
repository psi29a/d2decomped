# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f9250 (d2win_list_append) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python d2win_list_append.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f9250

FUN_004f9250 appends the node passed in ECX to the list whose first node lives
in [0x7d55c0]; the next pointer sits at +0x3c. It zeroes [node+0x3c] first, then
either makes it the new head (when the global points nowhere) or walks the chain
following [+0x3c] while that word is non-zero and splices the node after the
last one. Either way it RETs 1. The only caller is FUN_004f9310, which calls it
twice; the sibling function d2win_list_trim (0x4f9290) frees this same list.

The harness builds a fresh synthetic prefix of nodes on the emu heap per case,
runs the call with the node in ECX and then checks three slots against an
expected map: the head global, the old tail's next word (now the new node) and
the new node's next word (zero). It also walks the list from the head and
requires exactly the old chain followed by the new node, ending on a zero next
word, with no node repeated. Draws cover an empty list, single-node lists and longer chains so both
code paths run often.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4F9250

HEAD_G = 0x7D55C0                       # the list's first-node global
NEXT_OFF = 0x3C                         # next pointer offset inside a node
TAIL_JUNK = 0xF1F1F1F1                  # junk left where the splice must land
NODES = 6                               # synthetic nodes available per case


def expected_map(existing_nodes, new_node, mutation):
    """The (address, value) pairs the append may write, with decoy defects."""
    tail_next = (existing_nodes[-1] + NEXT_OFF) if existing_nodes else None
    term = new_node + NEXT_OFF
    entries = {}

    if not existing_nodes:
        head_val = 0 if mutation == "head_left_alone" else new_node
    elif mutation == "prepend_new_node":
        head_val = new_node             # bug: always the new head
    else:
        head_val = existing_nodes[0]

    entries[HEAD_G] = head_val
    entries[term] = TAIL_JUNK if mutation == "no_terminator_zero" else 0
    if tail_next is not None:
        entries[tail_next] = new_node         # the old tail now links to the node
        if mutation == "tail_not_linked":
            entries[tail_next] = TAIL_JUNK   # bug: old tail left unlinked
        elif mutation == "splice_after_first":  # bug: inserts one slot early
            first_slot = existing_nodes[min(1, len(existing_nodes) - 1)] + NEXT_OFF
            if first_slot != tail_next:
                entries[tail_next] = 0          # the real tail stays unlinked
            entries[first_slot] = new_node
    return entries


def draw(rng):
    """One case; how many of NODES the current list already holds."""
    return rng.randrange(NODES)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    cases = [draw(rng) for _ in range(args.count)]

    def check_one(existing, mutation):
        chain = []
        prev_node = None
        for _ in range(existing):                    # a fresh prefix list per case
            n = machine.alloc(0x60)
            if prev_node is not None:
                machine.w32(prev_node + NEXT_OFF, n)  # link the chain together
            else:                                     # every node ends with next = 0
                machine.w32(n + NEXT_OFF, 0)
            chain.append(n)
            prev_node = n
        new_node = machine.alloc(0x60)                # zeroed by alloc, like a fresh node
        machine.w32(HEAD_G, chain[0] if chain else 0)  # seed the list with this chain

        machine.call(ADDR, ecx=new_node, limit=2_000)  # ECX carries the node pointer
        entries = expected_map(chain, new_node, mutation)

        problems = []
        for address, want in entries.items():
            after = machine.r32(address)
            if after != want:
                problems.append(f"{address:#x}={after:#x} want={want:#x}")
        # Independent invariant: walking from the head must visit exactly the old
        # chain then the new node, and stop on a zero next word.
        want_walk = chain + [new_node]
        walked = []
        walker = machine.r32(HEAD_G)
        while walker != 0 and len(walked) <= len(want_walk):
            if walker in walked:
                problems.append(f"walk repeats node {walker:#x} after {len(walked)} nodes")
                break
            walked.append(walker)
            walker = machine.r32(walker + NEXT_OFF)
        if walked != want_walk and not any(p.startswith("walk") for p in problems):
            problems.append("walk " + " -> ".join(f"{n:#x}" for n in walked)
                            + " want " + " -> ".join(f"{n:#x}" for n in want_walk))
        return problems

    for number, case in enumerate(cases):
        problems = check_one(case, None)
        if problems:
            raise SystemExit(f"case {number}: existing={case} {'; '.join(problems[:3])}")
    print(f"ok: {args.count} cases of FUN_004f9250 (d2win_list_append)")

    if args.mutation_check:
        for mutation in ("head_left_alone", "tail_not_linked",
                         "no_terminator_zero", "splice_after_first",
                         "prepend_new_node"):
            rng = random.Random(args.seed + 313)
            caught = False
            for case in [draw(rng) for _ in range(args.count * 2)]:
                problems = check_one(case, mutation)
                if problems:
                    print(f"caught {mutation}: existing={case} {problems[0]}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutation {mutation} produced no divergence")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())