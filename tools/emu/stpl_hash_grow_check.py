# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00610840 (stpl_hash_grow_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python stpl_hash_grow_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00610840

FUN_00610840 (`0x610840..0x6108d2`, fastcall ECX an STPL hash table, stack word
a bucket index, `RET 4`) is stpl_hash_insert's grow check: it runs once per
insert and returns 1 only when the table must rehash. In order it does:

* mask `[T+0x24]` at or above 0x3ff -> 0, touching nothing;
* `[T+0x10]` (the collision budget) set to 0 when it holds 3 or less, else
  reduced by 3;
* the walk: `edx` starts as `[bucket + 8]`, kept only when its signed value is
  at least one; each step adds 1 to the budget and stops once that reaches 14 —
  the budget goes back to 0, stpl_hash_rehash runs with the table in `ECX` and
  the answer is 1. The next selector comes from `[bucket] + edx` plus four:
  with `[bucket]` at 0 the next word is at `edx + 4`, and with the bucket word
  at 4 it is at `edx + 8`. A signed word below one ends the chain. Bucket slots
  are 12 bytes apart from `[T+0x1c]`, and the only caller is FUN_00610BE0
  (stpl_hash_insert, names.tsv).

## The oracle

Every table field and bucket slot is real memory written once per case in one
persistent arena, and the walk follows those pointers through game.exe itself:
a head word below one dies at once, a chain ends after one or two steps, and a
self-linked node loops until the budget breaks 13. Rehash is hooked; return
value, final budget word, mask word and the call log are all compared.

`--mutation-check` flips one formula per defect: `guard_boundary_wrong`,
`entry_adjustment_missing`, `chain_head_read_wrong`, `rehash_call_skipped` and
`counter_increment_off_by_one`. The model caps its own walk so a broken claim
fails instead of hanging the sweep.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x610840            # the grow check itself; fastcall ECX table, stack bucket index
REHASH = 0x6101B0          # stpl_hash_rehash; a bare RET here, so the hook pops none
MASK_OFF = 0x24            # the mask word; at or above 0x3ff the check fails closed
COUNTER_OFF = 0x10         # the collision budget
BUCKETS_OFF = 0x1C         # pointer to the 12-byte buckets
BUCKET_STRIDE = 12
HEAD_SLOT = 8              # [bucket+8]: where the walk starts ([bucket] stays at 0)
DECOY_SLOT = 4             # a different word a wrong slot read would pick up
LIMIT = 13                 # a budget above this value rehashes (unsigned above)
GUARD = 0x3FE              # mask at or below this value passes the check (CMP 0x3ff, JC)
MODEL_STEP_CAP = 64        # a runaway claim stops instead of hanging the sweep
CALL_LIMIT = 4000
DIRTY = 0xDEADBEEF         # what the rig fills the arena with before each case


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


class Rig:
    """Runs FUN_00610840 on game.exe with the table, buckets and nodes in one arena."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per case

    def install(self):
        m = self.machine

        def rehash(e):
            self.events.append(("rehash", e.mu.reg_read(emu.UC_X86_REG_ECX)))
            return 0

        m.hook(REHASH, rehash, 0)
        self.arena = m.alloc(0x800)
        for off in range(0, 0x800, 4):            # dirty it once so a missing store shows up
            m.w32(self.arena + off, DIRTY)
        self.table = self.arena + 0x10
        self.buckets = self.arena + 0x200         # room for bucket indices 0..32
        self.node_a = self.arena + 0x700          # chain nodes, clear of every bucket
        self.node_b = self.arena + 0x740

    def prepare(self, case):
        """Write the table, one bucket slot and its scratch nodes for this case."""
        m = self.machine
        self.events.clear()
        b = self.buckets + case["h"] * BUCKET_STRIDE
        head = self.node_a if case["head"] == "node" else case["head"]
        decoy = self.node_a if case["decoy"] == "node" else case["decoy"]
        bucket_word = _u32(case.get("bucket", 0))
        m.w32(b, bucket_word)                     # [bucket+0]: the selector offset the walk adds
        m.w32(b + DECOY_SLOT, _u32(decoy))        # a different word at the wrong slot
        m.w32(b + HEAD_SLOT, _u32(head))          # where the real walk starts
        link = 4 + bucket_word                    # the link slot the walk reads next
        trap = 8 - bucket_word                    # the other slot, holding a shorter chain
        if case["chain"] == "loop":               # the node points back on itself
            m.w32(self.node_a + link, self.node_a)
            m.w32(self.node_a + trap, -7)
        elif case["chain"] == "die1":
            m.w32(self.node_a + link, -7)
            m.w32(self.node_a + trap, self.node_b)
            m.w32(self.node_b + trap, -7)
        elif case["chain"] == "die2":
            m.w32(self.node_a + link, self.node_b)
            m.w32(self.node_b + link, -7)
            m.w32(self.node_a + trap, -7)
        m.w32(self.table + COUNTER_OFF, _u32(case["counter"]))
        m.w32(self.table + MASK_OFF, _u32(case["mask"]))
        m.w32(self.table + BUCKETS_OFF, self.buckets)

    def call_case(self, case):
        """Call the function (inputs already prepared) and hand back what it left behind."""
        ret = self.machine.call(FUNC, case["h"], regs={"ecx": self.table}, limit=CALL_LIMIT)
        if self.machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        m = self.machine
        counter = _u32(m.r32(self.table + COUNTER_OFF))
        mask = _u32(m.r32(self.table + MASK_OFF))
        return _u32(ret), counter, mask, list(self.events)


class Model:
    """Simulates FUN_00610840 over the rig's arena memory; mutation flips one formula."""

    def __init__(self, rig):
        self.rig = rig

    def run(self, case, mutation=None):
        m = self.rig.machine
        mask = _u32(case["mask"])
        passes = mask <= GUARD if mutation != "guard_boundary_wrong" else mask <= GUARD + 1
        counter = _u32(case["counter"])
        events = []
        if not passes:
            return 0, counter, []                 # a failing guard leaves both words alone
        if mutation != "entry_adjustment_missing":
            counter = 0 if counter <= 3 else _u32(counter - 3)
        slot = DECOY_SLOT if mutation == "chain_head_read_wrong" else HEAD_SLOT
        e = _s32(m.r32(self.rig.buckets + case["h"] * BUCKET_STRIDE + slot))
        steps = 0
        while e >= 1:
            counter = _u32(counter + (0 if mutation == "counter_increment_off_by_one" else 1))
            steps += 1
            if steps > MODEL_STEP_CAP:
                return "runaway", -1, events
            if counter > LIMIT:                   # unsigned above 13
                counter = 0
                if mutation != "rehash_call_skipped":
                    events.append(("rehash", self.rig.table))
                return 1, counter, events
            e = _s32(m.r32(e + 4 + _u32(case.get("bucket", 0))))   # [bucket] + edx + 4
        return 0, counter, events


