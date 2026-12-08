# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b1bc0 (bucketed_entry_node_find) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bucketed_entry_node_find.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005b1bc0

FUN_005b1bc0 is reached from FUN_005b1c00 only (XrefsTo, measured 2026-12-05),
which ORs/ANDs bits into the node it returns. Fastcall with ECX an entry whose
dword +0 must be 0 or 1 and whose +0xd0 selects a bucket, EDX a structure whose
+0x10f8 array holds list heads (the unit lists of monster-ai.md / structs.tsv).
It returns the first node of that bucket's linked list whose dword +0 equals
ECX — walking only forward through each node's +8 — or 0 when any guard fails
or no node matches. The caller treats the result as an entry with a flags dword
at +4, which this function never reads or writes; a canary guards that claim.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5B1BC0

HEAD_OFF = 0x10F8       # the base's array of list heads (unit_lists at +0x10f8)
NO_BUCKET = 0xB         # the bucket index meaning "not on any list"
NODE_SIZE = 12          # key at +0, flags at +4 (untouched here), next at +8
CANARY = 0x5A5AA5A5     # written to every node's +4 and re-read after the call


class CaseFailure(Exception):
    pass


def write_word(machine, addr, value):
    machine.mu.mem_write(addr, (value & 0xFFFFFFFF).to_bytes(4, "little"))


def build_scenario(machine, spec):
    """One world for one scenario. Returns (call_args, nodes) where call_args
    carry the ECX/EDX values to pass. The entry pointer itself becomes the key
    of the node at match_index when a match is asked for."""
    base = None
    if not spec["base_null"]:
        base = machine.alloc(HEAD_OFF + 4 * 12)          # through bucket 11, the guard case included

    entry = None
    if not spec["entry_null"]:
        entry = machine.alloc(0xD4)                       # only +0 and +0xd0 are read
        write_word(machine, entry, spec["entry_first"])
        write_word(machine, entry + 0xD0, spec["p_list"])

    nodes = []
    if not spec["base_null"]:
        head = 0
        chain = spec["chain"]
        if chain is not None:
            for _ in range(len(chain)):
                node = machine.alloc(NODE_SIZE)
                write_word(machine, node + 4, CANARY)      # must survive the call untouched
                write_word(machine, node + 0xC, 0)         # the prev slot, deliberately empty
                nodes.append(node)
            for i in range(len(chain)):
                key = entry if (spec["match_index"] == i and entry is not None) else 0x12345678 + i
                nxt = nodes[i + 1] if i + 1 < len(nodes) else 0
                write_word(machine, nodes[i], key)
                write_word(machine, nodes[i] + 8, nxt)
            head = nodes[0]
        write_word(machine, base + HEAD_OFF + spec["p_list"] * 4, head)

    return dict(ecx=entry or 0, edx=base or 0), nodes


def expected_for(spec, nodes):
    """The answer the disassembly implies: walk the bucket forward for a key equal
    to the entry pointer itself. Returns the node's address or 0."""
    if spec["entry_first"] not in (0, 1):
        return 0                                          # guard: +0 must be 0 or 1
    if spec["p_list"] == NO_BUCKET:
        return 0                                          # guard: no bucket selected
    if spec["chain"] is None:
        return 0                                          # empty bucket: head was written null
    match = nodes[spec["match_index"]] if spec["match_index"] is not None else 0
    return match


