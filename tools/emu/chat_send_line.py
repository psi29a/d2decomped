# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004423b0 of game.exe 1.14d, the chat dialog's handler for a typed line,
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python chat_send_line.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004423b0

`FUN_004423b0` (`0x4423b0..0x44280e`, 1118 bytes) is the handler the chat
screen runs with the line a player typed (ECX).  It saves the line in the
history, then walks a ladder of command prefixes and runs the matching action.
Every callee is hooked here and the call sequence it produces is compared with
the model; both sides also keep the bytes of the frame, so the text handed to
each callee is checked and not only the order of the calls.

The command probes (`FUN_00442180` for `/r` and `/reply`, `FUN_0043e780` for
`/d2notify`), the interface calls through `DAT_0077b09c` and the IgnoreList
vtable results are scripted per case: the oracle checks the dispatch, so those
results come from the case.  `FUN_0043e6e0` (chat_prefix_compare) and
`FUN_0043f870` (chat_after_space) follow their real rule, so a random line
drives the ladder the way the game's own text does.  No MPQs are read.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4423B0
NAME = "chatdlg_typed_line"

# The command words the handler compares the line against, at their .rdata addresses.
CMD = {
    0x6D56D4: b"/r", 0x6D56CC: b"/reply", 0x6D56C0: b"/d2notify",
    0x6D56B0: b"/ignorepersist", 0x6D56A4: b"/ignore ", 0x6D5698: b"/squelch ",
    0x6D568C: b"/unignore ", 0x6D5680: b"/unsquelch ", 0x6D5674: b"/filtermsg ",
    0x6D5664: b"/unfiltermsg ", 0x6D5654: b"/homechannel ", 0x6D5640: b"/defaultchannel ",
    0x6D5638: b"/home ", 0x6D5630: b"/home",
}
SECTION, SECTION_NAME = 0x6CC8B8, b"Diablo II"
VALUE, VALUE_NAME = 0x6D5504, b"Default Channel"
VEC_KIND = 0x42F530       # the element kind the three vector constructors take
MSG_CANCEL = 0x43E6C0     # the callback FUN_00440140 gets with the unknown-command text
HOME_CHANNEL = b"home channel"

# Frame buffers, by their distance from EBP.
BUF_NAME = -0x20          # the channel name read from or written to the registry
BUF_TAIL = -0x14          # the 0x11-byte tail of an ignore-style command
BUF_TAIL2 = -0x13         # the same tail shifted by one, compared with the frontend record
BUF_UNITS = -0x64         # the tail widened (FUN_00526320, 0x22)
BUF_ARG = -0x578          # the first vector of the shared tail (0x208)
BUF_OUT = -0x988          # the formatted text of the shared tail (0x208)
BUF_LONG = -0x168         # the 0x104-byte tail of a filter command

SLOTS = (0x0, 0x4, 0xC, 0x10, 0x20, 0x24)          # the IgnoreList vtable slots used here
SLOT_ARGS = {0x0: 1, 0x4: 1, 0xC: 1, 0x10: 1, 0x20: 0, 0x24: 1}
RECORD_TEXT = b"frontend record"                     # the string at DAT_0077bbd8 + 0x8d


def after_space(line, size):
    """FUN_0043f870: the text after the first space, cut to size bytes."""
    cut = line.find(b" ")
    return b"" if cut < 0 else line[cut + 1:cut + size]


def prefix_compare(line, prefix):
    """FUN_0043e6e0: -1 when the line is shorter than the prefix, else the sign
    of the first case-folded difference over len(prefix) characters, 0 on a match."""
    if len(line) < len(prefix):
        return -1
    for a, b in zip(line, prefix, strict=False):
        low_a, low_b = chr(a).lower(), chr(b).lower()
        if low_a != low_b:
            return 1 if low_a > low_b else -1
    return 0


class Cursor:
    """Scripted results, taken in call order by the machine and by the model alike."""

    def __init__(self, values, default=0):
        self.values, self.default, self.index = list(values), default, 0

    def take(self):
        value = self.values[self.index] if self.index < len(self.values) else self.default
        self.index += 1
        return value


def script_of(case):
    return {"probe": Cursor([case.get("r", 0), case.get("reply", 0)]),
            "notify": Cursor([case.get("notify", 0)]),
            "reg": Cursor([case.get("reg", 0)]),
            "ifn68": Cursor([case.get("ifn68", 0)]),
            "lower": Cursor([case.get("lower", 1)], 1),
            "vt": Cursor(case.get("vt", ())),
            "obj": Cursor(case.get("obj", ()))}


