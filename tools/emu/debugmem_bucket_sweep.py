# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00412000 (debugmem_bucket_sweep) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python debugmem_bucket_sweep.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00412000

FUN_00412000 (`0x412000..0x41207f`, no arguments, plain RET) is the debug
memory sweep `chat-ignorelist.md` describes. It zeroes the global at
`DAT_007788c8`, then walks the 256 buckets in address order: for bucket b the
flag dword at `DAT_007784c8 + b*4` gates everything, and when it is set the
sweep enters the section whose address it pushes (`DAT_00776cc0 + b*0x18`),
zeroes the flag and walks that bucket's chain at `DAT_007768b8 + b*4`. Each
node is released through FUN_00411a80 when its +0x14 guard word is 0 and its
+4 hash has no bit 31; any other node only moves the walk to that node's own
next field. The section is left after the chain.

## The oracle

The three tables are reset before each case so no earlier case leaks into a
later one, and every chain is linked with its nodes' own next fields zeroed.
Enter/LeaveCriticalSection are recorded through their IAT slots (each pops its
one argument) and FUN_00411a80 unlinks the way the real helper does, so the
final list state stays observable. Expected release slots follow the game's
walk: the bucket head for a first element, the predecessor node for any other.

Fixed cases: a four-node chain with two nodes that must be skipped plus an
empty flagged bucket; no flags at all; three single-node buckets including the
last one; and a negative-hash boundary node alone. Random cases re-roll the
chains over random buckets.