def check_case(machine, spec):
    """Run the real function and compare EAX, plus the canary at every node's +4."""
    call_args, nodes = build_scenario(machine, spec)
    want = expected_for(spec, nodes) if not (spec["base_null"] or spec["entry_null"]) else 0
    got = machine.call(ADDR, ecx=call_args["ecx"], edx=call_args["edx"], limit=10_000) & 0xFFFFFFFF

    diffs = []
    if got != want:
        diffs.append(f"eax {got:#x}, model says {want:#x}")
    for i, node in enumerate(nodes):                      # the flags dword must be untouched
        canary = int.from_bytes(machine.read(node + 4, 4), "little")
        if canary != CANARY:
            diffs.append(f"node {i} +4 is {canary:#x}, canary was {CANARY:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def random_spec(rng):
    """A random scenario: guards on both sides, chains of 0..3 nodes, a match somewhere."""
    chain_len = rng.randrange(0, 4)
    match_index = None
    if chain_len and rng.random() < 0.6:
        match_index = rng.randrange(chain_len)
    return {"base_null": rng.random() < 0.15, "entry_null": rng.random() < 0.1,
            "entry_first": rng.choice((0, 1, 2)), "p_list": rng.randrange(0, 11),
            "chain": [None] * chain_len if chain_len else None, "match_index": match_index}


# Fixed scenarios: both sides of each guard plus found-first, found-last and not-found walks.
FIXED_CASES = [
    {"base_null": False, "entry_null": False, "entry_first": 0, "p_list": 3,     # +0 is 0: allowed
     "chain": None, "match_index": None},                                        # empty bucket -> 0
    {"base_null": False, "entry_null": False, "entry_first": 1, "p_list": 3,     # +0 is 1: allowed
     "chain": [None, None], "match_index": 0},                                   # match at the head
    {"base_null": False, "entry_null": False, "entry_first": 1, "p_list": 3,
     "chain": [None, None, None], "match_index": 2},                             # match at the tail
    {"base_null": False, "entry_null": False, "entry_first": 1, "p_list": 3,
     "chain": [None, None, None], "match_index": None},                          # no node matches -> 0
    {"base_null": False, "entry_null": False, "entry_first": 1, "p_list": NO_BUCKET,  # 0xb bucket guard...
     "chain": [None, None], "match_index": 0},                                   # ...with a match present
    {"base_null": False, "entry_null": False, "entry_first": 2, "p_list": 3,     # +0 is 2: type guard...
     "chain": [None, None], "match_index": 0},                                   # ...with a match present
    {"base_null": True,  "entry_null": False, "entry_first": 1, "p_list": 3,     # base null -> 0
     "chain": [None, None], "match_index": 0},
    {"base_null": False, "entry_null": True,  "entry_first": 1, "p_list": 3,     # entry null -> 0
     "chain": [None, None], "match_index": 0},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("zero_bucket_guard_ignored", "the 0xb bucket check is skipped"),
    ("type_guard_ignored", "the +0 in {0,1} check is skipped"),
    ("walk_follows_prev_slot", "the chain is walked through each node's prev slot (+0xc)"),
]


def mutated_expect(name, spec, nodes):
    """The answer a bent model would give; the real code must diverge on some case."""
    if name == "zero_bucket_guard_ignored":
        if spec["entry_first"] not in (0, 1):
            return 0
        chain = spec["chain"]
        if chain is None:
            return 0
        idx = spec["match_index"]
        return nodes[idx] if idx is not None else 0      # walks the NO_BUCKET bucket too
    if name == "type_guard_ignored":
        if spec["p_list"] == NO_BUCKET:
            return 0                                     # the bucket guard still applies
        chain = spec["chain"]
        if chain is None:
            return 0
        idx = spec["match_index"]
        return nodes[idx] if idx is not None else 0      # p_list still checked; +0 check gone
    # walk_follows_prev_slot: the walk still starts at the head, so a head match
    # answers; every +0xc link is zero, so a deeper match is never reached.
    if spec["entry_first"] not in (0, 1) or spec["p_list"] == NO_BUCKET:
        return 0
    if spec["chain"] is None:
        return 0
    return nodes[0] if spec["match_index"] == 0 else 0


def mutated_check(machine, name, spec):
    """One bent-expectation run against the real function; None when it would match."""
    call_args, nodes = build_scenario(machine, spec)
    real = machine.call(ADDR, ecx=call_args["ecx"], edx=call_args["edx"], limit=10_000) & 0xFFFFFFFF
    want = mutated_expect(name, spec, nodes) if not (spec["base_null"] or spec["entry_null"]) else 0
    return None if real == want else f"real {real:#x}, bent model says {want:#x}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_spec(rng))

    for case_index, spec in enumerate(cases):
        try:
            check_case(machine, spec)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            if mutated_check(machine, name, spec) is not None:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()