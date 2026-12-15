# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's calc operand emit, FUN_006c1a50.

Run: cd tools/emu; .venv/bin/python -u calc_operand_emit.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 006c1a50

skills.md:225 reads operand emit as `FUN_006c19c0` / `FUN_006c1a50`, the pair
that turns a value into an operand: a small value emits op 4 with a 1-byte id,
a larger one op 5 with 2 bytes or op 6 with 4, and skills.md:204 routes the
ternary `:` token through this one. Its twin `FUN_006c19c0` is the same body
with ops 7, 8 and 9. XrefsTo lists a single caller, `FUN_006c1ae0` at 0x6c1cb1,
the skillcalc compiler of skills.md.

The cursor arrives as the one stack word and comes back as the answer: the
function writes the op byte and the value after it, steps the cursor by 2, 3 or
5 and returns it, and bumps the dword at [EDI+0x144]. ECX is the buffer base and
ESI its size, and the room test compares the cursor's signed offset from ECX
plus 0, 3 or 5 with ESI. A failed test writes a zero byte at ECX and returns 0.
The caller passes the buffer it was handed as arg 2 and its size as arg 3, so
ECX is that buffer's base and ESI the 0x400 of skills.md's call. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x6c1a50 0x6c1ae0`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EBP)

import emu

FUNC = 0x6C1A50                                # the operand emit
NAME = "calc_operand_emit"
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
COUNTER = 0x144                                # the emitted-operand count in the context
ALT_COUNTER = 0x140                            # the dword below it, the wrong slot a claim reads
DECOY_COUNT = 0x5A5A5A5A                       # what that slot holds
OPS = {1: 4, 2: 5, 4: 6}                       # the op byte of each width
STEPS = {1: 2, 2: 3, 4: 5}                     # what each width takes out of the buffer
SLACK = {1: 0, 2: 3, 4: 5}                     # the extra bytes the room test asks for
KEEP_EBX = 0x40000011                          # a register the run must restore
KEEP_EBP = 0x60000033                          # a register the run must restore
KEEP_EAX = 0x70000044                          # a register the body replaces
CONTEXT_SIZE = 0x160                           # the bytes of the context block
DECOY_SIZE = 0x20                              # the bytes of the second stack word's block
BACK = 0x20                                    # the slack before the buffer base
TAIL = 0x60                                    # the slack after the buffer base
MASK = 0xFFFFFFFF
ENTRY_ARGS = 12                                # a return word and two words
CALL_LIMIT = 5000


class CaseFailure(Exception):
    pass


def signed(value):
    """A dword as the signed room test reads it."""
    value &= MASK
    return value - 0x100000000 if value & 0x80000000 else value


def pattern(size):
    return bytes(((i * 7 + 3) & 0xFF) for i in range(size))


def width_of(value, claim=None):
    """The width class the two unsigned tests pick: 1, 2 or 4 value bytes."""
    value &= MASK
    if claim == "width_wrap_dropped":
        if value <= 0x7F:
            return 1
        return 2 if value <= 0x7FFF else 4
    small = 0x100 if claim == "width_one_bound_off_by_one" else 0xFF
    wide = 0xFFFE if claim == "width_two_bound_off_by_one" else 0xFFFF
    if (value + 0x80) & MASK <= small:
        return 1
    return 2 if (value + 0x8000) & MASK <= wide else 4


def payload_of(value, width_class, claim=None):
    """The value bytes the emit writes after the op."""
    value &= MASK
    if width_class == 1:
        return bytes(((value >> 8) & 0xFF,)) if claim == "value_byte_taken_high" \
            else bytes((value & 0xFF,))
    if width_class == 2:
        half = (value >> 16) if claim == "value_word_taken_high" else value
        return (half & 0xFFFF).to_bytes(2, "little")
    return value.to_bytes(4, "big") if claim == "value_dword_byte_swapped" \
        else value.to_bytes(4, "little")


class Case:
    """One emit: a buffer, a cursor in it, a context and the value."""

    def __init__(self, machine, value=0x11, cursor=0, size=0x40, count=7, back=BACK):
        self.length = size + BACK + TAIL
        self.block = machine.alloc(self.length)
        self.base = self.block + back
        self.cursor = self.base + cursor
        self.context = machine.alloc(CONTEXT_SIZE)
        self.decoy = machine.alloc(DECOY_SIZE)
        self.value = value
        self.size = size
        self.count = count
        self.data = bytearray(pattern(self.length))

    def arm(self, machine):
        """Write the buffer and the context the way an emit starts."""
        machine.mu.mem_write(self.block, bytes(self.data))
        machine.w32(self.context + COUNTER, self.count)
        machine.w32(self.context + ALT_COUNTER, DECOY_COUNT)


def entry_stack():
    """The ESP machine.call starts FUN_006c1a50 at: a return word and two words."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_ARGS


def room(case, cursor, width_class, claim=None):
    """Whether the room test lets the emit through."""
    offset = signed((cursor - case.base) & MASK)
    if claim == "room_offset_cursor_only":
        offset = signed(cursor & MASK)
    elif claim == "room_offset_flipped":
        offset = signed((case.base - cursor) & MASK)
    slack = SLACK[width_class]
    if claim == "room_slack_dropped":
        slack = 0
    elif claim == "room_slack_extra":
        slack += 1
    elif claim == "room_slack_one_less":
        slack = max(slack - 1, 0)
    left = offset + slack
    if claim == "room_compare_unsigned":
        return (left & MASK) < (case.size & MASK)
    if claim == "room_compare_off_by_one":
        return left <= case.size
    return left < case.size


def model(case, claim=None):
    """What the run should leave, from the disassembly and the case."""
    width_class = width_of(case.value, claim)
    cursor = case.decoy if claim == "cursor_argument_offset_wrong" else case.cursor
    data = bytearray(case.data)
    emits = room(case, cursor, width_class, claim)
    if claim == "emit_ignores_room_test":
        emits = True
    counted = case.count
    if emits:
        op = OPS[width_class]
        if claim == "op_code_one_wrong":
            op = 5
        elif claim == "op_code_two_wrong":
            op = 6
        elif claim == "op_code_four_wrong":
            op = 4
        at = cursor - case.block
        if at < len(data):
            data[at] = op
            body = payload_of(case.value, width_class, claim)
            data[at + 1:at + 1 + len(body)] = body
        step = STEPS[width_class]
        if claim == "advance_off_by_one":
            step -= 1
        elif claim == "cursor_not_advanced":
            step = 0
        answer = cursor + step
        counted += 1
    else:
        at = cursor - case.block if claim == "fallback_nul_at_cursor" \
            else case.base - case.block
        if at < len(data):
            data[at] = 1 if claim == "fallback_nul_value_one" else 0
        answer = cursor if claim == "fallback_returns_cursor" else 0
        if claim == "fallback_counts":
            counted += 1
    if claim == "counter_not_incremented":
        counted = case.count
    elif claim == "counter_reset_to_one":
        counted = 1
    counters = (counted, DECOY_COUNT)
    if claim == "counter_offset_wrong":
        counters = (case.count, DECOY_COUNT + 1 if emits else DECOY_COUNT)
    kept = {"eax": answer, "ebx": KEEP_EBX, "ecx": case.base, "edx": case.value & MASK,
            "esi": case.size, "edi": case.context, "ebp": KEEP_EBP}
    esp = entry_stack() + (4 if claim == "stack_word_wrong" else 8)
    return bytes(data), counters, kept, esp


CLAIMS = (
    "width_wrap_dropped",
    "width_one_bound_off_by_one",
    "width_two_bound_off_by_one",
    "op_code_one_wrong",
    "op_code_two_wrong",
    "op_code_four_wrong",
    "value_byte_taken_high",
    "value_word_taken_high",
    "value_dword_byte_swapped",
    "room_offset_cursor_only",
    "room_offset_flipped",
    "room_compare_unsigned",
    "room_compare_off_by_one",
    "room_slack_dropped",
    "room_slack_extra",
    "room_slack_one_less",
    "emit_ignores_room_test",
    "fallback_nul_at_cursor",
    "fallback_nul_value_one",
    "fallback_returns_cursor",
    "fallback_counts",
    "counter_offset_wrong",
    "counter_not_incremented",
    "counter_reset_to_one",
    "cursor_not_advanced",
    "advance_off_by_one",
    "cursor_argument_offset_wrong",
    "stack_word_wrong",
    "ebx_not_restored",
    "ecx_not_kept",
    "edx_not_kept",
    "esi_not_kept",
    "edi_not_kept",
    "ebp_not_restored",
)


def verify(machine, case, claim=None):
    """One real emit against the model, or against a bent model when claimed."""
    case.arm(machine)
    want_data, want_counters, want_regs, want_esp = model(case, claim)
    answer = machine.call(FUNC, case.cursor, case.decoy, ecx=case.base,
                          edx=case.value & MASK, limit=CALL_LIMIT,
                          regs={"eax": KEEP_EAX, "ebx": KEEP_EBX, "esi": case.size,
                                "edi": case.context, "ebp": KEEP_EBP})
    mu = machine.mu
    diffs = []
    left = bytes(mu.mem_read(case.block, case.length))
    if left != want_data:
        for index, (got, want) in enumerate(zip(left, want_data, strict=False)):
            if got != want:
                diffs.append(f"byte {index:#x} of the buffer left at {got:#x}, "
                             f"the model wants {want:#x}")
                break
        else:
            diffs.append("the buffer length differs")
    for name, offset, wanted in (("the counter at +0x144", COUNTER, want_counters[0]),
                                 ("the dword at +0x140", ALT_COUNTER, want_counters[1])):
        got = machine.r32(case.context + offset)
        if got != wanted:
            diffs.append(f"{name} left at {got:#x}, the model wants {wanted:#x}")
    for name, register, wanted in (("EAX", UC_X86_REG_EAX, want_regs["eax"]),
                                   ("EBX", UC_X86_REG_EBX, want_regs["ebx"]),
                                   ("ECX", UC_X86_REG_ECX, want_regs["ecx"]),
                                   ("EDX", UC_X86_REG_EDX, want_regs["edx"]),
                                   ("ESI", UC_X86_REG_ESI, want_regs["esi"]),
                                   ("EDI", UC_X86_REG_EDI, want_regs["edi"]),
                                   ("EBP", UC_X86_REG_EBP, want_regs["ebp"])):
        got = mu.reg_read(register)
        if claim == name.lower() + "_not_kept" or claim == name.lower() + "_not_restored":
            wanted = 0
        if got != wanted:
            diffs.append(f"{name} left at {got:#x}, the model wants {wanted:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if answer != want_regs["eax"]:
        diffs.append(f"the call returned {answer:#x}, the model wants {want_regs['eax']:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                             # a 1-byte operand
        Case(machine, value=0x7F, cursor=0x3E),                    # the top of that class
        Case(machine, value=0x80, cursor=0x04),                    # a 2-byte operand
        Case(machine, value=0x7FFF, cursor=0x04),                  # the top of that class
        Case(machine, value=0x8000, cursor=0x3A),                  # a 4-byte operand
        Case(machine, value=0xFFFFFFFF, cursor=0x00),              # the value wraps into 1 byte
        Case(machine, value=0xFFFF8001, cursor=0x00),              # and into 2 bytes
        Case(machine, value=0x11, cursor=0x40),                    # the room test fails
        Case(machine, value=0x80, cursor=0x3E),                    # it fails with 3 bytes of slack
        Case(machine, value=0x8000, cursor=0x3B),                  # and with 5
        Case(machine, value=0x80, cursor=0x3D),                    # one byte short of that
        Case(machine, value=0x11, cursor=0x3F),                    # the last offset that emits
        Case(machine, value=0x11, cursor=-8),                      # a cursor below the base
        Case(machine, value=0x8000, cursor=0x60),                  # a cursor well past the end
        Case(machine, value=0x11, cursor=0x04, count=0),           # a counter starting at 0
    ]


def random_cases(rng, machine, count):
    """Emits with other values, cursors, sizes and counters."""
    cases = []
    for _ in range(count):
        size = rng.choice((0x10, 0x40, 0x100, 0x400))
        cases.append(Case(machine,
                          value=rng.choice((0, 1, 0x7F, 0x80, 0x7FFF, 0x8000, 0xFFFF,
                                            0xFFFFFFFF, 0xFFFF8001, 0xFFFFFF80, 0x12345678)),
                          cursor=rng.randrange(-8, size + 8),
                          size=size, count=rng.randrange(0, 4)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"buffer {case.block:#x} base {case.base:#x} size {case.size:#x}, "
            f"cursor {case.cursor - case.base:+#x}, value {case.value & MASK:#x}, "
            f"count {case.count}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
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
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, case)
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
                    verify(machine, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()