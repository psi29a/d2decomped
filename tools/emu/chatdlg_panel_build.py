# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0043ddd0 (chatdlg_panel_build) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chatdlg_panel_build.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043ddd0

FUN_0043ddd0 builds the chat screen's control set. It takes no argument and
returns nothing; everything it does goes through the globals it writes and the
collaborators it calls.

It clears the seventeen control slots DAT_0077b058..DAT_0077b098, resolves seven
control descriptions through FUN_004f93c0 into DAT_0077b070..DAT_0077b080 and
DAT_0077b094/DAT_0077b098, disables the one at DAT_0077b074 with
FUN_004f96f0(handle, 0), fills the two slots DAT_0077b050/DAT_0077b054 from the
descriptions at 0x70d180 and 0x70d1b0 with a stride of 0x30, and resolves
0x70d1e0 into DAT_0077bc40.

It then builds a narrow text out of the frontend record DAT_0077bbd8: the
string FUN_005068a0 picks from the record's +0x1ee byte and the +0x1ef word,
copied over a buffer that starts empty, followed by the record's +0xbd string.
That text goes to DAT_0077bc40 through FUN_004fcff0 together with bit 2 of the
record's +0x3cb byte. Next the record's +0x1ee byte picks a message through
FUN_0043dd00 into a 200-byte wide buffer, the record's +0x3c1 byte (or 1 when
it is 0) is formatted with the " %d " string at 0x6d4e24 into a narrow buffer
that starts as the message text, narrowed to nine wide units, and the three
pieces — the string 0xfd9, the number and the message — are concatenated wide
into a 200-byte buffer that DAT_0077bc40 receives through FUN_004fc9b0 with
three zero arguments. The string 0x2b74 follows, then one of 0x2b75, 0x1424,
0x1423 or 0x1422 chosen by ((+0x1ef >> 8) & 0x1f) divided by
((+0x1ef & 0x20) | 0x80) >> 5. Finally 0x70d2a0 resolves into
DAT_0077bd98 and, when that handle is not null, receives the string 0x2b73.

The transcription below mirrors the disassembly of 0x43ddd0..0x43e123. The
collaborators are hooked as black boxes: FUN_004f93c0 with nstack 1 (its
descriptions are read off the stack), FUN_004f96f0 with nstack 0,
FUN_005068a0 with nstack 4, FUN_004fcff0 with nstack 1, FUN_004fc9b0 with
nstack 3, FUN_00524a30 and FUN_0043dd00 with nstack 0, and the CRT sprintf at
0x6823fd with nstack 0 because its caller pops the three pushes. The three
string helpers FUN_00526700, FUN_005267e0 and FUN_00526f20 run as game.exe's
own code, so the wide buffer handed to FUN_004fc9b0 is the real concatenation.
The oracle compares the resolve order, the collaborator logs, the globals after
the run and the returned word.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43DDD0
NAME = "chatdlg_panel_build"
CALL_LIMIT = 400_000
SENTINEL = 0x5A5B5C5D

RECORD_SIZE = 0x500
G_RECORD = 0x77BBD8          # DAT_0077bbd8, the frontend record
G_SLOTS = 0x77B050           # DAT_0077b050 and DAT_0077b054
G_ROW = 0x77B058             # DAT_0077b058 .. DAT_0077b098
G_BOX = 0x77BC40             # DAT_0077bc40
G_INPUT = 0x77BD98           # DAT_0077bd98
ROW_COUNT = 17
SLOT_COUNT = 2

RESOLVE = 0x4F93C0           # FUN_004f93c0, ret 4
ENABLE = 0x4F96F0            # FUN_004f96f0, plain ret
PICK = 0x5068A0              # FUN_005068a0, ret 0x10
SET_NARROW = 0x4FCFF0        # FUN_004fcff0, ret 4
ADD_LINE = 0x4FC9B0          # FUN_004fc9b0, ret 0xc
STRING = 0x524A30            # FUN_00524a30, plain ret
MESSAGE = 0x43DD00           # FUN_0043dd00, plain ret
SPRINTF = 0x6823FD           # the CRT sprintf, cdecl, the caller pops

