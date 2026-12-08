# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0061bb60 (stamp_on_arg_78) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python stamp_on_arg_78.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0061bb60

FUN_0061bb60 is a leaf (XrefsTo found nothing, measured 2026-12-05) in the
room/light/env neighbourhood of 0x61bxxx with no traced user and no documentation
of what its marker means. It receives an object pointer in EAX and one dword on
the stack (ret 4): when that value is exactly 0x78 it writes the bytes f5, f0, ff
to +0x18, +0x19 and +0x1a of the object; for any other argument it touches nothing.
EAX passes through untouched, so the call returns the object pointer.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x61BB60

OBJ_SIZE = 0x1C           # +0x18..+0x1a are the only writable cells
TRIGGER = 0x78
MARKER = (0xF5, 0xF0, 0xFF)


class CaseFailure(Exception):
    pass


def build_object(machine):
    """One object whose every byte is a canary pattern."""
    obj = machine.alloc(OBJ_SIZE)
    machine.mu.mem_write(obj, bytes([(i * 7 + 3) & 0xFF for i in range(OBJ_SIZE)]))
    return obj


def wanted_image(stamped):
    """The expected byte image: the marker when stamped, canaries otherwise."""
    out = bytearray(OBJ_SIZE)
    for i in range(OBJ_SIZE):
        out[i] = (i * 7 + 3) & 0xFF
    if stamped:
        for off, value in zip((0x18, 0x19, 0x1A), MARKER, strict=True):
            out[off] = value
    return bytes(out)


def check_case(machine, arg, stamped):
    """Call once and compare the whole object plus EAX."""
    obj = build_object(machine)
    got_eax = machine.call(ADDR, arg, regs={"EAX": obj}) & 0xFFFFFFFF

    diffs = []
    if machine.read(obj, OBJ_SIZE) != wanted_image(stamped):
        for i in range(OBJ_SIZE):
            g, w = int.from_bytes(machine.read(obj + i, 1), "little"), wanted_image(stamped)[i]
            if g != w:
                diffs.append(f"+{i:#x} is {g:#x}, model says {w:#x}")
    if got_eax != obj:
        diffs.append(f"eax {got_eax:#x}, object is {obj:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


# Fixed scenarios: the one triggering value, both neighbours of it and other values.
FIXED_ARGS = [(TRIGGER, True), (0x77, False), (0x79, False), (0x00, False), (0xFFFF, False)]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("any_arg_stamps", "the marker is written for every argument"),
    ("marker_byte_bent", "the first marker byte is 0xf6 instead of 0xf5"),
    ("stamp_starts_one_higher", "the marker lands at +0x19..+0x1b"),
]


def mutated_check(machine, name, arg):
    """One bent-expectation run; returns a mismatch description or None."""
    obj = build_object(machine)
    got_eax = machine.call(ADDR, arg, regs={"EAX": obj}) & 0xFFFFFFFF

    if name == "any_arg_stamps":
        want = wanted_image(True)                     # stamped regardless of the argument
    elif name == "marker_byte_bent":
        want = bytearray(wanted_image(arg == TRIGGER))
        if arg == TRIGGER:
            want[0x18] = 0xF6                         # first marker byte wrong
        want = bytes(want)
    else:                                             # stamp_starts_one_higher
        base = bytearray(OBJ_SIZE)
        for i in range(OBJ_SIZE):
            base[i] = (i * 7 + 3) & 0xFF
        if arg == TRIGGER:
            for off, value in zip((0x19, 0x1A, 0x1B), MARKER, strict=True):
                base[off] = value
        want = bytes(base)

    diffs = []
    if machine.read(obj, OBJ_SIZE) != want:
        for i in range(OBJ_SIZE):
            g, w = int.from_bytes(machine.read(obj + i, 1), "little"), want[i]
            if g != w:
                diffs.append(f"+{i:#x} {g:#x} vs bent {w:#x}")
    if got_eax != obj:
        diffs.append(f"eax {got_eax:#x} vs object {obj:#x}")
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
    cases = list(FIXED_ARGS)
    while len(cases) < args.count:
        value = rng.randrange(0, 1 << 32)
        cases.append((value, value == TRIGGER))

    for case_index, (arg, stamped) in enumerate(cases):
        try:
            check_case(machine, arg, stamped)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (arg, _) in enumerate(FIXED_ARGS):
            if mutated_check(machine, name, arg) is not None:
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