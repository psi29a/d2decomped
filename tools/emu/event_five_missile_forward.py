#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005a43b0: forward event 5 ("it makes a missile") to the hook runner.

    cd tools/emu && .venv/bin/python event_five_missile_forward.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x5a43b0 0x5a43d8`, re-run 2026-12-17) is: ECX and
a pointer in EDX, one stack word x above the return address, `ret 4`. Three
tests gate the call: EDX non-zero, its first dword exactly 1, and x non-zero.
Only when the three hold does it forward — push EBX (the incoming EBX, saved
under the words below), push 5 (the event), push x, push ECX, then `MOV EBX,EDX`
loads the flag-word pointer into EBX for the runner (monsters.md: "run by
FUN_005a4270 ... with the monster's flag 8 passed along"; the name is not in
names.tsv yet), call `FUN_005a4270` at 0x5a4270 (the three words it pops are
ECX, x and 5; its `ret 0xc` leaves the saved EBX word under them for the POP
below — the same four pushes `object_blast_3` at 0x5a4390 does unconditionally
with event 3, and the twin at 0x5a43a0 with event 4), pop EBX back. EAX carries the
runner's answer out on a forwarded call; on the skipped paths nothing touches
EAX and the incoming EBX survives either way. Its one caller is FUN_0059fa30
(0x59feac, XrefsTo 2026-12-17), the monsters.md mode-5 row "it makes a missile"
(monsters.md:484). Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x5a43b0 0x5a43d8 /tmp/d.txt

# gaps-runs: 005a43b0
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "null_edx_test_dropped",
    "word_one_test_dropped",
    "x_null_test_dropped",
    "event_wrong",
    "first_arg_swapped",
    "second_arg_wrong",
    "ebx_save_dropped",
    "ret_word_wrong",
)

FUNC = 0x5A43B0
NAME = "event_five_missile_forward"
HOOK_RUNNER = 0x5A4270                               # FUN_005a4270, ret 0xc, the object in EBX
EVENT = 5                                            # the event this forwarder sends
WORD_SIZE = 8                                        # the flag word block; the rest is slack
ENTRY_FLAGS = (1, 2, 0)                              # what the first dword of EDX can hold
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 23 + 5) & 0xFF) for i in range(size))


SENTINEL = pattern(4)


def simulate(case, claim=None):
    """Whether the forwarder calls and with which three words."""
    events = []
    gated = case.edx != 0 and case.edx_word == 1 and case.x != 0
    if claim == "null_edx_test_dropped":
        gated = case.x != 0 and (case.edx == 0 or case.edx_word == 1)
    if claim == "word_one_test_dropped":
        gated = case.edx != 0 and case.x != 0
    if claim == "x_null_test_dropped":
        gated = case.edx != 0 and case.edx_word == 1
    if not gated:
        return events
    first, second = case.ecx_value, case.x
    if claim == "first_arg_swapped":
        first, second = case.x, case.ecx_value
    if claim == "second_arg_wrong":
        second = 0
    event = 4 if claim == "event_wrong" else EVENT
    events.append((first, second, event))
    return events


def entry_stack():
    """The ESP machine.call starts FUN_005a43b0 at (before its return word)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class World:
    """The rig: the hook runner, hooked with a distinct random answer per case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(HOOK_RUNNER, self.on_runner, 3)     # ret 0xc: the callee pops three

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_runner(self, machine):
        self.events.append((machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.case.answer


def show(events):
    return "[" + ", ".join("(" + ", ".join([f"{v & 0xFFFFFFFF:#x}" for v in event]) + ")"
                           for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, case.x, ecx=case.ecx_value, edx=case.edx,
                          limit=CALL_LIMIT, regs={"EBX": case.ebx_value})
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    # On a forwarded call EAX carries the runner's answer out; on a skipped
    # path nothing touches EAX, and machine.call clears it on entry.
    want_answer = case.answer if want_events else 0
    if answer != want_answer & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x} "
                     f"(the runner's answer carried through, or 0 when no call happens)")
    got_ebx = mu.reg_read(UC_X86_REG_EBX)
    want_ebx = 0 if claim == "ebx_save_dropped" else case.ebx_value
    if got_ebx != want_ebx & 0xFFFFFFFF:
        diffs.append(f"EBX left at {got_ebx:#x}, the model wants {want_ebx & 0xFFFFFFFF:#x} "
                     f"(the saved object must come back)")
    for name, register in (("EBP", UC_X86_REG_EBP), ("ESI", UC_X86_REG_ESI)):
        got = mu.reg_read(register)
        if got:
            diffs.append(f"{name} left at {got:#x}, the model wants 0x0")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    got_flag = machine.read(case.edx, 4) if case.edx else b""
    if got_flag and got_flag != case.edx_word.to_bytes(4, "little"):
        diffs.append(f"the flag word at {case.edx:#x} was changed: it holds "
                     f"{got_flag.hex()}, the model wants {case.edx_word.to_bytes(4, 'little').hex()}")
    if diffs:
        raise CaseFailure("; ".join(diffs))





class Case:
    """One call: the registers and words the forwarder tests."""

    def __init__(self, machine, edx_word, x, ecx_value=0x20040000, ebx_value=0x20048000, answer=1):
        self.edx_word = edx_word
        self.x = x & 0xFFFFFFFF
        self.ecx_value = ecx_value
        self.ebx_value = ebx_value
        self.answer = answer
        self.edx = machine.alloc(WORD_SIZE) if edx_word is not None else 0

    def arm(self, machine):
        """Seed the flag word block; its four bytes are the only memory this reads."""
        if self.edx:
            machine.mu.mem_write(self.edx, (self.edx_word or 0).to_bytes(4, "little") + SENTINEL)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    rng = random.Random(20261216)
    return [
        Case(machine, edx_word=1, x=7, answer=rng.randrange(1, 1 << 30)),      # the three gates pass
        Case(machine, edx_word=None, x=7, answer=rng.randrange(1, 1 << 30)),   # EDX null: nothing runs
        Case(machine, edx_word=2, x=7, answer=rng.randrange(1, 1 << 30)),      # the word is not 1
        Case(machine, edx_word=1, x=0, answer=rng.randrange(1, 1 << 30)),      # x null: nothing runs
        Case(machine, edx_word=1, x=0xFFFFFFFF, ecx_value=0x20044000,
             answer=rng.randrange(1, 1 << 30)),                                # a second shape that runs
    ]


def random_cases(rng, machine, count):
    """Flag words and data words of other shapes."""
    cases = []
    for _ in range(count):
        if rng.randrange(5):                                   # the forward path most of the time
            word, x = 1, rng.randrange(1, 1 << 32)
        else:
            word, x = rng.choice((0, 2, 3)), rng.randrange(0, 1 << 32)
        cases.append(Case(machine, edx_word=word, x=x, answer=rng.randrange(1, 1 << 30)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return f"edx word {case.edx_word}, x {case.x:#x}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=32)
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
    cases += random_cases(random.Random(args.seed), machine, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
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