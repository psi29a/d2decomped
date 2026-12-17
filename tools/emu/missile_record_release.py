# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004cd170 (missile_record_release) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_record_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004cd170

FUN_004cd170 releases a type-3 client record. ECX the record, plain RET, no stack
arguments. The body pushes the record through four releases in order: misstream_free
(FUN_00663d90), missile_data_free (FUN_0064a150), motion_free (FUN_004da080) and,
fastcall in ECX, gfx_record_free (FUN_0046ec10). When the client act pointer
DAT_0x7a0634 is non-zero it runs two more with the record: FUN_00649f50 (which
lifts the path stamp through FUN_00649560 when the record has a path) and
FUN_0064c370 (asserts non-null, then calls unit_roomtype FUN_00620bb0). Then it
calls the Path.cpp pool wrapper FUN_00648460(0, [rec+0x2c]) — the file tag string
at 0x6eb534 is ".\\PATH\\Path.cpp" — sets [rec+0x2c] to 0 and returns whatever the
pool wrapper answered. The caller is the type-3 arm of the record disposal
dispatcher FUN_00465870 (call at 0x465958, jump table at 0x4659a4; missiles.md
"Shared creation and data helpers").

Each callee is hooked, so this test supplies the values, and the act pointer is
written directly. Observations are the returned EAX, the ordered hook log with
each argument, the +0x2c word after the call, and the registers after the return
(EBX/ESI/EDI kept, ECX left on the record, EDX zero). Fixed cases walk the gate
on and off with and without a path, a gate value other than 1 and a junk path
pointer; each planted defect diverges on at least one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4CD170
MISSTREAM_FREE = 0x663D90     # misstream_free(rec): one stack arg
MISSILE_DATA_FREE = 0x64A150  # missile_data_free(rec): one stack arg
MOTION_FREE = 0x4DA080        # motion_free(rec): one stack arg, frees the gfx +0x30
GFX_RECORD_FREE = 0x46EC10    # gfx_record_free(ECX rec): fastcall, no stack arg
STAMP_LIFT = 0x649F50         # FUN_00649f50(rec): path stamp lift via FUN_00649560
ROOMTYPE_CALL = 0x64C370      # FUN_0064c370(rec): assert then unit_roomtype (FUN_00620bb0)
PATH_FREE = 0x648460          # Path.cpp pool wrapper: (0, [rec+0x2c]), ret 0x8
ACT_POINTER = 0x7A0634        # DAT_007a0634: the client act pointer, the gate
PATH_FIELD = 0x2C
PATH_FREE_RET = 0x50415448    # what the hooked pool wrapper answers ("PATH")
LIMIT = 1000
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
JUNK_PATH = 0xDEADBEEF


class CaseFailure(Exception):
    pass