`--mutation-check` flips one expectation per defect; case 0 catches each alone:
`guard_ignored`, `hash_gate_dropped`, `sentinel_not_cleared`,
`section_pointer_shifted`, `release_order_reversed`, `flags_left_set`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import itertools
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x412000
SENTINEL = 0x7788C8          # the global the sweep zeroes first
FLAG_TABLE = 0x7784C8        # one flag dword per bucket, b*4 apart
SECTION_BASE = 0x776CC0      # the section pointer pushed is SECTION_BASE + b*0x18
HEAD_TABLE = 0x7768B8        # the bucket chain head, b*4 apart
RELEASE = 0x411A80           # unlink + VirtualFree; plain RET with the link slot in ECX
BUCKETS = 256
SECTION_STRIDE = 0x18
SIGN_BIT = 0x80000000        # a hash carrying this bit is left alone
CALL_LIMIT = 2000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00412000 on game.exe with the three callees replaced by recorders."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []                   # one record per case

    def install(self):
        m = self.machine

        def enter(e):
            self.calls.append(("enter", _u32(e.arg(0))))
            return (1, 1)                 # stdcall: the stub pops the section pointer

        def leave(e):
            self.calls.append(("leave", _u32(e.arg(0))))
            return (1, 1)

        def release(e):                   # the helper unlinks its slot then frees the node
            ecx = _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))
            node = _u32(m.r32(ecx))
            nxt = _u32(m.r32(node))
            m.w32(ecx, nxt)               # the slot takes the freed node's successor
            self.calls.append(("release", ecx, node, nxt))
            return 0

        m.slots[next(a for a, (n, _) in m.slots.items() if n == "EnterCriticalSection")] = ("EnterCriticalSection", enter)
        m.slots[next(a for a, (n, _) in m.slots.items() if n == "LeaveCriticalSection")] = ("LeaveCriticalSection", leave)
        m.hook(RELEASE, release, 0)

    def run_case(self, case):
        """Reset the tables, link the chains and call the sweep."""
        m = self.machine
        self.calls.clear()
        m.mu.mem_write(FLAG_TABLE, b"\x00" * (BUCKETS * 4))
        m.mu.mem_write(HEAD_TABLE, b"\x00" * (BUCKETS * 4))
        m.w32(SENTINEL, case["seed"])
        node_of = {}                      # bucket -> [node addresses] in chain order
        for bucket in sorted(case["chains"]):
            nodes = []
            for descriptor in case["chains"][bucket]:
                node = _u32(m.alloc(0x20, zero=False))
                m.mu.mem_write(node, b"\x00" * 0x20)
                m.w32(node + 4, descriptor["hash"])
                m.w32(node + 0x14, descriptor["guard"])
                nodes.append(node)
            node_of[bucket] = nodes
            for a, b_ in itertools.pairwise(nodes):
                m.w32(a, _u32(b_))         # each node points at its successor; the last stays 0
            if nodes:
                m.w32(HEAD_TABLE + bucket * 4, _u32(nodes[0]))
            m.w32(FLAG_TABLE + bucket * 4, 1)
        ret = m.call(FUNC, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return _u32(ret), list(self.calls), node_of


def simulate(case, bucket, nodes, accept=None):
    """The ordered trace, final chains and releases the sweep must produce.

    The walk's probe starts at the bucket head and only moves when a node is
    skipped: the next round probes through that node's own next field. A
    release frees the probed node through the current probe slot, which stays.
    """
    accept = accept or (lambda d: d["guard"] == 0 and not (d["hash"] & SIGN_BIT))
    section = SECTION_BASE + bucket * SECTION_STRIDE
    trace = [("enter", section)]
    releases = []
    anchor = HEAD_TABLE + bucket * 4
    chain = list(nodes)                  # what stays linked as releases unlink nodes
    probe = 0
    while probe < len(chain):
        node = chain[probe]
        d = case["chains"][bucket][nodes.index(node)]
        if accept(d):
            nxt = _u32(chain[probe + 1]) if probe + 1 < len(chain) else 0
            releases.append((anchor, _u32(node), nxt))
            trace.append(("release", anchor, _u32(node), nxt))
            del chain[probe]             # the probe slot keeps the successor
        else:
            anchor = _u32(node)
            probe += 1
    trace.append(("leave", section))
    final = [HEAD_TABLE + bucket * 4, _u32(chain[0]) if chain else 0]
    final_links = [(_u32(node), _u32(chain[i + 1]) if i + 1 < len(chain) else 0)
                   for i, node in enumerate(chain)]
    return trace, releases, final, final_links


def expectation(case, accept=None):
    """Every observable of one case, as the real sweep must produce them."""
    enters, leaves, releases, trace = [], [], [], []
    finals, final_links = [], []
    for bucket in sorted(case["chains"]):
        nodes = case["_nodes"][bucket]
        bucket_trace, bucket_releases, final, links = simulate(case, bucket, nodes, accept)
        trace.extend(bucket_trace)
        enters.append(bucket_trace[0][1])
        leaves.append(bucket_trace[-1][1])
        releases.extend(bucket_releases)
        finals.append(final)
        final_links.extend(links)
    return {
        "trace": trace,
        "enters": enters,
        "leaves": leaves,
        "releases": releases,
        "finals": finals,
        "final_links": final_links,
        "sentinel_final": 0,
        "flags_keep_set": {},            # bucket -> value that must survive the sweep
    }


def _reverse_releases(exp, case):
    """The same trace with the release entries read in the opposite order."""
    trace = list(exp["trace"])
    spots = [i for i, e in enumerate(trace) if e[0] == "release"]
    values = [trace[i] for i in reversed(spots)]
    for i, value in zip(spots, values, strict=True):
        trace[i] = value
    return {**exp, "trace": trace}


MUTATIONS = {   # one flipped expectation each; case 0 catches every one alone
    "guard_ignored": lambda exp, case: expectation(case, accept=lambda d: True),
    "hash_gate_dropped": lambda exp, case: expectation(case, accept=lambda d: d["guard"] == 0),
    "sentinel_not_cleared": lambda exp, case: {**exp, "sentinel_final": case["seed"]},
    "section_pointer_shifted": lambda exp, case: {**exp,
                                                  "trace": [(e[0], e[1] + SECTION_STRIDE) if e[0] in ("enter", "leave") else e
                                                            for e in exp["trace"]]},
    "release_order_reversed": _reverse_releases,
    "flags_left_set": lambda exp, case: {**exp, "flags_keep_set": {b: 1 for b in case["_flagged"]}},
}


def case_from(fixed, rng):
    """A fixed shape per seed number, otherwise random chains over random buckets."""
    if fixed is not None:
        return {"chains": dict(fixed[0]), "seed": fixed[1]}
    chains = {}
    for _ in range(rng.randrange(1, 3)):
        bucket = rng.randrange(BUCKETS)
        chain = [{"guard": rng.choice((0, 0, rng.randrange(1, 9))), "hash": rng.randrange(1 << 32)}
                 for _ in range(rng.randrange(0, 4))]
        chains[bucket] = chain
    return {"chains": chains, "seed": rng.randrange(1, 0xFFFFFF) | 1}


FIXED_CASES = [
    ({3: [{"hash": 0x12345678, "guard": 0}, {"hash": 0x77777777, "guard": 9},
          {"hash": 0xAAAAAAAA, "guard": 0}, {"hash": 0x7FFFFFFF, "guard": 0}], 200: []}, 0xCAFEBABE),
    ({}, 0x11111111),                                          # nothing flagged at all
    ({7: [{"hash": 0x0BADBEEF, "guard": 0}], 51: [{"hash": 0xFFFF0000, "guard": 0}],
      255: [{"hash": 1, "guard": 0}]}, 0),                     # three single-node buckets
    ({9: [{"hash": 0xFFFFFFFF, "guard": 0}]}, 3),              # the hash sign boundary alone
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES))
    for number in range(total):
        case = case_from(FIXED_CASES[number] if number < len(FIXED_CASES) else None, rng)
        _ret, calls, node_of = rig.run_case(case)
        case["_nodes"] = node_of
        case["_flagged"] = sorted(case["chains"])
        exp = MUTATIONS[mutation](expectation(case), case) if mutation else expectation(case)

        problems = []
        m = rig.machine
        got_trace = [tuple(c) for c in calls]
        if got_trace != exp["trace"]:
            problems.append("the ordered lock/release/leave trace differs from the walk's rule")
        for slot, value in exp["finals"]:
            seen = _u32(m.r32(slot))
            if seen != value:
                problems.append(f"bucket head at {slot:#x} holds {seen:#x}, expected {value:#x}")
        for node, nxt in exp["final_links"]:
            seen = _u32(m.r32(node))
            if seen != nxt:
                problems.append(f"node {node:#x} next holds {seen:#x}, expected {nxt:#x}")

        sentinel = _u32(m.r32(SENTINEL))
        if sentinel != exp["sentinel_final"]:
            problems.append(f"the global at {SENTINEL:#x} holds {sentinel:#x} != expected {exp['sentinel_final']:#x}")
        flags = m.read(FLAG_TABLE, BUCKETS * 4)
        for b in range(BUCKETS):
            keep = exp["flags_keep_set"].get(b)
            seen = int.from_bytes(flags[b * 4:b * 4 + 4], "little")
            if keep is None and seen != 0:
                problems.append(f"the flag of bucket {b} survived the sweep")
            elif keep is not None and seen != keep:
                problems.append(f"the flag of bucket {b} should have stayed {keep:#x}, holds {seen:#x}")

        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()