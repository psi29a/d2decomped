# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041d810 (storm_checksum_step) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python storm_checksum_step.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041d810

The Storm file checksum step, called by the disk-file checksum FUN_00415d50
(modes 1, then 2 per 0x1000-byte read, then 4), the sector reader FUN_00417040
and the request worker (storm-file.md). ECX = bytes, EDX = count, one stack word
the accumulator pointer (read and written only when non-null), one stack word the
mode byte (`ret 8`).

h starts at *acc when acc is non-null and at 0 otherwise. Bit 0 of the mode ORs
-1 into h (reseeds it to all ones). Bit 1 then walks the count bytes with

    idx = (byte ^ h) & 0xff
    h   = (h >> 8) ^ table[idx]          # table: 256 dwords at 0x708448

and bit 2 complements h (`h ^= 0xffffffff`, a bitwise NOT, not a negation).
The model below keeps that loop; the fixed and random cases
cover reseeds, plain feeds, finalize and null-accumulator calls.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41D810
TABLE = 0x708448                 # the hash step's 256-dword table, in game.exe data


class CaseFailure(Exception):
    pass


def run_model(case, table, bent=None):
    """The checksum this case must end with, from inputs only (bent=name bends it)."""
    h = case["seed"] if case["acc"] else 0
    mode = case["mode"]
    if mode & 1:
        h = {"reseed_to_zero": 0, "reseed_none": h}.get(bent, -1)
    count = case["count"] if (mode & 2) else 0      # the byte walk runs on bit 1 alone
    if bent == "process_one_less":
        count = max(count - 1, 0)
    for b in case["data"][:count]:
        h &= 0xFFFFFFFF                             # SHR is logical, Python >> is not
        idx = (b & 0xFF) if bent == "index_without_xor" else (b ^ h) & 0xFF
        shift = 4 if bent == "shift_by_four" else 8
        entry = table[(idx + 1) % 256] if bent == "table_off_by_one" else table[idx]
        h = ((h >> shift) ^ entry) & 0xFFFFFFFF
    if (mode & 4) and bent != "no_invert":
        h ^= 0xFFFFFFFF
    return h & 0xFFFFFFFF


# The real table, loaded once in main() into _TABLE so the model and the bent
# copies share it. Mutations bend h's path, never the table contents.
_TABLE = []


def load_table(machine):
    """The 256 dwords of the hash step's table, as the game holds them."""
    raw = machine.mu.mem_read(TABLE, 1024)
    return list(struct.unpack("<256I", bytes(raw)))


ACC = 0x2A100000                 # the accumulator word this test scripts in main()


def check_case(machine, case):
    want = run_model(case, _TABLE)
    machine.w32(ACC, case["seed"])                  # what a caller leaves in *acc (null: unused)
    machine.mu.mem_write(0x5A5A1000 + (case["index"] & 0xFFFF), b"\xdd\xdd\xdd\xdd")
    machine.call(ADDR, ACC if case["acc"] else 0, case["mode"], ecx=case["buf"], edx=case["count"])
    if case["acc"]:
        got = machine.r32(ACC)
        if got != want:
            raise CaseFailure(f"*acc holds {got:#010x}, the model says {want:#010x}")
    else:
        sentinel = machine.r32(0x5A5A1000 + (case["index"] & 0xFFFF))
        if sentinel != 0xDDDDDDDD:
            raise CaseFailure("a null-accumulator call wrote somewhere it must not")
        if machine.r32(ACC) != case["seed"]:
            raise CaseFailure("a null-accumulator call wrote through *acc")
        if bytes(machine.read(case["buf"], len(case["data"]))) != case["data"]:
            raise CaseFailure("a null-accumulator call changed the input bytes")


MUTATIONS = {
    "reseed_to_zero": "bit 0 seeds the hash with 0 instead of all ones",
    "reseed_none": "bit 0 leaves the incoming seed alone",
    "no_invert": "bit 2 does not complement h",
    "index_without_xor": "the table index is just the byte, without the running h",
    "shift_by_four": "the hash shifts right by 4 instead of 8",
    "table_off_by_one": "the table index runs one slot off",
    "process_one_less": "one byte fewer is fed into the hash",
}


# Fixed scenarios: reseed then feed then finalize (the FUN_00415d50 shape), a
# plain feed, a null-accumulator call, and count 0 modes.
FIXED_CASES = [
    {"acc": True, "seed": 0xDEADBEEF, "mode": 1, "count": 0, "data": b""},
    {"acc": True, "seed": 0, "mode": 7, "count": 8, "data": bytes(range(0x20, 0x28))},
    {"acc": False, "seed": 0, "mode": 6, "count": 12, "data": b"stormchecksumstep"},
    {"acc": True, "seed": 1, "mode": 2, "count": 3, "data": b"\x00\x01\x02"},
    {"acc": True, "seed": 5, "mode": 0, "count": 6, "data": b"abcdef"},
    {"acc": False, "seed": 0, "mode": 4, "count": 0, "data": b""},
]


def make_case(rng, index):
    n = rng.randrange(0, 24)
    data = bytes(rng.randrange(256) for _ in range(n + rng.randrange(0, 9)))
    mode = rng.choice((0, 1, 2, 3, 4, 5, 6, 7))
    if rng.randrange(2):
        return {"acc": True, "seed": rng.randrange(0, 0x100000000), "mode": mode,
                "count": min(n, len(data)), "data": data, "index": index}
    return {"acc": False, "seed": 0, "mode": mode, "count": min(n, len(data)),
            "data": data, "index": index}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261213)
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
    _TABLE.clear()
    _TABLE.extend(load_table(machine))

    rng = random.Random(args.seed)
    cases = [dict(fixed, index=i) for i, fixed in enumerate(FIXED_CASES)]
    while len(cases) < args.count:
        made = make_case(rng, len(cases))
        cases.append(made)
    for index, case in enumerate(cases):            # one private data page per case
        case["buf"] = 0x2B100000 + index * 0x1000
        machine.mu.mem_write(case["buf"], case["data"])

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except CaseFailure as e:
            raise SystemExit(f"case {index}: FAIL: {e}") from None
    print(f"ok: {len(cases)} calls of FUN_0041d810")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases):
            bent = run_model(case, _TABLE, bent=name)
            machine.w32(ACC, case["seed"])
            machine.call(ADDR, ACC if case["acc"] else 0, case["mode"], ecx=case["buf"], edx=case["count"])
            got = machine.r32(ACC) if case["acc"] else None
            if got != bent:
                caught_at = f"case {index} ({reason}): *acc holds {got:#010x}, the bent model says {bent:#010x}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()