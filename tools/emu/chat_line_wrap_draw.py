#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047b4f0: draw both chat buffers, each dropped one line when it would pass the right edge.

    cd tools/emu && .venv/bin/python chat_line_wrap_draw.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0047b4f0..0x0047b5bc, 202 bytes, stdcall RET 8):
- Inputs: [EBP+8] = x into ESI, [EBP+0xC] = y into EDI. EBX is cleared to hold a width.
- First buffer 0x7bb5f8: wide_length (FUN_00526800) gates the block. With at least one unit,
  FUN_00501820 measures its pixel width into EBX and `x + width - 0x83` is compared signed
  with `[0x71146c] - 0x109`; above it ESI becomes 0x83 and EDI gains 0xF. The buffer is then
  drawn at ESI whatever the compare answered (FUN_00502320, three stack words y, 4, 0). An
  empty buffer leaves EBX 0, ESI x, EDI y and draws nothing.
- Second buffer 0x7bc850: FUN_00501820's width is stored over the caller's [EBP+8] *before*
  wide_length gates the block, so the tail reads it even when the block is skipped. When it
  reads at least one unit, the same compare runs on `stored + ESI + EBX - 0x83` and can shift
  again; that draw passes x = ESI + EBX.
- The tail always runs: FUN_0047b450 with EAX 4, ECX y and EDX `stored + ESI + EBX - 0x83`,
  no stack words (plain RET at its entry and exit). Its answer becomes this function's EAX.
  POP EDI/ESI/EBX restore the caller's registers on both exits.

FUN_00526800 runs for real over each buffer's u16 units; FUN_00501820, FUN_00502320 and
FUN_0047b450 are hooked with this case's answers. The claim: both gate conditions, the two
signed comparisons with their 0x83 / 0x109 margins, the shifted y reaching the draws, the
width stored over [EBP+8] feeding both later expressions, the tail arguments and the restored
registers.

# gaps-runs: 0047b4f0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX,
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
FUNC = 0x0047B4F0
TEXT_WIDTH = 0x00501820
TEXT_DRAW = 0x00502320
TAIL_CALL = 0x0047B450
BUF_A = 0x007BB5F8
BUF_B = 0x007BC850
SCREEN_WIDTH = 0x0071146C
CALL_LIMIT = 50000

WORD_MASK = 0xFFFFFFFF
RIGHT_MARGIN = 0x83
LINE_DROP = 0xF
SCREEN_MARGIN = 0x109
MARKER = 0x2A2A

CLAIMS = (
    "first_gate_ignores_the_buffer_length",
    "first_line_never_wraps",
    "first_wrap_margin_is_one_unit_short",
    "first_wrap_compare_unsigned",
    "first_wrap_bound_keeps_the_screen_margin",
    "wrapped_first_line_is_not_drawn",
    "second_line_never_wraps",
    "second_draw_uses_only_the_current_x",
    "stored_width_stays_the_caller_x",
    "tail_skipped_when_the_first_buffer_is_empty",
    "tail_y_is_the_unshifted_one",
    "caller_registers_keep_the_working_values",
    "returned_value_is_the_line_count",
)


class CaseFailure(Exception):
    pass


def signed(value):
    """Read a 32-bit word as a signed value."""
    return value - 0x100000000 if value & 0x80000000 else value


def past_the_edge(base, screen, claim=None):
    """`base - 0x83 > [0x71146c] - 0x109`, read signed on the word; base is x + a width."""
    margin = RIGHT_MARGIN - 1 if claim == "first_wrap_margin_is_one_unit_short" else RIGHT_MARGIN
    bound = screen if claim == "first_wrap_bound_keeps_the_screen_margin" else (screen - SCREEN_MARGIN) & WORD_MASK
    left = (base - margin) & WORD_MASK
    return (left > bound) if claim == "first_wrap_compare_unsigned" else signed(left) > signed(bound)


def edge_case(x, y, first, second, width_a, width_b, delta, tail_answer):
    """A case whose bound sits `delta` past the first buffer's left edge."""
    edge = (x + width_a - RIGHT_MARGIN) & WORD_MASK
    screen = (edge + SCREEN_MARGIN + delta) & WORD_MASK
    return (x, y, first, second, width_a, width_b, screen, tail_answer)


