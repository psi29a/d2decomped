# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004df9e6 (sample_slot_lowest) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sample_slot_lowest.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004df9e6

FUN_004df9e6 is the body of the sound-slot lookup entered through its stub
FUN_004df9d0, which saves the ECX argument at [EBP-4] and jumps into the body
only when DAT_0x7c8c78 is nonzero. With the gate set it scans the 16 entries of
the slot array at 0x7c8a78 (stride 0x20, i = 0..15). For each entry it passes
the pointer stored at [entry] to FUN_00515710 (the key getter: returns the dword
at +0x1c of that struct after asserting the struct is non-null with a nonzero
first dword), then requires all three:

  - the key to be nonzero;
  - the record pointer stored at [entry+8] to be nonzero;
  - the record's field +4 to equal the ECX argument.

Among the entries passing all three tests it keeps the one whose record's +0x34
rank is lowest unsigned: a later candidate replaces the current pick only when
strictly lower, so ties keep the earlier slot. It returns the address of the
winning entry ([0x7c8a78 + i*0x20]) or 0 when nothing matches or the gate is
clear. The body writes nothing to memory. Callers pass the argument in ECX at
0x482412 (in FUN_004823e0), 0x482537 (in FUN_004824a0) and 0x4e01db (in
FUN_004e01b0), measured 2026-12-04.

The oracle builds a fake key struct and record struct per slot on the emu heap,
saves DAT_0x7c8c78 and the whole 512-byte slot array region, calls the stub with
the argument in ECX, restores both globals even on failure, and requires: the
return value equals an independently computed model; EIP halted at RET_MAGIC (a
real return, not a budget stop); and the gate dword plus the full slot region
equal exactly the bytes the oracle wrote. `--mutation-check` plants one defect
at a time in the model and requires each to be caught on some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STUB = 0x4DF9D0          # FUN_004df9d0: frame + gate, jumps into FUN_004df9e6
GATE = 0x7C8C78          # DAT_0x7c8c78: body runs only when nonzero
SLOT_BASE = 0x7C8A78     # entry i is at SLOT_BASE + i*0x20 (key struct, then record)
SLOTS = 16
KEY_JUNK = 0x5A5A5A5A    # written at +0 of every key struct so the getter's assert holds


class Entry:
    """What one slot entry of a constructed world holds."""

    def __init__(self, key=0, v4=None, rank=None):
        self.key = key & 0xFFFFFFFF           # value FUN_00515710 returns (+0x1c)
        self.v4 = None if v4 is None else (v4 & 0xFFFFFFFF)   # record field +4
        self.rank = None if rank is None else (rank & 0xFFFFFFFF)  # record field +0x34


def signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def model(entries, arg, gate_on, mutation):
    """The expected return value of FUN_004df9e6 for a constructed world.

    Computed only from the case inputs (entries and arg), never from anything
    the emulator or hooks recorded during the run.
    """
    if not gate_on and mutation != "gate_always_on":   # the mutant ignores the clear gate
        return 0
    best = None                                # (rank, slot index) of the current pick
    count = SLOTS - 1 if mutation == "loop_off_by_one" else SLOTS
    for i in range(count):
        e = entries[i]
        rec_v4, rec_rank = e.v4, e.rank
        key_ok = e.key != 0
        if mutation == "key_zero_kept":        # bug: a zero key still enters the tests
            key_ok = True
        if mutation == "rec_read_from_pointer":  # bug: record read from [entry] (the key struct)
            rec_v4, rec_rank = 0, 0
        if not key_ok:
            continue
        if rec_v4 is None or rec_v4 != arg:    # no record pointer, or field +4 differs
            continue
        rank = rec_rank & 0xFFFFFFFF
        if best is None:
            best = (rank, i)
            continue
        cur_rank = best[0]
        take = False
        if mutation == "rank_test_ignored":   # bug: every match replaces the pick, no rank test
            take = True
        elif mutation == "rank_direction":     # bug: adopts when rank >= current
            take = rank >= cur_rank
        elif mutation == "rank_signed":        # bug: ranks compared as signed dwords
            take = signed(rank) < signed(cur_rank)
        else:                                  # correct: strictly lower replaces, ties keep first
            take = rank < cur_rank
        if take:
            best = (rank, i)
    return SLOT_BASE + best[1] * 0x20 if best else 0


