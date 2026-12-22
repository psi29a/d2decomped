# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004dfb50 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sample_slot_pick.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004dfb50

`sample_slot_pick` picks a sound slot for a new sound (0x4dfb50..0x4dfc1c,
the flags value in EBX and the new sound record as its one stack word,
`RET 4`; the one caller FUN_004e01b0 builds EBX from the sound's type
flags at 0x4e025d..0x4e0289):

    pass 1, the 16 slots at 0x7c8a78 (stride 0x20), in order:
        slot +8 (record) == 0 and slot +4 == EBX:
            FUN_00515710(slot +0)          ; the key getter
            answer 0: return the slot address
    pass 2, the 16 slots in order:
        slot +4 == EBX and slot +8 != 0:
            first match: it is the pick
            later: FUN_004b9da0(pick rec, candidate rec, 1, 1)
                   non-zero (the pick ranks above the candidate): the
                   candidate replaces the pick, so the lowest-ranked
                   sound's slot wins
    no match: return 0
    FUN_004b9da0(new rec, pick rec, 0, 0):
        0: return 0, the slot untouched
        non-zero: the new sound takes the slot
            slot +0 != 0:
                FUN_005159b0(slot +0) -> the pick record +0x41
                FUN_00515ee0(slot +0)
            pick record +0x30 = 2, +0x2c = 0, slot +8 = 0
            return the slot address

The rank comparator (FUN_004b9da0, `ret 8`) is hooked with the per-record
priority the case supplies: the hook answers 1 when priority(a) >
priority(b), which the model replays. The key getter, the samples-left
getter and the stop hook record their arguments and answer from the case
too; the records sit on the emu heap with junk pre-written at +0x2c, +0x30
and +0x41, so a missed write shows up. The oracle reads back the return
value, the call list, the 512-byte slot region and the three record fields
of each record. `--mutation-check` plants one defect per run; each mutant
must be caught by a fixed case. Fixed fixtures cover the free pass (a slot
answered 1 before the winner, a record slot before it, two free slots for
the scan order), the pick evolution, the winner in the last slot, a new
sound that ranks below, a null key struct on the pick, a flags-mismatch
decoy that would win, a free slot in the last position and a keyget chain.

Sound domain context: unit-sounds.md documents the slot array and the
comparator; sample_slot_lowest.py covers the sibling lookup FUN_004df9e6.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DFB50                  # sample_slot_pick
KEYGET = 0x515710                # the key getter: the key struct's key dword
RANK = 0x4B9DA0                  # the rank comparator (a, b, two flags), ret 8
LEFT = 0x5159B0                  # stream_samples_left
STOP = 0x515EE0                  # sample_stop
SLOT_BASE = 0x7C8A78             # the 16 slots, stride 0x20
SLOTS = 16
REGION = SLOTS * 0x20            # 512 bytes
KEY0 = 0x60000000                # the synthetic key struct of slot i is KEY0 + i
MISMATCH = 0x100                 # a flags-mismatch slot +4 holds key + MISMATCH
JUNK_2C = 0x11111111             # pre-written at record +0x2c
JUNK_30 = 0x22222222             # pre-written at record +0x30
JUNK_41 = 0x33333333             # pre-written at record +0x41
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000


def wrap(x):
    return x & M32


def left_answer(key_ptr):
    """The samples-left answer of a key struct: fixed by its address."""
    return (0x07000000 + (key_ptr - KEY0) * 0x1111) & M32


