# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's zero body for an SBig number, FUN_00422cc0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u sbig_zero_used_count.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00422cc0

The number travels in EDI: `sbig_set_zero` (FUN_00423a60) loads its argument and
calls here.  The struct keeps its capacity at +0, its used count at +4, its dword
buffer at +8, its grow step at +0xc and its first digit's index at +0x10
(source-sbig-arrays.md).  The body takes n = [+0x10]; when both caps (+4 and +0)
sit below n it grows — the step comes from +0xc or, when that is 0, from
`sbig_grow_step(n)` (FUN_004210a0) — rounds n up to a multiple of that step and
passes the size to `sbig_resize` (FUN_004216e0, one stack word), then stores n at
+4.  Unlike the one-body FUN_00422c60 it reserves nothing and writes no digit.

The oracle hooks the two helpers as recorders, scripts the number's five words
and a buffer of dwords, and checks the event log, the used count after the call
and both blocks byte for byte: the body writes +4 and nothing else.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x422CC0
GROW_STEP = 0x4210A0                   # sbig_grow_step(n): ECX the number, the step in EAX
RESIZE = 0x4216E0                      # sbig_resize(num, size): one stack word
CAP_OFF, USED_OFF, BUF_OFF, STEP_OFF, FIRST_OFF = 0x0, 0x4, 0x8, 0xC, 0x10
NUMBER_SIZE = 0x20                     # the five words the body reads
BUFFER_SLOTS = 8                       # dwords the oracle fills the buffer with
FILL = 0x5A                            # the sentinel byte the two blocks start as


class CaseFailure(Exception):
    pass


class Case:
    """One call: the number's five words, the grow_step answer and the buffer."""

    def __init__(self, cap, used, step, first, grow_answer, buffer):
        self.cap = cap
        self.used = used
        self.step = step
        self.first = first
        self.grow_answer = grow_answer
        self.buffer = buffer
        self.num = 0
        self.buf = 0
        self.number_image = b""
        self.buffer_image = b""


class World:
    """The rig: the two helpers as recorders, grow_step answering from the case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.grow_answer = 1
        machine.hook(GROW_STEP, self._grow_step, 1)
        machine.hook(RESIZE, self._resize, 1)

    def _grow_step(self, machine):
        self.events.append(("grow_step", machine.mu.reg_read(UC_X86_REG_ECX), machine.arg(0) & 0xFFFFFFFF))
        return self.grow_answer

    def _resize(self, machine):
        self.events.append(("resize", machine.mu.reg_read(UC_X86_REG_ECX), machine.arg(0) & 0xFFFFFFFF))
        return 0


def entry_stack():
    """The ESP machine.call starts FUN_00422cc0 at: the return word, no stack arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def size_for(n, step, claim=None):
    """n as a multiple of the step: up by default, down or the step alone when a claim bends it."""
    if claim == "round_size_to_the_step":
        return step
    remainder = n % step
    if claim == "round_size_down":
        return n - remainder
    return n if remainder == 0 else step - remainder + n


def write_case(world, case):
    """Script the number and its buffer, and keep both blocks' bytes for the comparison."""
    machine = world.machine
    case.num = machine.alloc(NUMBER_SIZE)
    case.buf = machine.alloc(4 * BUFFER_SLOTS)
    for address, size in ((case.num, NUMBER_SIZE), (case.buf, 4 * BUFFER_SLOTS)):
        machine.mu.mem_write(address, bytes([FILL]) * size)
    for offset, value in ((CAP_OFF, case.cap), (USED_OFF, case.used), (BUF_OFF, case.buf),
                          (STEP_OFF, case.step), (FIRST_OFF, case.first)):
        machine.w32(case.num + offset, value)
    for slot, value in enumerate(case.buffer):
        machine.w32(case.buf + 4 * slot, value)
    case.number_image = machine.read(case.num, NUMBER_SIZE)
    case.buffer_image = machine.read(case.buf, 4 * BUFFER_SLOTS)


