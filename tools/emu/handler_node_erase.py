# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00426810 (handler_node_erase) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python handler_node_erase.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00426810

FUN_00426810 (0x426810..0x426888 and 0x426890..0x4268ff; 233 bytes excluding
the 7-byte padding at 0x426889..0x42688f; two stack words at [EBP+8] tag and
[EBP+0xc] window, `RET 8`, returns a flag). net-join.md:1037 left it unread
("What FUN_00426210 and FUN_00426810 do is not read"); the row above it
(names.tsv:540, the `handler_level_pop` pair) says `FUN_004269c0` calls it
when the top level has no level below, and tools/emu/source_cited.py:145
hooks it as the 'clear' step of the window teardown in `FUN_00420a10`.

    param_1 = tag        param_2 = window

The body, seen in the disassembly of 0x426810..0x426888 and 0x426890..0x4268ff
(Ghidra headless
Disasm on 2026-12-18):

    0042681b  CALL EnterCriticalSection(0x77930c)
    00426821  table = [0x779300]; null -> leave, return 0
    0042682f  buckets = [0x779304]; zero -> leave, return 0
    00426846  idx = (buckets - 1) & (tag ^ window); node = table[idx]
              null -> return 0; walk the chain through +0x10 to the node
              with +0 == tag and +4 == window (none -> return 0)
    00426880  level = node[+0xc]; while (level):
                  node[+0xc] = level[+0xc]        (unlink before the free)
                  FUN_00426210(level)             (the level free, source-module.md:65)
                  level = node[+0xc]
    004268a2  recompute idx; slot = &table[idx]; empty slot -> done below
              walk: while ((next = *slot)):
                  next == node: *slot = next[+0x10]; FUN_004053f0(next);
                                [0x779308] -= 1; keep walking the bucket
                  else: slot = &next[+0x10]
    004268e4  [0x7792f8] = 1; return 1

The oracle builds a synthetic hash table (a bucket array at [0x779300], its
count at [0x779304], the node count at [0x779308], the dirty word at
[0x7792f8]), chains bucket nodes through +0x10 and gives the matching node a
LIFO list of 0x10-byte level records linked through +0xc. It runs game.exe's
own code, hooking FUN_00426210 (the level free; the record arrives in EDI, a
bare CALL, logged by address) and FUN_004053f0 (the node free after the
unlink; its argument is cleaned by the caller's `ADD ESP,4`, so the hook pops
nothing). The CriticalSection pair rides the import stubs. The observables
are the returned flag, the dirty word, the node count, the nodes and levels
handed to the two hooks, the node's remaining level head and the bucket
chain after the call. A mutant plants one wrong rule in the model; each is
caught when the run disagrees on a case. Checks game.exe only; d2d has no
handler registry to compare (not ported).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_ESP, UC_X86_REG_EIP

FUNC = 0x426810
NAME = "handler_node_erase"
LEVEL_FREE = 0x426210          # the level free; the record arrives in EDI, bare CALL/RET
FREE_THUNK = 0x4053F0          # the node free after the unlink; the caller pops its own word
TABLE_PTR = 0x779300           # -> the bucket array
BUCKET_COUNT = 0x779304        # the number of buckets, masked with -1
NODE_COUNT = 0x779308          # the node total, minus one per node freed here
RESULT_FLAG = 0x7792F8         # the dirty word, set to 1 when a node is erased
N = 8                          # buckets for each case; mask is N-1
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 12   # RET_MAGIC and two arguments


def _index(tag, window):
    return (N - 1) & (tag ^ window)


def _labels_for(case):
    """The chain labels of the bucket, head first: decoys, the target, decoys."""
    return ([f"decoy_before{i}" for i in range(case["decoys_before"])]
            + ["target"]
            + [f"decoy_after{i}" for i in range(case["decoys_after"])])


