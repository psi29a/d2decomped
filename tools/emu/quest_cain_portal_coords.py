# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00594360 (quest_cain_portal_coords) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_cain_portal_coords.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00594360

FUN_00594360 takes one stack argument (the out pointer at [EBP+8], `ret 4`) and
inherits the game context in ECX from its caller, the Cain AI think FUN_005e7130.
It asks FUN_00543640 for internal quest record 4 — the Tristram Cain rescue;
quest_cain_spot.py uses the same record for the spot note, and quests-act1.md's
walk table describes this function as "returns the coords while +0x96 and !+0x92".
The record must be non-null, its byte +9 (intro) nonzero, and the data block at
record +0x18 must have byte +0x96 ("camp-side Cain portal exists") set and byte
+0x92 ("Cain done walking") clear; then the portal x/y dwords at data +0xa8/+0xac
go to [out]/[out+4] and the answer is 1. Any other case answers 0 with the out
buffer untouched. Six planted defects — dropped record gate, intro byte ignored,
camp-portal flag inverted, done-walking flag ignored, x/y swapped and success
answering 0 — each diverge on a fixed case. Checks game.exe only; d2d has no
Cain counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x594360
GETTER = 0x543640
MUTATIONS = ("record_gate_dropped", "intro_byte_ignored", "camp_flag_inverted",
             "done_flag_ignored", "coords_swapped", "success_returns_zero")
MASK32 = 0xFFFFFFFF
GAME_CTX = 0xDEADBEEF          # the inherited ECX the function must pass on
SENT32 = 0xA5A5A5A5            # what the out buffer holds before the call
EBX_IN, ESI_IN, EDI_IN = 0x0BADC0DE, 0xF1F2F3F4, 0xFEEDFACE
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000

mutation = None


class CaseFailure(Exception):
    pass


def passes(case):
    """Whether the record's flags let the coords through, per the model."""
    if not case["has_record"] and mutation != "record_gate_dropped":
        return False
    if case["intro"] == 0 and mutation != "intro_byte_ignored":
        return False
    camp_portal = case["b96"] != 0 if mutation != "camp_flag_inverted" else case["b96"] == 0
    done_walking = case["b92"] != 0 and mutation != "done_flag_ignored"
    return camp_portal and not done_walking


def expected(case):
    """The answer and the out pair the model predicts for one case."""
    if not passes(case):
        return 0, SENT32, SENT32
    x, y = case["x"], case["y"]
    if mutation == "coords_swapped":
        x, y = y, x
    return (0 if mutation == "success_returns_zero" else 1), x & MASK32, y & MASK32


def fixed_cases():
    """One case per gate combination; the scripted coordinates vary by case index."""
    cases = []
    i = 0
    for has_record in (True, False):
        for intro in (0, 1):
            for b96 in (0, 1):
                for b92 in (0, 1):
                    cases.append({"has_record": has_record, "intro": intro,
                                  "b96": b96, "b92": b92,
                                  "x": (0x11223344 + 0x101 * i) & MASK32,
                                  "y": (0x778899AA - 0x101 * i) & MASK32})
                    i += 1
    return cases


def random_case(rnd):
    """A case with random flag bytes and coordinates."""
    return {"has_record": True, "intro": rnd.randrange(256), "b96": rnd.randrange(256),
            "b92": rnd.randrange(256), "x": rnd.getrandbits(32), "y": rnd.getrandbits(32)}


def script(machine, state, case):
    """Write one case's fields into the record, data block and out buffer."""
    state["has_record"] = case["has_record"]
    machine.w32(state["rec"] + 0x18, state["data"] if case["has_record"] else 0)
    machine.mu.mem_write(state["rec"] + 9, bytes([case["intro"]]))
    machine.mu.mem_write(state["data"] + 0x92, bytes([case["b92"]]))
    machine.mu.mem_write(state["data"] + 0x96, bytes([case["b96"]]))
    machine.w32(state["data"] + 0xA8, case["x"])
    machine.w32(state["data"] + 0xAC, case["y"])
    machine.mu.mem_write(state["out"], bytes([SENT32 & 0xFF]) * 8)


def check_one(machine, state, case):
    """Run one case and compare the game with the model; raises on a mismatch."""
    script(machine, state, case)
    state["log"].clear()
    got = machine.call(FUNC, state["out"], ecx=GAME_CTX, limit=2000,
                       regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN}) & MASK32
    answer, out0, out1 = expected(case)
    seen = (got, machine.r32(state["out"]), machine.r32(state["out"] + 4))
    if seen != (answer, out0, out1):
        raise CaseFailure(f"case {case!r}: game.exe {seen}, model {(answer, out0, out1)}")
    if state["log"] != [(GAME_CTX, 4)]:
        raise CaseFailure(f"case {case!r}: getter calls {state['log']}, expected [(0x{GAME_CTX:08x}, 4)]")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}, expected {STACK_BASE:#x}")
    for register, sent in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN), (UC_X86_REG_EDI, EDI_IN)):
        actual = machine.mu.reg_read(register)
        if actual != sent:
            raise CaseFailure(f"case {case!r}: callee-saved register left at {actual:#x}, sentinel was {sent:#x}")


def check(machine, count):
    """Run the fixed cases and random padding up to count; returns the case count."""
    state = {"rec": machine.alloc(0x40), "data": machine.alloc(0xC0), "out": machine.alloc(8), "log": []}
    machine.mu.mem_write(state["data"], b"\x5A\xF0\x0D\xC3" * 0x30)

    def lookup(_emu):
        """The scripted quest-4 record; logs the ECX/EDX pair of each call."""
        state["log"].append((machine.mu.reg_read(UC_X86_REG_ECX), machine.mu.reg_read(UC_X86_REG_EDX)))
        return state["rec"] if state["has_record"] else 0

    machine.hook(GETTER, lookup, 0)
    state["has_record"] = True
    rnd = random.Random(20261217)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rnd))
    for entry in cases:
        check_one(machine, state, entry)
    return len(cases)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_cases()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_00594360 quest_cain_portal_coords")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()