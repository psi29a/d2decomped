# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's shrine row lookup, FUN_006414b0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u shrine_row_at.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 006414b0

One stack argument (ret 4), an index into the shrines.txt rows unnamed-frontier.md
describes. DAT_0096d468 holds the row base that d2d_shrines_txt_load
(FUN_00641320) writes and d2d_shrines_free (FUN_00641510) clears, and
DAT_0096d46c the row count shrines_count (FUN_00641500) returns. The body hands
back `base + index * 0xb8` once the index passes two checks: below the count
(`CMP EAX,[0x96d46c]; JL`) and not negative (`TEST EAX,EAX; JGE`). Either
check failing takes the internal-error path of runtime-support.md with the line
constant 0x15f for too large and 0x160 for negative — `assert_caller_address`
(FUN_00408090), `FUN_00408a60` with the text at DAT_006cc837 and that address,
then `FUN_00681e09` with -1, which does not return.

The oracle hooks the three runtime helpers as recorders — the exit one raising —
scripts a row base and a count, calls the function with a valid or an out-of-range
index and checks the event list, the returned pointer or the exit value, the
stack the `ret 4` leaves and the preserved EBX/ESI/EDI/EBP/ECX/EDX.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6414B0
BASE = 0x96D468                            # DAT_0096d468: the row base
COUNT = 0x96D46C                           # DAT_0096D46c: the row count
ROW_SIZE = 0xB8                            # IMUL EAX,EAX,0xb8
CALLER_ADDRESS = 0x408090                  # assert_caller_address
REPORT = 0x408A60                          # the internal-error report, inert here
EXIT = 0x681E09                            # the exit, raises in the oracle
LINE_LARGE = 0x15F                         # the index reached the count
LINE_NEGATIVE = 0x160                      # the index was negative
REPORT_TEXT = 0x6CC837                     # DAT_006cc837, its text an open question
CALLER_RETURN = 0x6414C8                   # what the real callee hands back
ARG_CLEAN = 4                              # the `ret 4` drops the stack argument
BLOCK = 0x400                              # the bytes the oracle scripts as the table
FILL = 0x5A
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344
CALL_LIMIT = 400


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """FUN_00681e09 ended the run: the value it was called with."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Case:
    """One call: the index asked for, the row base and the row count."""

    def __init__(self, index, count):
        self.index = index
        self.count = count
        self.base = 0
        self.block = b""


class World:
    """The rig: the three runtime helpers as recorders, the exit raising."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(CALLER_ADDRESS, self._caller_address, 0)
        machine.hook(REPORT, self._report, 2)
        machine.hook(EXIT, self._exit, 1)

    def _caller_address(self, machine):
        self.events.append(("line", machine.arg(0) & 0xFFFFFFFF))
        return CALLER_RETURN

    def _report(self, machine):
        self.events.append(("report", machine.arg(0) & 0xFFFFFFFF, machine.arg(1) & 0xFFFFFFFF))
        return 0

    def _exit(self, machine):
        code = machine.arg(0) & 0xFFFFFFFF
        self.events.append(("exit", code))
        raise Fatal(code)


