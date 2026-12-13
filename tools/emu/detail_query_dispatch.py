# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004e5a20 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python detail_query_dispatch.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004e5a20

`FUN_004e5a20` answers a detail query on an object. EAX holds the object and two
stack words come in: the selector at `[EBP+0x8]` and the wide-character output
buffer at `[EBP+0xc]`. A 0x200-byte local buffer is zeroed first, then
`selector - 0x11` indexes a 43-byte table at `0x4e5e64` whose values pick an
entry of the dword table at `0x4e5e28`; a selector outside 0x11..0x3b, or a
table value of 0x0e, returns 0 with the output untouched.

The entries:

- six return one field: 0x28 (selector 0x11), 0x70 (0x31), 0x58 (0x33), 0xa0
  (0x35), 0x40 (0x37) and 0x88 (0x3a and 0x3b).
- four format a pair of fields. Selector 0x30 guards on +0x70 and formats
  +0x60/+0x64, 0x32 guards on +0x58 and formats +0x48/+0x4c, 0x34 guards on
  +0xa0 and formats +0x90/+0x94, 0x36 guards on +0x40 and formats +0x30/+0x34.
  A zero guard returns 0. Otherwise the pair goes to `FUN_005269d0` with the
  format `FUN_00524a30` resolves for 0x1c/0x1d, 0x20/0x21, 0x22/0x23 or
  0x1e/0x1f: the first pointer below the second picks the format that takes
  two arguments, and the other comparison picks the one that takes a single
  argument.
- selector 0x39 divides: +0x88 zero returns 0, a divisor at +0x84 that is not
  above zero becomes 1, +0x80 is divided by it, the quotient scales the pair at
  +0x78/+0x7c, a magic multiply by 0x51eb851f with a `>> 3` and a sign fixup
  produces a third number, both pair members gain 0x80 and shift right by 8,
  and the format is 0x24 with two arguments or 0x25 with three.
- selector 0x18 returns 1 while the flag at +0x14 is set and otherwise the
  counter at +0x10.
- selectors 0x15..0x17 copy the buffer out and return 1 when the flag at +0x14
  is set; with the flag clear a zero +0x10 returns 0, `+0x00 >= +0x04` clears
  both and returns 0, and otherwise +0x14 becomes 1 and the format 0x27 takes
  the two fields.
- selector 0x12 builds a text: the strings 0xfa1, 0xf9b and 0xfa2 are resolved,
  an array is constructed, `FUN_00413a40` and `FUN_00526320` run, and with the
  field at +0x28 clear the call returns 0. Otherwise the output buffer receives
  0xfa2 by copy and 0xfa1, 0xf9b and 0x2727 appended after the array.

The tail copies the local buffer to the caller's output with `FUN_00526700`
(an append at the end of the destination) and returns 1.

The oracle answers the eight helpers with Python stubs that keep their own wide
text, and requires the call sequence with its arguments, the local buffer, the
output buffer, the object and the selector word to match the model.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4E5A20

MEMSET = 0x681EF0               # (dst, char, count), cdecl
STRING_FOR = 0x524A30           # ECX the string id, returns its text
WPRINTF = 0x5269D0              # (count, dst, fmt, ...), cdecl
WIDE_COPY = 0x5267E0            # ECX dst, EDX src: writes src at dst
WIDE_APPEND = 0x526700          # ECX dst, EDX src: writes src at the end of dst
ARRAY_FILL = 0x403040           # (dst, step, count, functor), stdcall, ret 0x10
LIST_BUILD = 0x413A40           # (dst, count, value, src), cdecl
WIDE_UNITS = 0x526320           # ECX dst, EDX src, count on the stack, ret 0x4

M32 = 0xFFFFFFFF
MAGIC = 0x51EB851F
ARRAY_FUNCTOR = 0x42F530
LIST_VALUE = 0x6D6454
ARRAY_STEP = 2
ARRAY_COUNT = 0xA
LIST_COUNT = 0xA
UNITS_COUNT = 9

# the call site (the instruction after the call) -> how many words that call pushes
WPRINTF_ARGS = {0x4E5AE0: 4, 0x4E5B05: 5, 0x4E5B3D: 4, 0x4E5B62: 5, 0x4E5B9A: 4,
                0x4E5BBF: 5, 0x4E5C00: 4, 0x4E5C25: 5, 0x4E5CB7: 5, 0x4E5CDC: 6,
                0x4E5D50: 5}

