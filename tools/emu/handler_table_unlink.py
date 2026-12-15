# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00426720 (handler_table_unlink) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python handler_table_unlink.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00426720

FUN_00426720 (0x426720..0x426802, four stack words at [EBP+8] tag, [EBP+0xc]
object, [EBP+0x10] code and [EBP+0x14] handler, `RET 0x10`, returns a flag).
net-join.md's shutdown section names it: under the critical section at 0x77930c it
looks a (tag, object) pair up in the D2Win message-handler hash and unlinks the entry
with that code, and that handler when nonzero, from its list.

    param_1 = tag      param_2 = object     param_3 = code       param_4 = handler

The body, seen in the disassembly of 0x426720..0x426802 (DumpBytes and a Ghidra
decompile on 2026-12-14):

    00426730  CALL EnterCriticalSection(0x77930c)
    00426736  table = [0x779300]; buckets = [0x779304]; both null -> leave
    0042675b  bucket = (tag ^ object) & (buckets - 1); walk the chain through +0x10
              at node whose +0 == tag and +4 == object
    00426786  sub = node[+0xc] dereferenced right away; its first slot head and
              its count at +4 must be nonzero or leave
    0042679d  slot = list_base + ((sub[+4] - 1) & code) * 4; if that head is null, leave
    loop:     rec = *slot
              while (rec and rec[0] == code and (handler == 0 or rec[8] == handler)):
                  *slot = rec[+0xc]; FUN_004053f0(rec); [0x7792f8] = 1; result = 1;
                  sub[+8] -= 1; continue on the next record
              else advance slot to &rec[+0xc] and reload
    004267f1  CALL LeaveCriticalSection(0x77930c); return the result

The oracle builds a synthetic hash table (a bucket array at [0x779300], its count at
[0x779304]), chains nodes through +0x10, and gives the matching node a sub struct with
an array of code slots holding linked lists of handler records. It leaves the result
flag at 0 and runs game.exe's own code, hooking FUN_004053f0 (the free that follows the
unlink; its argument is cleaned by the caller's `ADD ESP,4`, so the hook pops nothing).
The observables are the returned flag, [0x7792f8] afterwards, the sub struct's remaining
count and the records handed to the free. A mutant plants one wrong rule in the model;
each is caught when the run disagrees on a case. Checks game.exe only; d2d has no handler
registry to compare (not ported).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

FUNC = 0x426720
NAME = "handler_table_unlink"
FREE_THUNK = 0x4053F0         # the free after the unlink; caller does its own ADD ESP,4 (bare RET)
TABLE_PTR = 0x779300          # -> the bucket array
BUCKET_COUNT = 0x779304       # the number of buckets, masked with -1
RESULT_FLAG = 0x7792F8        # set to 1 when a record is unlinked
N = 4                         # buckets in every case; mask is N-1
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 20   # RET_MAGIC and four arguments


def _slot_index(code, count):
    return (count - 1) & code


def build_chain(machine, head_addrs):
    """Link a list of node addresses through +0x10 and return the first (or None)."""
    for i in range(len(head_addrs)):
        machine.w32(head_addrs[i] + 0x10, head_addrs[i + 1] if i + 1 < len(head_addrs) else 0)
    return head_addrs[0] if head_addrs else 0


