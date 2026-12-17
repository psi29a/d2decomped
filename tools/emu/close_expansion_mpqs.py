# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's expansion-MPQ close, FUN_004fad70.

Run: cd tools/emu; .venv/bin/python -u close_expansion_mpqs.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004fad70

Read from the disassembly (131 bytes, 0x4fad70..0x4fadf3, a plain RET) and
from mpq-archives.md, whose table names it CloseExpansionMpqs. The body keeps
the incoming ESI, zeroes it, then walks six archive-handle globals in the
order 0x7d5628, 0x7d5610, 0x7d5614, 0x7d5604, 0x7d5618, 0x7d562c: a nonzero
handle goes to the Storm close wrapper FUN_005173ac in ECX and the global is
then set to zero, a zero handle skips both. ESI comes back as it went in,
the registers the body does not touch stay, and EAX answers the last close
call, or the incoming EAX when no handle was nonzero. mpq-archives.md ties
the five game-data globals to game_data_archives_open and 0x7d5614 to the
expansion open; CloseAllMpqs (0x4fae00) closes the primaries and then calls
this function, and the cinematic wrappers (src-frontier.md) call it before
each video open. Run by tools/emu/close_expansion_mpqs.py
(--mutation-check), which hooks the close wrapper as a recorder, writes the
six globals per case, and reads the call list, the globals and the registers
back after the run. Re-check with
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4fad70 0x4fadf3.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x4FAD70
NAME = "close_expansion_mpqs"
CLOSE = 0x5173AC                                # FUN_005173ac, the Storm close wrapper
GLOBALS = (0x7D5628, 0x7D5610, 0x7D5614, 0x7D5604, 0x7D5618, 0x7D562C)
KEEP_EBX = 0x12345678                           # a register the run must keep
KEEP_ESI = 0x9ABCDEF0
KEEP_EDI = 0x51525354
KEEP_EBP = 0x77777777
KEEP_EDX = 0x66667777
MASK = 0xFFFFFFFF
CALL_LIMIT = 200000
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "order_reversed",
    "slot_5614_skipped",
    "last_slot_skipped",
    "first_nonnull_only",
    "null_check_missing",
    "zero_dropped",
    "zeroed_before_close",
    "handle_arg_truncated",
    "eax_is_zero",
    "eax_incoming_kept",
    "esi_not_restored",
    "ebx_not_restored",
    "edi_not_restored",
    "ebp_clobbered",
    "edx_not_kept",
    "ret_pops_wrong",
)


class CaseFailure(Exception):
    pass


class Case:
    """One call: the six globals' incoming handles, the incoming EAX, the close answer."""

    def __init__(self, machine, handles, eax_in=0, answer=1):
        self.handles = tuple(handles)
        self.eax_in = eax_in & MASK
        self.answer = answer & MASK

    def arm(self, machine):
        """Write the six archive-handle globals."""
        for address, handle in zip(GLOBALS, self.handles, strict=True):
            machine.w32(address, handle)