def model(case, claim=None):
    """The widths measured, the draws, the tail call and the registers a caller can see."""
    x_in, y_in, first, second, width_a, width_b, screen, tail_answer = case
    esi, edi = x_in & WORD_MASK, y_in & WORD_MASK
    draws, tail, widths = [], [], [BUF_B]

    measured_first = bool(first) or claim == "first_gate_ignores_the_buffer_length"
    if measured_first:
        widths.insert(0, BUF_A)
        width_first = width_a & WORD_MASK
        wrapped = past_the_edge((esi + width_first) & WORD_MASK, screen, claim)
        if wrapped and claim != "first_line_never_wraps":
            esi, edi = RIGHT_MARGIN, (edi + LINE_DROP) & WORD_MASK
        if not (wrapped and claim == "wrapped_first_line_is_not_drawn"):
            draws.append((BUF_A, esi, (edi, 4, 0)))
    else:
        width_first = 0

    stored = x_in & WORD_MASK if claim == "stored_width_stays_the_caller_x" else width_b & WORD_MASK

    if second:
        wrapped = past_the_edge((stored + esi + width_first) & WORD_MASK, screen)
        if wrapped and claim != "second_line_never_wraps":
            esi, edi = RIGHT_MARGIN, (edi + LINE_DROP) & WORD_MASK
        draw_x = (esi + width_first) & WORD_MASK
        if claim == "second_draw_uses_only_the_current_x":
            draw_x = esi
        draws.append((BUF_B, draw_x, (edi, 4, 0)))

    left = (stored + esi + width_first - RIGHT_MARGIN) & WORD_MASK
    if not (claim == "tail_skipped_when_the_first_buffer_is_empty" and not first):
        tail.append((4, edi if claim != "tail_y_is_the_unshifted_one" else y_in & WORD_MASK, left))

    eax = tail_answer & WORD_MASK if claim != "returned_value_is_the_line_count" else len(first)
    working = (esi, edi, width_first)
    registers = working if claim == "caller_registers_keep_the_working_values" else (x_in & WORD_MASK, y_in & WORD_MASK, MARKER)
    return widths, draws, tail, eax, registers


def write_text(machine, addr, units):
    """Store one case's u16 text with its terminating zero word."""
    body = struct.pack("<" + "H" * len(units), *units) if units else b""
    machine.mu.mem_write(addr, body + b"\x00\x00")


def fixed_cases():
    """Hand-picked cases: empty buffers, both on and off the bound, wrapped words."""
    return [
        edge_case(0x40, 0x100, (0x61, 0x62), (0x63,), 0x200, 0x80, -1, 0x11),   # one past the bound
        edge_case(0x40, 0x100, (0x61, 0x62), (0x63,), 0x200, 0x80, 0, 0x12),    # exactly on it
        edge_case(0xC0, 0xE0, (0x61,), (0x62, 0x63), 0xF7DE, 0x1C, 1, 0x13),    # one short of it
        edge_case(0x40, 0x100, (), (0x63,), 0x200, 0x80, 0, 0x14),              # first buffer empty
        edge_case(0x40, 0x100, (0x61,), (), 0x00, 0x80, 0, 0x15),               # its width reads zero
        edge_case(0x40, 0x100, (), (), 0x200, 0x80, 0, 0x16),                   # both empty: the tail still runs
        (0xC0, 0xE0, (0x64,), (0x65,), 0x80000000, 0x80000000, 0xF8E7, 0x17),   # high-bit words
        (0x7FFFFFFF, 0x7FFFFFFF, (0x61, 0x62), (0x63, 0x64), 0x100, 0x100, 0x80000000, 0x18),
        (0x0000, 0x0000, (0x0A,), (), 0x20, 0x20, 0x00, 0x19),                  # zero bound after the wrap
        edge_case(0x1234, 0x5678, (0x61, 0x61), (0x62,), 0xF7DE, 0x1C, 0, 0x1A),
    ]