def fixed_cases():
    """Specs of the fake table; each also drives at least one mutant to disagree."""
    return [
        # a single matching record, handler nonzero: it is unlinked and freed.
        {"match": True, "decoy_same_tag": False, "sub": "valid", "count": 4, "code": 2,
         "handler": 7, "remaining": 3,
         "slot_records": {2: [{"code": 2, "handler": 7}, {"code": 9, "handler": 1}]}},
        # handler 0 is a wildcard over any record; the one stored record has a set handler.
        {"match": True, "decoy_same_tag": False, "sub": "valid", "count": 4, "code": 2,
         "handler": 0, "remaining": 2,
         "slot_records": {2: [{"code": 2, "handler": 7}]}},
        # two matching records in the slot: both go, dropping the count by two.
        {"match": True, "decoy_same_tag": False, "sub": "valid", "count": 4, "code": 1,
         "handler": 0, "remaining": 5,
         "slot_records": {1: [{"code": 1, "handler": 3}, {"code": 1, "handler": 9}]}},
        # the records sit at the real slot, not where code & count would look.
        {"match": True, "decoy_same_tag": False, "sub": "valid", "count": 4, "code": 2,
         "handler": 7, "remaining": 1,
         "slot_records": {2: [{"code": 2, "handler": 7}]}},
        # a decoy with the same tag but another object comes first: only the second matches.
        {"match": True, "decoy_same_tag": True, "sub": "valid", "count": 4, "code": 3,
         "handler": 0, "remaining": 2,
         "slot_records": {3: [{"code": 3, "handler": 5}]}},
        # nothing matches in the slot: the walk runs and leaves it.
        {"match": True, "decoy_same_tag": False, "sub": "valid", "count": 4, "code": 2,
         "handler": 7, "remaining": 2,
         "slot_records": {2: [{"code": 8, "handler": 1}]}},
        # no node matches (tag/object key absent): it returns 0.
        {"match": False, "decoy_same_tag": False, "sub": "valid", "count": 4, "code": 2,
         "handler": 7, "remaining": 2, "slot_records": {}},
        # the code's own slot is empty (records sit in another one): no walk at all.
        {"match": True, "decoy_same_tag": False, "sub": "valid", "count": 4, "code": 2,
         "handler": 7, "remaining": 2, "slot_records": {3: [{"code": 2, "handler": 7}]}},
        # a zero slot count: the second guard sends it to leave.
        {"match": True, "decoy_same_tag": False, "sub": "zero_count", "count": 0, "code": 2,
         "handler": 7, "remaining": 2, "slot_records": {2: [{"code": 2, "handler": 7}]}},
    ]


def random_case(rng):
    """A draw over the same fields; slot records land where the real index points."""
    count = rng.randrange(1, 5)
    code = rng.getrandbits(4)
    handler = rng.choice([0, rng.randrange(0, 9)])
    sub_kind = rng.choice(["valid", "zero_count"])
    if sub_kind == "valid":
        idx = _slot_index(code, count)
        records = [{"code": code, "handler": rng.randrange(0, 9)} for _ in range(rng.randrange(0, 3))]
        slot_records = {idx: records}
    else:
        count = 0
        slot_records = {}
    return {"match": rng.random() < 0.75, "decoy_same_tag": rng.random() < 0.4,
            "sub": sub_kind, "count": count, "code": code, "handler": handler,
            "remaining": rng.randrange(0, 6), "slot_records": slot_records}


