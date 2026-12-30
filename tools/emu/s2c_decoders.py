# SPDX-License-Identifier: GPL-3.0-or-later
"""The client's S->C decoders in game.exe, frozen for tests/test_s2c_decoders.cpp.

    uv run python s2c_decoders.py [cases] [seed] > ../../tests/s2c_decoders_cases.inc

Each runs natively on random packets of its size, ECX the packet:
- FUN_0045d900 (0x18 life, mana and place, 15; EAX the packet, ESI the 15-byte
  record it unpacks to, the bit reader FUN_00410e40 / FUN_00411020 stock).
- FUN_0045d880 (0x20 stat of a unit, 10), FUN_0045dcd0 (0x21 skill level, 12),
  FUN_0045de10 (0x23 set skill, 13), FUN_0045dd10 (0x93, 8), FUN_0045de80
  (0x99 skill effect on a unit, 16), FUN_0045dec0 (0x9a, 17): the unit lookup
  FUN_00463990 (ECX id, EDX type) answers a unit or, one time in five, none.
- FUN_0045e890 (0x81 assign merc, 20).
The calls they make are stubbed to log what they're handed, a unit as U1 / U2
by its lookup: FUN_00627260, FUN_0045d4b0 (EAX the stat), FUN_00647280,
FUN_004aa8f0, FUN_00643bc0 / FUN_00643c50, FUN_004c7990, FUN_004ca200,
FUN_004ca230, FUN_00478bb0 (the stack's pointer as the three words it points
at). Each row: the packet (hex) and the calls, `;`-joined, as `<address>
<arguments>`; 0x18's as `18 <the record's fields>`.

Then, after those rows and each with a generator of its own, the packets about
units the client has (s2c_units.hpp):
- FUN_0045db20 (0x95, 13) and FUN_0045dc50 (0x96, 9), our own vitals and place:
  the client's player FUN_00463de0 is a unit or none, logged with its mode;
  the correction FUN_004804e0 (ECX unit, DX x, y, 0, u16, u16), FUN_00480e70
  (ECX unit, EDX mode) and FUN_004647d0 (ECX unit) are stubbed.
- FUN_0045d2e0 (0x16): 1 to 6 records; none is the fatal line 0x855.
- FUN_0045d540 (0x9e..0xa2): FUN_0045d3b0 (EAX unit) and FUN_006272b0 stubbed.
- FUN_0045f120 (0xab): the unit's type is the lookup's, its flag +0xc4 bit 9
  (logged) and whether it is the client's player vary; FUN_0047a690 (ECX id,
  DL) stubbed.
- FUN_0045e400 (0x57): FUN_004ac780, FUN_004ac810 and FUN_004ad020 stubbed,
  FUN_004ac740 answering a buffer whose first three bytes are logged after.
- FUN_0045e130 (0x3e): its three widths written as the server does and random
  bits besides; FUN_004c1f30 (ECX id, DL, stat, value, param) stubbed.

# gaps-runs: 0045db20 0045dc50 0045d2e0 0045d540 0045f120 0045e400 0045e130
# gaps-runs: 0045d880 0045d900 0045dcd0 0045dd10 0045de10 0045de80 0045dec0 0045e890
"""
import random
import struct
import sys

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

import emu

DECODERS = {0x18: (0x45D900, 15), 0x20: (0x45D880, 10), 0x21: (0x45DCD0, 12), 0x23: (0x45DE10, 13),
            0x81: (0x45E890, 20), 0x93: (0x45DD10, 8), 0x99: (0x45DE80, 16), 0x9A: (0x45DEC0, 17)}
FIELDS = ((0, 1), (1, 2), (3, 2), (5, 2), (7, 1), (8, 1), (9, 2), (0xB, 2), (0xD, 1), (0xE, 1))   # 0x18's record

UNIT_PACKETS = (0x95, 0x96, 0x16, 0x9E, 0x9F, 0xA0, 0xA1, 0xA2, 0xAB, 0x57, 0x3E)
HANDLERS = {0x95: 0x45DB20, 0x96: 0x45DC50, 0x16: 0x45D2E0, 0xAB: 0x45F120, 0x57: 0x45E400, 0x3E: 0x45E130,
            **dict.fromkeys(range(0x9E, 0xA3), 0x45D540)}
SIZES = {0x95: 13, 0x96: 9, 0x9E: 7, 0x9F: 8, 0xA0: 10, 0xA1: 7, 0xA2: 8, 0xAB: 7, 0x57: 14}
SIGNS = (0, 0x7F, 0x80, 0x81, 0xFF)                       # a delta is negative only above 0x80