DESCRIPTORS = (0x70CF70, 0x70CFA0, 0x70CFD0, 0x70D000, 0x70D030,
               0x70D120, 0x70D150, 0x70D180, 0x70D1B0, 0x70D1E0, 0x70D2A0)
ROW_OF = {0x77B070: 6, 0x77B074: 7, 0x77B078: 8, 0x77B07C: 9,
          0x77B080: 10, 0x77B094: 15, 0x77B098: 16}
TITLE_ID = 0x0FD9
STATUS_ID = 0x2B74
EMPTY_ID = 0x2B75
LADDER = (EMPTY_ID, 0x1424, 0x1423, 0x1422)
INPUT_ID = 0x2B73
NARROW_COUNT = 9
FMT_ADDRESS = 0x6D4E24

NAME_OFFSET = 0xBD
INDEX_OFFSET = 0x1EE
FLAGS_OFFSET = 0x1EF
COUNT_OFFSET = 0x3C1
SHOTS_OFFSET = 0x3CB

MUTATIONS = (
    "row_clear_skip", "row_clear_start_off", "slot_count_one", "slot_stride",
    "enable_missing", "enable_flag_one", "enable_target", "desc_order_swap",
    "box_resolve_first", "pick_index_off", "pick_arg_swap", "pick_arg_mask",
    "pick_null_ignored", "strcpy_skip", "strcat_skip", "strcat_offset",
    "narrow_bit_off", "narrow_bit_raw", "message_index_off", "message_skip",
    "sprintf_zero_kept", "sprintf_fmt_off", "narrow_count_four",
    "title_id_off", "concat_order", "line_args_one", "status_id_swap",
    "divisor_no_shift", "dividend_low", "ladder_permute", "ladder_tail",
    "input_null_ignored", "input_id_swap", "input_arg_zero", "line_box_wrong",
)


class Case:
    """One run's inputs: the record fields plus the handles the resolver hands out."""

    def __init__(self, name=b"", index=0, flags=0, count=0, shots=0,
                 pick_null=False, input_null=False, handles=None, label=""):
        self.name = bytes(name)
        self.index = index & 0xFF
        self.flags = flags & 0xFFFF
        self.count = count & 0xFF
        self.shots = shots & 0xFF
        self.pick_null = pick_null
        self.input_null = input_null
        self.handles = list(handles) if handles is not None else [
            0x21000000 + 16 * i for i in range(len(DESCRIPTORS))]
        if input_null:
            self.handles[-1] = 0
        self.label = label

    @property
    def hi(self):
        return (self.flags >> 8) & 0x1F

    @property
    def low_flag(self):
        return self.flags & 4

    @property
    def wide_flag(self):
        return self.flags & 0x20

    @property
    def quotient(self):
        return self.hi // (((self.wide_flag | 0x80) >> 5))

    @property
    def ladder_id(self):
        return LADDER[min(self.quotient, 3)]

    @property
    def value(self):
        return self.count or 1


def pick_text(args):
    """The narrow string FUN_005068a0 hands back for its four arguments."""
    return b"P%02x%02x%02x%02x" % tuple(args)


def string_text(sid):
    """The wide string FUN_00524a30 hands back for a string id."""
    return ("S%04x" % sid).encode("utf-16-le")


def message_text(index):
    """The wide string FUN_0043dd00 writes for a message index."""
    return ("M%04x" % index).encode("utf-16-le")


def apply_format(fmt, value):
    """The slice of printf this function needs: literal bytes and one %d."""
    out = bytearray()
    i = 0
    while i < len(fmt):
        if fmt[i] == 0x25 and i + 1 < len(fmt) and fmt[i + 1] == 0x64:
            out += str(value).encode("latin-1")
            i += 2
            continue
        out.append(fmt[i])
        i += 1
    return bytes(out)


