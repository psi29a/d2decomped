# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's five-slot push, FUN_0044b440.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u slot_push_five.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0044b440

FUN_0044b440 takes the value in ECX.  It reads the count at 0x7a044c and, while
that count is below 5, stores the value in the slot `count * 4` of the table at
0x7a0424 and writes count + 1 back.  At a count of 5 or more it takes the report
path: `FUN_00408090` (`assert_caller_address`, names.tsv:17) with the line 0xaa,
which answers its own return address 0x44b454; `FUN_00408a60` with the name at
0x6cc837 and that address 0x44b454, then `FUN_00681e09` with -1, which does not
return, so the table and the count stay as they were.

The oracle hooks the three callees, so the report path is observable, and checks
the table and the count byte for byte after each call.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP
from unicorn.x86_const import UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x44B440
TABLE = 0x7A0424               # five slots of four bytes, the count right behind them
COUNT = 0x7A044C               # the count, at TABLE + 0x28
SLOTS = 5
REGION = 64                    # bytes of the table the oracle compares
FILL = 0x5A                    # the filler byte the region starts as
LINE = 0xAA                    # the line the report path hands to FUN_00408090
NAME = 0x6CC837                # the name it hands over: the byte there is a NUL
FATAL = -1                     # the code FUN_00681e09 is called with
ASSERT_CALLER = 0x408090       # assert_caller_address: answers its own return address
REPORT = 0x408A60              # takes the name and the caller address
FATAL_CALL = 0x681E09          # does not return


class CaseFailure(Exception):
    pass


class Case:
    """One call: the count already in place and the value pushed."""

    def __init__(self, count, value):
        self.count = count
        self.value = value


class Reporter:
    """Stands in for the three callees of the report path."""

    def __init__(self, machine):
        self.calls = []
        machine.hook(ASSERT_CALLER, self.caller_address, 1)
        machine.hook(REPORT, self.report, 2)
        machine.hook(FATAL_CALL, self.fatal, 1)

    def caller_address(self, machine):
        self.calls.append(("caller", machine.arg(0)))
        return machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))

    def report(self, machine):
        self.calls.append(("report", machine.arg(0), machine.arg(1)))
        return 0

    def fatal(self, machine):
        self.calls.append(("fatal", machine.arg(0)))
        machine.mu.emu_stop()
        return 0

    @property
    def reported(self):
        return any(kind == "fatal" for kind, *_ in self.calls)


def prefill():
    return bytes([FILL]) * REGION


def push_events(claim=None):
    """What the report path records, with the reported line and name bent by a claim."""
    line = 0xAB if claim == "report_line_wrong" else LINE
    name = 0x6CC838 if claim == "report_name_wrong" else NAME
    code = 0 if claim == "fatal_code_wrong" else FATAL
    back = ADDR + 0x14                 # the address the CALL at 0x44b44f returns to
    return [("caller", line), ("report", name, back), ("fatal", code & 0xFFFFFFFF)]


def model(case, claim=None):
    """(the region bytes, the reported path) after the call, from the case alone."""
    seen = case.count - 1 if claim == "bound_off_by_one" else case.count
    image = bytearray(prefill())
    offset = COUNT - TABLE
    image[offset:offset + 4] = case.count.to_bytes(4, "little")   # the count the call starts with
    if seen >= SLOTS:
        return bytes(image), True
    at = (4 if claim == "wrong_table_base" else 0) + case.count * (8 if claim == "index_stride_wrong" else 4)
    if claim != "store_slot_not_written":
        image[at:at + 4] = case.value.to_bytes(4, "little")
    if claim != "counter_not_incremented":
        image[offset:offset + 4] = (case.count + 1).to_bytes(4, "little")
    return bytes(image), False


CLAIMS = (
    "bound_off_by_one",
    "counter_not_incremented",
    "store_slot_not_written",
    "wrong_table_base",
    "index_stride_wrong",
    "report_line_wrong",
    "report_name_wrong",
    "fatal_code_wrong",
)


def fixed_cases():
    """(name, Case): the counts below the limit, the limit and two beyond it."""
    return [(f"count_{count}", Case(count, 0x1000 + count)) for count in range(SLOTS + 3)]


def random_cases(rng, count):
    return [("random", Case(rng.randrange(0, SLOTS + 3), rng.randrange(0, 0x10000)))
            for _ in range(count)]


def describe(case):
    return f"count={case.count} value={case.value:#x}"


def verify(machine, reporter, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    machine.mu.mem_write(TABLE, prefill())
    machine.w32(COUNT, case.count)
    reporter.calls.clear()
    answer = machine.call(ADDR, ecx=case.value, edx=0x5678, limit=200,
                          regs={"ebx": 0x5150, "esi": 0x6162, "edi": 0x7172})
    want_image, want_report = model(case, claim)
    got_image = machine.read(TABLE, REGION)
    if got_image != want_image:
        first = next(i for i in range(REGION) if got_image[i] != want_image[i])
        raise CaseFailure(f"{describe(case)}: the table differs at +{first:#x}: got "
                          f"{got_image[first:first + 8].hex(' ')}, model wants "
                          f"{want_image[first:first + 8].hex(' ')}")
    if reporter.reported != want_report:
        raise CaseFailure(f"{describe(case)}: the report path ran "
                          f"({reporter.reported}), the model says {want_report}")
    if want_report:
        want_events = push_events(claim)
        if reporter.calls != want_events:
            raise CaseFailure(f"{describe(case)}: the callees saw {reporter.calls}, the model "
                              f"wants {want_events}")
        return answer
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the call did not return")
    if answer != case.count + 1:
        raise CaseFailure(f"{describe(case)}: EAX {answer:#x}, the count would be "
                          f"{case.count + 1:#x}")
    if reporter.calls:
        raise CaseFailure(f"{describe(case)}: the report path ran with no reason: {reporter.calls}")
    mu = machine.mu
    for register, want in ((UC_X86_REG_EBX, 0x5150), (UC_X86_REG_ESI, 0x6162),
                           (UC_X86_REG_EDI, 0x7172), (UC_X86_REG_EDX, 0x5678)):
        if mu.reg_read(register) != want:
            raise CaseFailure(f"{describe(case)}: register {register:#x} moved")
    return answer


def main():
    parser = argparse.ArgumentParser(description="the five-slot push")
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
    reporter = Reporter(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    extra = max(0, args.count - len(cases))
    cases += random_cases(rng, extra)

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, reporter, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_0044b440 slot_push_five")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, reporter, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_0044b440.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()