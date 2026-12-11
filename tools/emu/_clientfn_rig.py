# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared harness for the ClientFn handlers of the object dispatch table.

`FUN_004bdee0` dispatches on the byte at `+0x1b4` of an object record through
the 19-entry table at `0x7277f0` (function-ids.md, objects.md "ClientFn").
The handlers arrive fastcall on the object in `ECX`, keep their state in the
object's own fields, and call the same small set of helpers:

    0x624390(object)                  one stack word, the callee pops it
    0x624690(object, word)            two stack words, the callee pops them
    0x470610(object, word)            ECX the object, EDX the word, no stack word
    0x4cb460(object)                  ECX the object, no stack word
    0x4bc500(seed, min, max)          ECX the seed pair, EDX min, the max on
                                      the stack, the callee pops it
    0x463dd0()                        the client player, `[0x7a6a70]`, no
                                      stack word
    0x6416d0(a, b)                    the distance between two units, two
                                      stack words, the callee pops them
    0x465f00(handle, word)            ECX the handle, EDX the word, no stack word
    0x4b32d0(kind, sub)               two stack words, the callee pops them
    0x65c310(handle)                  one stack word, the callee pops it
    0x648730(pointer)                 one stack word, the callee pops it
    0x481030(kind, record, a, b, c)   ECX the kind, EDX the record, three
                                      stack words, the callee pops them

Every hook answers what the case says and records the call, so one oracle
compares the real body against a model on three things: the answer in `EAX`,
the object's own bytes, and the call log. Arguments that are addresses are
logged by role ("obj", "seed", "record", "handle", "free", "holder"), not as
heap addresses, so a model can predict them.

The seed is the 64-bit pair at `+0x20`/`+0x24`, advanced as

    low'  = (low * 0x6ac690c5 + high) & 0xffffffff
    high' = ((low * 0x6ac690c5 + high) >> 32) & 0xffffffff

i.e. both words come from one 64-bit product: the old low word times the
constant, the old high word added as a carry.
"""
import struct

import emu

STATE = 0x10
RECORD_PTR = 0x14
SEED_LO = 0x20
SEED_HI = 0x24
FREE_PTR = 0x2C
COMPARE = 0x44
ONESHOT = 0xC8
DEADLINE = 0xD4
HANDLE = 0xC
MASK = 0xFFFFFFFF
SEED_K = 0x6AC690C5

TIME_GET_TIME = 0x6CC260
DELAY = 0x4BC500
STATE_FLAG = 0x624690
STATE_LOAD = 0x470610
STATE_RESET = 0x4CB460
MODE_SET = 0x624390
PLAYER = 0x463DD0
DISTANCE = 0x6416D0
CLIENT_FN = 0x465F00
KIND_LOOKUP = 0x4B32D0
HANDLE_LOOKUP = 0x65C310
FREE = 0x648730
DISPATCH = 0x481030

FIELDS = (STATE, SEED_LO, SEED_HI, ONESHOT, DEADLINE, COMPARE, HANDLE, FREE_PTR)


def seed_step(lo, hi):
    """One seed advance: the low word times the constant, the old high word added."""
    product = lo * SEED_K
    low = (product + hi) & MASK
    high = ((product >> 32) + (1 if (product & MASK) + hi > MASK else 0)) & MASK
    return low, high


def dword(value):
    return struct.pack("<I", value & MASK)


class Case:
    """One run: the object's incoming fields and the answer of every hook."""

    def __init__(self, **fields):
        self.state = fields.get("state", 0)
        self.seed = fields.get("seed", (0x12345678, 0x9ABCDEF0))
        self.oneshot = fields.get("oneshot", 1)
        self.deadline = fields.get("deadline", 0)
        self.compare = fields.get("compare", 0)
        self.handle = fields.get("handle", 0x5000)
        self.free_ptr = fields.get("free_ptr", 0)
        self.player = fields.get("player", True)
        self.player_free = fields.get("player_free", 0)
        self.time = fields.get("time", 1000)
        self.record = dict(fields.get("record", {}))
        self.answers = dict(fields.get("answers", {}))
        self.label = fields.get("label", "")

    def answer(self, name, default=0):
        return self.answers.get(name, default)

    def lookup(self, name, key, default):
        value = self.answers.get(name, default)
        return value.get(key, default) if isinstance(value, dict) else value