def item_stat_packet(rng):
    """0x3e's bits: the id, set, stat, value and param, each at its width."""
    fields = []
    for limits in ((8, 16, 32), None, (8, 16, 32), (8, 16)):
        if limits is None:
            fields += [(rng.getrandbits(1), 1), (rng.choice((0x46, 0x48, 0xCC, rng.getrandbits(9))), 9)]
            continue
        size = rng.randrange(len(limits))
        fields += [(1, 1)] * size + [(0, 1)] * (size < len(limits) - 1) + [(rng.getrandbits(limits[size]), limits[size])]
    bits = count = 0
    for value, width in fields:
        bits |= value << count
        count += width
    body = bits.to_bytes((count + 7) // 8, "little")
    return bytes([0x3E, len(body) + 2]) + body


def unit_packet(rng, opcode, index):
    """A packet of one of UNIT_PACKETS: random bytes, its edges forced in turn."""
    if opcode == 0x3E:
        return item_stat_packet(rng)
    if opcode == 0x16:
        count = index % 6 + 1
        return struct.pack("<BHB", 0x16, 9 * count + 13, count) + rng.randbytes(9 * (count + 1))
    raw = bytearray([opcode]) + rng.randbytes(SIZES[opcode] - 1)
    if opcode in (0x95, 0x96):
        for at in (-2, -1):
            raw[at] = SIGNS[index // (1 if at == -1 else 5) % 5] if index < 25 else raw[at]
        if opcode == 0x95 and index % 4 == 3:
            raw[1], raw[2] = 0, raw[2] & 0x80                # no life
    elif opcode in range(0x9E, 0xA3):
        raw[1] = (12, raw[1])[index % 2]
    elif opcode == 0xAB:
        raw[1] = (1, 0, 1, 0, raw[1])[index % 5]
        raw[6] = (0, 1, 0x7F, 0x80, 0x81, 0xFF)[index] if index < 6 else raw[6]
    elif opcode == 0x57:
        raw[5] = raw[5] if index % 8 == 7 else 1
        raw[12:14] = ((0, 0), (1, 0), (0, 1), raw[12:14])[index % 4]
    return bytes(raw)


def main():
    """Print the cases."""
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 150
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 13)
    e = emu.Emu()
    calls, units, own = [], {}, {"flags": 0}
    reg = e.mu.reg_read

    def find(_e):
        if rng.random() < 0.2:
            calls.append(f"463990 {reg(UC_X86_REG_ECX)} {reg(UC_X86_REG_EDX)} none")
            return 0
        name = f"U{len(units) + 1}"
        units[name] = e.alloc(0x200)
        found = e.view("unit", units[name])
        found.type, found.flags = reg(UC_X86_REG_EDX), own["flags"]
        calls.append(f"463990 {reg(UC_X86_REG_ECX)} {reg(UC_X86_REG_EDX)} {name}")
        return units[name]

    def unit(value):
        return next((name for name, address in units.items() if address == value), str(value))

    def logged(address, nstack, regs=(), units_at=(), pointer_at=None):
        def run(_e):
            words = [reg(r) for r in regs] + [_e.arg(k) for k in range(nstack)]
            text = []
            for k, word in enumerate(words):
                if k in units_at:
                    text.append(unit(word))
                elif k == pointer_at:
                    text.append(" ".join(str(_e.r32(word + 4 * i)) for i in range(3)))
                else:
                    text.append(str(word))
            calls.append(" ".join([f"{address:x}"] + text))
            return 0
        e.hook(address, run, nstack)
    logged(0x627260, 4, units_at={0})
    logged(0x45D4B0, 1, regs=(UC_X86_REG_EAX,))
    logged(0x647280, 6, units_at={0})
    logged(0x4AA8F0, 0)
    logged(0x643BC0, 3, units_at={0})
    logged(0x643C50, 3, units_at={0})
    e.hook(0x4C7990, lambda _e: calls.append(f"4c7990 {unit(reg(UC_X86_REG_ECX))} {reg(UC_X86_REG_EDX)} {_e.arg(0)} {_e.arg(1) & 0xFF}") and 0, 2)
    logged(0x4CA200, 3, regs=(UC_X86_REG_ECX, UC_X86_REG_EDX), units_at={0, 3})
    logged(0x4CA230, 4, regs=(UC_X86_REG_ECX, UC_X86_REG_EDX), units_at={0})
    logged(0x478BB0, 3, regs=(UC_X86_REG_ECX, UC_X86_REG_EDX), pointer_at=4)
    e.hook(0x463990, find, 0)
    packet, record = e.alloc(0x20), e.alloc(0x40)
    top = emu.STACK + emu.STACK_SIZE - 0x1000
    print("// Stock game.exe 1.14d, FUN_0045d900 / FUN_0045d880 / FUN_0045dcd0 / FUN_0045de10 / FUN_0045e890 / FUN_0045dd10 /")
    print("// FUN_0045de80 / FUN_0045dec0; generated by tools/emu/s2c_decoders.py.")
    print('// "packet", "the calls it makes, ;-joined"')
    for _ in range(cases):
        for opcode, (addr, size) in DECODERS.items():
            raw = [opcode] + [rng.randrange(256) for _ in range(size - 1)]
            if opcode == 0x93 and rng.random() < 0.4:
                raw[5] = rng.choice((0, 0x7F, 0x80, 0x81, 0xFF))   # 0x93's delta: signed only above 0x80
            data = bytes(raw)
            e.mu.mem_write(packet, data)
            calls.clear()
            units.clear()
            if opcode == 0x18:
                e.mu.mem_write(record, b"\xa7" * 0x20)
                e.call(addr, regs={"eax": packet, "esi": record})
                body = e.read(record, 0x20)
                assert body[0xF:] == b"\xa7" * 0x11, "0x18 writes past its record"
                values = [int.from_bytes(body[at:at + width], "little") for at, width in FIELDS]
                calls.append("18 " + " ".join(map(str, values)))
            else:
                e.call(addr, ecx=packet)
            assert reg(UC_X86_REG_ESP) == top, f"{addr:x}: the stack after its ret"
            print(f'    {{ "{data.hex()}", "{";".join(calls)}" }},')

    def player(_e):
        """FUN_00463de0: none, the unit just found, or another, logged with its mode and flag +0xc4 bit 9."""
        if own["pick"] == "none":
            calls.append("463de0 none 0 0")
            return 0
        name = own["pick"] if own["pick"] in units else "U0"
        units.setdefault(name, own["unit"])
        flagged = e.view("unit", units["U1"]).flags >> 9 & 1 if "U1" in units else 0
        calls.append(f"463de0 {name} {own['mode']} {flagged}")
        return units[name]

    def named(address, nstack, regs, read=0xFFFFFFFF):
        """Log ECX as a unit, EDX when `regs` has it and the stack words, the bits of each the callee reads."""
        def run(_e):
            words = [reg(UC_X86_REG_EDX) & read] * regs + [_e.arg(k) & read for k in range(nstack)]
            calls.append(" ".join([f"{address:x}", unit(reg(UC_X86_REG_ECX)), *map(str, words)]))
            return mods if address == 0x4AC740 else 0
        e.hook(address, run, nstack)

    def fatal(_e):
        calls.append(f"fatal {_e.arg(2):x}")
        _e.mu.emu_stop()
    mods = e.alloc(0x10)
    named(0x4804E0, 4, 1, 0xFFFF)
    named(0x480E70, 0, 1)
    named(0x4647D0, 0, 0)
    named(0x4AC780, 0, 1)
    named(0x4AC740, 0, 0)
    named(0x4AC810, 1, 1)
    named(0x4AD020, 0, 0)
    named(0x47A690, 0, 1, 0xFF)
    logged(0x6272B0, 4, units_at={0})
    logged(0x45D3B0, 0, regs=(UC_X86_REG_EAX,), units_at={0})
    e.hook(0x4C1F30, lambda _e: calls.append(f"4c1f30 {reg(UC_X86_REG_ECX)} {reg(UC_X86_REG_EDX) & 0xFF} {_e.arg(0)} {_e.arg(1)} {_e.arg(2)}") and 0, 3)
    e.hook(0x463DE0, player, 0)
    e.hook(0x408A60, fatal, 3)
    packet, own["unit"] = e.alloc(0x100), e.alloc(0x200)
    for opcode in UNIT_PACKETS:
        rng = random.Random(f"unit packet {opcode:#x}")
        for index in range(cases // 2):
            data = unit_packet(rng, opcode, index)
            own.update(pick=rng.choice(("none", "U0", "U0", "U0") if opcode != 0xAB else ("U0", "U0", "U0", "U1")),
                       mode=rng.choice((0x11, 0x11, 1, 0)), flags=rng.getrandbits(32) & ~0x200 | rng.choice((0, 0, 0, 0x200)))
            calls.clear()
            units.clear()
            e.mu.mem_write(packet, data + rng.randbytes(8))
            e.mu.mem_write(mods, bytes(0x10))
            e.view("unit", own["unit"]).mode = own["mode"]
            e.call(HANDLERS[opcode], ecx=packet)
            assert reg(UC_X86_REG_ESP) == top, f"{opcode:x}: the stack after its ret"
            if opcode == 0x57 and any(call.startswith("4ac740") for call in calls):
                calls.append("mods " + " ".join(map(str, e.read(mods, 3))))
            print(f'    {{ "{data.hex()}", "{";".join(calls)}" }},')
    e.mu.mem_write(packet, b"\x16\x0d\x00\x00")
    calls.clear()
    e.call(HANDLERS[0x16], ecx=packet)
    assert calls[:1] == ["fatal 855"], f"0x16 of nobody: {calls}"
    return 0


if __name__ == "__main__":
    sys.exit(main())
