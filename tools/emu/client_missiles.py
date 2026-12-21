# SPDX-License-Identifier: GPL-3.0-or-later
"""The client's missile functions d2d ports (components/game/client_missiles.cpp), side by side with game.exe's.

    python client_missiles.py gen N SEED > cases       # N cases of each kind
    python client_missiles.py game cases > game.txt    # game.exe's own functions, under the emulator
    test_client_missiles cases > d2d.txt               # d2d's, the same lines
    diff game.txt d2d.txt
    python client_missiles.py inc cases game.txt > ../../tests/game/client_missiles_cases.inc

A case is `id kind seed_lo seed_hi time way_x way_y`. Kinds:
    do4     FUN_004ce140 (4d34e0's CltParams 6, 2, 6); time: frames left
    do6     FUN_004d3630 (CltParam1 4, rows 69 / 104 / 105)
    do20    FUN_004d47f0 (Param1 6, Param2 2); time: age
    do21    FUN_004d48b0 with FUN_004cc910 (CltParam1 20), its count out; time: age
    do22    FUN_004d49f0 (CltParam1 3), no new subtile; time: age
    do28    FUN_004d5200 (CltParam1 15); time: age
    do36    FUN_004d7400; time: frames left
    hit1    FUN_004ced60 (radius 3, row 265, odds 1, its RandStart 5)
    hit3    FUN_004cf300 (rows 51, 52..54)
    hit12   FUN_004cddb0 (rows 69, 104, 105, radius 3, 100 frames, odds 75)
    hit19   0x4cfc80 (rows 163..165)
Hooked, not the claim: the row, owner, skill, level, age, frames, position and data getters, the room and line tests
(all free), the standard step and the maker FUN_004cd540, whose request block is what's compared. Each prints
`id kind | row dx dy extra ... | seed_lo seed_hi`: every request in order, its subtile (or its target's) off the
missile's, `extra` the flag, start frame or Range the kind sets, and the seed after.
"""
import sys

MASK = 0xFFFFFFFF
KINDS = ("do4", "do6", "do20", "do21", "do22", "do28", "do36", "hit1", "hit3", "hit12", "hit19")
AT_X, AT_Y = 60, 70


def xorshift(state):
    x = state[0]
    x ^= (x << 13) & MASK
    x ^= x >> 17
    x ^= (x << 5) & MASK
    state[0] = x & MASK
    return state[0]


def gen(count, seed):
    state = [seed & MASK or 1]
    number = 0
    for kind in KINDS:
        for _ in range(count):
            time = {"do4": xorshift(state) % 3, "do28": 14 + xorshift(state) % 3}.get(kind, xorshift(state) % (400 if kind != "do20" else 9))
            print(number, kind, xorshift(state), xorshift(state), time, xorshift(state) % 61 - 30, xorshift(state) % 61 - 30)
            number += 1


