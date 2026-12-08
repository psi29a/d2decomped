# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041d330 (head-field forwarder to sbig_delete) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sbig_delete_head.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041d330

FUN_0041d330 is a nine-byte thunk: MOV EAX,[ECX] / PUSH EAX / CALL FUN_00424e40 / RET.
It hands the dword at offset 0 of the object in ECX to sbig_delete (already named; it runs
FUN_00421d80 on a non-null pointer before freeing) and passes the callee's EAX back through.
The four xrefs are MSVC exception-cleanup fragments around 0x6c9ef0 that load a local object
pointer into ECX, so the callers treat offset 0 as an SBig-managed member; no other in-image
entry point exists. The oracle hooks sbig_delete to record the pointer it receives instead of
letting the real free run, then compares against a one-line model.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41D330
SBIG_DELETE = 0x424E40       # sbig_delete (names.tsv): ret $4, frees its argument when non-null

STUB_RET = 0x12345678        # value the hooked callee returns; the thunk passes it through


class CaseFailure(Exception):
    pass


def model(passed_from, mode=None):
    """The observable contract: the pointer forwarded to sbig_delete. `mode` plants a bug."""
    if mode == "pass_object":                 # mutant that forwards ECX itself
        return passed_from["obj"]
    field = 4 if mode == "offset_four" else 0  # mutant that reads one dword later
    return passed_from["fields"][field]


def check(machine, seen, obj_addr, fields, mode=None):
    for off, value in enumerate(fields):
        machine.w32(obj_addr + off * 4, value & 0xFFFFFFFF)

    seen.clear()
    got_eax = machine.call(ADDR, regs={"ECX": obj_addr})

    want_passed = model({"obj": obj_addr, "fields": fields}, mode)
    problems = []
    if len(seen) != 1:
        problems.append(f"forwarded {len(seen)} call(s), expected exactly 1")
    elif seen[0] != (want_passed & 0xFFFFFFFF):
        problems.append(f"sbig_delete got {seen[0]:#x}, expected {want_passed:#x}")
    if got_eax != STUB_RET:
        problems.append(f"eax {got_eax:#x} != stub ret {STUB_RET:#x}")
    if problems:
        raise CaseFailure("obj fields [" + ", ".join(f"{v & 0xFFFFFFFF:#x}" for v in fields)
                          + "]: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261208)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    seen = []

    def delete_stub(e):                       # sbig_delete: record the pointer, return a marker
        seen.append(e.arg(0))
        return STUB_RET

    machine.hook(SBIG_DELETE, delete_stub, 1)

    fixed = [
        (0x11111111, 0x22222222, 0x33333333), # distinguishable fields: offset errors show
        (0, 0xABCD1234, 0),                   # null head still forwarded verbatim
        (0x80000000, 1, 2),                   # high-bit pointer survives the forward
        (0xFFFFFFFF, 0xFFFFFFFE, 0),          # near-null and all-ones neighbours
    ]

    def run_fixed(fields, mode=None):
        obj = machine.alloc(16)
        check(machine, seen, obj, fields, mode)

    for fields in fixed:
        run_fixed(list(fields))

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        fields = [rng.randrange(0, 2 ** 32) for _ in range(3)]
        if rng.random() < 0.25:
            fields[0] = 0                     # bias toward the null-head path
        run_fixed(fields)
    print("all scenarios ok")

    if args.mutation_check:
        mutants = [
            ("reads offset 4 instead of offset 0", "offset_four",
             (0x11111111, 0x22222222, 0, 0, 0x44444444)),
            ("forwards the object pointer itself", "pass_object", (0x11111111, 0, 0)),
        ]
        for name, mode, fields in mutants:
            try:
                run_fixed(list(fields), mode=mode)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught on {[hex(f) for f in fields]}")
        print("mutants ok")


if __name__ == "__main__":
    main()