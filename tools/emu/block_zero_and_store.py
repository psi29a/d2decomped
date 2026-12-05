# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00610610 (block_zero_and_store) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python block_zero_and_store.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00610610

FUN_00610610 is a leaf (XrefsTo found nothing, measured 2026-12-05) in the
stpl_* container region but takes no part in any traced list or hash code. It
receives an object pointer in ECX and one dword on the stack (ret 4): it zeroes
the five dwords at +0x4 through +0x14, stores the stack value at +0x18, and
returns the object pointer — EAX is never written after the first MOV. Nothing
else in the object's first 0x20 bytes is touched.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x610610

OBJ_SIZE = 0x20          # +0x0 untouched, five dwords cleared at +0x4..+0x14, arg stored at +0x18
CANARY = 0xDEADBEEF      # every dword before the call is this pattern


class CaseFailure(Exception):
    pass


def build_object(machine):
    """One object filled entirely with the canary dword."""
    obj = machine.alloc(OBJ_SIZE)
    for off in range(0, OBJ_SIZE, 4):
        machine.w32(obj + off, CANARY)
    return obj


def wanted_bytes(payload, clear_lo, clear_hi, store_at_0x18):
    """The expected 0x20-byte image: cleared range zeroed, +0x18 stored when
    asked, everything else canary."""
    out = bytearray(OBJ_SIZE)
    for off in range(0, OBJ_SIZE, 4):
        if clear_lo <= off < clear_hi:
            value = 0
        elif off == 0x18 and store_at_0x18:
            value = payload & 0xFFFFFFFF
        else:
            value = CANARY
        out[off:off + 4] = value.to_bytes(4, "little")
    return bytes(out)


def diff_cells(machine, obj, want):
    """Per-dword mismatch descriptions between memory and the wanted image."""
    got = machine.read(obj, OBJ_SIZE)
    if got == want:
        return []
    diffs = []
    for off in range(0, OBJ_SIZE, 4):
        g, w = machine.r32(obj + off), int.from_bytes(want[off:off + 4], "little")
        if g != w:
            diffs.append(f"+{off:#x} is {g:#x}, model says {w:#x}")
    return diffs


def check_case(machine, payload):
    """The real function against the disassembly's exact behaviour."""
    obj = build_object(machine)
    got_eax = machine.call(ADDR, payload, ecx=obj) & 0xFFFFFFFF

    want = wanted_bytes(payload, 0x4, 0x18, True)
    diffs = diff_cells(machine, obj, want)
    if got_eax != obj:
        diffs.append(f"eax {got_eax:#x}, object is {obj:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


# Fixed payloads span zero, one and the sign edge; the canary makes every write observable.
FIXED_PAYLOADS = [0, 1, -1, 0xFFFFFFFF, 0x7FFFFFFF, 0x80000000]

# Model defects; each must diverge from the real code on at least one fixed payload.
MUTATIONS = [
    ("arg_store_skipped", "the stack value is not stored at +0x18"),
    ("one_dword_kept", "the last cleared dword (+0x14) keeps its old value"),
    ("clear_overruns_to_zero", "the clear starts one dword earlier, at +0x0"),
]


def mutated_check(machine, name, payload):
    """One bent-expectation run; returns a mismatch description or None."""
    obj = build_object(machine)
    got_eax = machine.call(ADDR, payload, ecx=obj) & 0xFFFFFFFF

    if name == "arg_store_skipped":
        want = wanted_bytes(payload, 0x4, 0x18, False)     # +0x18 stays canary
    elif name == "one_dword_kept":
        want = wanted_bytes(payload, 0x4, 0x14, True)      # +0x14 never cleared
    else:                                                  # clear_overruns_to_zero
        want = wanted_bytes(payload, -4, 0x18, True)       # +0x0 cleared too

    diffs = diff_cells(machine, obj, want)
    if got_eax != obj:
        diffs.append(f"eax {got_eax:#x}, object is {obj:#x}")
    return None if not diffs else "; ".join(diffs)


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
    payloads = list(FIXED_PAYLOADS)
    while len(payloads) < args.count:
        payloads.append(rng.randrange(-(1 << 31), 1 << 31))

    for case_index, payload in enumerate(payloads):
        try:
            check_case(machine, payload)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(payloads)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, payload in enumerate(FIXED_PAYLOADS):
            if mutated_check(machine, name, payload) is not None:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()