def fixed_cases():
    """Specs of the fake table; each also drives at least one mutant to disagree."""
    return [
        # the plain erase: two levels, one node in the bucket.
        {"tag": 0x11, "window": 0x22, "table_null": False, "count_zero": False,
         "match": True, "levels": 2, "decoys_before": 0, "decoys_after": 0,
         "other_bucket": False, "flag_init": 0, "count_init": 5},
        # a node without levels: the found path still returns 1.
        {"tag": 0x11, "window": 0x22, "table_null": False, "count_zero": False,
         "match": True, "levels": 0, "decoys_before": 0, "decoys_after": 0,
         "other_bucket": False, "flag_init": 0, "count_init": 5},
        # a decoy with the same tag ahead of the node: the walk passes it.
        {"tag": 0x11, "window": 0x22, "table_null": False, "count_zero": False,
         "match": True, "levels": 1, "decoys_before": 1, "decoys_after": 0,
         "other_bucket": False, "flag_init": 0, "count_init": 5},
        # a decoy behind the node: the bucket walk continues past the free.
        {"tag": 0x11, "window": 0x22, "table_null": False, "count_zero": False,
         "match": True, "levels": 1, "decoys_before": 0, "decoys_after": 1,
         "other_bucket": False, "flag_init": 0, "count_init": 5},
        # the key is absent: the walk runs and leaves; the dirty word stays.
        {"tag": 0x11, "window": 0x22, "table_null": False, "count_zero": False,
         "match": False, "levels": 1, "decoys_before": 1, "decoys_after": 0,
         "other_bucket": False, "flag_init": 7, "count_init": 5},
        # an empty bucket slot: the null test before the walk returns 0.
        {"tag": 0x11, "window": 0x22, "table_null": False, "count_zero": False,
         "match": False, "levels": 0, "decoys_before": 0, "decoys_after": 0,
         "other_bucket": False, "flag_init": 7, "count_init": 5},
        # a null table pointer: the first gate, before any push but EBP/EDI.
        {"tag": 0x11, "window": 0x22, "table_null": True, "count_zero": False,
         "match": True, "levels": 2, "decoys_before": 1, "decoys_after": 1,
         "other_bucket": True, "flag_init": 7, "count_init": 5},
        # a zero bucket count: the second gate, after PUSH ESI, before PUSH EBX.
        {"tag": 0x11, "window": 0x22, "table_null": False, "count_zero": True,
         "match": True, "levels": 2, "decoys_before": 1, "decoys_after": 1,
         "other_bucket": True, "flag_init": 7, "count_init": 5},
        # three levels with a decoy on each side: the level loop and the one
        # node-count drop per erase.
        {"tag": 0x33, "window": 0x44, "table_null": False, "count_zero": False,
         "match": True, "levels": 3, "decoys_before": 1, "decoys_after": 1,
         "other_bucket": False, "flag_init": 0, "count_init": 9},
        # the node between two decoys, plus a node in another bucket untouched.
        {"tag": 0x55, "window": 0x66, "table_null": False, "count_zero": False,
         "match": True, "levels": 1, "decoys_before": 1, "decoys_after": 1,
         "other_bucket": True, "flag_init": 0, "count_init": 5},
        # tag ^ window == 8: the true index 0 and the off-by-one index 8 differ.
        {"tag": 1, "window": 9, "table_null": False, "count_zero": False,
         "match": True, "levels": 1, "decoys_before": 0, "decoys_after": 0,
         "other_bucket": False, "flag_init": 0, "count_init": 5},
        # a zero key: index 0, the node found at the bucket head.
        {"tag": 0, "window": 0, "table_null": False, "count_zero": False,
         "match": True, "levels": 1, "decoys_before": 0, "decoys_after": 0,
         "other_bucket": True, "flag_init": 0, "count_init": 5},
    ]


def random_case(rng):
    """A draw over the same fields."""
    return {"tag": rng.randrange(0, 256), "window": rng.randrange(0, 256),
            "table_null": rng.random() < 0.05,
            "count_zero": rng.random() < 0.05,
            "match": rng.random() < 0.75, "levels": rng.randrange(0, 4),
            "decoys_before": rng.randrange(0, 3), "decoys_after": rng.randrange(0, 3),
            "other_bucket": rng.random() < 0.3,
            "flag_init": rng.choice([0, 7]), "count_init": rng.randrange(1, 9)}


