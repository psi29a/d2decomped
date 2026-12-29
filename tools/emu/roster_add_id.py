# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0047a3d0 (roster_add_id) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python roster_add_id.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0047a3d0

FUN_0047a3d0 (0x0047a3d0..0x0047a48f, 192 bytes) is fastcall(roster_id, val).
It calls roster_find (FUN_004792e0) with EDX=roster_id. If absent, it allocates
a 0x84-byte record via FUN_0040b380 (tag line 0x686; asserts 0x687 on null),
zeroes it, sets [+0x10]=roster_id, and prepends it to the list at [0x7bb5c4]
via [+0x80]. It then searches the linked list at [rec+0x38] for val; if absent,
it allocates an 8-byte node (tag line 0x697; asserts 0x698 on null) and
prepends (val, old_head) to [rec+0x38].
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0047A3D0
FIND_FN = 0x004792E0
ALLOC_FN = 0x0040B380
ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
EXIT_FN = 0x00681E09
TAG_STR = 0x006D7268
G_ROSTER_HEAD = 0x007BB5C4
LIMIT = 10000


class Rig:
    def __init__(self, machine):
        self.find_ret = 0
        self.fail_alloc_at = 0
        self.find_calls = []
        self.alloc_calls = []
        self.assert_line = None
        machine.hook(FIND_FN, self._on_find, 0)
        machine.hook(ALLOC_FN, self._on_alloc, 2)
        machine.hook(ASSERT_CALLER, self._on_assert_caller, 0)
        machine.hook(ASSERT_LOG, lambda e: 0, 0)
        machine.hook(EXIT_FN, self._on_exit, 0)

    def reset(self, find_ret, fail_alloc_at):
        self.find_ret = find_ret
        self.fail_alloc_at = fail_alloc_at
        self.find_calls = []
        self.alloc_calls = []
        self.assert_line = None

    def _on_find(self, e):
        self.find_calls.append(e.mu.reg_read(UC_X86_REG_EDX))
        return self.find_ret

    def _on_alloc(self, e):
        size = e.mu.reg_read(UC_X86_REG_ECX)
        tag = e.mu.reg_read(UC_X86_REG_EDX)
        line = e.arg(0)
        flags = e.arg(1)
        self.alloc_calls.append((size, tag, line, flags))
        if len(self.alloc_calls) == self.fail_alloc_at:
            return 0
        ptr = e.alloc(max(size, 8))
        e.mu.mem_write(ptr, bytes([0xAA]) * size)
        return ptr

    def _on_assert_caller(self, e):
        self.assert_line = e.arg(0)
        return 0xDEAD0001

    def _on_exit(self, e):
        e.mu.emu_stop()
        return 0


def read_id_list(machine, head):
    vals = []
    cur = head
    while cur and len(vals) < 64:
        vals.append(machine.r32(cur))
        cur = machine.r32(cur + 4)
    return vals


def run_case(machine, rig, case):
    old_head = 0x55550000
    machine.w32(G_ROSTER_HEAD, old_head)
    existing_rec = 0
    if case["exists"]:
        existing_rec = machine.alloc(0x84)
        machine.w32(existing_rec + 0x10, case["roster_id"])
        head = 0
        for v in reversed(case["existing_ids"]):
            node = machine.alloc(8)
            machine.w32(node, v)
            machine.w32(node + 4, head)
            head = node
        machine.w32(existing_rec + 0x38, head)
    rig.reset(existing_rec, case["fail_alloc_at"])
    machine.call(FUNC, ecx=case["roster_id"], edx=case["val"], limit=LIMIT, require_return=False)
    head_after = machine.r32(G_ROSTER_HEAD)
    if rig.assert_line is not None:
        return {
            "assert_line": rig.assert_line,
            "find_calls": rig.find_calls,
            "alloc_calls": rig.alloc_calls,
            "head_changed": head_after != old_head,
            "rec_id": None,
            "rec_next": None,
            "ids": None,
        }
    rec = existing_rec if case["exists"] else head_after
    return {
        "assert_line": None,
        "find_calls": rig.find_calls,
        "alloc_calls": rig.alloc_calls,
        "head_changed": head_after != old_head,
        "rec_id": machine.r32(rec + 0x10),
        "rec_next": machine.r32(rec + 0x80) if not case["exists"] else None,
        "ids": read_id_list(machine, machine.r32(rec + 0x38)),
    }