class Run:
    """What one run produced: the answer in AL, the object's own bytes and the call log."""

    def __init__(self, eax, fields, calls):
        self.eax = eax
        self.fields = fields
        self.calls = calls

    def __eq__(self, other):
        return (self.eax, self.fields, self.calls) == (other.eax, other.fields, other.calls)

    def __repr__(self):
        return f"eax={self.eax:#x} fields={self.fields} calls={self.calls}"


def write_case(e, case):
    """Lay the case out in the emulator and return the object, the record and the roles."""
    obj = e.alloc(0x200)
    record = e.alloc(0x200)
    holder = e.alloc(0x10)
    e.w32(holder, record)
    for offset, value in case.record.items():
        if value < 0x100:
            e.mu.mem_write(record + offset, bytes([value & 0xFF]))
        else:
            e.w32(record + offset, value)
    e.w32(obj + STATE, case.state)
    e.w32(obj + RECORD_PTR, holder)
    e.w32(obj + SEED_LO, case.seed[0])
    e.w32(obj + SEED_HI, case.seed[1])
    e.w32(obj + ONESHOT, case.oneshot)
    e.w32(obj + DEADLINE, case.deadline)
    e.w32(obj + COMPARE, case.compare)
    e.w32(obj + HANDLE, case.handle)
    e.w32(obj + FREE_PTR, case.free_ptr)
    stamp = e.alloc(8)
    e.w32(stamp, case.time)
    stub = e.alloc(8)
    e.mu.mem_write(stub, b"\xa1" + dword(stamp) + b"\xc3")
    e.w32(TIME_GET_TIME, stub)
    roles = {obj: "obj", obj + SEED_LO: "seed", record: "record", holder: "holder"}
    if case.handle:
        roles[case.handle] = "handle"
    if case.free_ptr:
        roles[case.free_ptr] = "free"
    return obj, record, roles