def fixed_cases():
    """One case per branch of the ladder; --count 1 still runs these."""
    return [
        {"line": b"/r bob: hi", "r": 1},
        {"line": b"/reply bob: hi", "r": 0, "reply": 1},
        {"line": b"/d2notify", "r": 0, "reply": 0, "notify": 1},
        {"line": b"/ignorepersist all", "vt": (1, 0, 1), "obj": (0, 1, 2)},
        {"line": b"/ignorepersist all", "vt": (0, 1, 0), "obj": (2, 0, 1)},
        {"line": b"/ignore bob", "obj": (0,), "vt": (1,)},
        {"line": b"/squelch bob", "obj": (1,), "vt": (0,)},
        {"line": b"/ignore ", "obj": (2,), "vt": (1,), "lower": 0},
        {"line": b"/unignore bob", "obj": (0,), "vt": (1,)},
        {"line": b"/unsquelch bob", "obj": (1,), "vt": (0,)},
        {"line": b"/filtermsg a b", "obj": (2,), "vt": (1,)},
        {"line": b"/filtermsg a b", "obj": (0,), "vt": (0,)},
        {"line": b"/unfiltermsg a b", "obj": (1,), "vt": (1,)},
        {"line": b"/unfiltermsg a b", "obj": (2,), "vt": (0,)},
        {"line": b"/home", "reg": 1},
        {"line": b"/home", "reg": 0},
        {"line": b"/homechannel Bob", "reg": 1},
        {"line": b"/defaultchannel Bob", "reg": 1},
        {"line": b"/home Bob", "reg": 1},
        {"line": b"hello there", "ifn68": 0},
        {"line": b"hello there", "ifn68": 1},
    ]


WORDS = [b"/r", b"/reply", b"/d2notify", b"/ignorepersist", b"/ignore", b"/squelch",
         b"/unignore", b"/unsquelch", b"/filtermsg", b"/unfiltermsg", b"/homechannel",
         b"/defaultchannel", b"/home", b"hello", b"Bob", b"a", b"", b"/nope"]


def random_case(rng):
    parts = [rng.choice(WORDS) for _ in range(rng.randint(1, 3))]
    line = b" ".join(part for part in parts if part)
    if rng.random() < 0.7:
        line = b"/" + line
    return {"line": line[:64],
            "r": rng.randint(0, 1), "reply": rng.randint(0, 1), "notify": rng.randint(0, 1),
            "reg": rng.randint(0, 1), "ifn68": rng.randint(0, 1), "lower": rng.randint(0, 1),
            "vt": tuple(rng.randint(0, 1) for _ in range(4)),
            "obj": tuple(rng.randint(0, 2) for _ in range(4))}


def cases(seed, count):
    fixed = fixed_cases()
    rng = random.Random(seed)
    return fixed + [random_case(rng) for _ in range(max(count - len(fixed), 0))]


# ---- the model ------------------------------------------------------------

MUTATIONS = ("no_history", "probe_order", "notify_first", "persist_inverted",
             "squelch_inverted", "home_space_dropped", "ignore_id_swapped",
             "filter_slot_changed", "tail_size_changed", "tail_last_token",
             "join_args_swapped", "set_key_swapped", "no_record_compare",
             "vec_size_changed", "no_convert", "no_format", "no_wide_copy",
             "msg_id_changed", "fallback_inverted", "box_colour_changed")


def mut(flag, flags):
    return flag in flags


