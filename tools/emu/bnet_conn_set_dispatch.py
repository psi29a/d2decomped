# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006bc010 (bnet_conn_set_dispatch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bnet_conn_set_dispatch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006bc010

FUN_006bc010 is a cdecl setter that stores two dwords on a Battle.net connection
object (measured 2026-12-05). Given an object pointer it writes the first argument
to +0x168 and the second to +0x16c, but only when the object pointer is nonzero; a
null object is skipped without touching memory. Its sole caller FUN_0044a070 installs
the startup dispatch table (DAT_0044b1c0) at +0x168 with 0 at +0x16c on the "clt->mcp"
connection it builds via FUN_006bc6a0. The oracle fills a canary object and checks both
fields land, that the neighbours stay untouched, and that a null object writes nothing.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6BC010

MASK32 = 0xFFFFFFFF
PAD = 32
CANARY = 0xCDCDCDCD          # every un-written dword in the object reads back as this
OFF_A = 0x168               # first field (the dispatch/handler pointer)
OFF_B = 0x16C               # second field


class CaseFailure(Exception):
    pass


def alloc_obj(machine):
    """A canary-filled block; the object pointer lands PAD in so +0x16c stays inside."""
    block = machine.alloc(0x200)
    machine.mu.mem_write(block, b"\xcd" * 0x200)
    return block + PAD


def set_fields(machine, obj, v2, v3):
    machine.call(ADDR, obj & MASK32, v2 & MASK32, v3 & MASK32)


def check_case(machine, obj, v2, v3):
    """A nonzero object receives both dwords; a null one writes nothing."""
    set_fields(machine, obj, v2, v3)
    if obj == 0:
        return                                       # the guard skipped every write; nothing to read back
    got_a = machine.r32(obj + OFF_A) & MASK32
    got_b = machine.r32(obj + OFF_B) & MASK32
    want_a, want_b = v2 & MASK32, v3 & MASK32
    if got_a != want_a or got_b != want_b:
        raise CaseFailure(f"obj {obj:#x}: real [+{OFF_A:x}]={got_a:#x} [+{OFF_B:x}]={got_b:#x}, "
                          f"model wants {want_a:#x}/{want_b:#x}")
    for nb in (OFF_A - 4, OFF_B + 4):                # the dwords around the pair stay as the canary left them
        if machine.r32(obj + nb) & MASK32 != CANARY:
            raise CaseFailure(f"obj {obj:#x}: neighbour +{nb:x} clobbered")


def mutated_check(machine, obj, v2, v3, mutant):
    """One bent expectation of the two fields; a note when the real call disagrees (mutant caught)."""
    set_fields(machine, obj, v2, v3)
    got = {OFF_A: machine.r32(obj + OFF_A), OFF_B: machine.r32(obj + OFF_B)}
    if mutant == "swap_fields":                       # the two dwords would trade places
        want = {OFF_A: v3 & MASK32, OFF_B: v2 & MASK32}
    elif mutant == "second_field_skipped":            # only +0x168 would be written; +0x16c left as canary
        want = {OFF_A: v2 & MASK32, OFF_B: CANARY}
    elif mutant == "fields_shifted_plus_four":        # the pair would land 4 bytes later (+0x16c/+0x170)
        want = {OFF_A: CANARY, OFF_B: v2 & MASK32}
    else:
        raise ValueError(mutant)
    if got != want:
        return (f"real [+{OFF_A:x}]={got[OFF_A]:#x} [+{OFF_B:x}]={got[OFF_B]:#x}, "
                f"bent wants [+{OFF_A:x}]={want[OFF_A]:#x} [+{OFF_B:x}]={want[OFF_B]:#x}")
    return None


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

    obj = alloc_obj(machine)
    check_case(machine, obj, 0x11223344, 0x55667788)  # both fields land on a fresh canary object
    set_fields(machine, obj, 0xAAAABBBB, 0xCCCCDDDD)  # a second call overwrites the same two dwords
    check_case(machine, obj, 0xAAAABBBB, 0xCCCCDDDD)
    check_case(machine, 0, 0x12345678, 0x9ABCDEF0)    # null object: the guard skips every write

    rng = random.Random(args.seed)                    # fresh objects and random field values
    for _ in range(args.count):
        o = alloc_obj(machine)
        check_case(machine, o, rng.getrandbits(32), rng.getrandbits(32))
    print("all scenarios ok")

    if args.mutation_check:
        o = alloc_obj(machine)                         # re-arm a canary object for the mutants
        v2, v3 = 0x11223344, 0x55667788                # distinct so swap/shift are visible
        cases = [                                       # each mutant needs fields its bend changes
            ("swap_fields", o),                         # real [+0x168]=v2, bent wants v3
            ("second_field_skipped", o),                 # real [+0x16c]=v3, bent wants canary
            ("fields_shifted_plus_four", o),             # real [+0x168]=v2, bent wants canary there
        ]
        for name, obj in cases:
            machine.mu.mem_write(obj, b"\xcd" * 0x200)  # reset to canary before each mutant run
            note = mutated_check(machine, obj, v2, v3, name)
            if not note:
                raise CaseFailure(f"mutant {name} was not caught")
            print(f"mutant {name}: caught — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()