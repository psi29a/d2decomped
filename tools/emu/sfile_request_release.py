# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041a020 (sfile_request_release) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sfile_request_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041a020

The tracing agent chose the name; storm-file.md's list table names the object
of this queue `.?AUREQUEST@@` and its trace section calls FUN_0041a020 the
request destructor, which is where the wording comes from.

FUN_0041a020 takes one request in ECX (fastcall) and returns nothing worth
checking; plain RET. It drops two references: A = [req+0xc] with its count at
+0x144, then B = [req+0x30] with its count at +0x4c. When either count falls
to 0 the matching destructor runs (FUN_00419070 for the file, FUN_004199a0
for the stream) and SMemFree frees the object with the tag string at 0x6cc824
("delete"). Then it unlinks the embedded queue link: P = [req+0], C = [req+4];
when P is non-null the slot T is ~C while C reads negative, else req + C -
[P+4]; *T takes P, [P+4] takes C again and the pair is cleared. The same
formula runs in the worker's dequeue at 0x41a623 and inside the enqueue path;
storm-file.md describes it as the link idiom of five static Storm lists whose
requests head link is {0x708364, 0x708368}.

Hooks: the two destructors (plain RET; record ECX) and SMemFree (RET 0x10;
records the pointer and the tag word). Fixed cases cover both counts reaching
zero with a tail-shaped negative C, counts that stay alive under the middle
collapse [P+4] == req, the arithmetic path against a foreign head block, and
an empty request. --mutation-check plants one defect at a time in the model;
fixed cases must catch each mutant. A slot the model computes outside the
mapped heap is itself a failure, never read as memory.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41A020
FILE_DTOR = 0x419070           # the file teardown, plain RET
STREAM_DTOR = 0x4199A0         # the stream destructor, plain RET
SMEM_FREE = 0x412650           # SMemFree: (ptr, tag, -1, flags), RET 0x10
FREE_TAG = 0x6CC824            # the tag string "delete"


class CaseFailure(Exception):
    pass


def in_heap(addr):
    """True only for addresses inside the emu's bump heap, 4-byte aligned."""
    return emu.HEAP <= addr < emu.HEAP + emu.HEAP_SIZE and (addr & 3) == 0