def model(case, claim=None):
    """(events, the used count after the call, the buffer's first digit) from the case alone."""
    n = case.first
    grow = n > case.used and n > case.cap
    if claim == "grow_gate_always":
        grow = True
    elif claim == "grow_gate_never":
        grow = False
    elif claim == "grow_ignores_the_cap":
        grow = n > case.used
    elif claim == "grow_ignores_the_used_count":
        grow = n > case.cap
    events = []
    size = 0
    if grow:
        step = case.step
        if not step:
            if claim == "grow_step_not_called":
                return events, case.used, case.buffer[0]      # a step of 0 leaves nothing to predict
            events.append(("grow_step", case.num, n))
            step = case.grow_answer
        size = size_for(n, step, claim)
        if claim == "resize_takes_the_used_count":
            size = case.used
        events.append(("resize", case.num, size))
    used = n
    if claim == "used_not_written":
        used = case.used
    elif claim == "used_takes_the_size":
        used = size
    digit = 0 if claim == "first_digit_zeroed" else case.buffer[0]
    return events, used, digit


CLAIMS = (
    "grow_gate_always",
    "grow_gate_never",
    "grow_ignores_the_cap",
    "grow_ignores_the_used_count",
    "grow_step_not_called",
    "round_size_down",
    "round_size_to_the_step",
    "resize_takes_the_used_count",
    "used_not_written",
    "used_takes_the_size",
    "first_digit_zeroed",
)


def fixed_cases():
    """(name, Case): both gates shut, each gate open, a zero step and two rounding shapes."""
    return [
        ("no_grow_both_caps_above", Case(8, 8, 4, 3, 1, [0] * BUFFER_SLOTS)),
        ("cap_shuts_the_grow", Case(9, 2, 3, 5, 1, [7] * BUFFER_SLOTS)),
        ("used_count_shuts_the_grow", Case(2, 9, 3, 5, 1, [7] * BUFFER_SLOTS)),
        ("grow_with_the_step", Case(2, 1, 4, 6, 1, [1, 2, 3, 4, 5, 6, 7, 8])),
        ("grow_with_a_zero_step", Case(2, 1, 0, 6, 7, [0] * BUFFER_SLOTS)),
        ("grow_on_a_multiple", Case(1, 0, 4, 8, 1, [5] * BUFFER_SLOTS)),
        ("first_digit_set", Case(4, 4, 2, 0, 1, [9, 0, 0, 0, 0, 0, 0, 0])),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        first = rng.randrange(0, 10)
        cases.append(("random", Case(rng.choice((rng.randrange(0, 11), first + 2)),
                                     rng.randrange(0, 11),
                                     rng.choice((0, rng.randrange(1, 7))),
                                     first,
                                     rng.randrange(1, 7),
                                     [rng.randrange(256) for _ in range(BUFFER_SLOTS)])))
    return cases


def describe(case):
    return (f"cap={case.cap} used={case.used} step={case.step} first={case.first} "
            f"grow_answer={case.grow_answer}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    write_case(world, case)
    world.events = []
    world.grow_answer = case.grow_answer
    sp = entry_stack()
    machine.call(ADDR, limit=200, regs={"edi": case.num, "ebx": 0x5150, "esi": 0x8182})
    want_events, want_used, want_digit = model(case, claim)
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the helpers saw {got}, the model wants {want_events}")
    used = machine.r32(case.num + USED_OFF)
    if used != want_used:
        raise CaseFailure(f"{describe(case)}: +4 holds {used:#x}, the model wants {want_used:#x}")
    want_number = bytearray(case.number_image)
    want_number[USED_OFF:USED_OFF + 4] = want_used.to_bytes(4, "little")
    if machine.read(case.num, NUMBER_SIZE) != bytes(want_number):
        raise CaseFailure(f"{describe(case)}: the number block changed beyond +4")
    want_buffer = bytearray(case.buffer_image)
    want_buffer[0:4] = want_digit.to_bytes(4, "little")
    if machine.read(case.buf, 4 * BUFFER_SLOTS) != bytes(want_buffer):
        raise CaseFailure(f"{describe(case)}: the buffer changed")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4:
        raise CaseFailure(f"{describe(case)}: ESP left at {left:#x}, the model wants {sp + 4:#x}")
    for register, want in ((UC_X86_REG_EBX, 0x5150), (UC_X86_REG_ESI, 0x8182),
                           (UC_X86_REG_EDI, case.num)):
        if machine.mu.reg_read(register) != want:
            raise CaseFailure(f"{describe(case)}: register {register:#x} moved")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="the zero body of an SBig number")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_00422cc0 sbig_zero_used_count")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_00422cc0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()