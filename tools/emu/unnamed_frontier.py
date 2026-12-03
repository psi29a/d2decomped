# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs 114 small leaf functions of docs/research/re/unnamed-frontier.md
(no game.exe callees, at most 128 bytes, no oracle or port of their own
before this one) in stock game.exe and checks each against a model of the
reading written there.

    uv run python unnamed_frontier.py [--seed N] [--mutation-check | --coverage]

Each check sets up only what the function reads (globals, a fake record,
a fake data-table block at PTR 0x744304) with random values, runs
game.exe's own code and compares EAX (AL for a byte answer, the float
for an x87 one), the memory it writes, the bytes `ret n` pops and, for
the Win32 calls (EnterCriticalSection / LeaveCriticalSection,
GetTickCount), their arguments. Nothing is hooked: none of the 114
calls another game.exe function. A failing check prints the function,
what game.exe did and what the model says, and the script exits 1.

`--mutation-check` breaks the model one way at a time (MUTATIONS) and
fails if a broken model still passes. `--coverage` lists any instruction
of the 114 bodies the cases never reach.

The two null reads (FUN_005bdff0 with no unit, FUN_0044b860 with no
launch record) run with page 0 mapped, to show what they touch.
"""
import argparse
import random
import struct
import sys
from fractions import Fraction
from pathlib import Path

import capstone
from unicorn import UC_HOOK_CODE, UC_PROT_ALL
from unicorn.x86_const import UC_X86_REG_ESP

import emu

# gaps-runs: 00406d20 00411710 0044b7a0 0044b820 0044b860 00451910 00451970 00451980 00452170 0045afa0
# gaps-runs: 0045afb0 00466ff0 00468820 00473c80 00473c90 0047aa30 004817f0 00481800 00481810 00483300
# gaps-runs: 00483350 00483ab0 00483b10 00483bf0 00486b30 00486b80 00487b80 00487ca0 00487ea0 00489840
# gaps-runs: 0048a6f0 004ac740 004ac780 004ac7a0 004ac810 004ac840 004b1640 004b1980 004b1a10 004bdfd0
# gaps-runs: 004dbfe0 004dc0a0 004dcf70 004e4020 004e4160 004e4640 004f5210 004f5220 004f52a0 004f5a30
# gaps-runs: 004f8fc0 004f9140 004f9160 004f9200 00500c20 005204a0 00520ad0 00520bf0 00520c20 005249e0
# gaps-runs: 005266c0 00526740 0052be20 0052c060 00547300 00547360 00547390 00547400 00547490 00552aa0
# gaps-runs: 00552ab0 00564cb0 005a02e0 005bdff0 005c0d00 005fe060 006117d0 0061b840 0061b870 0061bac0
# gaps-runs: 0061bae0 0061bdf0 00624bd0 00624c10 00627af0 0063a4a0 0063a910 006412f0 00641500 00643580
# gaps-runs: 0064a1c0 0064a1e0 0064a240 0064a5f0 0064a690 00650e60 00650e70 00650eb0 00651040 0065c7a0
# gaps-runs: 0065c7d0 0065cb10 00661220 00668510 0066a200 0066a270 0066a280 0066ab70 0066ab90 0066abe0
# gaps-runs: 00683006 006c0b80 006c0ba0 006c9a38

M32 = 0xFFFFFFFF
TABLES_PTR = 0x744304           # PTR_DAT_00744304: the data tables block
CASES = 48                      # random cases per function
MUTATIONS = (
    "rect-x-inclusive",         # FUN_00483b10's x test taken as inclusive on the left
    "colour-ptr-unchecked",     # FUN_004ac740 answering block + 0x1c for a non-kind-1 record
    "wcs-needs-next",           # FUN_005266c0 answering only when a character follows the match
    "list-full-at-or-above",    # FUN_00547300/00547360 full at count >= +8 / 8
    "room-list-second-first",   # FUN_0061b840 trying the second list first
    "neighbours-no-early-out",  # FUN_0066ab90 still flagging the +0xc list when +0x14 is empty
    "montype-depth-each-row",   # FUN_00651040 writing +0x4b into the row walked through
    "affix-no-count",           # FUN_005c0d00 returning the slot, not the slot + 1
    "ftol-rounds",              # FUN_00683006 rounding to nearest instead of truncating
    "hash-unsigned-char",       # FUN_005249e0 adding the byte unsigned
    "range-no-floor",           # FUN_0064a240 clamping like FUN_0064a5f0
    "mode-b-no-f",              # FUN_00486b80 without mode 0xf
)

MUT = set()
failures = []
checked = set()
rnd = random.Random(1)


def mut(name):
    """True while the model carries this deliberate defect."""
    return name in MUT


def check(address, what, got, want):
    checked.add(address)
    if got != want:
        failures.append(f"FUN_{address:08x} {what}: game.exe {got!r}, model {want!r}")


def s32(value):
    value &= M32
    return value - (1 << 32) if value & 0x80000000 else value


def s16(value):
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def w8(machine, address, value):
    machine.mu.mem_write(address, bytes([value & 0xFF]))


def w16(machine, address, value):
    machine.mu.mem_write(address, struct.pack("<H", value & 0xFFFF))


def r8(machine, address):
    return machine.read(address, 1)[0]


def rand32():
    """A dword, often a small or edge value."""
    pick = rnd.random()
    if pick < 0.2:
        return rnd.choice((0, 1, 2, 0x7FFF, 0x8000, 0x7FFFFFFF, 0x80000000, M32, 0xFFFF8000, 0xFFFF7FFF))
    if pick < 0.5:
        return rnd.randrange(-300, 300) & M32
    return rnd.getrandbits(32)


def run(machine, address, *args, pops=None, owner=None, **kw):
    """Call a function and check the bytes `ret n` pops (default: every stack argument).
    owner: the function a trampoline at `address` calls, for the report."""
    top = emu.STACK + emu.STACK_SIZE - 0x1000
    eax = machine.call(address, *args, **kw)
    want = top - 4 * len(args) + (4 * len(args) if pops is None else pops)
    check(owner or address, "stack after ret", machine.mu.reg_read(UC_X86_REG_ESP), want)
    return eax


def spy(machine, name, log, result=0):
    """Log the first stack argument of a Win32 import (one-argument) and answer `result`."""
    for slot, (slot_name, _) in list(machine.slots.items()):
        if slot_name == name:
            machine.slots[slot] = (slot_name, lambda e: (log.append((name, e.arg(0))), (result, 1))[1])


def answer(machine, name, value):
    """A no-argument Win32 import answers `value`."""
    for slot, (slot_name, _) in list(machine.slots.items()):
        if slot_name == name:
            machine.slots[slot] = (slot_name, lambda e: (value, 0))


def call_rel(at, target):
    return b"\xe8" + struct.pack("<i", target - (at + 5))


def f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def round_bits(exact, bits):
    """exact (a Fraction) rounded to `bits` significant bits, to nearest even (x87's mode)."""
    if exact == 0:
        return exact
    sign = -1 if exact < 0 else 1
    exact = abs(exact)
    exponent = exact.numerator.bit_length() - exact.denominator.bit_length()
    if Fraction(2) ** exponent > exact:
        exponent -= 1
    scale = Fraction(2) ** (exponent - bits + 1)
    scaled = exact / scale
    whole = scaled.numerator // scaled.denominator
    rest = scaled - whole
    if rest > Fraction(1, 2) or (rest == Fraction(1, 2) and whole % 2):
        whole += 1
    return sign * whole * scale


def fake_tables(machine):
    block = machine.alloc(0x1000)
    machine.w32(TABLES_PTR, block)
    return block


# ---- globals, stubs, trivial returns ---------------------------------------------------------

GETTERS = ((0x406D20, 0x74C82C), (0x44B7A0, 0x7A0438), (0x451910, 0x7A277C), (0x451980, 0x7A2784),
           (0x45AFA0, 0x7A520C), (0x45AFB0, 0x7A5208), (0x4817F0, 0x7BC9B0), (0x481800, 0x7BC9B4),
           (0x481810, 0x7BC99C), (0x4F5210, 0x72DA50), (0x4F9200, 0x7D55CC), (0x641500, 0x96D46C),
           (0x66A200, 0x96D62C))
CONSTANT_SETTERS = ((0x451970, 0x7A2788, 4, 1), (0x466FF0, 0x7A6A98, 4, 0), (0x483300, 0x7BC9D4, 1, 1),
                    (0x48A6F0, 0x7BCE28, 4, 0), (0x4DC0A0, 0x7C89CC, 4, 0), (0x520AD0, 0x882528, 4, 1))
STUBS = (0x468820, 0x4E4020, 0x52BE20, 0x564CB0, 0x66A270, 0x66A280)


def globals_and_stubs(machine):
    for _ in range(CASES):
        for address, where in GETTERS:
            value = rand32()
            machine.w32(where, value)
            check(address, f"returns DAT_{where:08x}", run(machine, address), value)
        value = rnd.getrandbits(8)
        w8(machine, 0x7BC9D7, value)
        check(0x483350, "AL = byte 0x7bc9d7", run(machine, 0x483350) & 0xFF, value)
        for address, where, size, value in CONSTANT_SETTERS:
            before = machine.read(where - 4, size + 8)
            machine.mu.mem_write(where, rnd.randbytes(size))
            eax = run(machine, address)
            after = machine.read(where - 4, size + 8)
            want = before[:4] + value.to_bytes(size, "little") + before[4 + size:]
            check(address, f"DAT_{where:08x} = {value}", after, want)
            if address == 0x520AD0:
                check(address, "returns 1", eax, 1)
        machine.w32(0x88CB10, rand32())
        machine.w32(0x88CB0C, rand32())
        check(0x5FE060, "returns 0", run(machine, 0x5FE060), 0)
        check(0x5FE060, "both cleared", (machine.r32(0x88CB0C), machine.r32(0x88CB10)), (0, 0))
        for address, where in ((0x473C90, 0x7A8A10), (0x4F52A0, 0x7C8CC4)):
            value = rand32()
            run(machine, address, ecx=value)
            check(address, f"DAT_{where:08x} = ECX", machine.r32(where), value)
        value = rand32()
        check(0x4F5220, "returns the value", run(machine, 0x4F5220, value), value)
        check(0x4F5220, "DAT_0072da50 = the value", machine.r32(0x72DA50), value)
        for address, where in ((0x4F8FC0, 0x7D55D8), (0x4F9140, 0x7D55B0), (0x4F9160, 0x7D5594)):
            value = rand32()
            check(address, "returns 1", run(machine, address, value), 1)
            check(address, f"DAT_{where:08x} = the value", machine.r32(where), value)
        value = rand32()
        check(0x452170, "returns ECX", run(machine, 0x452170, ecx=value), value)
        check(0x552AB0, "AL = 2", run(machine, 0x552AB0) & 0xFF, 2)
        value = rand32()
        machine.w32(0x712EFC, value)
        check(0x47AA30, "bit 8", run(machine, 0x47AA30), (value >> 8) & 1)
    for address in STUBS:
        before = machine.read(0x700000, 0x2A0000)
        run(machine, address)
        check(address, "empty: memory unchanged", machine.read(0x700000, 0x2A0000) == before, True)


def float_getter(machine):
    out = machine.alloc(4)
    for _ in range(CASES):
        bits = rnd.getrandbits(32)
        if (bits >> 23) & 0xFF == 0xFF:     # no NaN / infinity: fstp would keep its payload anyway
            bits ^= 0x40000000
        machine.w32(0x7A89A0, bits)
        at = machine.alloc(16)
        stub = call_rel(at, 0x473C80) + b"\xd9\x1d" + struct.pack("<I", out) + b"\xc3"
        machine.mu.mem_write(at, stub)
        machine.mu.ctl_remove_cache(at, at + len(stub))
        run(machine, at, owner=0x473C80)
        check(0x473C80, "the float 0x7a89a0", machine.r32(out), bits)


# ---- launch record, rects, inventory modes ----------------------------------------------------

def with_page_zero(machine, body):
    machine.mu.mem_map(0, 0x1000, UC_PROT_ALL)
    try:
        machine.mu.mem_write(0, b"\0" * 0x1000)
        return body()
    finally:
        machine.mu.mem_unmap(0, 0x1000)


def launch_record(machine):
    for _ in range(CASES):
        record = machine.alloc(0x200)
        name = bytes(rnd.choice(b"abcxyz") for _ in range(rnd.choice((0, 0, 1, 5, 15))))
        machine.mu.mem_write(record + 0x37, name + b"\0")
        machine.w32(0x7A0438, record)
        check(0x44B820, f"name {name!r}", run(machine, 0x44B820), record + 0x37 if name else 0)
        word = rnd.getrandbits(16)
        w16(machine, record + 0x1EF, word)
        run(machine, 0x44B860)
        check(0x44B860, "word +0x1ef | 8", machine.r16(record + 0x1EF), word | 8)
    machine.w32(0x7A0438, 0)
    check(0x44B820, "no record", run(machine, 0x44B820), 0)
    machine.w32(0x7A0438, 0)
    check(0x44B860, "no record: writes address 0x1ef",
          with_page_zero(machine, lambda: (run(machine, 0x44B860), machine.r16(0x1EF))[1]), 8)


def rects(machine):
    for _ in range(CASES * 4):
        box = [rnd.randrange(-50, 50) for _ in range(4)]
        x, y = rnd.randrange(-60, 60), rnd.randrange(-60, 60)
        if rnd.random() < 0.4:
            x = rnd.choice((box[0], box[1], box[0] - 1, box[1] - 1))
        if rnd.random() < 0.4:
            y = rnd.choice((box[2], box[3], box[2] - 1, box[3] + 1))
        for address, base, regs, left_strict in ((0x483AB0, 0x7BCAA0, ("ecx", "edx"), False),
                                                  (0x483B10, 0x7BCA34, ("eax", "ecx"), True),
                                                  (0x483BF0, 0x7BCB74, ("eax", "ecx"), False)):
            for index, value in enumerate(box):
                machine.w32(base + 4 * index, value)
            strict = left_strict and not mut("rect-x-inclusive")
            inside = (x > box[0] if strict else x >= box[0]) and x < box[1] and box[2] <= y <= box[3]
            got = run(machine, address, regs={regs[0]: x & M32, regs[1]: y & M32})
            check(address, f"({x}, {y}) in {box}", got, int(inside))


def inventory_modes(machine):
    allows_a = {0, 1, 2, 0xB, 0xC, 0xE, 0x13}
    allows_b = allows_a | ({0xF} if not mut("mode-b-no-f") else set())
    for mode in list(range(0x22)) + [0xFFFFFFFF, 0x80000000, 0x100]:
        machine.w32(0x7BCBF0, mode)
        check(0x486B30, f"mode {mode:#x}", run(machine, 0x486B30), int(mode in allows_a))
        check(0x486B80, f"mode {mode:#x}", run(machine, 0x486B80), int(mode in allows_b))
        check(0x489840, f"mode {mode:#x}", run(machine, 0x489840), int(mode in (1, 2, 3)))
        machine.w32(0x7BCBF0, mode)
        check(0x487CA0, f"mode {mode:#x}", run(machine, 0x487CA0), int(mode != 6))
        check(0x487CA0, "mode after", machine.r32(0x7BCBF0), 6)
        machine.w32(0x7BCBF0, mode)
        w8(machine, 0x7BCC04, 0x5A)
        run(machine, 0x487B80)
        check(0x487B80, "byte 0x7bcc04 and the mode", (r8(machine, 0x7BCC04), machine.r32(0x7BCBF0)), (0, 0x13))
    for tab in range(8):
        base = 0x7BC9E0 + 20 * tab
        start = bytearray(rnd.randbytes(20 + 8))
        machine.mu.mem_write(base, bytes(start))
        run(machine, 0x487EA0, regs={"eax": tab})
        want = bytearray(start)
        want[0:4] = (0).to_bytes(4, "little")
        want[8:10] = (0).to_bytes(2, "little")
        want[0xA:0xE] = (1).to_bytes(4, "little")
        want[0xE:0x10] = (0).to_bytes(2, "little")
        want[0x10:0x14] = (1).to_bytes(4, "little")
        check(0x487EA0, f"tab {tab}", machine.read(base, 28), bytes(want))


# ---- colour records, NPC talk, client helpers ------------------------------------------------

def colour_record(machine, kind=None, block=True):
    record = machine.alloc(0x20)
    machine.w32(record, 1 if kind is None else kind)
    data = machine.alloc(0x40) if block else 0
    if data:
        machine.mu.mem_write(data, rnd.randbytes(0x40))
    machine.w32(record + 0x14, data)
    return record, data


def colour_records(machine):
    for _ in range(CASES):
        shape = rnd.choice(("ok", "ok", "ok", "null", "kind", "noblock"))
        record, data = colour_record(machine, kind=rnd.choice((0, 2, 3)) if shape == "kind" else None,
                                     block=shape != "noblock")
        holder = record          # the record's memory, checked unchanged after each setter
        if shape == "null":
            record = 0          # a write through it would fault: page 0 isn't mapped
        live = shape == "ok"
        unchecked = mut("colour-ptr-unchecked") and shape in ("kind", "noblock")
        check(0x4AC740, shape, run(machine, 0x4AC740, ecx=record),
              data + 0x1C if live or unchecked else 0)
        for address, offset in ((0x4AC780, 0x14), (0x4AC7A0, 0x26)):
            value = rnd.getrandbits(32)
            before = machine.read(data, 0x40) if data else b""
            kept = machine.read(holder, 0x20)
            run(machine, address, ecx=record, edx=value)
            check(address, f"{shape}: record unchanged", machine.read(holder, 0x20), kept)
            if data:
                want = bytearray(before)
                if live:
                    want[offset:offset + 2] = (value & 0xFFFF).to_bytes(2, "little")
                check(address, f"{shape} word +{offset:#x}", machine.read(data, 0x40), bytes(want))
        bits, on = rnd.getrandbits(16), rnd.choice((0, 1, 7))
        before = machine.r16(data + 0x16) if data else 0
        kept = machine.read(holder, 0x20)
        run(machine, 0x4AC810, on, ecx=record, edx=bits)
        check(0x4AC810, f"{shape}: record unchanged", machine.read(holder, 0x20), kept)
        if data:
            want = before if not live else (before | bits if on else before & ~bits & 0xFFFF)
            check(0x4AC810, f"{shape} flags {bits:#x} on={on}", machine.r16(data + 0x16), want)
        on = rnd.choice((0, 1, 0x100))
        before = machine.r16(data + 0x16) if data else 0
        kept = machine.read(holder, 0x20)
        run(machine, 0x4AC840, ecx=record, edx=on)
        check(0x4AC840, f"{shape}: record unchanged", machine.read(holder, 0x20), kept)
        if data:
            want = before if not live else (before | 0x100 if on else before & ~0x100)
            check(0x4AC840, f"{shape} bit 0x100 on={on}", machine.r16(data + 0x16), want)


NPC_CLASSES = {0x92, 0x20F, 0x219, 0x21A, 0x21B, 0x209, 0x10A, 0x17A, 0xFB, 0x179, 0x14B, 0x196, 0x198}


def npc_talk(machine):
    for _ in range(CASES):
        unit = machine.alloc(0x20)
        unit_id, class_id = rand32(), rand32()
        machine.w32(unit + 0xC, unit_id)
        machine.w32(unit + 4, class_id)
        before = machine.read(0x7C0D25, 12)
        if rnd.random() < 0.3:
            run(machine, 0x4B1640, regs={"eax": 0})
            check(0x4B1640, "none", machine.read(0x7C0D25, 12), before[:4] + b"\0" * 4 + before[8:])
        else:
            run(machine, 0x4B1640, regs={"eax": unit})
            check(0x4B1640, "unit", (machine.r32(0x7C0D29), machine.r32(0x7C0D25), machine.r32(0x7C0D2D)),
                  (1, unit_id, class_id))
    w16(machine, 0x7C0DAE, 0)
    said = []
    for _ in range(12):
        line = rnd.getrandbits(32)
        run(machine, 0x4B1980, ecx=line)
        if len(said) < 9:
            said.append(line & 0xFFFF)
        got = (machine.r16(0x7C0DAE), [machine.r16(0x7C0D9A + 2 * i) for i in range(len(said))])
        check(0x4B1980, "said list", got, (len(said), said))
    for class_id in list(range(0x230)) + [0x10092, 0xFFFFFFFF]:
        check(0x4B1A10, f"class {class_id:#x}", run(machine, 0x4B1A10, regs={"eax": class_id}) & 0xFF,
              int(class_id in NPC_CLASSES))


def client_helpers(machine):
    for _ in range(CASES):
        record = machine.alloc(0x20)
        value = rand32()
        machine.w32(record + 0x14, value)
        check(0x4BDFD0, "*(arg + 0x14) + 0x28", run(machine, 0x4BDFD0, ecx=record), (value + 0x28) & M32)
        now = rand32()
        answer(machine, "GetTickCount", now)
        run(machine, 0x4DBFE0)
        check(0x4DBFE0, "now + 500", machine.r32(0x7C89CC), (now + 500) & M32)
        grid = machine.alloc(0xEA80)
        origin_x, origin_y, size = rnd.randrange(-100, 100), rnd.randrange(-100, 100), rnd.randrange(0, 40)
        machine.w32(grid + 0xEA68, origin_x)
        machine.w32(grid + 0xEA6C, origin_y)
        machine.w32(grid + 0xEA78, size)
        for _ in range(8):
            x, y = origin_x + rnd.randrange(-5, 45), origin_y + rnd.randrange(-5, 45)
            inside = 0 <= x - origin_x < size and 0 <= y - origin_y < size
            got = run(machine, 0x4DCF70, regs={"eax": x & M32}, ecx=y & M32, edx=grid)
            check(0x4DCF70, f"({x}, {y}) in grid at ({origin_x}, {origin_y}) size {size}", got, int(inside))
        tables = fake_tables(machine)
        rows, count = rand32() & 0x0FFFFFFF, rnd.randrange(0, 20)
        machine.w32(tables + 0xC34, count)
        machine.w32(tables + 0xC3C, rows)
        for index in (rnd.randrange(-3, count + 3), 0, count - 1, count):
            want = (rows + 12 * index) & M32 if 0 <= index < count else rows
            check(0x4E4640, f"row {index} of {count}", run(machine, 0x4E4640, ecx=index & M32), want)
        renderer, busy = rnd.choice((0, 1, 0x1234)), rnd.choice((0, 0, 1, 5))
        machine.w32(0x7C8CC0, renderer)
        machine.w32(0x7C8CB4, busy)
        check(0x4F5A30, f"renderer {renderer:#x} busy {busy}", run(machine, 0x4F5A30), int(bool(renderer) and not busy))
        button = machine.alloc(0x20)
        left, bottom, width, height = (rnd.randrange(-50, 300) for _ in range(4))
        for offset, value in ((0xC, left), (0x10, bottom), (0x14, width), (0x18, height)):
            machine.w32(button + offset, value)
        for _ in range(6):
            x = rnd.choice((left, left - 1, left + width, left + width - 1, rnd.randrange(-100, 700)))
            y = rnd.choice((bottom, bottom - 1, bottom - height, bottom - height - 1, rnd.randrange(-100, 700)))
            inside = left <= x < left + width and bottom - height <= y < bottom
            got = run(machine, 0x500C20, regs={"eax": button, "esi": x & M32, "edi": y & M32})
            check(0x500C20, f"({x}, {y}) in {left, bottom, width, height}", got, int(inside))


def length_squared(machine):
    out = machine.alloc(4)
    for _ in range(CASES * 2):
        x, y = (f32(rnd.uniform(-1e4, 1e4) * rnd.choice((1, 1e-3, 1e3))) for _ in range(2))
        xb, yb = struct.pack("<f", x), struct.pack("<f", y)
        at = machine.alloc(32)
        stub = b"\x68" + yb + b"\x68" + xb
        stub += call_rel(at + len(stub), 0x4E4160) + b"\xd9\x1d" + struct.pack("<I", out) + b"\xc3"
        machine.mu.mem_write(at, stub)
        machine.mu.ctl_remove_cache(at, at + len(stub))
        run(machine, at, owner=0x4E4160)
        exact = Fraction(y) * Fraction(y) + Fraction(x) * Fraction(x)
        want = struct.pack("<f", float(round_bits(round_bits(exact, 64), 24)))
        check(0x4E4160, f"{x} ** 2 + {y} ** 2", machine.read(out, 4), want)


def float_to_int(machine):
    source, out = machine.alloc(8), machine.alloc(8)
    values = [0.0, -0.0, 0.5, -0.5, 1.0, -1.0, 2.5, -2.5, 4294967296.0, -4294967296.0, 4294967296.5,
              1e-30, -1e-30, 2.0 ** 52 + 1, -(2.0 ** 52) - 1, 2.0 ** 62]
    values += [rnd.uniform(-1, 1) * 2.0 ** rnd.randrange(0, 62) for _ in range(CASES * 4)]
    for value in values:
        machine.mu.mem_write(source, struct.pack("<d", value))
        at = machine.alloc(32)
        stub = b"\xdd\x05" + struct.pack("<I", source)
        stub += call_rel(at + len(stub), 0x683006)
        stub += b"\xa3" + struct.pack("<I", out) + b"\x89\x15" + struct.pack("<I", out + 4) + b"\xdd\xd8\xc3"
        machine.mu.mem_write(at, stub)
        machine.mu.ctl_remove_cache(at, at + len(stub))
        run(machine, at, owner=0x683006)
        want = round(value) if mut("ftol-rounds") else int(value)
        check(0x683006, f"{value!r}", struct.unpack("<q", machine.read(out, 8))[0], want)


# ---- Battle.net and client slots, Storm handle lock -------------------------------------------

def locks(machine):
    for _ in range(CASES):
        log = []
        spy(machine, "EnterCriticalSection", log)
        spy(machine, "LeaveCriticalSection", log)
        value, first = rand32(), rnd.choice((0, 0, rand32()))
        machine.w32(0x88201C, first)
        check(0x5204A0, "returns 1", run(machine, 0x5204A0, ecx=value), 1)
        check(0x5204A0, "set when unset", machine.r32(0x88201C), first or value)
        check(0x5204A0, "under 0x882004", log, [("EnterCriticalSection", 0x882004), ("LeaveCriticalSection", 0x882004)])
        index = rnd.getrandbits(32)
        for address, table in ((0x520BF0, 0x882128), (0x520C20, 0x8822A8)):
            value = rand32()
            machine.w32(table + 4 * (index & 0xFF), value)
            check(address, f"[{index & 0xff}]", run(machine, address, ecx=index), value)
        log.clear()
        slot_id = rnd.randrange(0, 0x400) | (rnd.getrandbits(16) << 16)
        value = rnd.choice((0, M32, rand32()))
        machine.w32(0x882D34 + 4 * (slot_id & 0xFFFF), value)
        check(0x52C060, f"slot {slot_id & 0xffff} = {value:#x}", run(machine, 0x52C060, ecx=slot_id),
              0 if value in (0, M32) else value)
        check(0x52C060, "under 0x882d18", log, [("EnterCriticalSection", 0x882D18), ("LeaveCriticalSection", 0x882D18)])
        log.clear()
        block_word = rnd.randrange(0x3000, 0x7000)
        block = block_word << 16
        machine.mu.mem_write(block, b"\0" * 0x10)
        index = rnd.randrange(0, 0x40)
        machine.w32(block + 8, index)
        handle = machine.alloc(0x10)
        w16(machine, handle + 4, block_word)
        out = machine.alloc(4)
        check(0x411710, "returns the block", run(machine, 0x411710, out, regs={"eax": handle}), block)
        check(0x411710, "index out", machine.r32(out), index)
        check(0x411710, "lock entered", log, [("EnterCriticalSection", 0x776CC0 + index * 0x18)])


# ---- strings -----------------------------------------------------------------------------------

def tbl_hash(text, size):
    value = 0
    for byte in text:
        char = byte if mut("hash-unsigned-char") or byte < 0x80 else byte - 0x100
        value = ((value << 4) + char) & M32
        top = value & 0xF0000000
        if top:
            value = ((top >> 24) ^ value) & 0x0FFFFFFF
    return value % size


def strings(machine):
    for _ in range(CASES * 2):
        text = rnd.randbytes(rnd.randrange(0, 40)).replace(b"\0", b"a")
        size = rnd.choice((1, 2, 0x100, rnd.randrange(1, 1 << 32)))
        where = machine.put(text + b"\0")
        check(0x5249E0, f"{text!r} mod {size}", run(machine, 0x5249E0, where, size), tbl_hash(text, size))
        check(0x6C9A38, f"strlen {text!r}", run(machine, 0x6C9A38, ecx=where), len(text))
        chars = [rnd.choice((0x3A, 0x41, 0x42, 0x2020, 0x43)) for _ in range(rnd.randrange(0, 8))]
        wide = machine.put(struct.pack(f"<{len(chars)}H", *chars) + b"\0\0")
        wanted = rnd.choice((0x3A, 0x41, 0, 0x2020, 0x10041))
        want = 0
        if wanted & 0xFFFF and (wanted & 0xFFFF) in chars:
            index = chars.index(wanted & 0xFFFF)
            follows = index + 1 < len(chars)
            want = wide + 2 * index if follows or not mut("wcs-needs-next") else 0
        check(0x5266C0, f"{chars} find {wanted:#x}", run(machine, 0x5266C0, wanted, ecx=wide), want)
        head = [rnd.randrange(1, 0x100) for _ in range(rnd.randrange(0, 6))]
        tail = [rnd.randrange(1, 0x100) for _ in range(rnd.randrange(0, 6))]
        count = rnd.randrange(0, 9)
        dst = machine.alloc(64)
        machine.mu.mem_write(dst, struct.pack(f"<{len(head)}H", *head) + b"\0\0" + b"\xee" * 20)
        src = machine.put(struct.pack(f"<{len(tail)}H", *tail) + b"\0\0")
        joined = head + tail[:count]
        check(0x526740, "returns dst", run(machine, 0x526740, count, ecx=dst, edx=src), dst)
        check(0x526740, f"{head} + {tail}[:{count}]", machine.read(dst, 2 * len(joined) + 2),
              struct.pack(f"<{len(joined)}H", *joined) + b"\0\0")
        word = bytes(rnd.choice(b"ab\0") for _ in range(4))
        padded = bytearray(b" " * 4)
        for index, byte in enumerate(word):
            if not byte:
                break
            padded[index] = byte
        source = machine.put(word)
        for address in (0x650EB0, 0x668510):
            out = machine.alloc(8)
            machine.mu.mem_write(out, b"\xee" * 8)
            run(machine, address, regs={"eax": out}, ecx=source)
            check(address, f"code {word!r}", machine.read(out, 8), bytes(padded) + b"\xee" * 4)


# ---- object groups, game, affixes ---------------------------------------------------------------

def object_groups(machine):
    for _ in range(CASES):
        game = machine.alloc(0x1100)
        levels = machine.alloc(0x200)
        machine.w32(game + 0x10F0, levels)
        level = rnd.randrange(0, 0x40)
        record = machine.alloc(0xA0)
        machine.w32(levels + 0x48 + 4 * level, record)
        cap = rnd.choice((rnd.randrange(-40, 120), 0, 7, 8, 31, 32, 33, 80))
        machine.w32(record + 8, cap)
        count_a, count_b = rnd.randrange(0, 5), rnd.randrange(0, 11)
        machine.w32(record + 0x18, count_a)
        machine.w32(record + 0x14, count_b)
        limit = int(cap / 8)
        for address, count, most in ((0x547300, count_a, 4), (0x547360, count_b, 10)):
            full = count == most or (count >= limit if mut("list-full-at-or-above") else count > limit)
            check(address, f"count {count} cap {cap}", run(machine, address, ecx=game, edx=level) & 0xFF, int(full))
        tally = rand32()
        machine.w32(record + 0x10, tally)
        run(machine, 0x547390, ecx=game, edx=level)
        check(0x547390, "+0x10 + 1", machine.r32(record + 0x10), (tally + 1) & M32)
        for address, count_at, list_at, most in ((0x547400, 0x18, 0x20, 4), (0x547490, 0x14, 0x40, 10)):
            before = machine.read(record, 0xA0)
            count = s32(machine.r32(record + count_at))
            x, y = rand32(), rand32()
            run(machine, address, x, y, ecx=game, edx=level)
            want = bytearray(before)
            if count < most:
                want[list_at + 8 * count:list_at + 8 * count + 8] = struct.pack("<II", x, y)
                want[count_at:count_at + 4] = struct.pack("<I", count + 1)
            check(address, f"append at {count}", machine.read(record, 0xA0), bytes(want))
        rows, total = rand32() & 0x0FFFFFFF, rnd.randrange(0, 30)
        machine.w32(0x96D478, rows)
        machine.w32(0x96D47C, total)
        for index in (rnd.randrange(0, total + 3), total, total - 1 if total else 0):
            want = (rows + 0x34 * index) & M32 if index < total else 0
            check(0x6412F0, f"row {index} of {total}", run(machine, 0x6412F0, index), want)


def game_values(machine):
    for _ in range(CASES):
        game = machine.alloc(0x200)
        value = rand32()
        machine.w32(game + 0x180, value)
        check(0x552AA0, "+0x180 x 2", run(machine, 0x552AA0, ecx=game), (value * 2) & M32)
        kind = rnd.choice((1, 1, 1, 0, 2))
        has_block = rnd.random() < 0.85
        unit = machine.alloc(0x20) if rnd.random() < 0.9 else 0
        block = machine.alloc(0x30)
        mods = [rnd.choice((0, 0, rnd.randrange(1, 256))) for _ in range(9)]
        if rnd.random() < 0.2:
            mods = [rnd.randrange(1, 256) for _ in range(9)]
        machine.mu.mem_write(block + 0x1C, bytes(mods) + b"\xee")
        if unit:
            machine.w32(unit, kind)
            machine.w32(unit + 0x14, block if has_block else 0)
        mod = rnd.getrandbits(32)
        run(machine, 0x5A02E0, mod, regs={"eax": unit})
        want = list(mods)
        if unit and kind == 1 and has_block and 0 in want:
            want[want.index(0)] = mod & 0xFF
        check(0x5A02E0, f"mods {mods} + {mod & 0xff}", list(machine.read(block + 0x1C, 10)), want + [0xEE])
        seed_unit = machine.alloc(0x80)
        low, high = rand32(), rand32()
        machine.w32(seed_unit + 0x6C, low)
        machine.w32(seed_unit + 0x70, high)
        marker = rand32()
        machine.w32(0x7415F0, marker)
        check(0x5BDFF0, "returns PTR 0x7415f0", run(machine, 0x5BDFF0, ecx=seed_unit), marker)
        step = low * 0x6AC690C5 + high
        check(0x5BDFF0, "seed stepped", (machine.r32(seed_unit + 0x6C), machine.r32(seed_unit + 0x70)),
              (step & M32, (step >> 32) & M32))
        span = 0x200 * 8 + 16           # every pair a count under 0x1ff can reach, the rejected 0x1ff one too
        base = machine.alloc(span)
        machine.mu.mem_write(base, rnd.randbytes(span))
        slot = rnd.choice((0, 1, rnd.randrange(0, 0x1FF), 0x1FE, 0x1FF, 0x200, 0x7FFFFFFF))
        weight, value = rand32(), rand32()
        before = machine.read(base, span)
        got = run(machine, 0x5C0D00, value, regs={"eax": slot}, ecx=base, edx=weight)
        want = bytearray(before)
        if slot < 0x1FF:
            check(0x5C0D00, f"slot {slot:#x}", got, slot if mut("affix-no-count") else slot + 1)
            want[8 * slot:8 * slot + 8] = struct.pack("<II", value, weight)
        else:
            check(0x5C0D00, f"full slot {slot:#x}", got, slot)
        check(0x5C0D00, f"list after slot {slot:#x}", machine.read(base, span), bytes(want))
        table, total = machine.alloc(0x100), rnd.randrange(0, 0x40)
        machine.mu.mem_write(table, rnd.randbytes(0x100))
        machine.w32(0x96BCAC, table)
        machine.w32(0x96BCB4, total)
        index = rnd.randrange(0, 0x40)
        want = machine.r32(table + 4 * index) if index < total else 0
        check(0x6117D0, f"[{index}] of {total}", run(machine, 0x6117D0, index), want)
    machine.w32(0x7415F0, 0x5151)

    def null_unit():
        machine.w32(0, 3)
        machine.w32(4, 9)
        eax = run(machine, 0x5BDFF0, ecx=0)
        return eax, machine.r32(0), machine.r32(4)

    step = 3 * 0x6AC690C5 + 9
    check(0x5BDFF0, "no unit: steps the seed at address 0", with_page_zero(machine, null_unit),
          (0x5151, step & M32, step >> 32))


# ---- rooms, levels, lights, grids -----------------------------------------------------------------

def room_lists(machine):
    for _ in range(CASES * 2):
        rooms = machine.alloc(0x200)
        first = rnd.choice((0, rooms + 0xA0, machine.alloc(0x40)))
        second = rnd.choice((0, rooms + 0x18C, machine.alloc(0x40)))
        for head in (first, second):
            if head and head not in (rooms + 0xA0, rooms + 0x18C):
                machine.w32(head + 0x30, rand32())
        machine.w32(rooms + 0xBC, first)
        machine.w32(rooms + 0x1A8, second)
        live = [head for head in ((second, first) if mut("room-list-second-first") else (first, second))
                if head and head not in (rooms + 0xA0, rooms + 0x18C)]
        want = machine.r32(live[0] + 0x30) if live else 0
        check(0x61B840, f"heads {first - rooms if first else 0:#x} {second - rooms if second else 0:#x}",
              run(machine, 0x61B840, ecx=rooms), want)
        room = machine.alloc(0x50)
        kind = rnd.choice((0, 0, 1, 0x80))
        link = rnd.choice((0, rooms + 0xA0, rooms + 0xA0, machine.alloc(0x40)))
        if link and link != rooms + 0xA0:
            machine.w32(link + 0x30, rand32())
        w8(machine, room + 0x44, kind)
        machine.w32(room + 0x1C, link)
        if kind == 0 and link == rooms + 0xA0:
            head = second if second != rooms + 0x18C else 0
        else:
            head = link
        want = machine.r32(head + 0x30) if head else 0
        check(0x61B870, f"kind {kind} link {link - rooms if link else 0:#x}", run(machine, 0x61B870, ecx=rooms, edx=room), want)
        flags, on = rand32(), rnd.choice((0, 1, 0x80000000))
        machine.w32(room + 0x28, flags)
        run(machine, 0x61BAC0, ecx=room, edx=on)
        check(0x61BAC0, f"on={on}", machine.r32(room + 0x28), flags & ~0x400000 if on else flags | 0x400000)
        check(0x61BAE0, "byte +0x44", run(machine, 0x61BAE0, ecx=room) & 0xFF, kind)


def chain(machine, length, size=0x30, next_at=4):
    nodes = [machine.alloc(size) for _ in range(length)]
    for node, after in zip(nodes, nodes[1:] + [0]):
        machine.mu.mem_write(node, rnd.randbytes(size))
        machine.w32(node + next_at, after)
    return nodes


def level_rooms(machine):
    for _ in range(CASES):
        level = machine.alloc(0x60)
        entries = chain(machine, rnd.randrange(0, 6))
        machine.w32(level + 0x4C, entries[0] if entries else 0)
        value = rand32()
        run(machine, 0x66AB70, ecx=level, edx=value)
        check(0x66AB70, f"{len(entries)} rooms", [machine.r32(node + 8) for node in entries], [value] * len(entries))
        entries = chain(machine, rnd.randrange(0, 6))
        machine.w32(level + 0x4C, entries[0] if entries else 0)
        tags = [rand32() for _ in entries]
        lists = {}
        for entry, tag in zip(entries, tags):
            holder = machine.alloc(4)
            machine.w32(holder, tag)
            machine.w32(entry + 0x10, holder)
            for offset in (0xC, 0x14):
                nodes = chain(machine, rnd.choice((0, 1, 3)), size=0x24, next_at=0x20)
                machine.w32(entry + offset, nodes[0] if nodes else 0)
                lists[entry, offset] = nodes
        room = rnd.choice(tags) if tags and rnd.random() < 0.8 else rand32()
        for address, clear_at, set_at in ((0x66AB90, 0x14, 0xC), (0x66ABE0, 0xC, 0x14)):
            before = {key: [machine.r32(node + 0x14) for node in nodes] for key, nodes in lists.items()}
            run(machine, address, ecx=level, edx=room)
            want = dict(before)
            hit = next((entry for entry, tag in zip(entries, tags) if tag == room), None)
            early_out = not (mut("neighbours-no-early-out") and address == 0x66AB90)
            if hit is not None and (lists[hit, clear_at] or not early_out):
                want[hit, clear_at] = [flags & ~8 & M32 for flags in before[hit, clear_at]]
                want[hit, set_at] = [flags | 8 for flags in before[hit, set_at]]
            got = {key: [machine.r32(node + 0x14) for node in nodes] for key, nodes in lists.items()}
            check(address, f"room {room:#x} in {len(entries)} entries", got, want)


def lights(machine):
    for _ in range(CASES):
        light = machine.alloc(0x40)
        kind, second = rnd.randrange(0, 12), rnd.choice((0, 1, 0x100))
        factor = rand32()
        machine.w32(light, kind)
        machine.w32(light + 0x30, second)
        machine.w32(light + 0x28, factor)
        table = (0x744480 if second else 0x7443F0) + 12 * kind
        run(machine, 0x61BDF0, regs={"eax": light})
        want = (machine.r32(table + 4), (s32(factor) * s32(machine.r32(table))) & M32)
        check(0x61BDF0, f"kind {kind} second={second}", (machine.r32(light + 4), machine.r32(light + 8)), want)


def grid_fill(machine):
    for _ in range(CASES):
        stride, rows = rnd.randrange(1, 24), 24
        data = machine.alloc(stride * rows * 4)
        start = rnd.randbytes(stride * rows * 4)
        machine.mu.mem_write(data, start)
        grid = machine.alloc(0x10)
        w8(machine, grid + 8, stride)
        machine.w32(grid + 0xC, data)
        top, left = rnd.randrange(0, 12), rnd.randrange(0, stride)
        height, width = rnd.randrange(0, rows - top), rnd.randrange(0, stride - left + 1)
        value = rand32()
        run(machine, 0x63A910, grid, height | 0xAB00, value, regs={"eax": top}, ecx=width | 0xCD00, edx=left)
        want = bytearray(start)
        for row in range(top, top + height):
            for col in range(left, left + width):
                at = 4 * (row * stride + col)
                want[at:at + 4] = struct.pack("<I", value)
        check(0x63A910, f"{width}x{height} at ({left}, {top}) stride {stride}", machine.read(data, len(start)), bytes(want))


# ---- stat lists, skill rows, states, missiles -------------------------------------------------------

def stat_lists(machine):
    for _ in range(CASES * 2):
        keys = sorted(rnd.sample(range(-200, 200), rnd.randrange(0, 20)))
        entries = machine.alloc(8 * len(keys) + 8)
        for index, key in enumerate(keys):
            machine.w32(entries + 8 * index, key)
            machine.w32(entries + 8 * index + 4, rand32())
        stat_list = machine.alloc(8)
        machine.w32(stat_list, entries)
        w16(machine, stat_list + 4, len(keys))
        key = rnd.choice(keys + [rnd.randrange(-210, 210)]) if keys else rnd.randrange(-5, 5)
        lower = sum(1 for k in keys if k < key)
        present = key in keys
        got = run(machine, 0x624BD0, regs={"eax": stat_list, "edi": key & M32})
        check(0x624BD0, f"insert {key} into {keys}", got, M32 if present else lower)
        got = run(machine, 0x624C10, key & M32, regs={"eax": stat_list})
        want = lower if present or lower < len(keys) else M32
        check(0x624C10, f"find {key} in {keys}", got, want)


def skill_rows(machine):
    for _ in range(CASES * 2):
        tables = fake_tables(machine)
        count, descs = rnd.randrange(0, 6), rnd.randrange(0, 50)
        rows = machine.alloc(0x23C * max(count, 1)) if rnd.random() < 0.9 else 0
        machine.w32(tables + 0xBA0, count)
        machine.w32(tables + 0xB98, rows)
        machine.w32(tables + 0xB94, descs)
        for index in range(count if rows else 0):
            row = rows + 0x23C * index
            w16(machine, row + 0x194, rnd.choice((rnd.randrange(-3, 60), 0xFFFF)))
            machine.w32(row + 0x160, rand32())
            machine.w32(row + 0x164, rand32())
        skill = rnd.choice((rnd.randrange(-2, count + 2), 0)) if rows else 0   # null rows: only row 0 is null
        row = (rows + 0x23C * skill) & M32
        valid = 0 <= skill < count and row != 0
        desc_ok = valid and 0 <= s16(machine.r16(row + 0x194)) < descs
        check(0x627AF0, f"skill {skill} of {count}", run(machine, 0x627AF0, ecx=skill & M32), int(desc_ok))
        level = rnd.choice((0, 1, 2, rnd.randrange(-5, 40)))
        want = 0
        if valid and level > 0:
            want = ((level - 1) * s32(machine.r32(row + 0x164)) + machine.r32(row + 0x160)) & M32
        check(0x643580, f"skill {skill} level {level}", run(machine, 0x643580, ecx=skill & M32, edx=level & M32), want)


def states(machine):
    for _ in range(CASES * 2):
        tables = fake_tables(machine)
        count = rnd.randrange(0, 200)
        plain, monster = machine.alloc(32), machine.alloc(32)
        machine.mu.mem_write(plain, rnd.randbytes(32))
        machine.mu.mem_write(monster, rnd.randbytes(32))
        machine.w32(tables + 0xC4, count)
        machine.w32(tables + 0x100, plain)
        machine.w32(tables + 0x104, monster)
        unit = rnd.choice((0, machine.alloc(8)))
        kind = rnd.choice((0, 1, 1, 3))
        if unit:
            machine.w32(unit, kind)
        state = rnd.choice((rnd.randrange(-3, count + 3), count - 1 if count else 0))
        want = 0
        if 0 <= state < count:
            words = monster if unit and kind == 1 else plain
            want = machine.r32(words + 4 * (state >> 5)) & (1 << (state & 31))
        check(0x63A4A0, f"state {state} of {count} unit kind {kind if unit else None}",
              run(machine, 0x63A4A0, unit, state & M32), want)


def clamp(value, low, high):
    return max(low, min(high, value))


def missiles(machine):
    for _ in range(CASES * 2):
        kind = rnd.choice((3, 3, 3, 1))
        unit = machine.alloc(0x60) if rnd.random() < 0.9 else 0
        data = machine.alloc(0x20) if rnd.random() < 0.9 else 0
        if unit:
            machine.mu.mem_write(unit, rnd.randbytes(0x60))
            machine.w32(unit, kind)
            machine.w32(unit + 0x14, data)
        if data:
            machine.mu.mem_write(data, rnd.randbytes(0x20))
        live = bool(unit) and kind == 3 and bool(data)
        value = rand32()
        cases = ((0x64A1C0, 0x14, 4, value), (0x64A1E0, 0xC, 2, value & 0xFFFF),
                 (0x64A240, 0xA, 2, clamp(s32(value), -0x8000 if mut("range-no-floor") else 0, 0x7FFF) & 0xFFFF),
                 (0x64A5F0, 8, 2, clamp(s32(value), -0x8000, 0x7FFF) & 0xFFFF))
        for address, offset, size, stored in cases:
            before = machine.read(data, 0x20) if data else b""
            run(machine, address, unit, value)
            if data:
                want = bytearray(before)
                if live:
                    want[offset:offset + size] = stored.to_bytes(size, "little")
                check(address, f"value {s32(value)} live={live}", machine.read(data, 0x20), bytes(want))
            else:
                check(address, "no data: no write", True, True)
        before = machine.read(unit, 0x60) if unit else b""
        run(machine, 0x64A690, unit, value)
        if unit:
            want = bytearray(before)
            if kind == 3:
                want[0x4C:0x4E] = (clamp(s32(value), -0x8000, 0x7FFF) & 0xFFFF).to_bytes(2, "little")
            check(0x64A690, f"unit word +0x4c value {s32(value)} kind {kind}", machine.read(unit, 0x60), bytes(want))
        else:
            check(0x64A690, "no unit: no write", True, True)


# ---- seeds, packed params, MonType walk, calc stack ------------------------------------------------

def seeds_and_params(machine):
    for _ in range(CASES):
        seed = machine.alloc(8)
        low, high = rand32(), rand32()
        run(machine, 0x650E60, high, ecx=seed, edx=low)
        check(0x650E60, "set", (machine.r32(seed), machine.r32(seed + 4)), (low, high))
        out_low, out_high = machine.alloc(4), machine.alloc(4)
        run(machine, 0x650E70, out_high, ecx=seed, edx=out_low)
        check(0x650E70, "get", (machine.r32(out_low), machine.r32(out_high)), (low, high))
        value = rand32()
        outs = [machine.alloc(4) for _ in range(4)]
        fields = [value & 0x1FF, (value >> 9) & 0x1F, (value >> 14) & 0xFF, (value >> 22) & 0xFF]
        for address, used, want in ((0x65C7A0, 2, fields[:2]), (0x65C7D0, 4, fields),
                                    (0x65CB10, 3, fields[:2] + [(value >> 14) & 0x7F])):
            for out in outs:
                machine.w32(out, M32)   # no field can be 0xffffffff: a skipped store shows
            run(machine, address, value, *outs[:used])
            check(address, f"{value:#x}", [machine.r32(out) for out in outs], want + [M32] * (4 - used))
        record = machine.alloc(0x10)
        machine.mu.mem_write(record, rnd.randbytes(0x10))
        check(0x661220, "byte +8", run(machine, 0x661220, record) & 0xFF, r8(machine, record + 8))
        stack = machine.alloc(0x104)
        depth = rnd.choice((0, 1, 0x3F, 0x40, 0x41, rnd.randrange(0, 0x40), 0xFFFFFFFF))
        machine.w32(stack + 0x100, depth)
        before = machine.read(stack, 0x100)
        value = rand32()
        run(machine, 0x6C0B80, regs={"eax": stack}, edx=value)
        want = bytearray(before)
        new_depth = depth
        if s32(depth) < 0x40:
            if s32(depth) >= 0:
                want[4 * depth:4 * depth + 4] = struct.pack("<I", value)
            new_depth = (depth + 1) & M32
        if s32(depth) >= 0:
            check(0x6C0B80, f"push at {s32(depth)}", (machine.read(stack, 0x100), machine.r32(stack + 0x100)),
                  (bytes(want), new_depth))
        depth = rnd.choice((0, 1, 0x40, rnd.randrange(0, 0x41), 0xFFFFFFFF))
        machine.w32(stack + 0x100, depth)
        if s32(depth) > 0:
            want = (machine.r32(stack + 4 * (depth - 1)), depth - 1)
        else:
            want = (0, depth)
        got = run(machine, 0x6C0BA0, ecx=stack)
        check(0x6C0BA0, f"pop at {s32(depth)}", (got, machine.r32(stack + 0x100)), want)


def montype_walk(rows):
    """FUN_00651040's walk, as the corrected unnamed-frontier.md row says it."""
    count = len(rows)
    depth = {}
    length = {}
    for index in range(count):
        at, steps = rows[index][0], 0
        while True:
            if at == index:
                depth[index] = steps
            if mut("montype-depth-each-row") and 0 <= at < count:
                depth[at] = steps
            parent = rows[at][1]
            steps += 1
            if at == parent or steps > 0xFF:
                break
            at = parent
            if at >= 0x8000:
                break
        length[index] = steps & 0xFF
    return depth, length


def montypes(machine):
    for _ in range(CASES):
        count = rnd.randrange(0, 24)
        rows = []
        for index in range(count):
            first = rnd.randrange(0, count)
            parent = rnd.choice((rnd.randrange(0, count), index, 0xFFFF, 0x8000 + rnd.randrange(0, 0x100)))
            rows.append((first, parent))
        table = machine.alloc(0x1A8 * max(count, 1))
        machine.mu.mem_write(table, rnd.randbytes(0x1A8 * max(count, 1)))
        for index, (first, parent) in enumerate(rows):
            w16(machine, table + 0x1A8 * index + 2, first)
            w16(machine, table + 0x1A8 * index + 4, parent)
        machine.w32(0x96C6A8, table)
        machine.w32(0x96C6B0, count)
        before = [machine.read(table + 0x1A8 * index + 0x4A, 2) for index in range(count)]
        run(machine, 0x651040)
        depth, length = montype_walk(rows)
        want = [bytes([length[index], depth.get(index, before[index][1])]) for index in range(count)]
        got = [machine.read(table + 0x1A8 * index + 0x4A, 2) for index in range(count)]
        check(0x651040, f"{count} rows {rows}", got, want)


CASES_RUN = (globals_and_stubs, float_getter, launch_record, rects, inventory_modes, colour_records, npc_talk,
             client_helpers, length_squared, float_to_int, locks, strings, object_groups, game_values,
             room_lists, level_rooms, lights, grid_fill, stat_lists, skill_rows, states, missiles,
             seeds_and_params, montypes)


def suite(machine, seed):
    rnd.seed(seed)
    failures.clear()
    checked.clear()
    for case in CASES_RUN:
        case(machine)


def targets():
    return [int(a, 16) for line in Path(__file__).read_text(encoding="utf-8").splitlines()
            if line.startswith("# gaps-runs:") for a in line.partition(":")[2].split()]


def coverage(seed):
    table = Path(__file__).resolve().parents[2] / "docs/research/re/game-functions.tsv"
    sizes = {int(row.split("\t")[0], 16): int(row.split("\t")[2])
             for row in table.read_text(encoding="utf-8").splitlines()[1:]}
    machine = emu.Emu()
    seen = set()
    for start in targets():
        machine.mu.hook_add(UC_HOOK_CODE, lambda mu, addr, size, _: seen.add(addr), None, start, start + sizes[start] - 1)
    suite(machine, seed)
    disasm = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    missed = 0
    for start in targets():
        for ins in disasm.disasm(machine.read(start, sizes[start]), start):
            if ins.address not in seen:
                print(f"{start:08x}: never ran {ins.address:08x} {ins.mnemonic} {ins.op_str}")
                missed += 1
    for line in failures[:60]:
        print(line)
    print(f"coverage: {len(targets())} functions, {missed} instructions never ran, {len(failures)} differences")
    return 1 if missed or failures else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--mutation-check", action="store_true")
    mode.add_argument("--coverage", action="store_true")
    args = parser.parse_args()
    if args.coverage:
        return coverage(args.seed)
    machine = emu.Emu()
    if args.mutation_check:
        MUT.clear()
        suite(machine, args.seed)
        if failures:
            for line in failures[:60]:
                print(line)
            print(f"FAIL: baseline: {len(failures)} differences before any mutation")
            return 1
        uncaught = []
        for name in MUTATIONS:
            MUT.clear()
            MUT.add(name)
            suite(machine, args.seed)
            if not failures:
                uncaught.append(name)
        MUT.clear()
        for name in uncaught:
            print(f"uncaught mutation: {name}")
        print(f"{'FAIL' if uncaught else 'ok'}: {len(MUTATIONS) - len(uncaught)} of {len(MUTATIONS)} mutations caught")
        return 1 if uncaught else 0
    suite(machine, args.seed)
    for line in failures[:60]:
        print(line)
    missing = sorted(set(targets()) - checked)
    for address in missing:
        print(f"FUN_{address:08x}: listed in gaps-runs, never checked")
    print(f"{'FAIL' if failures or missing else 'ok'}: {len(checked)} functions, {len(failures)} differences")
    return 1 if failures or missing else 0


if __name__ == "__main__":
    sys.exit(main())