def install_hooks(e, ctx):
    """Install the hooks once; each one answers from ctx["case"] and logs into ctx["calls"]."""
    def label(value):
        return ctx["roles"].get(value, value)

    def record(name, values, value):
        ctx["calls"].append((name,) + tuple(label(v) for v in values))
        return value

    def answer(name, default):
        return ctx["case"].answer(name, default)

    def table_value(name, key, default):
        value = ctx["case"].answers.get(name, default)
        return value.get(key, default) if isinstance(value, dict) else value

    e.hook(MODE_SET, lambda ev: record("MODE_SET", (ev.arg(0),), answer("MODE_SET", 1)), 1)
    e.hook(STATE_FLAG, lambda ev: record("STATE_FLAG", (ev.arg(0), ev.arg(1)), answer("STATE_FLAG", 0)), 2)
    e.hook(STATE_LOAD, lambda ev: record("STATE_LOAD",
                                         (ev.mu.reg_read(emu.UC_X86_REG_ECX), ev.mu.reg_read(emu.UC_X86_REG_EDX)),
                                         answer("STATE_LOAD", 0)), 0)
    e.hook(STATE_RESET, lambda ev: record("STATE_RESET", (ev.mu.reg_read(emu.UC_X86_REG_ECX),),
                                          answer("STATE_RESET", 0)), 0)
    e.hook(DELAY, lambda ev: record("DELAY", (ev.mu.reg_read(emu.UC_X86_REG_ECX),
                                              ev.mu.reg_read(emu.UC_X86_REG_EDX), ev.arg(0)),
                                    answer("DELAY", 100)), 1)
    e.hook(PLAYER, lambda ev: record("PLAYER", (), ctx["player_unit"] if ctx["case"].player else 0), 0)
    e.hook(DISTANCE, lambda ev: record("DISTANCE", (ev.arg(0), ev.arg(1)), answer("DISTANCE", 0)), 2)
    e.hook(CLIENT_FN, lambda ev: record("CLIENT_FN",
                                        (ev.mu.reg_read(emu.UC_X86_REG_ECX), ev.mu.reg_read(emu.UC_X86_REG_EDX)),
                                        answer("CLIENT_FN", 1)), 0)
    e.hook(KIND_LOOKUP, lambda ev: record("KIND_LOOKUP", (ev.arg(0), ev.arg(1)),
                                          table_value("KIND_LOOKUP", (ev.arg(0), ev.arg(1)), 0x1000)), 2)
    e.hook(HANDLE_LOOKUP, lambda ev: record("HANDLE_LOOKUP", (ev.arg(0),),
                                            table_value("HANDLE_LOOKUP", ev.arg(0), 1)), 1)

    e.hook(FREE, lambda ev: record("FREE", (ev.arg(0),), answer("FREE", 0)), 1)
    e.hook(DISPATCH, lambda ev: record("DISPATCH", (ev.mu.reg_read(emu.UC_X86_REG_ECX),
                                                    ev.mu.reg_read(emu.UC_X86_REG_EDX),
                                                    ev.arg(0), ev.arg(1), ev.arg(2)),
                                       answer("DISPATCH", 0)), 3)


def prepare(emu_obj):
    """One object, one record, the time stub, and the hook context; reused by every case."""
    obj = emu_obj.alloc(0x200)
    record = emu_obj.alloc(0x200)
    holder = emu_obj.alloc(0x10)
    emu_obj.w32(holder, record)
    stamp = emu_obj.alloc(8)
    stub = emu_obj.alloc(8)
    emu_obj.mu.mem_write(stub, b"\xa1" + dword(stamp) + b"\xc3")
    emu_obj.w32(TIME_GET_TIME, stub)
    player_unit = emu_obj.alloc(0x100)
    ctx = {"obj": obj, "record": record, "holder": holder, "stamp": stamp,
           "player_unit": player_unit, "calls": [], "roles": {}, "case": None}
    ctx["roles"] = {obj: "obj", obj + SEED_LO: "seed", record: "record", holder: "holder",
                    player_unit: "player"}
    install_hooks(emu_obj, ctx)
    return ctx


def load_case(e, ctx, case):
    """Write one case into the shared object, record and time stub."""
    obj, record, holder, stamp = ctx["obj"], ctx["record"], ctx["holder"], ctx["stamp"]
    e.mu.mem_write(obj, b"\0" * 0x200)
    e.mu.mem_write(record, b"\0" * 0x200)
    for offset, value in case.record.items():
        if value < 0x100:
            e.mu.mem_write(record + offset, bytes([value & 0xFF]))
        else:
            e.w32(record + offset, value)
    e.w32(obj + STATE, case.state)
    e.w32(obj + RECORD_PTR, holder)
    e.w32(obj + SEED_LO, case.seed[0])
    e.w32(obj + SEED_HI, case.seed[1])
    e.w32(obj + ONESHOT, case.oneshot)
    e.w32(obj + DEADLINE, case.deadline)
    e.w32(obj + COMPARE, case.compare)
    e.w32(obj + HANDLE, case.handle)
    e.w32(obj + FREE_PTR, case.free_ptr)
    e.w32(stamp, case.time)
    e.mu.mem_write(ctx["player_unit"], b"\0" * 0x100)
    e.w32(ctx["player_unit"] + FREE_PTR, case.player_free)
    ctx["case"] = case
    ctx["calls"] = []
    ctx["roles"] = {obj: "obj", obj + SEED_LO: "seed", record: "record", holder: "holder",
                    ctx["player_unit"]: "player"}
    if case.handle:
        ctx["roles"][case.handle] = "handle"
    if case.free_ptr:
        ctx["roles"][case.free_ptr] = "free"
    if case.player_free:
        ctx["roles"][case.player_free] = "free"


