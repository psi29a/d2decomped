# SPDX-License-Identifier: GPL-3.0-or-later
"""A save's character stats ("gf"): FUN_00569540, run by game.exe's own code.

    uv run python d2s_stats_write.py [--mutation-check]
    uv run python d2s_stats_write.py inc > d2s_stats_cases.inc.new && mv d2s_stats_cases.inc.new ../../tests/d2s_stats_cases.inc

FUN_00569540 (EDX the unit; the cursor's address and the buffer's end on the stack) runs for real with
its own bit writer (FUN_00410e40 / FUN_00410eb0); hooked is only the unit's stat list (FUN_00625c90: the
case's entries, u16 param, u16 stat, i32 value each). The ItemStatCost rows are fake ones (0x144 bytes
a row from [0x744304]+0xbcc, the count at +0xbd4): CSvBits +0xa, CSvParam +0xb, CSvSigned +5 bit 0x20
(FUN_00637a00's column table: csvsigned bit 13 of the dword at +4, csvbits and csvparam bytes).

The claim (d2s::write_stat_list, components/d2s/d2s_write.hpp): "gf", then each entry, in the list's
order, whose stat is a row with a nonzero CSvBits: its 9-bit id, the param in CSvParam bits when that's
nonzero, the value in CSvBits bits; under 32 bits an unsigned value is held to 0 .. 2^w - 1 and a signed
one to -2^(w-1) .. 2^(w-1) - 1; then 0x1ff, the bytes used.

`inc` writes the cases for tests/test_d2s_stats.cpp: the rows, the entries, then game.exe's bytes.
`--mutation-check` breaks the model one defect at a time and requires each to differ.
"""
import argparse
import random
import sys

import emu

ENTRY = 0x569540
ROWS = 24
MUTATIONS = ("no-clamp", "negative-kept", "signed-as-unsigned", "param-skipped", "zero-width-kept", "sorted")


class Bits:
    """An LSB-first bit writer, as FUN_00410eb0's: the value an int, shifted down arithmetically, so a width over
    32 repeats its sign bit."""

    def __init__(self):
        self.bits = []

    def put(self, value, width):
        for bit in range(width):
            self.bits.append((value >> bit) & 1)

    def bytes(self):
        out = bytearray((len(self.bits) + 7) // 8)
        for at, bit in enumerate(self.bits):
            out[at // 8] |= bit << (at % 8)
        return bytes(out)


def held(value, width, signed, mutation=None):
    """The value written, a signed 32-bit int (the list's i32)."""
    value = (value & 0xFFFFFFFF) - ((value & 0x80000000) << 1)
    if width >= 32 or width == 0 or mutation == "no-clamp":
        return value
    if signed and mutation != "signed-as-unsigned":
        low, high = -(1 << (width - 1)), (1 << (width - 1)) - 1
        return min(max(value, low), high)
    if value < 1 and mutation != "negative-kept":
        value = 0
    return min(value, (1 << width) - 1)


def model(rows, entries, mutation=None):
    """The bytes FUN_00569540 writes: "gf" and the stream."""
    out = Bits()
    order = sorted(entries, key=lambda entry: entry[0]) if mutation == "sorted" else entries
    for stat, param, value in order:
        if stat >= len(rows):
            continue
        width, param_bits, signed = rows[stat]
        if width == 0 and mutation != "zero-width-kept":
            continue
        out.put(stat, 9)
        if param_bits and mutation != "param-skipped":
            out.put(param, param_bits)
        out.put(held(value, width, signed, mutation), width)
    out.put(0x1FF, 9)
    return b"gf" + out.bytes()


class Rig:
    def __init__(self):
        self.e = m = emu.Emu()
        self.data = m.alloc(0x1000)
        self.isc = m.alloc(0x144 * ROWS)
        m.w32(self.data + 0xBCC, self.isc)
        m.w32(self.data + 0xBD4, ROWS)
        m.w32(0x744304, self.data)
        self.unit = m.alloc(0x100)
        m.w32(self.unit + 0x5C, 0x4444)
        self.buffer = m.alloc(0x2000)
        self.cursor = m.alloc(8)
        self.entries = []
        m.hook(0x625C90, self._list, 3)

    def _list(self, cur):
        out = cur.arg(1)
        for at, (stat, param, value) in enumerate(self.entries):
            self.e.mu.mem_write(out + 8 * at, (param & 0xFFFF).to_bytes(2, "little") + (stat & 0xFFFF).to_bytes(2, "little")
                                + (value & 0xFFFFFFFF).to_bytes(4, "little"))
        return len(self.entries)

    def run(self, rows, entries):
        m = self.e
        self.entries = entries
        m.mu.mem_write(self.isc, bytes(0x144 * ROWS))
        for stat, (width, param_bits, signed) in enumerate(rows):
            row = self.isc + 0x144 * stat
            m.mu.mem_write(row + 5, bytes([0x20 if signed else 0]))
            m.mu.mem_write(row + 0xA, bytes([width, param_bits]))
        m.mu.mem_write(self.buffer, bytes(0x2000))
        m.w32(self.cursor, self.buffer)
        failed = m.call(ENTRY, self.cursor, self.buffer + 0x2000, edx=self.unit)
        assert failed == 0, "FUN_00569540 refused the buffer"
        return bytes(m.mu.mem_read(self.buffer, m.r32(self.cursor) - self.buffer))


def cases(count, seed):
    rng = random.Random(seed)
    for _ in range(count):
        rows = [(rng.choice((0, 0, 1, 7, 8, 10, 21, 25, 31, 32, 33)), rng.choice((0, 0, 0, 3, 8, 16)), rng.random() < 0.3) for _ in range(ROWS)]
        entries = []
        for _ in range(rng.randint(0, 12)):
            width = rng.choice((1, 5, 7, 10, 21, 25, 31))
            value = rng.choice((0, 1, -1, (1 << width) - 1, 1 << width, -(1 << width), rng.randint(-(1 << 31), (1 << 31) - 1),
                                rng.randint(-3000, 3000), (1 << 31) - 1, -(1 << 31)))
            entries.append((rng.randrange(ROWS + 4), rng.randrange(0x10000), value))
        yield rows, entries


def check(rig, mutation=None):
    return [(case, got) for case in cases(2000, 1) if (got := rig.run(*case)) != model(*case, mutation)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", nargs="?", default="check", choices=("check", "inc"))
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig()
    if args.mode == "inc":
        print("// Stock game.exe 1.14d, FUN_00569540's bytes; generated by tools/emu/d2s_stats_write.py inc.")
        print("// the rows (CSvBits, CSvParam, CSvSigned), the entries (stat, param, value; stat -1 ends), the bytes (-1 ends)")
        for rows, entries in cases(300, 2):
            got = rig.run(rows, entries)
            cells = ", ".join(f"{{ {width}, {param}, {int(signed)} }}" for width, param, signed in rows)
            listed = ", ".join(f"{{ {stat}, {param}, {value} }}" for stat, param, value in entries + [(-1, 0, 0)])
            print(f"    {{ {{ {cells} }}, {{ {listed} }}, {{ {', '.join(map(str, list(got) + [-1]))} }} }},")
        return 0
    wrong = check(rig)
    if wrong:
        for case, got in wrong[:4]:
            print(f"differ {case}: game.exe {got.hex()}, model {model(*case).hex()}")
        sys.exit(f"{len(wrong)} cases differ")
    print("ok: 2000 FUN_00569540 cases, no difference")
    if args.mutation_check:
        for name in MUTATIONS:
            if not check(rig, name):
                sys.exit(f"mutation {name} was not caught")
            print(f"mutation {name}: failed as required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
