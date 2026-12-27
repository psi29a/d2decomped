# SPDX-License-Identifier: GPL-3.0-or-later
"""The shared rig for the item_client_*.py oracles (game.exe's client item handlers, UNIT/Item.cpp).

Not run by itself: each oracle imports it. Every callee of a handler is hooked, records the registers and
stack words it was given and answers from the case; the oracle's model, written from the disassembly,
makes the same calls on a `Model` and the two call lists, the returned value and the memory it writes are
compared. The model asks the same answers in the same order as game.exe's code, so a lost or added call
shows. Nothing of the callees' own behaviour is checked.
"""
import argparse
import hashlib
import struct

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDI,
                               UC_X86_REG_EDX, UC_X86_REG_ESI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FILE_NAME = 0x6DAB78                    # ".\\UNIT\\Item.cpp"
LOCAL_X, LOCAL_Y = 0x7C78A8, 0x7C78AC   # two words some handlers clear

REG = {"ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX, "eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX,
       "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI}


class Fatal(Exception):
    """The assert trio's exit: FUN_00681e09 does not return."""


class CaseFailure(Exception):
    """game.exe and the model differ."""


def low(mask):
    """A converter keeping the low bits of an argument."""
    return lambda machine, value: value & mask


def dword_at(machine, value):
    """A converter reading what a pointer argument points at."""
    return machine.r32(value)


def header_at(machine, value):
    """A converter for the parsed-header pointer: its 0x14 bytes."""
    return machine.read(value, 0x14)


class Spec:
    """One hooked callee: how many stack words it pops, and what to record (register names, stack
    indices, or (source, converter) pairs)."""

    def __init__(self, address, pops, *record):
        """The callee at `address`."""
        self.address, self.pops, self.record = address, pops, record


def args(address, count, *registers):
    """A callee popping `count` stack words, all recorded after its registers."""
    return Spec(address, count, *registers, *range(count))


class Rig:
    """Hooks `specs` in a machine; `run` calls a handler with a case's answers."""

    def __init__(self, machine, specs):
        """Plant the hooks."""
        self.machine, self.events, self.answers = machine, [], {}
        self.specs = specs
        for name, spec in specs.items():
            machine.hook(spec.address, self._hook(name, spec), spec.pops)

    def _hook(self, name, spec):
        """The hook for one callee: records the call, then answers."""
        def run(machine):
            """Record the registers and stack words."""
            values = []
            for source in spec.record:
                convert = None
                if isinstance(source, tuple):
                    source, convert = source
                value = machine.arg(source) if isinstance(source, int) else machine.mu.reg_read(REG[source])
                values.append(convert(machine, value) if convert else value)
            self.events.append((name, *values))
            if name == "exit":
                raise Fatal
            return answer(self.answers, name, values) & 0xFFFFFFFF
        return run

    def run(self, address, answers, ecx=0, stack=(), regs=None):
        """The handler's EAX, or None when it left through the assert exit."""
        self.events, self.answers = [], answers
        try:
            return self.machine.call(address, *stack, ecx=ecx, regs=regs, limit=2_000_000)
        except Fatal:
            return None


def answer(answers, name, values):
    """A case's answer to a callee: a value, a list consumed in order (the last repeats) or a function."""
    value = answers.get(name, 0)
    if callable(value):
        return value(*values)
    if isinstance(value, list):
        return value.pop(0) if len(value) > 1 else value[0]
    return value


class Model:
    """The model's side of the calls: the same answers, the same record."""

    def __init__(self, answers, mutation):
        """An empty call list."""
        self.events, self.answers, self.mutation = [], answers, mutation

    def __call__(self, name, *values):
        """One call the model makes; the case's answer."""
        self.events.append((name, *values))
        if name == "exit":
            raise Fatal
        return answer(self.answers, name, values) & 0xFFFFFFFF

    def bent(self, mutation):
        """True when the planted defect is this one."""
        return self.mutation == mutation

    def stop(self, line):
        """The assert trio for Item.cpp line `line`."""
        self("assert_line", line)
        self("app_error", 0x6CC837, self.answers.get("assert_line", 0))
        self("exit", 0xFFFFFFFF)


ASSERT_SPECS = {
    "assert_line": Spec(0x408090, 0, 0),
    "app_error": Spec(0x408A60, 0, 0, 1),
    "exit": Spec(0x681E09, 0, 0),
}

# The handlers' callees: name -> Spec. Stack words in push order from the top (first argument first).
SPECS = {
    "parse": Spec(0x62E410, 4, 0, 1, 2),                  # saved_item_header_60; writes the header
    "find": args(0x463990, 0, "ecx", "edx"),              # client_unit_find(id, type)
    "local": args(0x463DD0, 0),                           # the client's own player
    "player_checks": Spec(0x4C1350, 0, "ebx"),
    "new_at": Spec(0x4C0F20, 3, ("eax", header_at), "ebx", 0, 1, 2),
    "new_in": Spec(0x4C0FF0, 3, ("eax", header_at), "ebx", 0, 1, 2),
    "finish": args(0x4C2180, 0, "ecx"),
    "set_mode": Spec(0x4C1910, 4, "ecx", "edx", (0, low(0xFFFF)), (1, low(0xFFFF)), (2, low(0xFF)), 3),
    "stamp": Spec(0x628280, 2, 0, (1, low(0xFF))),
    "mask": args(0x6287A0, 2),                            # flags & mask
    "room_at": args(0x465420, 0, "ecx", "edx"),
    "free_id": args(0x465EE0, 0, "ecx", "edx"),
    "cursor_get": args(0x63C1E0, 1),
    "cursor_set": args(0x63C180, 2),
    "cursor_ui": args(0x468070, 0, "ecx"),
    "cursor_gone": args(0x4B29E0, 0, "ecx"),
    "wield_leaves": args(0x63D2B0, 2),
    "component": args(0x623D60, 2),
    "body_slot": args(0x627D40, 1),
    "place_body": Spec(0x63E490, 4, 0, 1, (2, dword_at), 3),
    "inv_remove": args(0x63AD90, 2),
    "set_slot": args(0x63BE30, 2),
    "hand_item": args(0x63BDE0, 2),
    "gfx_a": Spec(0x46F950, 0, "ecx"),
    "gfx_b": Spec(0x46F280, 0, "ecx", ("edx", low(0xFF))),
    "gfx_c": Spec(0x46F020, 0, "ecx", ("edx", low(0xFF))),
    "gfx_d": args(0x470610, 0, "ecx", "edx"),
    "wielded": args(0x63BEF0, 1),
    "flag_test": args(0x6280A0, 4),
    "flag_set": args(0x6280D0, 3),
    "stats_on": args(0x6277F0, 2),
    "set_lists": args(0x663CC0, 4),
    "usable": args(0x62FF70, 2),
    "apply": Spec(0x4C0D20, 1, 0),
    "mouse": args(0x453B00, 0),
    "grid_add": args(0x63B210, 3),
    "anim_a": args(0x45ADF0, 0, "ecx"),
    "anim_b": args(0x45AE20, 0, "ecx"),
    "grid_put": args(0x63C4F0, 3),
    "grid_place": args(0x63BCF0, 8),
    "place_check": args(0x63BCC0, 7),
    "room_item": Spec(0x498D50, 0, "ecx", "edx"),
    "room_note": args(0x498D60, 0),
    "pos_set_x": args(0x620470, 2),
    "pos_set_y": args(0x6204C0, 2),
    "path_x": args(0x6488C0, 1),
    "path_y": args(0x648900, 1),
    "ui_a": args(0x4B2A20, 0, "ecx"),
    "ui_b": args(0x4B2A40, 0, "ecx"),
    "ui_c": args(0x4B2A60, 0, "ecx"),
    "ui_d": args(0x487990, 0),
    "owner_value": args(0x44DCC0, 0),
    "owner_stat": args(0x621050, 3),
    "mode_of": Spec(0x628250, 1, 0),
    "place_tail": Spec(0x4C2540, 3, "esi", ("ebx", low(0xFFFF)), ("edi", low(0xFFFF)), (0, low(0xFF)), 1, 2),
    "place": Spec(0x4C2970, 3, "ecx", ("eax", low(0xFFFF)), (0, low(0xFFFF)), (1, low(0xFF)), 2),
    "set_body": Spec(0x627D70, 2, 0, (1, low(0xFF))),
    "body_free": Spec(0x4C1C90, 1, "esi", 0),
    "check_slot": args(0x63BDB0, 3),
    "body_refresh": Spec(0x63D1D0, 2, 0, 1),
    "hand_glow": Spec(0x4C1C20, 0, "eax", ("ebx", low(0xFF))),
    "body_put": Spec(0x4C1C50, 1, "ecx", "edx", (0, low(0xFF))),
    "drop_in": args(0x63C550, 2),
    "anim_skill": args(0x470390, 6, "ecx", "edx"),
    "drop_mode": args(0x624690, 2),
    "head": args(0x63B2C0, 1),
    "next_node": args(0x63DFA0, 1),
    "node_item": args(0x63DFD0, 1),
    "node_kind": args(0x63E020, 1),
    "node_slot": args(0x63C110, 2),
    "release": args(0x63E0B0, 1),
    "drop_sound": Spec(0x4C18B0, 0, "eax"),
    "fail_a": args(0x477EE0, 0),
    "fail_b": args(0x44B880, 0, "ecx"),
    "fail_c": args(0x44C860, 0, "ecx"),
    "fail_d": args(0x44D520, 0),
    **ASSERT_SPECS,
}


def pick(*names):
    """The SPECS a handler calls (the assert trio always)."""
    return {name: SPECS[name] for name in (*names, *ASSERT_SPECS)}


class Memory:
    """A handler's fake world: units, a packet and the parsed header."""

    def __init__(self, machine):
        """Allocate in `machine`."""
        self.machine = machine

    def unit(self, kind=4, cls=0, ident=0, mode=0, inventory=0, path=0):
        """A unit with type, class, id, mode, inventory and path set."""
        address = self.machine.alloc(0x100)
        for offset, value in ((0, kind), (4, cls), (0xC, ident), (0x10, mode), (0x2C, path), (0x60, inventory)):
            self.machine.w32(address + offset, value)
        return address

    def packet(self, data):
        """The packet bytes."""
        return self.machine.put(data)


def header(flags=0, x=0, y=0, location=0, page=0, slot=0):
    """The 0x14 header bytes the parser hands back: +4 x, +6 y, +8 location, +0xc flags, +0x10 page, +0x11 body slot."""
    return struct.pack("<IHHBxxxIBBxx", 0x11, x, y, location, flags, page, slot)


def parser(machine, data):
    """The parse hook's answer: writes `data` to the fourth stack word."""
    def run(*_recorded):
        """Write the header."""
        machine.mu.mem_write(machine.arg(3), data)
        return 0
    return run


def check(label, rig, model, got, want, failures):
    """Raise on any difference between a run and its model."""
    if rig.events != model.events:
        for index, (left, right) in enumerate(zip(rig.events + [None], model.events + [None])):
            if left != right:
                raise CaseFailure(f"{label}: call {index} is {left}, the model has {right}")
        raise CaseFailure(f"{label}: {len(rig.events)} calls, the model has {len(model.events)}")
    if got != want:
        raise CaseFailure(f"{label}: ended with {got!r}, the model has {want!r}")


def main(doc, run_all, mutations):
    """Command line of an oracle: a baseline, then each planted defect must be caught."""
    parser_ = argparse.ArgumentParser(description=doc.splitlines()[0])
    parser_.add_argument("--exe", help="game.exe 1.14d (default: $D2_MPQ_DIR/bin/game.exe)")
    parser_.add_argument("--mutation-check", action="store_true", help="plant each defect in the model: it must be caught")
    parser_.add_argument("--cases", type=int, default=1500)
    parser_.add_argument("--write", action="store_true", help="write the frozen cases for the C++ test")
    options = parser_.parse_args()
    exe = options.exe or emu.os.path.join(emu.data_path(), "bin", "game.exe")
    with open(exe, "rb") as handle:
        if hashlib.sha256(handle.read()).hexdigest() != GAME_SHA256:
            raise SystemExit(f"{exe}: not game.exe 1.14d")
    print(run_all(exe, None, options.cases, options.write))
    if options.mutation_check:
        for mutation in mutations:
            try:
                run_all(exe, mutation, options.cases, False)
            except CaseFailure as failure:
                print(f"caught {mutation}: {str(failure)[:110]}")
            else:
                raise SystemExit(f"mutation {mutation} was not caught")