def entry_stack():
    """The ESP machine.call starts FUN_006414b0 at: the return word and the index."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 8


def within(case, index):
    """The two checks the body makes, in the order it makes them."""
    return 0 <= index < case.count


def model(case, claim=None):
    """(events, the pointer or the exit value, halted, the stack the ret drops)."""
    index = case.index
    signed = index - (1 << 32) if index >= (1 << 31) else index
    too_large = signed >= case.count
    if claim == "large_index_allowed":
        bad = signed > case.count
    elif claim == "negative_index_allowed":
        bad = too_large
    elif claim == "no_bounds_check":
        bad = False
    else:
        bad = not within(case, index)
    if bad:
        if claim == "large_line_wrong":
            line = 0x161 if too_large else LINE_NEGATIVE
        elif claim == "negative_line_wrong":
            line = LINE_LARGE
        else:
            line = LINE_LARGE if too_large else LINE_NEGATIVE
        text = 0x6CC838 if claim == "report_text_wrong" else REPORT_TEXT
        returned = 0 if claim == "caller_return_ignored" else CALLER_RETURN
        code = 0 if claim == "exit_value_wrong" else 0xFFFFFFFF
        return [("line", line), ("report", text, returned), ("exit", code)], code, True, ARG_CLEAN
    pointer = case.base + (index * ROW_SIZE & 0xFFFFFFFF)
    if claim == "returns_the_index":
        pointer = index
    elif claim == "element_size_wrong":
        pointer = case.base + (index * (ROW_SIZE + 4) & 0xFFFFFFFF)
    elif claim == "base_read_from_the_count":
        pointer = case.count + (index * ROW_SIZE & 0xFFFFFFFF)
    return [], pointer, False, 0 if claim == "stack_argument_not_cleaned" else ARG_CLEAN


CLAIMS = (
    "large_index_allowed",
    "negative_index_allowed",
    "large_line_wrong",
    "negative_line_wrong",
    "no_bounds_check",
    "report_text_wrong",
    "caller_return_ignored",
    "exit_value_wrong",
    "returns_the_index",
    "element_size_wrong",
    "base_read_from_the_count",
    "stack_argument_not_cleaned",
)


def fixed_cases():
    """(name, Case): rows 0 to the last, the count itself, past it, and negatives."""
    return [
        ("first_row", Case(0, 5)),
        ("middle_row", Case(3, 5)),
        ("last_row", Case(4, 5)),
        ("index_at_the_count", Case(5, 5)),
        ("index_past_the_count", Case(9, 5)),
        ("negative_index", Case(0xFFFFFFFF, 5)),
        ("far_negative_index", Case(0x80000000, 5)),
        ("empty_table", Case(0, 0)),
        ("single_row_table", Case(0, 1)),
        ("large_table", Case(0x7FFFFFFE, 0x7FFFFFFF)),
        ("wide_row_stride", Case(0x1234, 0x20000)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        top = rng.choice([1, 5, 64, 0x1000, 0x7FFFFFFF])
        index = rng.choice([rng.randrange(0, top + 2), rng.randrange(0, 1 << 32),
                            rng.randrange(-8, 0)])
        cases.append(("random", Case(index & 0xFFFFFFFF, top)))
    return cases


def describe(case):
    signed = case.index - (1 << 32) if case.index >= (1 << 31) else case.index
    return f"index={signed:#x} count={case.count:#x}"


def write_case(machine, case):
    """Script the row base: a filled block the oracle points DAT_0096d468 at."""
    case.base = machine.alloc(BLOCK, zero=False)
    machine.mu.mem_write(case.base, bytes([FILL]) * BLOCK)
    case.block = machine.read(case.base, BLOCK)
    machine.w32(BASE, case.base)
    machine.w32(COUNT, case.count)


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    write_case(machine, case)
    world.events = []
    sp = entry_stack()
    want_events, want_answer, want_halt, want_pop = model(case, claim)
    halted, answer = False, 0
    try:
        answer = machine.call(ADDR, case.index, limit=CALL_LIMIT,
                              regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN})
    except Fatal as err:
        halted, answer = True, err.code
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the helpers saw {got}, the model wants {want_events}")
    if halted != want_halt:
        raise CaseFailure(f"{describe(case)}: the run "
                          f"{'halted' if halted else 'returned'} 0x{answer:x}, the model wants a "
                          f"{'halt' if want_halt else 'return'}")
    if answer != (want_answer & 0xFFFFFFFF):
        raise CaseFailure(f"{describe(case)}: the run gave 0x{answer:x}, the model wants "
                          f"{want_answer & 0xFFFFFFFF:#x}")
    if machine.read(case.base, BLOCK) != case.block:
        raise CaseFailure(f"{describe(case)}: the row block moved")
    if not halted:
        left = machine.mu.reg_read(UC_X86_REG_ESP)
        if left != sp + 4 + want_pop:
            raise CaseFailure(f"{describe(case)}: ESP left at {left:#x}, the model wants "
                              f"{sp + 4 + want_pop:#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"{describe(case)}: the run stopped at "
                              f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        for register, want in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN),
                               (UC_X86_REG_EDI, EDI_IN), (UC_X86_REG_EBP, EBP_IN),
                               (UC_X86_REG_ECX, 0), (UC_X86_REG_EDX, 0)):
            if machine.mu.reg_read(register) != want:
                raise CaseFailure(f"{describe(case)}: register {register:#x} moved")
    return 0


def main():
    parser = argparse.ArgumentParser(description="the shrine row lookup of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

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
    print(f"ok: {len(cases)} cases for FUN_006414b0 shrine_row_at")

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
            print(f"caught FUN_006414b0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()