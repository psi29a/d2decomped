# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00478b10 (netgame_slot_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python netgame_slot_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00478b10

FUN_00478b10 (0x00478b10..0x00478ba7, 151 bytes) stores a netgame slot.
ECX is the key, EDX is a value, and two stack words (ret 8) are the kind
and another value. When the kind is 7 it calls FUN_00478ab0 with EDX the
key, which unlinks and frees the first node whose dword +4 is 7 and whose
dword +8 is the key. It then walks the list at 0x7bb5bc through dword
+0x30. If a node has dword +8 equal to the key, it stores the second
stack value at +0, the kind at +4, EDX at +0xc, and 0 at +0x20. Otherwise
it allocates 0x34 bytes with FUN_0040b380, clears them with memset, and
stores the second stack value at +0, the kind at +4, the key at +8, EDX
at +0xc, 0x64 at +0x1c, and the old head at +0x30, then makes the new
node the head. Allocation, free and memset are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 8000
SEED = 741
NAME = "netgame_slot_set"

FUNC = 0x00478B10
ALLOC = 0x0040B380
FREE = 0x0040B3C0
MEMSET = 0x00681EF0
HEAD = 0x007BB5BC
NODES = 3
SIZE = 0x34


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.nodes = [machine.alloc(SIZE) for _ in range(NODES)]
        self.fresh = machine.alloc(SIZE)
        self.calls = []
        machine.hook(ALLOC, self._alloc, 2)
        machine.hook(FREE, self._free, 2)
        machine.hook(MEMSET, self._memset, 0)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.fresh:
            return "fresh"
        for i, node in enumerate(self.nodes):
            if ptr == node:
                return f"node{i}"
        return "other"

    def _alloc(self, e):
        self.calls.append(("alloc", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return self.fresh

    def _free(self, e):
        self.calls.append(("free", self.label(e.mu.reg_read(UC_X86_REG_ECX)),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 1

    def _memset(self, e):
        dst, val, n = e.arg(0), e.arg(1), e.arg(2)
        self.calls.append(("memset", self.label(dst), val, n))
        self.machine.mu.mem_write(dst, bytes([val & 0xFF]) * n)
        return dst


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def read_node(machine, ptr):
    raw = bytes(machine.mu.mem_read(ptr, SIZE))
    def d(off):
        return int.from_bytes(raw[off:off + 4], "little")
    return {"v0": d(0), "kind": d(4), "key": d(8), "edx": d(0xC),
            "f1c": d(0x1C), "f20": d(0x20), "next": d(0x30)}


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = {"key": case["key"], "edx": case["edx"], "kind": case["kind"],
            "arg2": case["arg2"], "nodes": [dict(n) for n in case["nodes"]]}
    for i, node in enumerate(snap["nodes"]):
        base = rig.nodes[i]
        machine.mu.mem_write(base, b"\xAA" * SIZE)
        machine.w32(base + 0, node["v0"])
        machine.w32(base + 4, node["kind"])
        machine.w32(base + 8, node["key"])
        machine.w32(base + 0xC, node["edx"])
        machine.w32(base + 0x1C, node["f1c"])
        machine.w32(base + 0x20, node["f20"])
        nxt = rig.nodes[i + 1] if i + 1 < len(snap["nodes"]) else 0
        machine.w32(base + 0x30, nxt)
    machine.w32(HEAD, rig.nodes[0] if snap["nodes"] else 0)
    machine.mu.mem_write(rig.fresh, b"\xBB" * SIZE)
    machine.call(FUNC, snap["kind"], snap["arg2"], ecx=snap["key"], edx=snap["edx"],
                 limit=LIMIT, require_return=True)
    head = machine.r32(HEAD)
    order = []
    seen = set()
    ptr = head
    while ptr and ptr not in seen and len(order) < 6:
        seen.add(ptr)
        order.append(rig.label(ptr))
        ptr = machine.r32(ptr + 0x30)
    nodes = {rig.label(p): read_node(machine, p) for p in rig.nodes[:len(snap["nodes"])] + [rig.fresh]}
    for item in nodes.values():
        item["next"] = rig.label(item["next"])
    return rig.label(head), order, nodes, list(rig.calls)


def model(case, remove_kind=7, clear20=True):
    nodes = [dict(n, name=f"node{i}", next=(f"node{i+1}" if i + 1 < len(case["nodes"]) else "null"))
             for i, n in enumerate(case["nodes"])]
    calls = []
    head = nodes[0]["name"] if nodes else "null"
    by = {n["name"]: n for n in nodes}

    if case["kind"] == remove_kind:
        prev = None
        cur = head
        while cur != "null":
            node = by[cur]
            if node["kind"] == 7 and node["key"] == case["key"]:
                nxt = node["next"]
                if prev is None:
                    head = nxt
                else:
                    by[prev]["next"] = nxt
                calls.append(("free", cur, 0x6D7250, 0x59, 0))
                break
            prev = cur
            cur = node["next"]

    cur = head
    found = None
    while cur != "null":
        if by[cur]["key"] == case["key"]:
            found = cur
            break
        cur = by[cur]["next"]

    fresh = {"v0": 0xBBBBBBBB, "kind": 0xBBBBBBBB, "key": 0xBBBBBBBB, "edx": 0xBBBBBBBB,
             "f1c": 0xBBBBBBBB, "f20": 0xBBBBBBBB, "next": "other", "name": "fresh"}
    if found is not None:
        node = by[found]
        node["v0"] = case["arg2"]
        node["kind"] = case["kind"]
        node["edx"] = case["edx"]
        if clear20:
            node["f20"] = 0
    else:
        calls.append(("alloc", 0x34, 0x6D7250, 0x7A, 0))
        calls.append(("memset", "fresh", 0, 0x34))
        fresh = {"v0": case["arg2"], "kind": case["kind"], "key": case["key"], "edx": case["edx"],
                 "f1c": 0x64, "f20": 0, "next": head, "name": "fresh"}
        head = "fresh"

    out = {}
    for n in nodes:
        out[n["name"]] = {k: n[k] for k in ("v0", "kind", "key", "edx", "f1c", "f20", "next")}
    out["fresh"] = {k: fresh[k] for k in ("v0", "kind", "key", "edx", "f1c", "f20", "next")}
    order = []
    cur = head
    seen = set()
    while cur != "null" and cur not in seen and len(order) < 6:
        seen.add(cur)
        order.append(cur)
        cur = out[cur]["next"] if cur in out else "null"
    return head, order, out, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "remove_kind_6":
        return model(case, remove_kind=6)
    if name == "keep_field_20":
        return model(case, clear20=False)
    if name == "never_update":
        head, order, nodes, calls = model(case)
        return head, order, nodes, calls + [("extra",)]
    if name == "always_alloc":
        return model(dict(case, key=case["key"] ^ 0x55AA))
    raise ValueError(name)


MUTATIONS = {
    "remove_kind_6": "kind 6 triggers the removal instead of kind 7",
    "keep_field_20": "existing node dword +0x20 not cleared",
    "never_update": "extra call recorded",
    "always_alloc": "key matched against a different value",
}


def node(kind, key, v0=1, edx=2, f1c=3, f20=4):
    return {"kind": kind, "key": key, "v0": v0, "edx": edx, "f1c": f1c, "f20": f20}


BASE_NODES = [node(1, 10), node(7, 20), node(2, 30)]

FIXED_CASES = [
    {"key": 20, "edx": 9, "kind": 3, "arg2": 8, "nodes": BASE_NODES},
    {"key": 99, "edx": 9, "kind": 3, "arg2": 8, "nodes": BASE_NODES},
    {"key": 20, "edx": 9, "kind": 7, "arg2": 8, "nodes": BASE_NODES},
    {"key": 10, "edx": 9, "kind": 7, "arg2": 8, "nodes": BASE_NODES},
    {"key": 20, "edx": 9, "kind": 7, "arg2": 8, "nodes": [node(7, 20), node(1, 10)]},
    {"key": 5, "edx": 1, "kind": 1, "arg2": 2, "nodes": []},
    {"key": 30, "edx": 4, "kind": 7, "arg2": 6, "nodes": BASE_NODES},
    {"key": 10, "edx": 4, "kind": 2, "arg2": 6, "nodes": BASE_NODES},
]


def make_case(rng):
    keys = [10, 20, 30, 40]
    nodes = [node(rng.choice([1, 2, 7]), rng.choice(keys)) for _ in range(rng.randrange(0, 4))]
    return {"key": rng.choice(keys + [99]), "edx": rng.randrange(1, 20),
            "kind": rng.choice([1, 2, 6, 7]), "arg2": rng.randrange(1, 20), "nodes": nodes}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    if not args.exe or not Path(args.exe).is_file():
        raise SystemExit("pass --exe /path/to/Game.exe")
    if sha256(args.exe) != GAME_SHA256:
        raise SystemExit("unexpected Game.exe sha256")

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    machine = emu.Emu(args.exe)
    setup(machine)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        try:
            actual = run_case(machine, case)
        except RuntimeError as err:
            fails.append(f"case {idx}: {err}")
            results.append(None)
            continue
        results.append(actual)
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, case) != actual
                       for case, actual in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