def random_cases(count, seed):
    """Random buffers and widths with each case's bound on, at or beside its edge."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        x = rng.choice([rng.randrange(-0x140, 0x320), rng.randrange(WORD_MASK)])
        y = rng.choice([rng.randrange(0, 0x320), rng.randrange(WORD_MASK)])

        def text():
            """Zero to three units."""
            return tuple(rng.randrange(1, 0x2200) for _ in range(rng.randrange(3)))
        width_a = rng.choice([rng.randrange(0, 0x320), rng.randrange(WORD_MASK)])
        width_b = rng.choice([rng.randrange(0, 0x320), rng.randrange(WORD_MASK)])
        cases.append(edge_case(x, y, text(), text(), width_a, width_b,
                               rng.choice((-2, -1, 0, 1, 2)), rng.randrange(WORD_MASK)))
    return cases


def verify(machine, seen, case, claim=None):
    """Run one case and diff the recorded calls against the model."""
    x_in, y_in, first, second, width_a, width_b, screen, tail_answer = case
    write_text(machine, BUF_A, first)
    write_text(machine, BUF_B, second)
    machine.w32(SCREEN_WIDTH, screen)

    seen["widths"].clear()
    seen["draws"].clear()
    seen["tail"].clear()
    seen["answers"] = {BUF_A: width_a & WORD_MASK, BUF_B: width_b & WORD_MASK}
    seen["tail_answer"] = tail_answer & WORD_MASK

    eax = machine.call(
        FUNC, x_in & WORD_MASK, y_in & WORD_MASK, limit=CALL_LIMIT,
        regs={"esi": x_in & WORD_MASK, "edi": y_in & WORD_MASK, "ebx": MARKER},
    )

    want_widths, want_draws, want_tail, want_eax, want_registers = model(case, claim)
    diffs = []
    if seen["widths"] != want_widths:
        diffs.append(f"widths={seen['widths']} want {want_widths}")
    if seen["draws"] != want_draws:
        diffs.append(f"draws={seen['draws']} want {want_draws}")
    if seen["tail"] != want_tail:
        diffs.append(f"tail={seen['tail']} want {want_tail}")
    if eax != want_eax:
        diffs.append(f"eax={eax:#x} want {want_eax:#x}")

    mu = machine.mu
    for name, register, want in zip(("esi", "edi", "ebx"), (UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBX), want_registers):
        got = mu.reg_read(register)
        if got != want:
            diffs.append(f"{name}={got:#x} want {want:#x}")
    expected_end = emu.STACK + emu.STACK_SIZE - 0x1000
    if mu.reg_read(UC_X86_REG_ESP) != expected_end:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {expected_end:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, seen, cases, claim=None):
    for case in cases:
        verify(machine, seen, case, claim)


def install(machine, seen):
    """Answer the width, draw and tail calls; record what each got."""

    def width(callee):
        """FUN_00501820: this case's pixel width for ECX's buffer."""
        buffer = callee.mu.reg_read(UC_X86_REG_ECX)
        seen["widths"].append(buffer)
        return seen["answers"][buffer]

    def draw(callee):
        """FUN_00502320: remember the buffer, its x and the caller's three stack words."""
        buffer = callee.mu.reg_read(UC_X86_REG_ECX)
        left = callee.mu.reg_read(UC_X86_REG_EDX)
        seen["draws"].append((buffer, left, (callee.arg(0), callee.arg(1), callee.arg(2))))
        return 0

    def tail(callee):
        """FUN_0047b450 takes three register arguments and no stack words."""
        seen["tail"].append((
            callee.mu.reg_read(UC_X86_REG_EAX),
            callee.mu.reg_read(UC_X86_REG_ECX),
            callee.mu.reg_read(UC_X86_REG_EDX),
        ))
        return seen["tail_answer"]

    machine.hook(TEXT_WIDTH, width, 0)
    machine.hook(TEXT_DRAW, draw, 3)
    machine.hook(TAIL_CALL, tail, 0)


def main():
    """Run the cases and the planted-defect check."""
    parser = argparse.ArgumentParser(description="Oracle for FUN_0047b4f0 (chat_line_wrap_draw)")
    parser.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    parser.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    parser.add_argument("--seed", type=int, default=20261223, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = parser.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    seen = {"widths": [], "draws": [], "tail": [], "answers": {}, "tail_answer": 0}
    install(machine, seen)
    cases = random_cases(args.count, args.seed)
    run_suite(machine, seen, cases)
    print(f"FUN_0047b4f0 (chat_line_wrap_draw): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, seen, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())