# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064a7b0 (missile_set_data_20_pair) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_set_data_20_pair.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064a7b0

FUN_0064a7b0 is a leaf (XrefsTo found nothing, measured 2026-12-05). It takes
two stack pointers (ret 8): a record and a vector. When the record is not null,
its first dword is 3 and its data pointer at +0x14 is nonzero, it stores a
dword pair into the data block:

    vector given : data+0x20 = vec[0], data+0x24 = vec[3]   (the word at +0xc)
    vector null  : data+0x20 = 0,      data+0x24 = -1

Any guard failing writes nothing at all. Each scenario builds every block it
mentions with canary fills; the oracle compares the two output dwords against
values built before the call and checks that no other byte moved.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x64A7B0

MASK32 = 0xFFFFFFFF
DATA_FILL = 0xC7C7C7C7         # data block: an untouched slot stays recognisable


class CaseFailure(Exception):
    pass


def build(machine, type_value=3, data_ok=True, vec_words=None):
    """Record, data block and optional vector; returns the three pointers."""
    rec = machine.alloc(0x20)
    machine.mu.mem_write(rec, bytes(0x20))                     # zeroed body
    data_base = None
    if data_ok:
        data_base = machine.alloc(0x30)
        machine.mu.mem_write(data_base, bytes((DATA_FILL & 0xFF,) * (4 * 12)))
    record = machine.view("missile_record", rec)                # docs/research/re/structs.tsv
    record.type = type_value & MASK32                          # first dword: the type marker
    record.data = data_base or 0                               # data pointer slot
    vec = None
    if vec_words is not None:
        vec = machine.alloc(0x10)
        machine.mu.mem_write(vec, b"".join((v & MASK32).to_bytes(4, "little") for v in vec_words))
    return rec, data_base, vec


def check_normal(machine, rng_words):
    """Type 3 with a vector: both dwords must land from the vector."""
    want20, want24 = rng_words[0] & MASK32, rng_words[3] & MASK32
    rec, data_base, vec = build(machine, vec_words=rng_words)
    got20 = machine.r32(data_base + 0x20) & MASK32
    got24 = machine.r32(data_base + 0x24) & MASK32
    body_before = bytes(machine.read(data_base, 0x30))
    machine.call(ADDR, rec, vec)

    diffs = []
    if (machine.r32(data_base + 0x20) & MASK32) != want20:
        diffs.append(f"data+0x20 {got20:#x} -> now, model says {want20:#x}")
    if (machine.r32(data_base + 0x24) & MASK32) != want24:
        diffs.append(f"data+0x24 {got24:#x} -> now, model says {want24:#x}")
    after = bytearray(body_before)
    after[0x20:0x24] = want20.to_bytes(4, "little")
    after[0x24:0x28] = want24.to_bytes(4, "little")
    if bytes(machine.read(data_base, 0x30)) != bytes(after):
        diffs.append("the data block does not match the wanted image")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def check_vec_null(machine):
    """Vector argument null: the pair must default to 0 and -1."""
    rec, data_base, _ = build(machine)                    # no vector built; pass 0 below
    want20, want24 = 0, 0xFFFFFFFF
    body_before = bytes(machine.read(data_base, 0x30))
    machine.call(ADDR, rec, 0)

    diffs = []
    got20 = machine.r32(data_base + 0x20) & MASK32
    got24 = machine.r32(data_base + 0x24) & MASK32
    if got20 != want20:
        diffs.append(f"data+0x20 {got20:#x}, model says {want20:#x}")
    if got24 != want24:
        diffs.append(f"data+0x24 {got24:#x}, model says {want24:#x}")
    after = bytearray(body_before)
    after[0x20:0x28] = want20.to_bytes(4, "little") + want24.to_bytes(4, "little")
    if bytes(machine.read(data_base, 0x30)) != bytes(after):
        diffs.append("the data block does not match the wanted image")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def check_no_write(machine, p1, p2, blocks):
    """A scenario where a guard fails: call and verify every listed block."""
    snaps = {name: bytes(machine.read(block, size)) for name, (block, size) in blocks.items()}
    machine.call(ADDR, p1, p2 or 0)
    for name, (block, size) in blocks.items():
        if bytes(machine.read(block, size)) != snaps[name]:
            raise CaseFailure(f"the {name} block was modified")


def mutant_second_slot_untouched(machine):
    """Bent model: the second slot keeps its canary. Returns a mismatch or None."""
    rec, data_base, vec = build(machine, vec_words=[11, 22, 33, 44])
    machine.call(ADDR, rec, vec)
    got24 = machine.r32(data_base + 0x24) & MASK32
    if got24 == (DATA_FILL & MASK32):
        return None                                      # indistinguishable from the bend
    return f"bent model leaves +0x24 at {DATA_FILL:#x}, real wrote {got24:#x}"


def mutant_null_vec_defaults_swapped(machine):
    """Bent model: the null-vector defaults are -1 then 0 instead of 0 then -1."""
    rec, data_base, _ = build(machine)
    machine.call(ADDR, rec, 0)
    got20 = machine.r32(data_base + 0x20) & MASK32
    got24 = machine.r32(data_base + 0x24) & MASK32
    if (got20, got24) == (0xFFFFFFFF & MASK32, 0):       # what the bend expects
        return None
    return f"bent model gives (-1, 0), real gives ({got20:#x}, {got24:#x})"


def mutant_wrong_type_still_writes(machine):
    """Bent model: a wrong type marker still stores the vector pair."""
    rec, data_base, vec = build(machine, type_value=5, vec_words=[1, 2, 3, 4])
    machine.call(ADDR, rec, vec)
    got20 = machine.r32(data_base + 0x20) & MASK32
    if got20 == (1 & MASK32):                            # what the bend expects
        return None
    return f"bent model writes 1 at +0x20, real left {got20:#x}"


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

    # Guard sides first: nothing written when a guard fails.
    vec_only = machine.alloc(0x10)
    machine.mu.mem_write(vec_only, b"".join((v & MASK32).to_bytes(4, "little") for v in (9, 8, 7, 6)))
    check_no_write(machine, 0, vec_only, {"vec": (vec_only, 0x10)})       # null record
    rec5, data5, vec5 = build(machine, type_value=5, vec_words=[1, 2, 3, 4])
    check_no_write(machine, rec5, vec5, {"rec": (rec5, 0x20), "data": (data5, 0x30), "vec": (vec5, 0x10)})
    rec_n, _, _ = build(machine, data_ok=False, vec_words=[7, 8, 9, 10])   # data pointer null
    check_no_write(machine, rec_n, 0, {"rec": (rec_n, 0x20)})
    print("guards ok")

    check_vec_null(machine)                                # the null-vector default pair
    fixed_words = [[11, 22, 33, 44],
                   [-1, -2, -3, -4],
                   [0, 0x7FFFFFFF, 0, -0x80000000]]
    for words in fixed_words:
        check_normal(machine, words)                       # before the call, from inputs only
    print("fixed cases ok")

    cases = list(range(len(fixed_words)))
    while len(cases) < args.count:
        words = [rng.randrange(-(1 << 31), 1 << 31) for _ in range(4)]
        check_normal(machine, words)
        cases.append(len(cases))
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    mutants = (("second_slot_untouched", mutant_second_slot_untouched),
               ("null_vec_defaults_swapped", mutant_null_vec_defaults_swapped),
               ("wrong_type_still_writes", mutant_wrong_type_still_writes))
    uncaught = []
    for name, run in mutants:
        mismatch = run(machine)
        if mismatch is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught — {mismatch}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()