# the 43 bytes at 0x4e5e64, for selectors 0x11..0x3b
INDEX_TABLE = (0x00, 0x01, 0x0E, 0x0E, 0x02, 0x02, 0x02, 0x03,
               0x0E, 0x0E, 0x0E, 0x0E, 0x0E, 0x0E, 0x0E, 0x0E,
               0x0E, 0x0E, 0x0E, 0x0E, 0x0E, 0x0E, 0x0E, 0x0E,
               0x0E, 0x0E, 0x0E, 0x0E, 0x0E, 0x0E, 0x0E, 0x04,
               0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0E,
               0x0C, 0x0D, 0x0D)

# slot -> the field a plain entry returns
PLAIN = {0: 0x28, 5: 0x70, 7: 0x58, 9: 0xA0, 11: 0x40, 13: 0x88}
# slot -> (guard field, first pointer, second pointer, one-argument format, two-argument format)
PAIRS = {4: (0x70, 0x60, 0x64, 0x0E1C, 0x0E1D),
         6: (0x58, 0x48, 0x4C, 0x0E20, 0x0E21),
         8: (0xA0, 0x90, 0x94, 0x0E22, 0x0E23),
         10: (0x40, 0x30, 0x34, 0x0E1E, 0x0E1F)}

# the string ids the function resolves, and the text the stub answers each with
STRINGS = {0x0E1C: "alpha", 0x0E1D: "beta", 0x0E1E: "gamma", 0x0E1F: "delta",
           0x0E20: "epsilon", 0x0E21: "zeta", 0x0E22: "eta", 0x0E23: "theta",
           0x0E24: "iota", 0x0E25: "kappa", 0x0E27: "lambda",
           0x0F9B: "milk", 0x0FA1: "honey", 0x0FA2: "flour", 0x2727: "salt"}
STR_BASE = 0x2A000000           # where the oracle writes those texts

OBJ_SIZE = 0xB0
BUF_SIZE = 0x200
OUT_SIZE = 0x400
PATTERN = 0xA5

# Emu.call leaves ESP here; the prologue then builds the frame below it
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE_SP - 12
FRAME_EBP = ENTRY_SP - 4
BUFFER = FRAME_EBP - 0x220      # the 0x200-byte local buffer
ARRAY_SLOT = FRAME_EBP - 0x20   # what FUN_00403040 and FUN_00526320 write
LIST_SLOT = FRAME_EBP - 0xC     # what FUN_00413a40 writes
SELECTOR_SLOT = ENTRY_SP + 4    # [EBP+0x8], overwritten by the 0xfa2 text
OUT_SLOT = ENTRY_SP + 8         # [EBP+0xc]

FIELDS = (0x00, 0x04, 0x10, 0x14, 0x18, 0x28, 0x30, 0x34, 0x40, 0x48, 0x4C,
          0x58, 0x60, 0x64, 0x70, 0x78, 0x7C, 0x80, 0x84, 0x88, 0x90, 0x94, 0xA0)

MUTATIONS = (
    "selector_range_wide",
    "index_table_shifted",
    "memset_count_half",
    "plain_field_shifted",
    "pair_guard_other",
    "pair_test_inverted",
    "pair_arguments_swapped",
    "pair_second_dropped",
    "pair_formats_swapped",
    "numeric_dividend_unsigned",
    "numeric_clamp_not_stored",
    "numeric_shift_dropped",
    "numeric_sign_dropped",
    "numeric_bias_dropped",
    "numeric_pair_shift_7",
    "numeric_formats_swapped",
    "flag_case_inverted",
    "flag_case_not_cleared",
    "flag_case_guard_dropped",
    "builder_guard_dropped",
    "builder_copy_dropped",
    "builder_append_order",
    "tail_dropped",
    "tail_returns_zero",
)


class CaseFailure(Exception):
    """A case the exe answered differently from the model."""


def s32(value):
    value &= M32
    return value - 0x100000000 if value & 0x80000000 else value


def str_ptr(ident):
    return STR_BASE + 0x40 * ident