def predict(case):
    allocs = []
    head_changed = False
    ids = list(case["existing_ids"]) if case["exists"] else []
    if not case["exists"]:
        allocs.append((0x84, TAG_STR, 0x686, 0))
        if case["fail_alloc_at"] == len(allocs):
            return {
                "assert_line": 0x687,
                "find_calls": [case["roster_id"]],
                "alloc_calls": allocs,
                "head_changed": False,
                "rec_id": None,
                "rec_next": None,
                "ids": None,
            }
        head_changed = True
    if case["val"] not in ids:
        allocs.append((8, TAG_STR, 0x697, 0))
        if case["fail_alloc_at"] == len(allocs):
            return {
                "assert_line": 0x698,
                "find_calls": [case["roster_id"]],
                "alloc_calls": allocs,
                "head_changed": head_changed,
                "rec_id": None,
                "rec_next": None,
                "ids": None,
            }
        ids = [case["val"]] + ids
    return {
        "assert_line": None,
        "find_calls": [case["roster_id"]],
        "alloc_calls": allocs,
        "head_changed": head_changed,
        "rec_id": case["roster_id"],
        "rec_next": 0x55550000 if not case["exists"] else None,
        "ids": ids,
    }


def mutated_predict(name, case):
    res = predict(case)
    if name == "allow_duplicates" and case["exists"] and case["val"] in case["existing_ids"]:
        res["alloc_calls"] = list(res["alloc_calls"]) + [(8, TAG_STR, 0x697, 0)]
        res["ids"] = [case["val"]] + list(res["ids"])
    elif name == "append_instead_of_prepend" and res["ids"] is not None and len(res["ids"]) >= 2:
        res["ids"] = list(res["ids"][1:]) + [res["ids"][0]]
    elif name == "skip_head_link" and not case["exists"] and res["assert_line"] is None:
        res["head_changed"] = False
    elif name == "wrong_assert_rec" and res["assert_line"] == 0x687:
        res["assert_line"] = 0x686
    elif name == "wrong_assert_node" and res["assert_line"] == 0x698:
        res["assert_line"] = 0x697
    elif name == "skip_rec_id" and not case["exists"] and res["assert_line"] is None:
        res["rec_id"] = 0
    return res


MUTATIONS = {
    "allow_duplicates": "adds duplicate val even when already in +0x38 list",
    "append_instead_of_prepend": "appends new node instead of prepending to +0x38",
    "skip_head_link": "new roster record not linked into 0x7bb5c4",
    "wrong_assert_rec": "record alloc failure asserts wrong line",
    "wrong_assert_node": "node alloc failure asserts wrong line",
    "skip_rec_id": "new roster record does not store roster_id at +0x10",
}

FIXED_CASES = [
    {"exists": False, "roster_id": 7, "val": 100, "existing_ids": [], "fail_alloc_at": 0},
    {"exists": False, "roster_id": 8, "val": 101, "existing_ids": [], "fail_alloc_at": 1},
    {"exists": False, "roster_id": 9, "val": 102, "existing_ids": [], "fail_alloc_at": 2},
    {"exists": True, "roster_id": 10, "val": 200, "existing_ids": [300, 400], "fail_alloc_at": 0},
    {"exists": True, "roster_id": 11, "val": 300, "existing_ids": [200, 300, 400], "fail_alloc_at": 0},
    {"exists": True, "roster_id": 12, "val": 500, "existing_ids": [10], "fail_alloc_at": 1},
]


def make_case(rng):
    exists = rng.choice([True, False])
    existing = [rng.randint(1, 20) for _ in range(rng.randint(0, 4))] if exists else []
    return {
        "exists": exists,
        "roster_id": rng.randint(1, 999),
        "val": rng.randint(1, 20),
        "existing_ids": existing,
        "fail_alloc_at": rng.choice([0, 0, 0, 1, 2]),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=473)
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
    rig = Rig(machine)
    actuals = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, rig, case)
        exp = predict(case)
        actuals.append((case, actual))
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in actuals):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: roster_add_id ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