def narrow_units(src, count):
    """FUN_00526f20: zero-extend until the NUL or the count, then place a 0."""
    def at(i):
        return src[i] if i < len(src) else 0

    n = 0
    while n < count and at(n) != 0:
        n += 1
    if at(n) == 0:
        return list(src[:n]) + [0]
    return list(src[:count - 1]) + [0]


def wide_units(src):
    """The u16 units of a utf-16-le byte string."""
    return [int.from_bytes(src[i:i + 2], "little") for i in range(0, len(src), 2)]


def wide_copy_units(src):
    """FUN_005267e0: the units of src up to and including its 0."""
    return wide_units(src) + [0]


def wide_join(base, extra):
    """FUN_00526700: extra overwrites base's 0 and brings its own."""
    return base[:-1] + extra


def load_format(exe):
    data = Path(exe).read_bytes()
    start = FMT_ADDRESS - 0x400000
    end = data.index(b"\0", start)
    return data[start:end]


def reg(e, name):
    """A register of the running guest, read inside a hook."""
    return e.mu.reg_read(name)


class State:
    def __init__(self):
        self.case = None
        self.handles = []
        self.resolves = []
        self.enable = []
        self.pick = []
        self.narrow = []
        self.strings = []
        self.messages = []
        self.lines = []
        self.formats = []