def want(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    # bucket = (tag ^ object) & (N-1); both model and rig place the matching node there.
    code = case["code"]
    handler = case["handler"]

    found = case["match"]                       # decoys never carry the full (tag, object) key
    if not found:
        return {"ret": 0, "flag": 0, "remaining": None, "freed": [], "kept": []}

    if case["sub"] == "zero_count":
        # the count guard exits before any write; the remaining field is untouched.
        return {"ret": 0, "flag": 0, "remaining": case["remaining"], "freed": [], "kept": []}

    idx = code & case["count"] if mutation == "mask_off_by_one" else _slot_index(code, case["count"])
    records = case["slot_records"].get(idx, [])

    freed = []
    for rec in records:
        key_hit = rec["code"] == code
        if mutation == "handler_wildcard_dropped":
            key_hit = key_hit and rec["handler"] == handler
        elif not (handler == 0 or rec["handler"] == handler):
            key_hit = False
        if key_hit:
            freed.append(rec)
            if mutation == "stop_after_first_match":
                break

    kept = [rec for rec in records if not any(rec is gone for gone in freed)]
    remaining = case["remaining"]
    if freed and mutation != "no_remaining_decrement":
        remaining -= len(freed)
    ret = 1 if freed else 0
    flag = 1 if freed else 0
    return {"ret": ret, "flag": flag, "remaining": remaining, "freed": freed,
            "kept": kept}


OBSERVABLES = ("ret", "flag", "remaining", "freed", "slot_head", "slot_links")

MUTATIONS = ("mask_off_by_one", "handler_wildcard_dropped", "stop_after_first_match",
             "no_remaining_decrement")


def describe(key, got, want_value):
    if key in ("freed", "slot_links", "slot_head"):
        if key == "slot_head" and isinstance(got, int):
            return f"got={got:#x} want={want_value:#x}"
        if key == "slot_links":
            return f"got={tuple(hex(a) for a in got)} want={tuple(hex(a) for a in want_value)}"
    if key == "freed":
        g = [(c, h) for (c, h) in got]
        w = [(c, h) for (c, h) in want_value]
        return f"got={g} want={w}"
    return f"got={got!r} want={want_value!r}"


class Rig:
    """One emulator; each case builds a fresh table, chain, sub struct and slot lists."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.freed = None
        self.sub_addr = 0
        self.rec_addr = {}
        self.list_base = 0
        self.machine.hook(FREE_THUNK, self._free, 0)   # bare RET; the caller pops its own word

    def _free(self, e):
        # the hook fires at a bare-RET thunk; [ESP+4] is the record about to be freed
        p = e.r32(e.mu.reg_read(UC_X86_REG_ESP) + 4)
        self.freed.append((e.r32(p), e.r32(p + 8)))   # (code, handler), like the model's records
        return 0

    def run(self, case):
        m = self.machine
        tag = case.get("tag", 0x11)
        obj = case.get("object", 0x22)
        code = case["code"]

        buckets = m.alloc(N * 4)                     # N dwords of bucket heads
        m.w32(TABLE_PTR, buckets)
        m.w32(BUCKET_COUNT, N)
        m.mu.mem_write(RESULT_FLAG, b"\x00\x00\x00\x00")

        # a node whose key does not match comes first when the decoy shares the tag
        chain = []
        if case["decoy_same_tag"]:
            d = m.alloc(0x20)
            m.w32(d + 0, tag); m.w32(d + 4, obj ^ 0xFFFFFFFF); m.w32(d + 0xc, m.alloc(0x10))
            chain.append(d)
        target = None
        if case["match"] or case["sub"] != "valid":   # the node exists when a key could match or guards run
            target = m.alloc(0x20)
            m.w32(target + 0, tag); m.w32(target + 4, obj if case["match"] else obj ^ 0x1)
            chain.append(target)
        head = build_chain(m, chain)
        bucket = (tag ^ obj) & (N - 1)
        m.w32(buckets + bucket * 4, head)

        # the sub struct exists only when a matching node could reach it; records land at
        # their own slots (a zero-count struct trips the count guard without any write).
        self.sub_addr = 0
        self.rec_addr = {}
        self.list_base = 0
        self.freed = []
        if target is not None and case["match"]:
            sub = m.alloc(0x10)
            self.sub_addr = sub
            m.w32(target + 0xc, sub)
            list_base = m.alloc(case["count"] * 4 if case["count"] else 4)
            self.list_base = list_base
            m.w32(sub + 0, list_base)
            m.w32(sub + 4, case["count"])
            m.w32(sub + 8, case["remaining"])
            for slot_idx, records in case["slot_records"].items():
                prev = 0
                for rec in reversed(records):         # head-first spec, linked back to front
                    r = m.alloc(0x18)
                    self.rec_addr[id(rec)] = r
                    m.w32(r + 0, rec["code"]); m.w32(r + 8, rec["handler"])
                    m.w32(r + 0xc, prev); prev = r
                if slot_idx < case["count"]:
                    m.w32(list_base + slot_idx * 4, prev)

        ret = m.call(FUNC, tag, obj, code, case["handler"], limit=1_000_000) & 0xFFFFFFFF
        eip = m.mu.reg_read(UC_X86_REG_EIP)
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        flag = m.r32(RESULT_FLAG) & 0xFFFFFFFF
        remaining = m.s32(self.sub_addr + 8) if self.sub_addr else None
        slot_head = 0
        slot_links = []
        if self.sub_addr and case["count"]:
            idx = _slot_index(code, case["count"])
            head = m.r32(self.list_base + idx * 4)
            slot_head = head
            seen = set()
            at = head
            while at and at not in seen:
                seen.add(at)
                slot_links.append(at)
                at = m.r32(at + 0xc)
        return {"ret": ret, "flag": flag, "remaining": remaining, "freed": list(self.freed),
                "slot_head": slot_head, "slot_links": tuple(slot_links),
                "eip": eip, "esp": esp}


def check(exe, seed, count, mutation=None):
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        expected = want(case, mutation)
        exp_freed = [(r["code"], r["handler"]) for r in expected["freed"]]
        exp_links = tuple(rig.rec_addr[id(r)] for r in expected["kept"])
        exp_head = exp_links[0] if exp_links else 0
        if (got["eip"], got["esp"]) != (emu.RET_MAGIC, ENTRY_ESP + 20):
            return (f"case {number} FUN_{FUNC:08x} inputs={case!r} did not return cleanly: "
                    f"eip={got['eip']:#x} esp={got['esp']:#x}")
        for key in OBSERVABLES:
            g = got[key]
            if key == "freed":
                w = exp_freed
            elif key == "slot_links":
                w = exp_links
            elif key == "slot_head":
                w = exp_head
            else:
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