def game(path, exe_path):
    import emu
    from unicorn.x86_const import UC_X86_REG_ECX

    exe = emu.Emu(exe_path)
    table, rows, unit, path_record, owner = exe.alloc(0x1000), exe.alloc(700 * 0x1A4), exe.alloc(0x200), exe.alloc(0x200), exe.alloc(0x200)
    exe.w32(0x744304, table)
    exe.w32(table + 0xB64, rows)
    exe.w32(table + 0xB6C, 700)

    def row(number, words=(), dwords=()):
        base = rows + number * 0x1A4
        for at in range(0x1E, 0x34, 2):
            exe.mu.mem_write(base + at, b"\xff\xff")
        for at, value in words:
            exe.mu.mem_write(base + at, (value & 0xFFFF).to_bytes(2, "little"))
        for at, value in dwords:
            exe.w32(base + at, value)
        return number

    kinds = {
        "do4": row(1, [(0x1E, 141)], [(0x58, 6), (0x5C, 2), (0x60, 6)]),
        "do6": row(2, [(0x1E, 69), (0x20, 104), (0x22, 105)], [(0x58, 4)]),
        "do20": row(3, [], [(0x58, 6), (0x5C, 2)]),
        "do21": row(4, [(0x1E, 285)], [(0x58, 20)]),
        "do22": row(5, [(0x1E, 286)], [(0x58, 3)]),
        "do28": row(6, [(0x1E, 115)], [(0x58, 15)]),
        "do36": 363, "hit1": 62, "hit3": row(7, [(0x2C, 51), (0x2E, 52), (0x30, 54)]), "hit12": 85, "hit19": row(8, [(0x2C, 163), (0x2E, 165)]),
    }
    row(265, [], [(0x17C, 5)])
    row(69, [(0x96, 90)])
    kinds_table = exe.alloc(12)
    for slot, number in enumerate((69, 104, 105)):
        exe.w32(kinds_table + 4 * slot, number)

    now, made = {}, []

    def make(emulator):
        block = emulator.mu.reg_read(UC_X86_REG_ECX)
        flags = emulator.r32(block)
        x, y = (emulator.s32(block + 0x14), emulator.s32(block + 0x18)) if flags & 1 else (AT_X, AT_Y)
        off_x, off_y = x - AT_X, y - AT_Y
        if flags & 2:
            off_x, off_y = off_x + emulator.s32(block + 0x1C), off_y + emulator.s32(block + 0x20)
        elif flags & 0x20 and now["kind"] == "do4":
            off_x, off_y = emulator.s32(block + 0x1C) - AT_X, emulator.s32(block + 0x20) - AT_Y
        extra = {"do6": 1 if flags & 0x4000 else 0, "hit1": emulator.s32(block + 0x40), "hit12": emulator.s32(block + 0x4C)}.get(now["kind"], 0)
        made.append(f"{emulator.s32(block + 0x10)} {off_x} {off_y} {extra}")
        return 0

    def way(which):
        def keep(emulator):
            now[which] = emulator.arg(1)
            return 0
        return keep

    exe.stub(owner, {0x4639D0: 0})
    exe.stub(0, {0x64A280: 1, 0x64A210: 1, 0x4DA150: 1, 0x4D30C0: 0, 0x4CD390: 0, 0x476A80: 2, 0x649970: 3, 0x648AD0: 3, 0x61AB00: 1, 0x64E260: 4,
                 0x6203B0: 1, 0x620410: 1, 0x6489A0: 2, 0x6489B0: 2})
    exe.stub(0x5000, {0x620BB0: 1})
    exe.hook(0x463740, lambda _e: 0x6000, 1)
    exe.hook(0x6488C0, lambda _e: AT_X, 1)
    exe.hook(0x648900, lambda _e: AT_Y, 1)
    exe.hook(0x45ADF0, lambda _e: AT_X, 0)
    exe.hook(0x45AE20, lambda _e: AT_Y, 0)
    exe.hook(0x64A380, lambda _e: now["time"], 1)
    exe.hook(0x64A3B0, lambda _e: now["time"], 1)
    exe.hook(0x6505C0, lambda _e: 1 if now["kind"] == "do6" else 0, 1)
    exe.hook(0x64A730, lambda _e: 0 if now["kind"] == "do21" else now["x"] & MASK, 1)
    exe.hook(0x64A780, lambda _e: now["y"] & MASK, 1)
    exe.hook(0x64A710, way("x"), 2)
    exe.hook(0x64A760, way("y"), 2)
    exe.hook(0x4CD540, make, 0)

    with open(path, encoding="ascii") as lines:
        for line in lines:
            number, kind, low, high, time, way_x, way_y = line.split()
            made.clear()
            now.update(kind=kind, time=int(time), x=int(way_x), y=int(way_y))
            exe.w32(unit, 3)
            exe.w32(unit + 4, kinds[kind])
            exe.w32(unit + 0x20, int(low))
            exe.w32(unit + 0x24, int(high))
            exe.w32(unit + 0x2C, path_record)
            if kind == "hit1":
                exe.call(0x4CED60, AT_Y, 3, 265, 0, 1, 1, 1, ecx=unit, edx=AT_X)
            elif kind == "hit12":
                exe.call(0x4CDDB0, 3, 3, 100, 75, ecx=unit, edx=kinds_table)
            else:
                exe.call({"do4": 0x4D34E0, "do6": 0x4D3630, "do20": 0x4D47F0, "do21": 0x4D48B0, "do22": 0x4D49F0, "do28": 0x4D5200,
                          "do36": 0x4D7400, "hit3": 0x4CF300, "hit19": 0x4CFC80}[kind], ecx=unit)
            if kind in ("do20", "do22"):
                signed = [value - (1 << 32) if value >> 31 else value for value in (now["x"] & MASK, now["y"] & MASK)]
                made.append(f"way {signed[0]} {signed[1]} 0")
            elif kind == "do21":
                made.append(f"count {now['x']} 0 0")
            print(number, kind, "|", " ".join(made), "|", exe.r32(unit + 0x20), exe.r32(unit + 0x24))


def inc(cases, results):
    print("// Stock game.exe 1.14d's client missile functions; generated by tools/emu/client_missiles.py (gen, game, inc).")
    print("// The case, then the line game.exe gives for it.")
    with open(cases, encoding="ascii") as given, open(results, encoding="ascii") as got:
        for case, result in zip(given, got, strict=True):
            print(f'{{ "{case.strip()}", "{result.strip()}" }},')


def main():
    args = sys.argv[1:]
    exe_path = None
    if "--exe" in args:
        at = args.index("--exe")
        exe_path = args[at + 1]
        del args[at:at + 2]
    if len(args) == 3 and args[0] == "gen":
        gen(int(args[1]), int(args[2]))
    elif len(args) == 2 and args[0] == "game":
        game(args[1], exe_path)
    elif len(args) == 3 and args[0] == "inc":
        inc(args[1], args[2])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