def render(value):
    """What a printf argument looks like: a resolved text, or a signed number."""
    for ident, text in STRINGS.items():
        if value == str_ptr(ident):
            return text
    return str(s32(value))


def wide(text):
    return text.encode("utf-16-le") + b"\0\0"


def padded(text, size):
    data = wide(text)
    if len(data) > size:
        raise CaseFailure(f"the text {text!r} does not fit in {size} bytes")
    return data + b"\0" * (size - len(data))


def array_text(count, step, functor):
    return "A%02X%02X%02X" % (count & 0xFF, step & 0xFF, functor & 0xFF)


def list_text(value):
    return "L%04X" % (value & 0xFFFF)


def high32(left, right):
    return s32(((s32(left) * s32(right)) >> 32) & M32)


def sar32(value, count):
    return s32(value) >> count & M32


def idiv32(dividend, divisor):
    quotient = abs(s32(dividend)) // abs(s32(divisor))
    if (s32(dividend) < 0) != (s32(divisor) < 0):
        quotient = -quotient
    return quotient & M32


def mul32(left, right):
    return (s32(left) * s32(right)) & M32


def install(machine, state):
    """Answer the helpers FUN_004e5a20 calls, recording what it asked for."""

    def do_memset(e):
        dst, char, count = e.arg(0), e.arg(1), e.arg(2)
        state["events"].append(("memset", dst, char, count))
        state["held"][dst] = ""
        machine.mu.mem_write(dst, bytes([char & 0xFF]) * count)
        return dst

    def do_string_for(e):
        ident = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append(("str", ident))
        state["held"][str_ptr(ident)] = STRINGS[ident]
        machine.mu.mem_write(str_ptr(ident), wide(STRINGS[ident]))
        return str_ptr(ident)

    def do_printf(e):
        count, dst, fmt = e.arg(0), e.arg(1), e.arg(2)
        caller = e.r32(e.mu.reg_read(UC_X86_REG_ESP))
        args = [e.arg(i) for i in range(3, WPRINTF_ARGS[caller])]
        state["events"].append(("printf", count, dst, fmt) + tuple(args))
        text = (render(fmt) + "|" + "|".join(render(a) for a in args))[:count - 1]
        state["held"][dst] = text
        machine.mu.mem_write(dst, wide(text))
        return dst

    def do_copy(e):
        dst = e.mu.reg_read(UC_X86_REG_ECX)
        src = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("copy", dst, src))
        state["held"][dst] = state["held"][src]
        machine.mu.mem_write(dst, wide(state["held"][src]))
        return dst

    def do_append(e):
        dst = e.mu.reg_read(UC_X86_REG_ECX)
        src = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("append", dst, src))
        held = state["held"].get(dst, "")
        state["held"][dst] = held + state["held"][src]
        machine.mu.mem_write(dst + 2 * len(held), wide(state["held"][src]))
        return dst

    def do_array(e):
        dst, step, count, functor = e.arg(0), e.arg(1), e.arg(2), e.arg(3)
        state["events"].append(("array", dst, step, count, functor))
        state["held"][dst] = array_text(count, step, functor)
        machine.mu.mem_write(dst, wide(state["held"][dst]))
        return dst

    def do_list(e):
        dst, count, value, src = e.arg(0), e.arg(1), e.arg(2), e.arg(3)
        state["events"].append(("list", dst, count, value, src))
        state["held"][dst] = list_text(value)
        machine.mu.mem_write(dst, wide(state["held"][dst]))
        return dst

    def do_units(e):
        dst = e.mu.reg_read(UC_X86_REG_ECX)
        src = e.mu.reg_read(UC_X86_REG_EDX)
        count = e.arg(0)
        state["events"].append(("units", dst, src, count))
        state["held"][dst] = state["held"][src][:count]
        machine.mu.mem_write(dst, wide(state["held"][dst]))
        return dst

    machine.hook(MEMSET, do_memset, 0)
    machine.hook(STRING_FOR, do_string_for, 0)
    machine.hook(WPRINTF, do_printf, 0)
    machine.hook(WIDE_COPY, do_copy, 0)
    machine.hook(WIDE_APPEND, do_append, 0)
    machine.hook(ARRAY_FILL, do_array, 4)
    machine.hook(LIST_BUILD, do_list, 0)
    machine.hook(WIDE_UNITS, do_units, 1)