class Model:
    """The call sequence FUN_004423b0 makes, plus the bytes of its frame."""

    def __init__(self, case, flags=frozenset()):
        self.case, self.flags = case, flags
        self.line = case["line"]
        self.trace = []
        self.frame = bytearray(0x1000)
        self.script = script_of(case)
        self.vt, self.obj = self.script["vt"], self.script["obj"]

    def write(self, offset, text):
        start = offset + 0x1000
        self.frame[start:start + len(text) + 1] = text + b"\0"

    def read(self, offset):
        start = offset + 0x1000
        end = self.frame.find(b"\0", start)
        return bytes(self.frame[start:end if end >= 0 else len(self.frame)])

    def add(self, entry):
        self.trace.append(entry)

    def tail(self, offset, size):
        text = after_space(self.line, size)
        if mut("tail_last_token", self.flags) and b" " in text:
            text = text[text.rfind(b" ") + 1:]
        self.write(offset, text)
        self.add(("after_space", offset, 0x20 if mut("tail_size_changed", self.flags) else size,
                  self.read(offset)))

    def vector(self, offset, size):
        size = 0x208 if mut("vec_size_changed", self.flags) else size
        self.write(offset, b"")
        self.add(("vector", offset, size, 2, VEC_KIND))

    def widen(self, offset, source):
        if not mut("no_convert", self.flags):
            self.write(offset, self.read(source))
            self.add(("to_units", offset, self.read(source), 0x22))

    def object(self):
        index = self.obj.take()
        self.add(("ignorelist", index))
        return index

    def vtable(self, slot, index, argument):
        result = self.vt.take()
        self.add(("vtable", slot, index, argument, result))
        return result

    def ignore_object(self, slot, argument):
        return self.vtable(slot, self.object(), argument)

    def message(self, string_id):
        self.add(("string", string_id))
        return b"<str %x>" % string_id

    def box(self, text):
        self.add(("chat_box", text, 0 if mut("box_colour_changed", self.flags) else 3))

    def shared_tail(self, string_id):
        text = self.message(string_id)
        formatted = b"<%s|%s>" % (text, self.read(BUF_UNITS))
        if mut("no_format", self.flags):
            self.write(BUF_ARG, b"")
        else:
            self.add(("format", 0x208, BUF_ARG, text, BUF_UNITS))
            self.write(BUF_ARG, formatted)
        if not mut("no_wide_copy", self.flags):
            self.write(BUF_OUT, self.read(BUF_ARG))
            self.add(("wide_copy", BUF_OUT, BUF_ARG))
        self.box(self.read(BUF_OUT))

    def run(self):
        if not mut("no_history", self.flags):
            self.add(("history", self.line))
        probes = [("probe", CMD[0x6D56D4], self.script["probe"]),
                  ("probe", CMD[0x6D56CC], self.script["probe"])]
        if mut("probe_order", self.flags):
            probes.reverse()
        if mut("notify_first", self.flags):
            self.add(("notify", self.line, self.script["notify"].take()))
            if self.trace[-1][-1]:
                return self.trace
        for _, command, cursor in probes:
            value = cursor.take()
            self.add(("probe", command, self.line, value))
            if value:
                return self.trace
        value = self.script["notify"].take()
        self.add(("notify", self.line, value))
        if value:
            return self.trace
        matched = prefix_compare(self.line, CMD[0x6D56B0]) == 0
        self.add(("prefix", self.line, CMD[0x6D56B0], matched))
        if matched or mut("persist_inverted", self.flags):
            return self.persist()
        return self.ladder()

    def persist(self):
        """0x442410: two objects are in hand before the first slot runs."""
        first = self.object()
        second = self.object()
        flag = self.vtable(0x20, first, None)
        self.vtable(0x24, second, 1 if flag == 0 else 0)
        third = self.vtable(0x20, self.object(), None)
        self.box(self.message(0x2BA1 if third else 0x2BA2))
        return self.trace

    def ladder(self):
        matched = prefix_compare(self.line, CMD[0x6D56A4]) == 0
        self.add(("prefix", self.line, CMD[0x6D56A4], matched))
        if matched:
            return self.ignore()
        matched = prefix_compare(self.line, CMD[0x6D5698]) == 0
        self.add(("prefix", self.line, CMD[0x6D5698], matched))
        if matched or mut("squelch_inverted", self.flags):
            return self.ignore()
        for address in (0x6D568C, 0x6D5680):
            matched = prefix_compare(self.line, CMD[address]) == 0
            self.add(("prefix", self.line, CMD[address], matched))
            if matched:
                return self.unignore()
        matched = prefix_compare(self.line, CMD[0x6D5674]) == 0
        self.add(("prefix", self.line, CMD[0x6D5674], matched))
        if matched:
            return self.filter(0xC, 0x2BA7, 0x2BA8)
        matched = prefix_compare(self.line, CMD[0x6D5664]) == 0
        self.add(("prefix", self.line, CMD[0x6D5664], matched))
        if matched:
            return self.filter(0x10, 0x2BA9, 0x2BAA)
        addresses = [0x6D5654, 0x6D5640]
        if not mut("home_space_dropped", self.flags):
            addresses.append(0x6D5638)
        for address in addresses:
            matched = prefix_compare(self.line, CMD[address]) == 0
            self.add(("prefix", self.line, CMD[address], matched))
            if matched:
                return self.set_channel()
        matched = prefix_compare(self.line, CMD[0x6D5630]) == 0
        self.add(("prefix", self.line, CMD[0x6D5630], matched))
        if matched:
            return self.join()
        return self.unknown()

    def ignore(self):
        self.vector(BUF_ARG, 0x208)
        self.vector(BUF_OUT, 0x208)
        self.vector(BUF_UNITS, 0x22)
        self.tail(BUF_TAIL, 0x11)
        compared = self.script["lower"].take()
        if not mut("no_record_compare", self.flags):
            self.add(("record_compare", BUF_TAIL2, RECORD_TEXT, 0x7FFFFFFF, compared))
            if compared == 0:
                return self.trace
        self.widen(BUF_UNITS, BUF_TAIL)
        yes, no = 0x2BA3, 0x2BA4
        if mut("ignore_id_swapped", self.flags):
            yes, no = no, yes
        self.shared_tail(yes if self.ignore_object(0x0, BUF_TAIL) else no)
        return self.trace

    def unignore(self):
        self.vector(BUF_ARG, 0x208)
        self.vector(BUF_OUT, 0x208)
        self.vector(BUF_UNITS, 0x22)
        self.tail(BUF_TAIL, 0x11)
        self.widen(BUF_UNITS, BUF_TAIL)
        result = self.ignore_object(0x4, BUF_TAIL)
        self.shared_tail(0x2BA5 if result else 0x2BA6)
        return self.trace

    def filter(self, slot, yes, no):
        self.tail(BUF_LONG, 0x104)
        result = self.ignore_object(0x10 if mut("filter_slot_changed", self.flags) else slot,
                                    BUF_LONG)
        self.box(self.message(yes if result else no))
        return self.trace

    def set_channel(self):
        self.tail(BUF_NAME, 0x20)
        key, section = VALUE_NAME, SECTION_NAME
        if mut("set_key_swapped", self.flags):
            key, section = section, key
        self.add(("reg_set", section, key, 0, BUF_NAME, self.read(BUF_NAME)))
        return self.trace

    def join(self):
        key, section = VALUE_NAME, SECTION_NAME
        if mut("join_args_swapped", self.flags):
            key, section = section, key
        result = self.script["reg"].take()
        self.add(("reg_get", section, key, 0, BUF_NAME, 0x20, result))
        if result:
            self.write(BUF_NAME, HOME_CHANNEL)
            self.add(("join_channel", BUF_NAME, HOME_CHANNEL))
        return self.trace

    def unknown(self):
        result = self.script["ifn68"].take()
        self.add(("interface_call", 0x68, result))
        if result == 0 and not mut("fallback_inverted", self.flags):
            string_id = 0x2BA3 if mut("msg_id_changed", self.flags) else 0x14E7
            self.add(("message_box", self.message(string_id), MSG_CANCEL))
        else:
            self.add(("interface_call", 0x14, self.line))
        return self.trace