class Rig:
    """Runs one scripted case against the hooked callees."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(MISSTREAM_FREE, lambda e: self.push_one("misstream", e), 1)
        machine.hook(MISSILE_DATA_FREE, lambda e: self.push_one("missile_data", e), 1)
        machine.hook(MOTION_FREE, lambda e: self.push_one("motion", e), 1)
        machine.hook(GFX_RECORD_FREE, self.on_gfx, 0)
        machine.hook(STAMP_LIFT, lambda e: self.push_one("stamp_lift", e), 1)
        machine.hook(ROOMTYPE_CALL, lambda e: self.push_one("roomtype", e), 1)
        machine.hook(PATH_FREE, self.on_path_free, 2)

    def push_one(self, name, e):
        self.log.append((name, e.arg(0) & 0xFFFFFFFF))
        return 0

    def on_gfx(self, e):
        self.log.append(("gfx", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return 0

    def on_path_free(self, e):
        self.log.append(("path_free", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF))
        return PATH_FREE_RET


def build(machine, spec):
    """Script one case: a record with a path word and the act-pointer gate."""
    rec = machine.alloc(0x60)
    path = 0
    if spec["path"] is True:
        path = machine.alloc(0x20)
    elif spec["path"]:
        path = spec["path"] & 0xFFFFFFFF
    machine.w32(rec + PATH_FIELD, path)
    machine.w32(ACT_POINTER, spec["gate"] & 0xFFFFFFFF)
    return {"rec": rec, "path": path, "gate": spec["gate"] & 0xFFFFFFFF}


def predict(case, mutation):
    """What a model of this function produces for one case; `mutation` bends the logic and must
    diverge on some fixed case."""
    gate_on = case["gate"] != 0
    if mutation == "gate_ignored":
        gate_on = True
    elif mutation == "gate_inverted":
        gate_on = not gate_on
    log = [("misstream", case["rec"]), ("missile_data", case["rec"]),
           ("motion", case["rec"]), ("gfx", case["rec"])]
    if mutation == "misstream_dropped":
        log = log[1:]
    if gate_on:
        pair = [("stamp_lift", case["rec"]), ("roomtype", case["rec"])]
        if mutation == "pair_order_swapped":
            pair.reverse()
        log += pair
    free = ("path_free", 0, case["path"])
    if mutation == "free_args_swapped":
        free = ("path_free", case["path"], 0)
    if not (mutation == "path_free_skipped_when_null" and case["path"] == 0):
        log.append(free)
    cleared = case["path"] if mutation == "pointer_not_cleared" else 0
    eax = case["path"] if mutation == "eax_from_path_word" else PATH_FREE_RET
    return (eax, log, cleared)


def check(rig, case, mutation=None):
    want = predict(case, mutation)
    machine = rig.machine
    rig.log = []
    eax = machine.call(ADDR, ecx=case["rec"], limit=LIMIT,
                       regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    got = (eax & 0xFFFFFFFF, list(rig.log), machine.r32(case["rec"] + PATH_FIELD))
    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base:
        diffs.append(f"stack pointer after return: got {machine.mu.reg_read(UC_X86_REG_ESP):#010x}, want {base:#010x}")
    if got[0] != want[0]:
        diffs.append(f"eax: got {got[0]:#010x}, model says {want[0]:#010x}")
    if got[1] != want[1]:
        diffs.append(f"calls: got {got[1]}, model says {want[1]}")
    if got[2] != want[2]:
        diffs.append(f"[rec+{PATH_FIELD:#x}]: got {got[2]:#010x}, model says {want[2]:#010x}")
    for register, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP),
                           (UC_X86_REG_EDI, EDI_KEEP), (UC_X86_REG_ECX, case["rec"]),
                           (UC_X86_REG_EDX, 0)):
        after = machine.mu.reg_read(register) & 0xFFFFFFFF
        if after != keep:
            diffs.append(f"register {register:#x}: got {after:#010x}, expected {keep:#010x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: the gate on and off, with and without a path, a gate value other than 1,
# a junk path pointer and the gate at its widest value.
FIXED_CASES = [
    {"gate": 1, "path": True},
    {"gate": 0, "path": True},
    {"gate": 1, "path": False},
    {"gate": 0, "path": False},
    {"gate": 2, "path": True},
    {"gate": 0, "path": JUNK_PATH},
    {"gate": 0xFFFFFFFF, "path": False},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("gate_ignored", "the act pair runs with the act pointer clear"),
    ("gate_inverted", "the act pair runs only with the act pointer clear"),
    ("pair_order_swapped", "roomtype runs before the stamp lift"),
    ("misstream_dropped", "the stream free is skipped"),
    ("path_free_skipped_when_null", "a null +0x2c skips the pool free"),
    ("free_args_swapped", "the pool free gets the path first and 0 second"),
    ("pointer_not_cleared", "the +0x2c word keeps the path pointer"),
    ("eax_from_path_word", "the return is the old +0x2c word, not the pool free's answer"),
]


def random_case(rng):
    path = False
    roll = rng.random()
    if roll < 0.7:
        path = True
    elif roll < 0.85:
        path = rng.randrange(1, 0x1_0000_0000)
    return {"gate": rng.choice((0, 1, 2, 0xFFFFFFFF, rng.randrange(0, 0x1_0000_0000))),
            "path": path}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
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
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    rig = Rig(machine)
    for case_index, spec in enumerate(cases):
        case = build(machine, spec)
        try:
            check(rig, case)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            case = build(machine, spec)
            try:
                check(rig, case, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()