def plan(case, mutation=None):
    """What FUN_004e5a20 decides on this selector and these fields."""
    events = []
    words = struct.unpack("<%dI" % (OBJ_SIZE // 4), case["block"])
    fields = {4 * i: words[i] for i in range(len(words))}
    buffer = ""
    out = ""
    selector = case["selector"]
    word = selector

    def done(eax):
        return dict(events=events, fields=fields, buffer=buffer, out=out,
                    eax=eax, word=word)

    def tail():
        nonlocal out
        if mutation != "tail_dropped":
            events.append(("append", case["out"], BUFFER))
            out = buffer
        return done(0 if mutation == "tail_returns_zero" else 1)

    def format(ident, args):
        """Resolve the format with FUN_00524a30, then fill the local buffer."""
        nonlocal buffer
        events.append(("str", ident))
        text = (STRINGS[ident] + "|" + "|".join(render(a) for a in args))[:0xFF]
        events.append(("printf", 0x100, BUFFER, str_ptr(ident)) + tuple(args))
        buffer = text

    events.append(("memset", BUFFER, 0, BUF_SIZE))
    if mutation == "memset_count_half":
        events[-1] = ("memset", BUFFER, 0, BUF_SIZE // 2)

    index = (selector - 0x11) & M32
    limit = 0x2B if mutation == "selector_range_wide" else 0x2A
    if index > limit:
        return done(0)
    slot = INDEX_TABLE[index] if index < len(INDEX_TABLE) else 0x00
    if mutation == "index_table_shifted":
        slot = INDEX_TABLE[(index + 1) % len(INDEX_TABLE)]
    if slot == 0x0E:
        return done(0)

    if slot in PLAIN:
        offset = PLAIN[slot]
        if mutation == "plain_field_shifted":
            offset += 4
        return done(fields[offset])

    if slot in PAIRS:
        guard, first, second, one, two = PAIRS[slot]
        if mutation == "pair_guard_other":
            guard = 0x70 if guard != 0x70 else 0x40
        if fields[guard] == 0:
            return done(0)
        low, high = fields[first], fields[second]
        if mutation == "pair_test_inverted":
            ordered = s32(low) >= s32(high)
        else:
            ordered = s32(low) < s32(high)
        if ordered:
            ident, args = two, (low, high)
        else:
            ident, args = one, (high,)
        if mutation == "pair_arguments_swapped":
            args = tuple(reversed(args))
        if mutation == "pair_second_dropped":
            args = args[:1]
        if mutation == "pair_formats_swapped":
            ident = one if ident == two else two
        format(ident, args)
        return tail()

    if slot == 12:
        if fields[0x88] == 0:
            return done(0)
        divisor = fields[0x84]
        if s32(divisor) <= 0:
            divisor = 1
            if mutation != "numeric_clamp_not_stored":
                fields[0x84] = 1
        if mutation == "numeric_dividend_unsigned":
            quotient = (fields[0x80] // divisor) & M32
        else:
            quotient = idiv32(fields[0x80], divisor)
        fields[0x80] = quotient
        left = mul32(fields[0x78], quotient)
        right = mul32(fields[0x7C], quotient)
        scaled = high32(quotient, MAGIC)
        if mutation != "numeric_shift_dropped":
            scaled = sar32(scaled, 3)
        value = scaled if mutation == "numeric_sign_dropped" else ((scaled >> 31) + scaled) & M32
        bias = 0 if mutation == "numeric_bias_dropped" else 0x80
        shift = 7 if mutation == "numeric_pair_shift_7" else 8
        left = sar32(left + bias, shift)
        right = sar32(right + bias, shift)
        fields[0x78], fields[0x7C] = left, right
        ordered = s32(left) >= s32(right)
        if mutation == "numeric_formats_swapped":
            ordered = not ordered
        if ordered:
            format(0x0E24, (right, value))
        else:
            format(0x0E25, (left, right, value))
        return tail()

    if slot == 3:
        if mutation == "flag_case_inverted":
            set_flag = not fields[0x14]
        else:
            set_flag = bool(fields[0x14])
        return done(1 if set_flag else fields[0x10])

    if slot == 2:
        if fields[0x14] and mutation != "flag_case_guard_dropped":
            return tail()
        if fields[0x10] == 0:
            return done(0)
        low, high = fields[0x00], fields[0x04]
        if s32(low) >= s32(high):
            if mutation != "flag_case_not_cleared":
                fields[0x14] = 0
                fields[0x10] = 0
            return done(0)
        fields[0x14] = 1
        format(0x0E27, (low, high))
        return tail()

    # slot 1, selector 0x12
    events.append(("str", 0xFA1))
    events.append(("str", 0xF9B))
    events.append(("str", 0xFA2))
    word = str_ptr(0xFA2)
    events.append(("array", ARRAY_SLOT, ARRAY_STEP, ARRAY_COUNT, ARRAY_FUNCTOR))
    events.append(("list", LIST_SLOT, LIST_COUNT, LIST_VALUE, fields[0x18]))
    array = list_text(LIST_VALUE)[:UNITS_COUNT]
    events.append(("units", ARRAY_SLOT, LIST_SLOT, UNITS_COUNT))
    if fields[0x28] == 0 and mutation != "builder_guard_dropped":
        return done(0)
    if mutation != "builder_copy_dropped":
        events.append(("copy", BUFFER, str_ptr(0xFA2)))
        buffer = STRINGS[0xFA2]
    order = ((ARRAY_SLOT, array, None), (str_ptr(0xFA1), STRINGS[0xFA1], None),
             (str_ptr(0xF9B), STRINGS[0xF9B], None),
             (str_ptr(0x2727), STRINGS[0x2727], 0x2727))
    if mutation == "builder_append_order":
        order = (order[0], order[2], order[1], order[3])
    for source, text, ident in order:
        if ident is not None:
            events.append(("str", ident))
        events.append(("append", BUFFER, source))
        buffer += text
    return tail()


def build(machine, selector, fields, rng=None):
    """One object, one output buffer and the words the call receives."""
    block = bytearray(OBJ_SIZE)
    if rng is not None:
        for offset in range(0, OBJ_SIZE, 4):
            struct.pack_into("<I", block, offset, rng.randrange(1 << 32))
    for offset, value in fields.items():
        struct.pack_into("<I", block, offset, value & M32)
    obj = machine.alloc(OBJ_SIZE)
    machine.mu.mem_write(obj, bytes(block))
    out = machine.alloc(OUT_SIZE)
    return dict(selector=selector, block=bytes(block), obj=obj, out=out)


def run_case(machine, state, case, mutation=None):
    """One call of the function, then the model's verdict on it."""
    state["events"] = []
    state["held"] = {}
    machine.mu.mem_write(case["obj"], case["block"])
    machine.mu.mem_write(case["out"], b"\0" * OUT_SIZE)
    machine.mu.mem_write(BUFFER - 0x100, bytes([PATTERN]) * (OUT_SIZE + 0x140))

    machine.call(ADDR, case["selector"], case["out"], regs={"eax": case["obj"]},
                 limit=4_000_000)
    want = plan(case, mutation)

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    got = machine.mu.reg_read(UC_X86_REG_EAX)
    if got != want["eax"]:
        raise CaseFailure(f"EAX = {got:#x}, want {want['eax']:#x}")

    if state["events"] != want["events"]:
        got_events, want_events = state["events"], want["events"]
        index = next((i for i in range(min(len(got_events), len(want_events)))
                      if got_events[i] != want_events[i]),
                     min(len(got_events), len(want_events)))
        got = got_events[index] if index < len(got_events) else None
        expected = want_events[index] if index < len(want_events) else None
        raise CaseFailure(f"call {index} differs:\n  got  {got}\n  want {expected}")

    block = bytearray(case["block"])
    for offset, value in want["fields"].items():
        struct.pack_into("<I", block, offset, value & M32)
    got_block = machine.read(case["obj"], OBJ_SIZE)
    if got_block != bytes(block):
        diff = next(i for i in range(OBJ_SIZE) if got_block[i] != block[i])
        raise CaseFailure(f"the object differs at {diff:#x}: "
                          f"got {got_block[diff]:#02x}, want {block[diff]:#02x}")

    got_buffer = machine.read(BUFFER, BUF_SIZE)
    if got_buffer != padded(want["buffer"], BUF_SIZE):
        diff = next(i for i in range(BUF_SIZE)
                    if got_buffer[i] != padded(want["buffer"], BUF_SIZE)[i])
        raise CaseFailure(f"the local buffer differs at {diff:#x}")
    got_out = machine.read(case["out"], OUT_SIZE)
    if got_out != padded(want["out"], OUT_SIZE):
        diff = next(i for i in range(OUT_SIZE) if got_out[i] != padded(want["out"], OUT_SIZE)[i])
        raise CaseFailure(f"the output buffer differs at {diff:#x}")

    stack = machine.mu.reg_read(UC_X86_REG_ESP)
    if stack - 8 != SELECTOR_SLOT:
        raise CaseFailure(f"ESP {stack:#x} is not where the model expects")
    if machine.r32(SELECTOR_SLOT) != want["word"]:
        raise CaseFailure(f"the selector word is {machine.r32(SELECTOR_SLOT):#x}, "
                          f"want {want['word']:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--exe", type=Path, default=None)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=11)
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
    if machine.brk >= STR_BASE:
        raise SystemExit("the oracle heap reaches the string arena")
    state = {}
    install(machine, state)

    fixed = [(0x10, {0x28: 0x4321}), (0x3C, {0x28: 0x4321}), (0x13, {}),
             (0x11, {0x28: 0x1234}),
             (0x31, {0x70: 0x77}), (0x3A, {0x88: 0x89}),
             (0x30, {0x70: 1, 0x60: 5, 0x64: 9}),
             (0x30, {0x70: 1, 0x60: 9, 0x64: 5}),
             (0x30, {0x70: 0}),
             (0x32, {0x58: 1, 0x48: str_ptr(0x0E20), 0x4C: 7}),
             (0x34, {0xA0: 1, 0x90: -3, 0x94: -4}),
             (0x36, {0x40: 1, 0x30: 4, 0x34: 4}),
             (0x39, {0x88: 1, 0x84: 3, 0x80: 100, 0x78: 1000, 0x7C: 2000}),
             (0x39, {0x88: 1, 0x84: 0, 0x80: -7, 0x78: -1000, 0x7C: 0x7FFFFFFF}),
             (0x39, {0x88: 1, 0x84: 3, 0x80: -100, 0x78: 7, 0x7C: 9}),
             (0x39, {0x88: 0}),
             (0x18, {0x14: 1, 0x10: 5}), (0x18, {0x14: 0, 0x10: 5}),
             (0x15, {0x14: 1}), (0x15, {0x14: 0, 0x10: 0}),
             (0x16, {0x14: 0, 0x10: 3, 0x00: 9, 0x04: 4}),
             (0x17, {0x14: 0, 0x10: 3, 0x00: -4, 0x04: 2}),
             (0x12, {0x28: 0, 0x18: 0x11223344}),
             (0x12, {0x28: 1, 0x18: 0x2233}),
             (0x33, {0x58: 0x58}), (0x35, {0xA0: 1}), (0x37, {0x40: 2})]
    cases = [build(machine, selector, fields) for selector, fields in fixed]

    rng = random.Random(args.seed)
    pool = [0, 1, -1, 2, -2, 0x7FFFFFFF, -0x80000000, 0x100, str_ptr(0x0E1C),
            str_ptr(0x0FA1), 0x12345678]
    for _ in range(max(0, args.count - len(cases))):
        selector = rng.choice([rng.randrange(0x11, 0x3C), rng.randrange(0x100),
                               rng.randrange(0x11, 0x3C)])
        fields = {offset: rng.choice(pool) for offset in FIELDS}
        cases.append(build(machine, selector, fields, rng))

    for index, case in enumerate(cases):
        try:
            run_case(machine, state, case, None)
        except CaseFailure as error:
            raise SystemExit(f"case {index}: FAIL: {error}") from error
    print(f"ok: {len(cases)} cases")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught_at = None
            for index, case in enumerate(cases):
                try:
                    run_case(machine, state, case, mutation)
                except CaseFailure:
                    caught_at = index
                    break
            if caught_at is None:
                raise SystemExit(f"mutant {mutation}: not caught")
            print(f"mutant {mutation}: caught by case {caught_at}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()