# ---- the machine ----------------------------------------------------------

class Rig:
    """game.exe with every callee of FUN_004423b0 hooked."""

    def __init__(self, machine):
        self.m = machine
        self.trace = []
        self.script = {}
        self.objects = [machine.alloc(0x20) for _ in range(3)]
        for index, object_address in enumerate(self.objects):
            machine.w32(object_address, self.vtable(index))
        machine.w32(0x77B09C, self.interface())
        machine.w32(0x77BBD8, self.record())
        self.hooks()

    def slot(self, name, handler):
        """A stub address outside game.exe, numbered the way Emu.hook numbers them."""
        address = emu.STUB + 16 * (len(self.m.slots) + 1)
        self.m.slots[address] = (name, handler)
        return address

    def vtable(self, index):
        table = self.m.alloc(0x28)
        for slot in SLOTS:
            self.m.w32(table + slot, self.slot(
                f"ignorelist_{index}_{slot:x}",
                lambda e, s=slot, i=index: (self.vtable_call(s, i), SLOT_ARGS[s])))
        return table

    def interface(self):
        block = self.m.alloc(0xC0)
        self.m.w32(block + 0x14, self.slot("interface_14", lambda e: (self.interface_14(), 0)))
        self.m.w32(block + 0x68, self.slot("interface_68", lambda e: (self.interface_68(), 0)))
        return block

    def record(self):
        block = self.m.alloc(0xC0)
        self.m.mu.mem_write(block + 0x8D, RECORD_TEXT + b"\0")
        return block

    def ebp(self):
        return self.m.mu.reg_read(UC_X86_REG_EBP)

    def put(self, pointer, text):
        self.m.mu.mem_write(pointer, text + b"\0")

    def get(self, pointer):
        return self.m.cstr(pointer)

    def render(self, value):
        if value in CMD:
            return CMD[value]
        if value in (SECTION, VALUE):
            return self.m.cstr(value).encode()
        frame = self.ebp()
        if frame - 0x1000 <= value < frame:
            return value - frame
        if 0x20000000 <= value < 0x7C000000:
            return self.get(value).encode()
        return value

    def stack_arg(self, index):
        return self.m.r32(self.m.mu.reg_read(UC_X86_REG_ESP) + 4 + 4 * index)

    def hooks(self):
        m = self.m
        m.hook(0x43F510, lambda e: self.history(e), 0)
        m.hook(0x442180, lambda e: self.command(e), 0)
        m.hook(0x43E780, lambda e: self.notify(e), 0)
        m.hook(0x43E6E0, lambda e: self.prefix(e), 4)
        m.hook(0x43F870, lambda e: self.after_space(e), 4)
        m.hook(0x611560, lambda e: self.ignorelist(), 0)
        m.hook(0x524A30, lambda e: self.string(e), 0)
        m.hook(0x43E5F0, lambda e: self.chat_box(e), 0)
        m.hook(0x403040, lambda e: self.vector(e), 4)
        m.hook(0x526320, lambda e: self.to_units(e), 4)
        m.hook(0x5269D0, lambda e: self.format(e), 0)
        m.hook(0x526700, lambda e: self.wide_copy(e), 0)
        m.hook(0x414E50, lambda e: self.reg_get(e), 5)
        m.hook(0x415070, lambda e: self.reg_set(e), 4)
        m.hook(0x413590, lambda e: self.record_compare(e), 12)
        m.hook(0x4411E0, lambda e: self.join_channel(e), 0)
        m.hook(0x440140, lambda e: self.message_box(e), 0)

    def history(self, e):
        self.add(("history", self.get(e.mu.reg_read(UC_X86_REG_ESI)).encode()))
        return 0

    def command(self, e):
        value = self.script["probe"].take()
        self.add(("probe", self.render(e.mu.reg_read(UC_X86_REG_EBX)),
                  self.get(e.mu.reg_read(UC_X86_REG_EAX)).encode(), value))
        return value

    def notify(self, e):
        value = self.script["notify"].take()
        self.add(("notify", self.get(e.mu.reg_read(UC_X86_REG_EAX)).encode(), value))
        return value

    def prefix(self, e):
        line = self.get(e.arg(0)).encode()
        command = self.render(e.mu.reg_read(UC_X86_REG_EAX))
        self.add(("prefix", line, command, prefix_compare(line, command) == 0))
        return prefix_compare(line, command)

    def after_space(self, e):
        out, size = e.mu.reg_read(UC_X86_REG_ESI), e.arg(0)
        self.put(out, after_space(self.get(e.mu.reg_read(UC_X86_REG_EAX)).encode(), size))
        self.add(("after_space", out - self.ebp(), size, self.get(out).encode()))
        return 0

    def ignorelist(self):
        index = self.script["obj"].take()
        self.add(("ignorelist", index))
        return self.objects[index]

    def vtable_call(self, slot, index):
        argument = self.render(self.stack_arg(0)) if SLOT_ARGS[slot] else None
        result = self.script["vt"].take()
        self.add(("vtable", slot, index, argument, result))
        return result

    def string(self, e):
        string_id = e.mu.reg_read(UC_X86_REG_ECX)
        self.add(("string", string_id))
        return self.m.put(b"<str %x>" % string_id)

    def chat_box(self, e):
        self.add(("chat_box", self.get(e.mu.reg_read(UC_X86_REG_ECX)).encode(),
                  e.mu.reg_read(UC_X86_REG_EDX)))
        return 1

    def vector(self, e):
        destination, count, size, kind = (self.stack_arg(0), self.stack_arg(1),
                                          self.stack_arg(2), self.stack_arg(3))
        self.put(destination, b"")
        self.add(("vector", destination - self.ebp(), size, count, kind))
        return 0

    def to_units(self, e):
        destination = e.mu.reg_read(UC_X86_REG_ECX)
        source, size = e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)
        self.put(destination, self.get(source).encode())
        self.add(("to_units", destination - self.ebp(), self.get(source).encode(), size))
        return 0

    def format(self, e):
        """FUN_005269d0 reads only its stack arguments: size, destination, format, argument."""
        size, destination, source, argument = (self.stack_arg(0), self.stack_arg(1),
                                               self.stack_arg(2), self.stack_arg(3))
        text = b"<%s|%s>" % (self.get(source).encode(), self.get(argument).encode())
        self.put(destination, text)
        self.add(("format", size, destination - self.ebp(), self.get(source).encode(),
                  argument - self.ebp()))
        return 0

    def wide_copy(self, e):
        destination, source = e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)
        self.put(destination, self.get(source).encode())
        self.add(("wide_copy", destination - self.ebp(), source - self.ebp()))
        return 0

    def reg_get(self, e):
        """The section is pushed first, so it is the last argument: reg_get(section, key, 0, out, size)."""
        section, key, flag = self.render(e.arg(0)), self.render(e.arg(1)), e.arg(2)
        out, size = e.arg(3), e.arg(4)
        value = self.script["reg"].take()
        self.add(("reg_get", section, key, flag, out - self.ebp(), size, value))
        if value:
            self.put(out, HOME_CHANNEL)
        return value

    def reg_set(self, e):
        section, key, flag = self.render(e.arg(0)), self.render(e.arg(1)), e.arg(2)
        value = e.arg(3)
        self.add(("reg_set", section, key, flag, value - self.ebp(), self.get(value).encode()))
        return 0

    def record_compare(self, e):
        first, second, limit = self.stack_arg(0), self.stack_arg(1), self.stack_arg(2)
        result = self.script["lower"].take()
        self.add(("record_compare", first - self.ebp(), self.get(second).encode(), limit, result))
        return result

    def join_channel(self, e):
        name = e.mu.reg_read(UC_X86_REG_ECX)
        self.add(("join_channel", name - self.ebp(), self.get(name).encode()))
        return 0

    def message_box(self, e):
        self.add(("message_box", self.get(e.mu.reg_read(UC_X86_REG_ECX)).encode(),
                  e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def interface_68(self):
        result = self.script["ifn68"].take()
        self.add(("interface_call", 0x68, result))
        return result

    def interface_14(self):
        self.add(("interface_call", 0x14, self.get(e_reg(self.m, UC_X86_REG_ECX)).encode()))
        return 0

    def add(self, entry):
        self.trace.append(entry)


def e_reg(machine, register):
    return machine.mu.reg_read(register)


def difference(case, machine_trace, flags):
    expected = Model(case, flags).run()
    if len(expected) != len(machine_trace):
        return f"{len(expected)} model calls vs {len(machine_trace)} machine calls"
    for position, (want, got) in enumerate(zip(expected, machine_trace, strict=True)):
        if tuple(want) != tuple(got):
            return f"call {position}: model {want!r} vs machine {got!r}"
    return None


def check(exe, seed, count, flags=frozenset()):
    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    for case in cases(seed, count):
        rig.trace.clear()
        rig.script = script_of(case)
        machine.call(FUNC, regs={"ecx": machine.put(case["line"])}, limit=200000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            return f"{case['line']!r} did not return"
        found = difference(case, rig.trace, flags)
        if found:
            return f"{case['line']!r}: {found}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    machine = emu.Emu(str(exe))
    for address, text in CMD.items():
        if machine.cstr(address).encode() != text:
            raise SystemExit(f"0x{address:x} is not {text!r} in this image")
    fixed = len(fixed_cases())
    found = check(exe, args.seed, args.count)
    if found:
        raise SystemExit(f"FAIL {found}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for flag in MUTATIONS:
            caught = check(exe, args.seed, args.count, frozenset((flag,)))
            if not caught:
                raise SystemExit(f"FAIL mutation {flag} not caught")
            print(f"caught FUN_{FUNC:08x}.{flag}: {caught[:140]}")


if __name__ == "__main__":
    main()