class Rig:
    """The eight hooks, registered once, reading a per-run State."""

    def __init__(self, machine):
        self.machine = machine
        self.state = State()
        self.row_preset = [SENTINEL] * ROW_COUNT
        self.slot_preset = [SENTINEL] * SLOT_COUNT
        machine.hook(RESOLVE, self._resolve, 1)
        machine.hook(ENABLE, self._enable, 0)
        machine.hook(PICK, self._pick, 4)
        machine.hook(SET_NARROW, self._set_narrow, 1)
        machine.hook(ADD_LINE, self._add_line, 3)
        machine.hook(STRING, self._string, 0)
        machine.hook(MESSAGE, self._message, 0)
        machine.hook(SPRINTF, self._sprintf, 0)

    def _resolve(self, e):
        self.state.resolves.append(e.arg(0))
        return self.state.handles.pop(0) if self.state.handles else 0

    def _enable(self, e):
        self.state.enable.append((reg(e, UC_X86_REG_ECX), reg(e, UC_X86_REG_EDX)))
        return 0

    def _pick(self, e):
        args = tuple(e.arg(i) for i in range(4))
        self.state.pick.append(args)
        if self.state.case.pick_null:
            return 0
        return e.put(pick_text(args) + b"\0")

    def _set_narrow(self, e):
        handle = reg(e, UC_X86_REG_ECX)
        text = e.cstr(reg(e, UC_X86_REG_EDX))
        self.state.narrow.append((handle, text, e.arg(0)))
        return 0

    def _add_line(self, e):
        handle = reg(e, UC_X86_REG_ECX)
        text = wide_at(e, reg(e, UC_X86_REG_EDX))
        self.state.lines.append((handle, text, e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def _string(self, e):
        sid = reg(e, UC_X86_REG_ECX) & 0xFFFF
        self.state.strings.append(sid)
        return e.put(string_text(sid) + b"\0\0")

    def _message(self, e):
        index = reg(e, UC_X86_REG_EAX) & 0xFF
        data = message_text(index)
        e.mu.mem_write(reg(e, UC_X86_REG_ESI), data + b"\0\0")
        self.state.messages.append((index, data))
        return 0

    def _sprintf(self, e):
        dst, fmt_at, value = e.arg(0), e.arg(1), e.arg(2)
        out = apply_format(e.read(fmt_at, 16).split(b"\0")[0], value & 0xFFFFFFFF)
        e.mu.mem_write(dst, out + b"\0")
        self.state.formats.append((value & 0xFFFFFFFF, out))
        return len(out)

    def reset(self, case):
        machine = self.machine
        record = machine.alloc(RECORD_SIZE)
        machine.mu.mem_write(record + NAME_OFFSET, case.name + b"\0")
        machine.mu.mem_write(record + INDEX_OFFSET, bytes([case.index]))
        machine.mu.mem_write(record + FLAGS_OFFSET,
                             struct.pack("<H", case.flags))
        machine.mu.mem_write(record + COUNT_OFFSET, bytes([case.count]))
        machine.mu.mem_write(record + SHOTS_OFFSET, bytes([case.shots]))
        machine.w32(G_RECORD, record)
        machine.w32(G_BOX, SENTINEL)
        machine.w32(G_INPUT, SENTINEL)
        for i, value in enumerate(self.row_preset):
            machine.w32(G_ROW + 4 * i, value)
        for i, value in enumerate(self.slot_preset):
            machine.w32(G_SLOTS + 4 * i, value)
        state = State()
        state.case = case
        state.handles = list(case.handles)
        self.state = state


def wide_at(e, addr):
    out = bytearray()
    while True:
        word = e.r16(addr + len(out))
        if word == 0:
            return out.decode("utf-16-le")
        out += struct.pack("<H", word)


def model(case, fmt, mutation=None):
    """What FUN_0043ddd0 leaves behind for this case."""
    handles = list(case.handles)
    resolves = []

    order = list(range(len(DESCRIPTORS)))
    if mutation == "desc_order_swap":
        order[5], order[6] = order[6], order[5]

    def resolve():
        index = len(resolves)
        slot = order[index]
        resolves.append(DESCRIPTORS[slot])
        return handles[slot]

    row = [0] * ROW_COUNT
    slots = [0] * SLOT_COUNT
    if mutation == "row_clear_skip":
        row = [SENTINEL] * ROW_COUNT
    elif mutation == "row_clear_start_off":
        row = [SENTINEL] + [0] * (ROW_COUNT - 1)

    h70 = resolve()
    h74 = resolve()
    h78 = resolve()
    h7c = resolve()
    h80 = resolve()
    h94 = resolve()
    h98 = resolve()
    row[ROW_OF[0x77B070]] = h70
    row[ROW_OF[0x77B074]] = h74
    row[ROW_OF[0x77B078]] = h78
    row[ROW_OF[0x77B07C]] = h7c
    row[ROW_OF[0x77B080]] = h80
    row[ROW_OF[0x77B094]] = h94
    row[ROW_OF[0x77B098]] = h98

    enable = []
    target = h74 if mutation != "enable_target" else h70
    if mutation != "enable_missing":
        enable.append((target, 1 if mutation == "enable_flag_one" else 0))

    for i in range(1 if mutation == "slot_count_one" else SLOT_COUNT):
        slots[i] = handles[7 + i] if mutation != "slot_stride" else handles[7]
        resolves.append(DESCRIPTORS[7 + i])

    box = resolve()
    if mutation == "box_resolve_first":
        resolves = [DESCRIPTORS[9], *resolves[:9]]

    pick_args = (case.index, case.hi, case.low_flag, case.wide_flag)
    if mutation == "pick_index_off":
        pick_args = ((case.index - 1) & 0xFF, case.hi, case.low_flag, case.wide_flag)
    elif mutation == "pick_arg_swap":
        pick_args = (case.index, case.low_flag, case.hi, case.wide_flag)
    elif mutation == "pick_arg_mask":
        pick_args = (case.index, case.hi, case.flags & 0x10, case.wide_flag)
    pick = [pick_args]
    body = b"" if (case.pick_null or mutation == "strcpy_skip") else pick_text(pick_args)
    if mutation == "pick_null_ignored":
        body = pick_text(pick_args)

    name = case.name
    if mutation == "strcat_skip":
        name = b""
    elif mutation == "strcat_offset":
        name = case.name[1:] if case.name else b""
    text = (body + name).decode("latin-1")
    bit = (case.shots >> 2) & 1
    if mutation == "narrow_bit_off":
        bit = (case.shots >> 3) & 1
    elif mutation == "narrow_bit_raw":
        bit = case.shots
    narrow = [(box, text, bit)]

    index = case.index
    if mutation == "message_index_off":
        index = (case.flags >> 8) & 0xFF
    messages = [] if mutation == "message_skip" else [(index, message_text(index))]

    value = case.value
    if mutation == "sprintf_zero_kept":
        value = case.count
    fmt_bytes = fmt
    if mutation == "sprintf_fmt_off":
        fmt_bytes = fmt.lstrip(b" ")[:len(fmt) - 1] if fmt.endswith(b" ") else fmt
    out = apply_format(fmt_bytes, value)
    formats = [(value, out)]

    count = 4 if mutation == "narrow_count_four" else NARROW_COUNT
    number = narrow_units(out, count)
    title_id = TITLE_ID - 1 if mutation == "title_id_off" else TITLE_ID
    strings = [title_id]
    title = wide_copy_units(string_text(title_id))
    message = messages[0][1] if messages else b""
    message_units = wide_copy_units(message)
    parts = (title, message_units, number) if mutation == "concat_order" \
        else (title, number, message_units)
    buf = parts[0]
    for extra in parts[1:]:
        buf = wide_join(buf, extra)

    lines = []
    box_handle = h80 if mutation == "line_box_wrong" else box
    lines.append((box_handle, decode(buf),
                  1 if mutation == "line_args_one" else 0, 0, 0))

    status_id = STATUS_ID
    if mutation == "status_id_swap":
        status_id = EMPTY_ID
    strings.append(status_id)
    lines.append((box_handle, decode(string_text(status_id)), 0, 0, 0))

    hi = case.hi if mutation != "dividend_low" else (case.flags & 0x1F)
    divisor = ((case.wide_flag | 0x80) >> 5)
    if mutation == "divisor_no_shift":
        divisor = case.wide_flag | 0x80
    quotient = hi // divisor
    ladder = LADDER
    if mutation == "ladder_permute":
        ladder = (LADDER[0], LADDER[2], LADDER[1], LADDER[3])
    chosen = ladder[min(quotient, 3)]
    if mutation == "ladder_tail":
        chosen = ladder[2] if quotient >= 3 else chosen
    strings.append(chosen)
    lines.append((box_handle, decode(string_text(chosen)), 0, 0, 0))

    resolves.append(DESCRIPTORS[10])
    inbox = handles[10]
    if not case.input_null or mutation == "input_null_ignored":
        input_id = STATUS_ID if mutation == "input_id_swap" else INPUT_ID
        strings.append(input_id)
        lines.append((inbox, decode(string_text(input_id)),
                      0 if mutation == "input_arg_zero" else 3, 0, 0))

    return {
        "eax": 0,
        "resolves": resolves,
        "enable": enable,
        "pick": pick,
        "narrow": narrow,
        "strings": strings,
        "messages": messages,
        "lines": lines,
        "formats": formats,
        "row": row,
        "slots": slots,
        "box": box,
        "input": inbox,
    }


def decode(units):
    """The text a wide buffer holds: the units up to its first 0."""
    if isinstance(units, bytes):
        return units.decode("utf-16-le")
    out = []
    for unit in units:
        if unit == 0:
            break
        out.append(chr(unit))
    return "".join(out)


def run(machine, rig, case, fmt, mutation=None):
    rig.reset(case)
    eax = machine.call(FUNC, limit=CALL_LIMIT)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the panel builder did not return within the budget")
    got = {
        "eax": eax,
        "resolves": list(rig.state.resolves),
        "enable": list(rig.state.enable),
        "pick": list(rig.state.pick),
        "narrow": list(rig.state.narrow),
        "strings": list(rig.state.strings),
        "messages": list(rig.state.messages),
        "lines": list(rig.state.lines),
        "formats": list(rig.state.formats),
        "row": [machine.r32(G_ROW + 4 * i) for i in range(ROW_COUNT)],
        "slots": [machine.r32(G_SLOTS + 4 * i) for i in range(SLOT_COUNT)],
        "box": machine.r32(G_BOX),
        "input": machine.r32(G_INPUT),
    }
    want = model(case, fmt, mutation)
    for key in ("resolves", "enable", "pick", "narrow", "strings", "messages",
                "lines", "formats", "row", "slots", "box", "input", "eax"):
        if got[key] != want[key]:
            raise CaseFailure(f"{key}: got {got[key]!r} want {want[key]!r}")
    return got


class CaseFailure(Exception):
    pass


def fixed_cases():
    return [
        Case(label="bare"),
        Case(name=b"Channel", index=3, flags=0x0100, count=5, shots=0x04,
             label="a channel name"),
        Case(index=255, flags=0x0400, count=1, label="ladder one"),
        Case(flags=0x0800, count=255, shots=0x08, label="ladder two"),
        Case(flags=0x0C00, index=7, label="ladder three"),
        Case(flags=0x2C00, count=9, label="ladder past three"),
        Case(flags=0x2000, label="wide flag, quotient zero"),
        Case(flags=0x0400, label="wide divisor four, hi 4 (0x1424)"),
        Case(flags=0x0420, label="wide divisor five, hi 4 (0x2b75)"),
        Case(flags=0x2040 | 0x0500, label="wide flag, quotient one"),
        Case(flags=0x2A20, label="wide flag, quotient two"),
        Case(flags=0x2F20, count=64, label="wide flag, quotient three"),
        Case(pick_null=True, label="the pick gives nothing"),
        Case(input_null=True, label="the input slot is null"),
        Case(pick_null=True, input_null=True, label="both null"),
        Case(count=0, label="the count byte is zero"),
        Case(shots=0xFF, name=b"abc", label="every shot bit set"),
        Case(name=bytes(range(0x41, 0x59)), index=0x60, label="a long name"),
        Case(flags=0x00FF, label="the low flag byte is set"),
        Case(flags=0x1F00, label="the high field is at its top"),
    ]


def random_case(rng):
    alphabet = bytes(range(0x20, 0x7F))
    length = rng.randrange(0, 20)
    return Case(
        name=bytes(rng.choice(alphabet) for _ in range(length)),
        index=rng.randrange(0x100),
        flags=rng.randrange(0x10000),
        count=rng.randrange(0x100),
        shots=rng.randrange(0x100),
        pick_null=rng.random() < 0.15,
        input_null=rng.random() < 0.15,
        label="random",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(machine)
    fmt = load_format(exe)
    rng = random.Random(args.seed)
    fixed = [(case.label, case) for case in fixed_cases()]
    specs = list(fixed)
    specs += [(f"random {i}", random_case(rng))
              for i in range(max(0, args.count - len(fixed)))]

    failures = 0
    for index, (label, case) in enumerate(specs):
        try:
            run(machine, rig, case, fmt)
        except (CaseFailure, RuntimeError) as err:
            failures += 1
            print(f"case {index} ({label}): FAIL: {err}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"ok: {len(specs)} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed)} of them fixed)")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, (_label, case) in enumerate(specs):
                try:
                    run(machine, rig, case, fmt, mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"MUTATION NOT CAUGHT: {mutation}")
            elif caught_at >= len(fixed):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, "
                      f"not by a fixed case")
            else:
                print(f"caught FUN_{FUNC:08x}.{mutation}: case {caught_at} "
                      f"({specs[caught_at][0]})")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()