class World:
    """The rig: the close wrapper hooked, each call recorded with its handle and the globals."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(CLOSE, self.on_close, 0)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_close(self, machine):
        """FUN_005173ac(handle in ECX): the handle and the six globals at call time."""
        handle = machine.mu.reg_read(UC_X86_REG_ECX)
        snapshot = tuple(machine.r32(address) for address in GLOBALS)
        self.events.append((handle, snapshot))
        return self.case.answer


def simulate(case, claim=None):
    """What one call leaves: the close calls, the globals after and the EAX at the RET."""
    order = list(range(len(GLOBALS)))
    if claim == "order_reversed":
        order.reverse()
    if claim == "slot_5614_skipped":
        order.remove(2)
    if claim == "last_slot_skipped":
        order.pop()
    closed = []
    for index in order:
        if case.handles[index] or claim == "null_check_missing":
            closed.append(index)
            if claim == "first_nonnull_only":
                break
    events = []
    for position, index in enumerate(closed):
        handle = case.handles[index] & MASK
        if claim == "handle_arg_truncated":
            handle &= 0xFFFF
        snapshot = []
        for slot, value in enumerate(case.handles):
            done = slot in closed[:position]
            if claim == "zeroed_before_close":
                done = done or slot == index
            snapshot.append(0 if done else value & MASK)
        events.append((handle, tuple(snapshot)))
    after = tuple(0 if claim != "zero_dropped" else value & MASK
                  for value in case.handles)
    want_eax = case.eax_in
    if events:
        want_eax = case.answer
        if claim == "eax_is_zero":
            want_eax = 0
        elif claim == "eax_incoming_kept":
            want_eax = case.eax_in
    return events, after, want_eax


def show(events):
    return "[" + ", ".join("(h " + f"{handle:#x}" + ", snap "
                           + ",".join(f"{value & MASK:#x}" for value in snapshot) + ")"
                           for handle, snapshot in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_after, want_eax = simulate(case, claim)
    machine.call(FUNC, ecx=0, edx=KEEP_EDX, limit=CALL_LIMIT,
                 regs={"eax": case.eax_in, "ebx": KEEP_EBX, "esi": KEEP_ESI,
                       "edi": KEEP_EDI, "ebp": KEEP_EBP})
    mu = machine.mu
    diffs = []
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    for address, wanted in zip(GLOBALS, want_after, strict=True):
        got = machine.r32(address)
        if got != wanted:
            diffs.append(f"the global {address:#x} left at {got:#x}, "
                         f"the model wants {wanted:#x}")
    got = mu.reg_read(UC_X86_REG_EAX)
    if got != want_eax:
        diffs.append(f"EAX left at {got:#x}, the model wants {want_eax:#x}")
    for name, register, keep, bend in (
            ("EBX", UC_X86_REG_EBX, KEEP_EBX, "ebx_not_restored"),
            ("ESI", UC_X86_REG_ESI, KEEP_ESI, "esi_not_restored"),
            ("EDI", UC_X86_REG_EDI, KEEP_EDI, "edi_not_restored"),
            ("EDX", UC_X86_REG_EDX, KEEP_EDX, "edx_not_kept")):
        wanted = 0 if claim == bend else keep
        got = mu.reg_read(register)
        if got != wanted:
            diffs.append(f"{name} left at {got:#x}, the model wants {wanted:#x}")
    wanted = 0 if claim == "ebp_clobbered" else KEEP_EBP
    got = mu.reg_read(UC_X86_REG_EBP)
    if got != wanted:
        diffs.append(f"EBP left at {got:#x}, the model wants {wanted:#x}")
    want_esp = FINAL_ESP + 4 if claim == "ret_pops_wrong" else FINAL_ESP
    got = mu.reg_read(UC_X86_REG_ESP)
    if got != want_esp:
        diffs.append(f"ESP left at {got:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs[:6]))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, (0x11110001, 0x22220002, 0x33330003, 0x44440004,
                       0x55550005, 0x66660006),
             eax_in=0x77770007),                              # six handles, six closes
        Case(machine, (0, 0x0000AAAA, 0, 0x0000BBBB, 0, 0x0000CCCC),
             eax_in=0x21, answer=0x2A),                       # alternating null and set
        Case(machine, (0, 0, 0, 0, 0, 0),
             eax_in=0x33334444, answer=9),                    # six nulls, no call
        Case(machine, (0x55550000, 0, 0, 0, 0, 0), answer=3),  # the first slot only
        Case(machine, (0, 0, 0, 0, 0, 0x66660006), answer=7),  # the last slot only
        Case(machine, (0, 0, 0x77770000, 0, 0, 0), answer=5),  # the expansion slot only
        Case(machine, (1, 1, 1, 1, 1, 1), eax_in=0, answer=1),  # one small handle six times
        Case(machine, (0x0000ABCD,) * 6, eax_in=0x99998888, answer=0x12345678),
    ]


def random_cases(rng, machine, count):
    """Calls with random handle subsets, values, incoming EAX and answers."""
    cases = []
    for _ in range(count):
        handles = []
        for _ in range(len(GLOBALS)):
            handles.append(rng.randrange(1, 1 << 32) if rng.randrange(4) else 0)
        cases.append(Case(machine, handles, eax_in=rng.getrandbits(32),
                          answer=rng.randrange(1, 1 << 16)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return ("handles " + ",".join(f"{handle:#x}" for handle in case.handles)
            + f", eax_in {case.eax_in:#x}, answer {case.answer:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()