def real_run(emu_obj, func, case, ctx):
    """Run game.exe's own body over the case and collect its observables."""
    load_case(emu_obj, ctx, case)
    result = emu_obj.call(func, ecx=ctx["obj"])
    fields = tuple(emu_obj.r32(ctx["obj"] + offset) for offset in FIELDS)
    return Run(result & 0xFF, fields + (emu_obj.r32(ctx["record"]),), tuple(ctx["calls"]))


class Model:
    """A model's run: the same observables, computed in Python."""

    def __init__(self):
        self.state = 0
        self.seed_lo = 0
        self.seed_hi = 0
        self.oneshot = 0
        self.deadline = 0
        self.compare = 0
        self.handle = 0
        self.free_ptr = 0
        self.player_free = 0
        self.record = {}
        self.answers = {}
        self.calls = []
        self.time = 0

    def answer(self, name, default=0):
        return self.answers.get(name, default)

    def lookup(self, name, key, default):
        value = self.answers.get(name, default)
        return value.get(key, default) if isinstance(value, dict) else value

    def call(self, name, *args, value=0):
        self.calls.append((name,) + args)
        return value

    def run(self, case):
        self.state = case.state
        self.seed_lo, self.seed_hi = case.seed
        self.oneshot = case.oneshot
        self.deadline = case.deadline
        self.compare = case.compare
        self.handle = case.handle
        self.free_ptr = case.free_ptr
        self.player_free = case.player_free
        self.record = dict(case.record)
        self.answers = case.answers
        self.time = case.time
        self.calls = []
        eax = self.body(case)
        fields = (self.state, self.seed_lo, self.seed_hi, self.oneshot, self.deadline,
                  self.compare, self.handle, self.free_ptr, self.record.get(0, 0))
        return Run(eax & MASK, fields, tuple(self.calls))

    def body(self, case):
        raise NotImplementedError

    def seed(self):
        self.seed_lo, self.seed_hi = seed_step(self.seed_lo, self.seed_hi)
        return self.seed_lo


def check(emu_obj, func, model, cases, ctx=None):
    """Compare every case against the model; return the first disagreement."""
    ctx = ctx or prepare(emu_obj)
    for index, case in enumerate(cases):
        real = real_run(emu_obj, func, case, ctx)
        expected = model.run(case)
        if real != expected:
            return f"case {index} {case.label!r}: real {real!r} != model {expected!r}"
    return None


def record_byte(value):
    return value & 0xFF


def cli(func, name, sha256, model_class, case_builder, mutations):
    """The command line every ClientFn oracle shares: run the cases, then the mutants."""
    import argparse
    import hashlib
    import os
    from pathlib import Path

    parser = argparse.ArgumentParser(description=f"oracle for FUN_{func:08x} {name}")
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != sha256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    emu_obj = emu.Emu(exe=exe)
    all_cases = case_builder(options.count)
    ctx = prepare(emu_obj)
    message = check(emu_obj, func, model_class(), all_cases, ctx)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {len(all_cases)} cases for FUN_{func:08x} {name}")
    if options.mutation_check:
        uncaught = []
        for mutant in mutations:
            model = model_class()
            model.defect = mutant
            if check(emu_obj, func, model, all_cases, ctx):
                print(f"caught FUN_{func:08x}.{mutant}")
            else:
                uncaught.append(mutant)
        if uncaught:
            raise SystemExit(f"MUTATION NOT CAUGHT: {', '.join(uncaught)}")
        print(f"ok: {len(mutations)} mutations caught for FUN_{func:08x}")