def make_entries(spec):
    """A world of 16 entries; spec maps slot index -> Entry."""
    entries = []
    for i in range(SLOTS):
        entries.append(spec.get(i, Entry()))
    return entries


MUTATIONS = (
    "loop_off_by_one",         # scans 15 entries instead of all 16
    "rank_direction",          # adopts when the rank is >= instead of strictly lower
    "rank_signed",             # compares ranks as signed dwords
    "rank_test_ignored",      # replaces the pick on every match, no rank test
    "key_zero_kept",           # treats a zero key as passing
    "rec_read_from_pointer",   # reads the record struct from [entry] instead of [entry+8]
    "gate_always_on",          # ignores DAT_0x7c8c78 being clear
)


def fixed_cases():
    """(name, gate_on, entries, arg): each announced boundary both ways."""
    slot15 = make_entries({15: Entry(key=1, v4=0x1234, rank=7)})
    return [
        # gate clear: the world is fully valid, the expected result is still 0
        ("gate_off_no_call", 0, slot15, 0x1234),
        ("only_slot15_matches", 1, slot15, 0x1234),
        ("single_match_first_entry", 1, make_entries({0: Entry(key=1, v4=9, rank=5)}), 9),
        # unsigned ranks: adopt -> skip (9 >= 5) -> adopt (1 < 9)
        ("rank_descending_adopt_skip_adopt", 1, make_entries(
            {2: Entry(key=1, v4=3, rank=5),
             4: Entry(key=2, v4=3, rank=9),
             9: Entry(key=3, v4=3, rank=1)}), 3),
        ("rank_tie_keeps_first", 1, make_entries(
            {2: Entry(key=1, v4=7, rank=6), 7: Entry(key=2, v4=7, rank=6)}), 7),
        # unsigned: 0x80000000 is the maximum and never adopted over 1
        ("rank_high_bit_is_unsigned_max", 1, make_entries(
            {3: Entry(key=1, v4=4, rank=2), 6: Entry(key=2, v4=4, rank=0x80000000)}), 4),
        # records everywhere and one arg match at slots 1..15, but every key is zero
        ("all_keys_zero_never_passes", 1, make_entries(
            {i: Entry(key=0, v4=(2 if i == 0 else 1), rank=i) for i in range(SLOTS)}), 1),
        # a slot whose +4 matches holds no record pointer at all
        ("rec_null_skipped", 1, make_entries(
            {3: Entry(key=1, v4=8, rank=4), 4: Entry(key=1)}), 8),
        ("rank_zero_beats_ones", 1, make_entries(
            {1: Entry(key=1, v4=6, rank=0xFFFFFFFF), 5: Entry(key=2, v4=6, rank=0)}), 6),
        # a low-rank record whose +4 differs must never be picked
        ("arg_mismatch_beats_low_rank", 1, make_entries(
            {0: Entry(key=1, v4=7, rank=1), 3: Entry(key=2, v4=8, rank=9)}), 8),
        # the key struct's +4 is zero, so a mutant reading the record from [entry]
        # finds nothing here while slot 5 clearly matches
        ("rec_read_from_pointer_decoy", 1, make_entries({5: Entry(key=1, v4=2, rank=3)}), 2),
    ]