class Rig:
    """Hooks the three callees; records events in call order."""

    def __init__(self):
        self.events = []

    def hook_up(self, machine):
        machine.hook(FILE_DTOR, self.on_file_dtor, 0)
        machine.hook(STREAM_DTOR, self.on_stream_dtor, 0)
        machine.hook(SMEM_FREE, self.on_smem_free, 4)

    def on_file_dtor(self, machine):
        self.events.append(("file_dtor", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_stream_dtor(self, machine):
        self.events.append(("stream_dtor", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_smem_free(self, machine):
        self.events.append(("free", machine.arg(0), machine.arg(1)))
        return 1


def unlink_slot(req, head_word, c_val, mutation=None):
    """Where the splice writes P when the link pair is non-null."""
    if mutation == "complement_inverted":
        negative = not (c_val & 0x8000_0000)
    else:
        negative = bool(c_val & 0x8000_0000)
    if negative:
        return (~c_val) & 0xFFFF_FFFF
    slot = req + c_val - head_word
    if mutation == "slot_without_add":
        slot = req - head_word
    return slot & 0xFFFF_FFFF


def simulate(machine, case, mutation=None):
    """Expected (events, post-call writes) from memory alone."""
    req = case["req"]
    events = []
    writes = [(req, 0), (req + 4, 0)]          # the pair is always cleared

    a = machine.r32(req + 0x0C)
    if a:
        count_a = (machine.r32(a + 0x144) - 1) & 0xFFFF_FFFF
        writes.append((a + 0x144, count_a))
        if count_a == 0 and mutation != "file_dtor_never":
            release = [("file_dtor", a), ("free", a, FREE_TAG)]
            events += list(reversed(release) if mutation == "free_before_dtor" else release)

    b_off = 0x34 if mutation == "stream_offset_wrong" else 0x30
    b = machine.r32(req + b_off)
    if b:
        count_b = (machine.r32(b + 0x4C) - 1) & 0xFFFF_FFFF
        writes.append((b + 0x4C, count_b))
        if count_b == 0 and mutation != "file_dtor_never":
            release = [("stream_dtor", b), ("free", b, FREE_TAG)]
            events += list(reversed(release) if mutation == "free_before_dtor" else release)

    p = machine.r32(req)
    c_slot = req + 8 if mutation == "next_field_is_eight" else req + 4
    c_val = machine.r32(c_slot)
    if p:
        head_word = machine.r32(p + 4)
        slot = unlink_slot(req, head_word, c_val, mutation)
        writes.append((slot, p))
        writes.append((p + 4, c_val))

    if mutation == "dtor_args_swapped" and events:
        for i, ev in enumerate(events):
            if ev[0] == "file_dtor":
                events[i] = ("file_dtor", case["stream_obj"])
            elif ev[0] == "stream_dtor":
                events[i] = ("stream_dtor", case["file_obj"] or 0)

    if mutation == "clear_pair_omitted" and p:
        writes = [w for w in writes if not (w[0] in (req, req + 4))]
        writes += [(req, p), (req + 4, c_val)]

    return events, writes


def layout(machine, case):
    """Rebuild every field each run: runs must not see the previous run's state."""
    machine.w32(case["req"], case["p"])
    machine.w32(case["req"] + 4, case["c_val"])
    machine.w32(case["req"] + 8, case["noise"])        # read by no real path
    machine.w32(case["req"] + 0x0C, case["file_obj"])
    machine.w32(case["req"] + 0x30, case["stream_obj"])
    machine.w32(case["req"] + 0x34, case["dead_obj"])  # never read by real code
    if case["p"]:
        machine.w32(case["p"] + 4, case["head_word"])
    if case["file_obj"]:
        machine.w32(case["file_obj"] + 0x144, case["file_count"])
    if case["stream_obj"]:
        machine.w32(case["stream_obj"] + 0x4C, case["stream_count"])
    if case["dead_obj"]:
        machine.w32(case["dead_obj"] + 0x4C, 9)       # alive: the offset mutant sees none


def run_case(machine, rig, case, mutation=None):
    layout(machine, case)
    want_events, want_writes = simulate(machine, case, mutation)
    rig.events.clear()
    machine.call(ADDR, ecx=case["req"], limit=10_000)
    if rig.events != want_events:
        raise CaseFailure(f"events {rig.events}, want {want_events}")
    for addr, val in want_writes:
        if not in_heap(addr):
            raise CaseFailure(f"model slot {addr:#x} outside the heap")
        got = machine.r32(addr)
        if got != val:
            raise CaseFailure(f"memory at {addr:#x} = {got:#x}, want {val:#x}")


NOISE = 0x1122_3344              # the junk word at [req+8] that real code never reads
FOREIGN_HEAD_WORD = 0x02A9_51C7  # a foreign value living at [P+4] in the formula cases

# Fixed cases: (name, kind). kinds pick the link shape and the counts.
FIXED_SPECS = [
    ("both_destroy", "tail"),      # counts 1/1 -> destructors fire; negative C tail unlink
    ("middle_alive", "middle"),    # counts 5/3; [P+4] == req so the slot collapses to C
    ("head_foreign", "foreign"),   # no children; formula path against a foreign head word
    ("empty_req", "none"),         # everything null: only the pair-clear checks remain
]


def make_case(machine, spec):
    name, kind = spec
    counts = {"tail": (1, 1), "middle": (5, 3), "foreign": (0, 0), "none": (0, 0)}[kind]
    case = {"machine": machine, "kind": kind, "name": name,
            "req": machine.alloc(0x60), "file_obj": 0, "stream_obj": 0,
            "dead_obj": 0, "p": 0, "head_word": 0, "c_val": 0, "noise": NOISE,
            "slot_addrs": [], "file_count": counts[0], "stream_count": counts[1]}
    if kind != "none":
        case["file_obj"] = machine.alloc(0x160)
        case["stream_obj"] = machine.alloc(0x60)
        case["dead_obj"] = machine.alloc(0x60)       # the wrong-offset mutant's bait
    if kind == "tail":                               # C reads negative; ~C is the slot
        slot = machine.alloc(8)
        case["slot_addrs"].append(slot)
        case["p"] = machine.alloc(16)                # head word unused by this branch
        case["head_word"] = case["file_obj"]
        case["c_val"] = (~slot) & 0xFFFF_FFFF
    elif kind == "middle":                           # [P+4] == req, so T collapses to C
        slot = machine.alloc(8)
        case["slot_addrs"].append(slot)
        case["p"] = machine.alloc(16)                # prev node: its +4 points at the req
        case["head_word"] = case["req"]
        case["c_val"] = slot
    elif kind == "foreign":                          # formula path; back C out of a slot
        slot = machine.alloc(8)
        case["slot_addrs"].append(slot)
        case["p"] = machine.alloc(16)
        case["head_word"] = FOREIGN_HEAD_WORD
        case["c_val"] = (slot - case["req"] + FOREIGN_HEAD_WORD) & 0xFFFF_FFFF
    return case


MUTATIONS = [
    "file_dtor_never",         # a zero count destroys nothing at all
    "stream_offset_wrong",     # the stream is read at +0x34 instead of +0x30
    "free_before_dtor",        # SMemFree's record lands before each destructor
    "next_field_is_eight",     # C is taken from [req+8]
    "slot_without_add",        # the slot drops the +C term
    "complement_inverted",     # ~C applies to non-negative C and back
    "dtor_args_swapped",       # the destructors get the wrong object
    "clear_pair_omitted",      # the link pair is left in place
]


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

    machine = emu.Emu(str(exe))
    rig = Rig()
    rig.hook_up(machine)

    cases = []
    for spec in FIXED_SPECS:
        cases.append((spec[0], make_case(machine, spec)))

    rng = random.Random(args.seed)
    n_random = max(0, args.count - len(cases))
    for _ in range(n_random):
        kind = rng.choice(["tail", "middle", "foreign", "none"])
        cases.append(("random", make_case(machine, ("random", kind))))

    failures = 0
    for index, (name, case) in enumerate(cases):
        try:
            run_case(machine, rig, case)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} ({name}): FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(cases)} cases failed")
    print(f"{len(cases)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, (_, case) in enumerate(cases):
                try:
                    run_case(machine, rig, case, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(FIXED_SPECS):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()