def want(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    tag = case["tag"]
    window = case["window"]
    chain = _labels_for(case)
    out = {"ret": 0, "flag": case["flag_init"], "count": case["count_init"],
           "freed": [], "levels": [],
           "level_head": "level0" if case["levels"] else 0,
           "chain_after": chain}
    if case["table_null"] or case["count_zero"]:
        return out                      # the gates leave before any write
    index = N & (tag ^ window) if mutation == "bucket_index_off" else _index(tag, window)
    found = case["match"] and index == _index(tag, window)
    if not found:
        if mutation == "dirty_when_absent":
            out["flag"] = 1
        return out
    levels = [f"level{i}" for i in range(case["levels"])]
    if mutation == "levels_first_only":
        levels = levels[:1]
    level_head = 0
    if mutation == "level_head_kept" and case["levels"]:
        level_head = "level0"
    freed = ["target"]
    rest = [label for label in chain if label != "target"]
    if mutation == "node_not_unlinked":
        rest = list(chain)
    count = case["count_init"] - 1
    if mutation == "count_not_decremented":
        count = case["count_init"]
    ret = 1
    if mutation == "ret_zero_no_levels" and not case["levels"]:
        ret = 0
    return {"ret": ret, "flag": 1, "count": count, "freed": freed, "levels": levels,
            "level_head": level_head, "chain_after": rest}


OBSERVABLES = ("ret", "flag", "count", "freed", "levels", "level_head", "chain_after")

MUTATIONS = ("bucket_index_off", "dirty_when_absent", "count_not_decremented",
             "levels_first_only", "level_head_kept", "ret_zero_no_levels",
             "node_not_unlinked")


def describe(key, got, want_value):
    if key in ("freed", "levels", "chain_after"):
        return f"got={got} want={want_value}"
    return f"got={got!r} want={want_value!r}"


class Rig:
    """One emulator; each case builds a fresh table, chain, levels and decoys."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.freed = None
        self.levels = None
        self.labels = {}
        self.target = 0
        self.bucket_base = 0
        self.index = 0
        self.machine.hook(LEVEL_FREE, self._level_free, 0)   # bare RET; the record rides EDI
        self.machine.hook(FREE_THUNK, self._free, 0)         # bare RET; the caller pops its own word

    def _level_free(self, e):
        self.levels.append(e.mu.reg_read(UC_X86_REG_EDI))
        return 0

    def _free(self, e):
        # the hook fires at a bare-RET thunk; [ESP+4] is the node about to be freed
        self.freed.append(e.r32(e.mu.reg_read(UC_X86_REG_ESP) + 4))
        return 0

    def _make_node(self, key_tag, key_window):
        m = self.machine
        node = m.alloc(0x20)
        m.w32(node + 0, key_tag)
        m.w32(node + 4, key_window)
        return node

    def run(self, case):
        m = self.machine
        tag = case["tag"]
        window = case["window"]
        self.freed = []
        self.levels = []
        self.labels = {}

        buckets = m.alloc(N * 4)                     # N dwords of bucket heads
        self.bucket_base = buckets
        m.w32(TABLE_PTR, 0 if case["table_null"] else buckets)
        m.w32(BUCKET_COUNT, 0 if case["count_zero"] else N)
        m.w32(NODE_COUNT, case["count_init"])
        m.w32(RESULT_FLAG, case["flag_init"])

        self.index = _index(tag, window)
        chain = []
        for i in range(case["decoys_before"]):
            decoy = self._make_node(tag, window ^ 0xFF)
            self.labels[decoy] = f"decoy_before{i}"
            chain.append(decoy)
        target = self._make_node(tag, window if case["match"] else window ^ 1)
        self.target = target
        self.labels[target] = "target"
        level_addrs = []
        for i in range(case["levels"]):
            level = m.alloc(0x10)
            m.w32(level + 0, m.alloc(0x20))          # a plausible bucket array pointer
            m.w32(level + 4, 2)                      # a plausible slot count
            self.labels[level] = f"level{i}"
            level_addrs.append(level)
        for i, level in enumerate(level_addrs):      # head first, linked back to front
            m.w32(level + 0xc, level_addrs[i + 1] if i + 1 < len(level_addrs) else 0)
        if level_addrs:
            m.w32(target + 0xc, level_addrs[0])
        chain.append(target)
        for i in range(case["decoys_after"]):
            decoy = self._make_node(tag, window ^ 0xFF)
            self.labels[decoy] = f"decoy_after{i}"
            chain.append(decoy)
        for i in range(len(chain)):
            m.w32(chain[i] + 0x10, chain[i + 1] if i + 1 < len(chain) else 0)
        m.w32(buckets + self.index * 4, chain[0])

        if case["other_bucket"]:
            other = self._make_node(tag, window ^ 1)
            self.labels[other] = "other"
            m.w32(buckets + ((self.index + 1) & (N - 1)) * 4, other)

        ret = m.call(FUNC, tag, window, limit=1_000_000) & 0xFFFFFFFF
        eip = m.mu.reg_read(UC_X86_REG_EIP)
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        flag = m.r32(RESULT_FLAG) & 0xFFFFFFFF
        count = m.r32(NODE_COUNT) & 0xFFFFFFFF
        head = m.r32(target + 0xc)
        level_head = 0 if head == 0 else self.labels[head]
        chain_after = []
        seen = set()
        at = m.r32(buckets + self.index * 4)
        while at and at not in seen:
            seen.add(at)
            chain_after.append(self.labels[at])
            at = m.r32(at + 0x10)
        return {"ret": ret, "flag": flag, "count": count,
                "freed": [self.labels[p] for p in self.freed],
                "levels": [self.labels[p] for p in self.levels],
                "level_head": level_head, "chain_after": chain_after,
                "eip": eip, "esp": esp}





def check(exe, seed, count, mutation=None):
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        expected = want(case, mutation)
        if (got["eip"], got["esp"]) != (emu.RET_MAGIC, ENTRY_ESP + 12):
            return (f"case {number} FUN_{FUNC:08x} inputs={case!r} did not return cleanly: "
                    f"eip={got['eip']:#x} esp={got['esp']:#x}")
        for key in OBSERVABLES:
            g = got[key]
            w = expected[key]
            if g != w:
                return f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: {describe(key, g, w)}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != \
            "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf":
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()