class Rig:
    """One emulator; the case fills the slot region and the heap, the hooks
    record the calls and answer from the case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        self.saved_region = m.read(SLOT_BASE, REGION)
        self.calls = []
        self.kget = {}
        self.left = {}
        self.prio = {}
        m.hook(KEYGET, self.on_keyget, 0)
        m.hook(RANK, self.on_rank, 2)
        m.hook(LEFT, self.on_left, 0)
        m.hook(STOP, self.on_stop, 0)

    def on_keyget(self, e):
        ptr = e.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("keyget", ptr))
        return self.kget.get(ptr, 0)

    def on_rank(self, e):
        a = e.mu.reg_read(UC_X86_REG_ECX)
        b = e.mu.reg_read(UC_X86_REG_EDX)
        self.calls.append(("rank", a, b, e.arg(0), e.arg(1)))
        return 1 if self.prio.get(a, 0) > self.prio.get(b, 0) else 0

    def on_left(self, e):
        ptr = e.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("left", ptr))
        return self.left.get(ptr, 0)

    def on_stop(self, e):
        self.calls.append(("stop", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def setup(self, spec):
        """(key, new_rank, slot_specs): slot_specs maps a slot index to
        (match, has_rec, has_key, kget_answer, rank); the other slots stay
        empty. Builds the slot region and the record heap blocks."""
        key, new_rank, slot_specs = spec
        m = self.machine
        self.calls = []
        self.kget = {}
        self.left = {}
        self.prio = {}
        region = bytearray(REGION)
        slots = []
        recs = []
        for i in range(SLOTS):
            match, has_rec, has_key, kget_ans, rank = \
                slot_specs.get(i, (False, False, False, 0, 0))
            k_ptr = KEY0 + i if has_key else 0
            rec = 0
            if has_rec:
                rec = m.alloc(0x60)
                m.w32(rec + 0x2C, JUNK_2C)
                m.w32(rec + 0x30, JUNK_30)
                m.w32(rec + 0x41, JUNK_41)
                recs.append(rec)
                self.prio[rec] = rank
            if has_key:
                self.kget[k_ptr] = kget_ans
                self.left[k_ptr] = left_answer(k_ptr)
            off = i * 0x20
            region[off:off + 4] = k_ptr.to_bytes(4, "little")
            region[off + 4:off + 8] = \
                (key if match else wrap(key + MISMATCH)).to_bytes(4, "little")
            region[off + 8:off + 12] = rec.to_bytes(4, "little")
            slots.append({"key": k_ptr, "rec": rec,
                          "id": key if match else wrap(key + MISMATCH)})
        new_rec = m.alloc(0x60)
        m.w32(new_rec + 0x2C, JUNK_2C)
        m.w32(new_rec + 0x30, JUNK_30)
        m.w32(new_rec + 0x41, JUNK_41)
        recs.append(new_rec)
        self.prio[new_rec] = new_rank
        m.mu.mem_write(SLOT_BASE, bytes(region))
        return {"key": key, "new_rec": new_rec, "slots": slots, "recs": recs,
                "kget": self.kget, "left": self.left, "prio": self.prio,
                "region": bytes(region)}

    def run(self, case):
        """The call; requires a real return, not a budget stop."""
        eax = self.machine.call(FUNC, case["new_rec"],
                                regs={"ebx": case["key"]}, limit=CALL_LIMIT)
        eip = self.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"did not return (EIP {eip:#x})")
        return eax

    def observe(self, case, eax):
        return {"calls": list(self.calls), "eax": eax,
                "region": bytes(self.machine.read(SLOT_BASE, REGION)),
                "records": [tuple(self.machine.r32(r + off)
                                  for off in (0x2C, 0x30, 0x41))
                            for r in case["recs"]]}


def fixed_cases():
    """(key, new_rank, slot_specs): the free pass with a record-slot decoy
    and two free slots, the pick evolution, the winner in the last slot, a
    new sound that ranks below, a null key struct on the pick, a
    flags-mismatch decoy that would win, a free slot in the last position
    and a keyget chain."""
    return [
        # pass 1: slot 1 holds a record (decoy), slot 2 answers 0 and wins;
        # slots 5 (answered 1) and 9 exist for the inverted-order mutants
        (3, 50, {1: (True, True, False, 0, 5),
                 2: (True, False, True, 0, 0),
                 5: (True, False, True, 1, 0),
                 9: (True, False, True, 0, 0)}),
        # pass 2: ranks 3, 9, 1 -> the pick walks to slot 7; the new sound
        # (5) ranks above it and takes the slot
        (1, 5, {0: (True, True, True, 0, 3),
                4: (True, True, True, 0, 9),
                7: (True, True, True, 0, 1)}),
        # the winning record sits in the last slot (rank 1 beats rank 8)
        (2, 2, {0: (True, True, True, 0, 8),
                15: (True, True, True, 0, 1)}),
        # the new sound ranks below the pick: return 0, nothing written
        (0, 0, {2: (True, True, True, 0, 5),
                6: (True, True, True, 0, 7)}),
        # the pick has a record but no key struct: no left/stop calls
        (9, 4, {3: (True, True, False, 0, 1)}),
        # a flags-mismatch decoy with the lowest rank must stay out
        (6, 10, {3: (False, True, True, 0, 1),
                 6: (True, True, True, 0, 9)}),
        # pass 1 finds its free slot in the last position
        (0, 1, {15: (True, False, True, 0, 0)}),
        # keyget chain: slot 1 answers 1, slot 3 answers 0 and wins
        (7, 9, {1: (True, False, True, 1, 0),
                3: (True, False, True, 0, 0),
                8: (True, True, True, 0, 4)}),
    ]


def random_case(rng):
    """A random flags value, world and new-sound rank; the priorities are a
    shuffled unique pool so no comparison ties."""
    key = rng.choice((0, 1, 7, rng.getrandbits(32)))
    ranks = rng.sample(range(1, 400), SLOTS + 1)
    slot_specs = {}
    for i in range(SLOTS):
        slot_specs[i] = (rng.random() < 0.6, rng.random() < 0.5,
                         rng.random() < 0.8, rng.randrange(2), ranks[i])
    return (key, ranks[SLOTS], slot_specs)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    key = case["key"]
    slots = case["slots"]
    calls = []
    region = bytearray(case["region"])
    fields = {r: (JUNK_2C, JUNK_30, JUNK_41) for r in case["recs"]}

    def done(slot_index):
        return {"calls": list(calls),
                "eax": SLOT_BASE + slot_index * 0x20 if slot_index is not None else 0,
                "region": bytes(region),
                "records": [fields[r] for r in case["recs"]]}

    order = range(SLOTS)
    if mutation == "pass1_order_reversed":
        order = range(SLOTS - 1, -1, -1)
    for i in order:
        s = slots[i]
        free = s["rec"] == 0 or mutation == "pass1_rec_check_dropped"
        if free and s["id"] == key:
            calls.append(("keyget", s["key"]))
            ans = case["kget"].get(s["key"], 0)
            hit = (ans != 0) if mutation == "keyget_zero_inverted" else (ans == 0)
            if hit:
                return done(i)
    retained = None
    limit = SLOTS - 1 if mutation == "scan_bound_short" else SLOTS
    for i in range(limit):
        s = slots[i]
        if s["id"] == key or mutation == "pass2_flags_dropped":
            if s["rec"] == 0:
                continue
            if retained is None:
                retained = i
                continue
            a, b = slots[retained]["rec"], s["rec"]
            f1, f2 = (0, 0) if mutation == "rank_flags_swapped" else (1, 1)
            calls.append(("rank", a, b, f1, f2))
            higher = 1 if case["prio"].get(a, 0) > case["prio"].get(b, 0) else 0
            if (not higher) if mutation == "loop2_keeps_highest" else higher:
                retained = i
    if retained is None:
        return done(None)
    rec = slots[retained]["rec"]
    f1, f2 = (1, 1) if mutation == "rank_flags_swapped" else (0, 0)
    calls.append(("rank", case["new_rec"], rec, f1, f2))
    higher = 1 if case["prio"].get(case["new_rec"], 0) > case["prio"].get(rec, 0) else 0
    if mutation == "new_rank_ignored":
        take = True
    elif mutation == "new_rank_inverted":
        take = not higher
    else:
        take = bool(higher)
    if not take:
        return done(None)
    s = slots[retained]
    if s["key"] != 0:
        if mutation != "left_call_dropped":
            calls.append(("left", s["key"]))
            if mutation != "left_store_skipped":
                fields[rec] = (fields[rec][0], fields[rec][1],
                               case["left"].get(s["key"], 0))
        if mutation != "stop_call_dropped":
            calls.append(("stop", s["key"]))
    c2c = JUNK_2C if mutation == "bump_clear_dropped" else 0
    c30 = 1 if mutation == "bump_state_wrong" else 2
    fields[rec] = (c2c, c30, fields[rec][2])
    if mutation != "slot_clear_dropped":
        off = retained * 0x20 + 8
        region[off:off + 4] = (0).to_bytes(4, "little")
    return done(retained)


MUTATIONS = ("pass1_rec_check_dropped", "pass1_order_reversed",
             "keyget_zero_inverted", "pass2_flags_dropped",
             "scan_bound_short", "loop2_keeps_highest", "rank_flags_swapped",
             "new_rank_ignored", "new_rank_inverted", "bump_state_wrong",
             "bump_clear_dropped", "slot_clear_dropped", "left_call_dropped",
             "left_store_skipped", "stop_call_dropped")

OBSERVABLES = ("calls", "eax", "region", "records")


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            eax = rig.run(case)
            got = rig.observe(case, eax)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        finally:
            rig.machine.mu.mem_write(SLOT_BASE, rig.saved_region)
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sample_slot_pick")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()