def random_cases(rng, n):
    """Random worlds that actually reach each branch of every comparison."""
    keys = (0, 1, 2, rng.getrandbits(31) | 1, rng.getrandbits(32))
    v4s = (None, 0, 1, 0x7FFFFFFF, 0xFFFFFFFF, rng.getrandbits(32))
    ranks = (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
             rng.getrandbits(32), rng.randrange(-64, 65))

    cases = []
    for _ in range(n):
        arg = rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF))
        if rng.random() < 0.5:
            arg = rng.getrandbits(32)
        entries = []
        for _ in range(SLOTS):
            if rng.random() < 0.4:
                entries.append(Entry())
                continue
            e = Entry(key=rng.choice(keys))
            if rng.random() < 0.6:
                e.v4 = rng.choice(v4s)
                e.rank = rng.choice(ranks) & 0xFFFFFFFF
                if e.v4 is not None and rng.random() < 0.25:   # near miss on equality
                    e.v4 = (e.v4 + rng.choice((-1, 1))) & 0xFFFFFFFF
            entries.append(e)
        cases.append(("random", 1, entries, arg))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    minimum = len(fixed_cases()) + 1          # every accepted --count adds >= 1 random case
    if args.count < minimum:
        raise SystemExit(f"--count must be at least {minimum} (fixed cases plus one random case)")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    saved_gate = machine.r32(GATE)
    saved_region = machine.read(SLOT_BASE, SLOTS * 0x20)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))

    def build_and_run(gate_on, entries, arg):
        gate_value = 1 if gate_on else 0
        try:
            machine.w32(GATE, gate_value)
            machine.mu.mem_write(SLOT_BASE, bytes(SLOTS * 0x20))
            for i in range(SLOTS):
                e = entries[i]
                k_addr = machine.alloc(0x40)          # key struct: first_word junk, key
                r_addr = None
                if e.v4 is not None:                  # record struct: match, rank
                    r_addr = machine.alloc(0x40)
                key = machine.view("sample_key", k_addr)
                key.first_word = KEY_JUNK             # the getter asserts on a nonzero first dword
                if e.key:
                    key.key = e.key
                if r_addr is not None:
                    record = machine.view("sample_record", r_addr)
                    machine.w32(r_addr, KEY_JUNK)     # record word +0 has no field; junk it
                    record.match = e.v4
                    record.rank = e.rank
                slot = machine.view("sample_slot", SLOT_BASE + i * 0x20)
                slot.key_ptr = k_addr
                slot.record_ptr = r_addr if r_addr is not None else 0
            region = bytes(machine.read(SLOT_BASE, SLOTS * 0x20))    # the bytes written, before the call

            eax = machine.call(STUB, ecx=arg & 0xFFFFFFFF, limit=100_000)
            eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
            got_region = machine.read(SLOT_BASE, SLOTS * 0x20)   # before restoring
            gate_after = machine.r32(GATE)                       # checked below, before the restore
        finally:
            machine.w32(GATE, saved_gate)             # restore the globals even on failure
            machine.mu.mem_write(SLOT_BASE, saved_region)

        if eip_after != emu.RET_MAGIC:                # a real return, not a budget stop
            raise SystemExit(f"gate_on={gate_on}: did not return (EIP {eip_after:#x})")
        if gate_after != gate_value:                  # the gate must be left as written
            raise SystemExit(f"gate_on={gate_on} arg={arg & 0xFFFFFFFF:#x}: gate dword "
                             f"{gate_after:#x} want {gate_value:#x}")
        if bytes(region) != got_region:               # the function writes nothing at all
            first = next(j for j in range(len(region)) if region[j] != got_region[j])
            raise SystemExit(
                f"gate_on={gate_on} arg={arg & 0xFFFFFFFF:#x}: slot region changed at +{first:#x} "
                f"got={got_region[first]:#x} want={region[first]:#x}")
        return eax

    def field_dump(gate_on, entries, arg):
        per_slot = ", ".join(f"{e.key:#x}/{e.v4 if e.v4 is None else format(e.v4, 'x')}/"
                             f"{e.rank if e.rank is None else format(e.rank, 'x')}" for e in entries)
        return f"gate_on={gate_on} arg={arg & 0xFFFFFFFF:#x} slots=[{per_slot}]"

    for number, (name, gate_on, entries, arg) in enumerate(cases):
        got = build_and_run(gate_on, entries, arg)
        want = model(entries, arg & 0xFFFFFFFF, gate_on, None)
        if got != want:
            raise SystemExit(f"case {number} {name}: got={got:#x} want={want:#x} "
                             f"{field_dump(gate_on, entries, arg)}")
    print(f"ok: {len(cases)} cases of FUN_004df9e6 via stub FUN_004df9d0 (sample_slot_lowest)")

    if args.mutation_check:
        for mutation in MUTATIONS:
            first_bad = None
            for number, (name, gate_on, entries, arg) in enumerate(cases):
                want = model(entries, arg & 0xFFFFFFFF, gate_on, mutation)
                got = build_and_run(gate_on, entries, arg)
                if got != want:
                    first_bad = (number, name, got, want, gate_on, entries, arg)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, name, got, want, gate_on, entries, arg = first_bad
            print(f"caught {mutation}: case {number} {name} got={got:#x} want={want:#x} "
                  f"{field_dump(gate_on, entries, arg)}")


if __name__ == "__main__":
    main()