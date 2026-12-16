# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's item bitstream call, FUN_006313e0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u item_bitstream_serialize.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 006313e0

Six stack arguments (ret 0x18). collision.md:5067 reads it as
`FUN_006313e0(item, buf, 0x400, 1, 1, 0)`, the item going into a stack buffer,
and frontier-ring.md:311 has `plrsave_item_read` call it the same way. The body
starts a bit reader over the second and third arguments with the real
`bitreader_init` (`FUN_00410e40`: +0 buffer, +4 bytes * 8, +8/+0xc/+0x10 clear),
hands the reader in EDX with the unit in ECX and the last three arguments on the
stack to the big serializer `FUN_006312b0` (0x2990 bytes, hooked here), then
reads the flag at reader +0x10: set, the call answers 0; clear, it answers
`bitreader_bytes_used` (`FUN_00410e90`, the reader's +8 plus 1 when +0xc is set).

The oracle lets the two small helpers run for real and hooks the serializer as a
recorder that also scripts what it leaves in the reader block, so both branches
run. It checks the recorded call — the unit, the three stack arguments, the
reader pointer and the reader's first two fields — the answer, the stack the
`ret 0x18` leaves and the preserved EBX/ESI/EDI/EBP.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6313E0
INIT = 0x410E40                           # bitreader_init(reader, buffer, bytes), runs for real
SERIALIZE = 0x6312B0                      # the item serializer, hooked here
USED = 0x410E90                           # bitreader_bytes_used, runs for real
READER_SIZE = 0x14                        # SUB ESP,0x14: the reader block
BUFFER_OFF, BITS_OFF, USED_OFF, PART_OFF, FLAG_OFF = 0x0, 0x4, 0x8, 0xC, 0x10
ARGS_CLEAN = 0x18                         # the `ret 0x18` drops the six arguments
STACK_ARGS = 3                            # the serializer takes three of them
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Case:
    """One call: the six arguments and what the serializer leaves in the reader."""

    def __init__(self, unit, buffer, bytes_, first, second, third, used, partial, fail):
        self.unit = unit
        self.buffer = buffer
        self.bytes = bytes_
        self.first = first
        self.second = second
        self.third = third
        self.used = used
        self.partial = partial
        self.fail = fail


class World:
    """The rig: the serializer as a recorder that scripts the reader block."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(SERIALIZE, self._serialize, STACK_ARGS)

    def _serialize(self, machine):
        reader = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("reader", machine.r32(reader + BUFFER_OFF),
                            machine.r32(reader + BITS_OFF)))
        self.events.append(("serialize", machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            machine.arg(0) & 0xFFFFFFFF, machine.arg(1) & 0xFFFFFFFF,
                            machine.arg(2) & 0xFFFFFFFF, reader & 0xFFFFFFFF))
        machine.w32(reader + USED_OFF, self.case.used)
        machine.w32(reader + PART_OFF, self.case.partial)
        machine.w32(reader + FLAG_OFF, 1 if self.case.fail else 0)
        return 0


def entry_stack():
    """The ESP machine.call starts FUN_006313e0 at: the return word and six arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 - 4 * 6


def reader_pointer():
    """Where the body keeps its reader: EBP - 0x14, EBP the frame after the push."""
    return entry_stack() - 4 - READER_SIZE


def model(case, claim=None):
    """(events, the answer, the stack the ret drops) from the case alone."""
    buffer = case.buffer
    bits = (case.bytes * 8) & 0xFFFFFFFF
    if claim == "init_bytes_and_buffer_swapped":
        buffer = case.bytes
    if claim == "init_bits_not_scaled":
        bits = case.bytes
    unit = case.unit
    if claim == "this_slot_wrong":
        unit = case.buffer
    elif claim == "first_argument_is_the_reader":
        unit = reader_pointer()
    stack = [case.first, case.second, case.third]
    if claim == "stack_arguments_shifted":
        stack = [case.second, case.third, case.first]
    reader = reader_pointer()
    if claim == "edx_not_the_reader":
        reader = 0
    events = [("reader", buffer, bits),
              ("serialize", unit, stack[0], stack[1], stack[2], reader)]
    if claim == "third_stack_argument_dropped":
        events = [("reader", buffer, bits), ("serialize", unit, stack[0], stack[1], reader)]

    flag = case.partial if claim == "flag_from_the_wrong_field" else (1 if case.fail else 0)
    if claim == "error_flag_test_inverted":
        flag = 0 if flag else 1
    if flag and claim != "error_flag_ignored":
        answer = 1 if claim == "error_returns_one" else 0
    else:
        answer = case.used
        if case.partial and claim != "partial_byte_not_counted":
            answer = (case.used + 1) & 0xFFFFFFFF
    pop = 0 if claim == "stack_argument_not_cleaned" else ARGS_CLEAN
    return events, answer, pop


CLAIMS = (
    "this_slot_wrong",
    "first_argument_is_the_reader",
    "stack_arguments_shifted",
    "third_stack_argument_dropped",
    "edx_not_the_reader",
    "init_bytes_and_buffer_swapped",
    "init_bits_not_scaled",
    "flag_from_the_wrong_field",
    "error_flag_ignored",
    "error_flag_test_inverted",
    "error_returns_one",
    "partial_byte_not_counted",
    "stack_argument_not_cleaned",
)


def fixed_cases():
    """(name, Case): the shape collision.md and plrsave_item_read use, then the branches."""
    return [
        ("clean_first_try", Case(0x1000, 0x2000, 0x400, 1, 1, 0, 0x2A, 0, 0)),
        ("partial_byte_counts", Case(0x1000, 0x2000, 0x400, 1, 1, 0, 0x2A, 1, 0)),
        ("error_flag_set", Case(0x1000, 0x2000, 0x400, 1, 1, 0, 0x2A, 1, 1)),
        ("no_bytes_at_all", Case(0x1000, 0x2000, 0x400, 1, 1, 0, 0, 0, 0)),
        ("no_bytes_partial", Case(0x1000, 0x2000, 0x400, 1, 1, 0, 0, 1, 0)),
        ("error_with_everything_set", Case(0x1000, 0x2000, 0x400, 1, 1, 0, 0xFFFF, 1, 1)),
        ("other_arguments", Case(0x11111111, 0x22222222, 0x33, 4, 5, 6, 7, 1, 0)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        cases.append(("random", Case(rng.getrandbits(32), rng.getrandbits(32),
                                     rng.getrandbits(16), rng.getrandbits(32),
                                     rng.getrandbits(32), rng.getrandbits(32),
                                     rng.getrandbits(16), rng.randrange(2), rng.randrange(3) == 0)))
    return cases


def describe(case):
    return (f"unit={case.unit:#x} buffer={case.buffer:#x} bytes={case.bytes:#x} "
            f"({case.first:#x}, {case.second:#x}, {case.third:#x}) "
            f"used={case.used:#x} partial={case.partial} fail={case.fail}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.case = case
    world.events = []
    sp = entry_stack()
    want_events, want_answer, want_pop = model(case, claim)
    answer = machine.call(ADDR, case.unit, case.buffer, case.bytes, case.first, case.second,
                          case.third, limit=CALL_LIMIT,
                          regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN})
    diffs = []
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the serializer saw {got}, the model wants "
                          f"{want_events}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"the call answered {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4 + want_pop:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4 + want_pop:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN),
                           (UC_X86_REG_EDI, EDI_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want:
            diffs.append(f"register moved (wanted {want:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the item bitstream call of game.exe")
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
    print(f"ok: {len(cases)} cases for FUN_006313e0 item_bitstream_serialize")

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
            print(f"caught FUN_006313e0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()