def fixed_cases():
    """One case per claim the docstring makes; head "node" means the rig's first node."""
    return [
        {"chain": "dead", "h": 1, "head": -7, "decoy": "node", "mask": 0x400, "counter": 9},   # guard: nothing happens
        {"chain": "die1", "h": 3, "head": "node", "decoy": -9, "mask": GUARD, "counter": 9},  # boundary mask passes; adjust -3; one step
        {"chain": "dead", "h": 2, "head": -7, "decoy": "node", "mask": 0x2, "counter": 2},    # budget low: set to 0, no walk
        {"chain": "die2", "h": 5, "head": "node", "decoy": -9, "mask": 0x7, "counter": 6},    # two steps, then the chain dies
        {"chain": "dead", "h": 4, "head": 0, "decoy": -9, "mask": 0x1, "counter": 4},         # budget just over three
        {"chain": "loop", "h": 7, "head": "node", "decoy": -9, "mask": 0x100, "counter": 1},   # self-link rehashes at step 14
        {"chain": "die2", "h": 8, "head": "node", "decoy": -9, "mask": GUARD, "counter": 6, "bucket": 4},  # bucket word 4: walk reads +8, the trap at +4 dies in one step
        {"chain": "die1", "h": 9, "head": "node", "decoy": -9, "mask": 0x3FF, "counter": 9},  # guard: 0x3ff rejects; guard_boundary_wrong enters
    ]


def make_case(rng):
    chain = rng.choice(("dead", "die1", "die2", "loop"))
    mask = rng.choice((rng.randrange(0, GUARD + 1), rng.randrange(0, GUARD + 1), GUARD))
    return {
        "chain": chain,
        "h": rng.randrange(0, 33),
        "head": "node" if chain != "dead" else rng.choice((-3, -7, -9)),
        "decoy": "node" if chain == "dead" else -9,
        "bucket": rng.choice((0, 4)),
        "mask": mask,
        "counter": rng.randrange(0, 14),
    }


def compare(rig, model, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    total = max(count, len(cases)) + 20
    for number in range(total):
        case = cases[number] if number < len(cases) else make_case(rng)
        rig.prepare(case)                              # the model simulates over prepared memory
        want_ret, want_counter, want_events = model.run(case, mutation)
        ret, counter, mask, events = rig.call_case(case)
        problems = []
        if ret != want_ret:
            problems.append(f"return {ret} != expected {want_ret}")
        if counter != want_counter:
            problems.append(f"budget word {counter:#x} != expected {want_counter:#x}")
        if mask != _u32(case["mask"]):
            problems.append(f"mask word {mask:#x} was written over")
        if events != want_events:
            problems.append(f"events {events} != expected {want_events}")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


MUTATIONS = [
    "guard_boundary_wrong",         # mask 0x3ff would fail the check closed
    "entry_adjustment_missing",     # the budget keeps its incoming value
    "chain_head_read_wrong",        # the walk starts from [bucket+4] instead of [bucket+8]
    "rehash_call_skipped",          # the overflow answer stays 1 but stpl_hash_rehash never runs
    "counter_increment_off_by_one",  # every step adds nothing to the budget
]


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
    model = Model(rig)
    difference = compare(rig, model, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases())) + 20} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, model, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()