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
    do17    FUN_004d44b0 (CltParam1 7, its row 181), radius way_x's size % 12; time: age
    do20    FUN_004d47f0 (Param1 6, Param2 2); time: age
    do21    FUN_004d48b0 with FUN_004cc910 (CltParam1 20), its count out; time: age
    do22    FUN_004d49f0 (CltParam1 3), no new subtile; time: age
    do28    FUN_004d5200 (CltParam1 15); time: age
    do35    FUN_004d72c0 (row 354); time: frames left
    do36    FUN_004d7400; time: frames left
    do42    FUN_004d66e0 with FUN_004d1300 (row 379's 200, 25, 150; rows 380, 382 and its pull); time: frames left
    hit1    FUN_004cf250 with FUN_004cef50 and FUN_004ced60 (radius 3, row 265, odds 1, its RandStart 5)
    hit3    FUN_004cf300 (rows 51, 52..54)
    hit12   FUN_004cf500 with FUN_004cddb0 (rows 69, 104, 105, odds 75; its two calcs hooked: radius 3, 100 frames)
    hit19   0x4cfc80 (rows 163..165)
    hit39   FUN_004d1ec0 (its row's next two)
    hit41   0x4d1f50 with FUN_004c7700 (rows 365, 366), its target its own subtile
    hit48   FUN_004d2760 (rows 88, 89, 417: 15 frames, pace 1152; its frames and pace)
    hit50   FUN_004d0b90 (rows 456 and 423, 10 tries)
    hit14   FUN_004cf640 (rows 88, 89 and the subtile each faces)
    hit31   FUN_004d14a0 (row time % 4 of 272, 273, 274, 417); its rate x 100 + its facing, time % 64
    hit32   FUN_004d06f0 with FUN_004cef50 (rows 42, 265, radius 1, odds 2); the unit's overlays (FUN_00470390) hooked
    hit52   FUN_004d0e00 with FUN_004d0b90 (rows 454, 456, 455, 10 tries), on nothing or a large monster
    hit55   FUN_004d1040 (rows 482, 483, 484)
    hit56   FUN_004d1110 (row 500); its facing, time % 64
    hit57   FUN_004d11d0 with FUN_004cef50 (row 591, radius 10, odds 20)
    hit60   FUN_004d1240 (rows 604, 621); its height
A hit from hit14 on struck a unit when way_x is odd.
And of the casts (components/game/fight/client_casts.cpp), at the target the caster's spot + (way_x, way_y):
    bone    FUN_004f3680 (row 218)
    blood   FUN_004c9490 (rows 18..20), its caster standing
    gore    FUN_004f3a60 (rows 115, 42, 151; subs 20 and 21), the corpse at the target; time % 3: small, large, neither
    fists   FUN_004f28a0 (row 556, radius 4)
Hooked, not the claim: the row, owner, skill, level, age, frames, position and data getters, the room and line tests
(all free), the standard step and the maker FUN_004cd540, whose request block is what's compared. Each prints
`id kind | row dx dy extra ... | seed_lo seed_hi`: every request in order, its subtile (or its target's) off the
missile's, `extra` the flag, start frame, Range or throw the kind sets, and the seed after.
"""
import sys

MASK = 0xFFFFFFFF
KINDS = ("do4", "do6", "do17", "do20", "do21", "do22", "do28", "do36", "hit1", "hit3", "hit12", "hit19", "bone", "blood", "gore", "fists",
         "do35", "do42", "hit39", "hit41", "hit48", "hit50", "hit14", "hit31", "hit32", "hit52", "hit55", "hit56", "hit57", "hit60")
CASTS = ("bone", "blood", "gore", "fists")
THROWN = ("do35", "do42", "hit39", "hit41", "hit48", "hit50", "hit14", "hit31", "hit52", "hit55", "hit56", "hit60")
MELTS = (272, 273, 274, 417)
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
    from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESP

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
        "do17": row(9, [], [(0x58, 7)]),
        "do20": row(3, [], [(0x58, 6), (0x5C, 2)]),
        "do21": row(4, [(0x1E, 285)], [(0x58, 20)]),
        "do22": row(5, [(0x1E, 286)], [(0x58, 3)]),
        "do28": row(6, [(0x1E, 115)], [(0x58, 15)]),
        "do35": row(12), "do42": 379, "hit39": row(10), "hit41": row(13), "hit48": row(14), "hit50": row(15),
        "do36": 363, "hit1": row(62, [(0x2C, 265)], [(0x6C, 3), (0x70, 1)]), "hit3": row(7, [(0x2C, 51), (0x2E, 52), (0x30, 54)]), "hit12": row(85, [(0x2C, 69), (0x2E, 104), (0x30, 105)], [(0x70, 75)]), "hit19": row(8, [(0x2C, 163), (0x2E, 165)]),
        "bone": 0, "blood": 0, "gore": 0, "fists": 0,
        "hit14": row(96, [(0x2C, 88), (0x2E, 89)]), "hit32": row(277, [(0x2C, 42), (0x2E, 265)], [(0x6C, 1), (0x70, 2)]),
        "hit52": row(452, [(0x2C, 454), (0x2E, 456), (0x30, 455)], [(0x6C, 10), (0x70, 15)]), "hit55": row(16, [(0x2C, 482), (0x2E, 483), (0x30, 484)]),
        "hit56": row(499, [(0x2C, 500)]), "hit57": row(550, [(0x2C, 591)], [(0x6C, 10), (0x70, 20)]), "hit60": row(603, [(0x2C, 604), (0x2E, 621)], [(0x6C, 85)]),
    }
    struck = exe.alloc(0x200)                        # a monster (type 1)
    exe.w32(struck, 1)
    row(379, [(0x96, 200)], [(0x38, 25), (0x3C, 150)])
    child, child_path = exe.alloc(0x200), exe.alloc(0x200)
    exe.w32(child + 0x2C, child_path)
    row(265, [], [(0x17C, 5)])
    row(69, [(0x96, 90)])
    row(181)
    row(115, [(0x18, 20), (0x1A, 21)])
    skills, kind_row = exe.alloc(0x23C), exe.alloc(0x200)
    exe.w32(table + 0xB98, skills)
    exe.w32(table + 0xBA0, 1)
    exe.w32(skills + 0x114, 0x3333)                  # cltcalc1's marker: Sacrifice's 3

    now, made = {}, []

    def make(emulator):
        block = emulator.mu.reg_read(UC_X86_REG_ECX)
        flags = emulator.r32(block)
        if now["kind"] in CASTS:
            x, y = (emulator.s32(block + 0x14), emulator.s32(block + 0x18)) if flags & 1 else (AT_X, AT_Y)
            to_x, to_y = emulator.s32(block + 0x1C), emulator.s32(block + 0x20)
            if not flags & 2:
                to_x, to_y = (to_x - x, to_y - y) if flags & 0x20 else (0, 0)
            if emulator.s32(block + 0x10) in (42, 151):      # no velocity: they stand, and the scatter's last aim is left in the block
                to_x = to_y = 0
            made.append(f"{emulator.s32(block + 0x10)} {x - AT_X} {y - AT_Y} {to_x} {to_y}")
            return 0
        x, y = (emulator.s32(block + 0x14), emulator.s32(block + 0x18)) if flags & 1 else (AT_X, AT_Y)
        if now["kind"] in THROWN:
            number, off_x, off_y = emulator.s32(block + 0x10), x - AT_X, y - AT_Y
            to_x, to_y = emulator.s32(block + 0x1C), emulator.s32(block + 0x20)
            if flags & 0x20 and (to_x or to_y):
                off_x, off_y = to_x - AT_X, to_y - AT_Y
                if off_x == off_y == 0 and number in (354, 380, 382):
                    off_y = 2                        # FUN_004c51e0's, facing 0
            made.append(f"{number} {off_x} {off_y} 0")
            return child
        off_x, off_y = x - AT_X, y - AT_Y
        if flags & 2:
            off_x, off_y = off_x + emulator.s32(block + 0x1C), off_y + emulator.s32(block + 0x20)
        elif flags & 0x20 and now["kind"] == "do4":
            off_x, off_y = emulator.s32(block + 0x1C) - AT_X, emulator.s32(block + 0x20) - AT_Y
        extra = {"do6": 1 if flags & 0x4000 else 0, "hit1": emulator.s32(block + 0x40), "hit32": emulator.s32(block + 0x40), "hit57": emulator.s32(block + 0x40), "hit12": emulator.s32(block + 0x4C)}.get(now["kind"], 0)
        made.append(f"{emulator.s32(block + 0x10)} {off_x} {off_y} {extra}")
        return 0

    def way(which):
        def keep(emulator):
            now[which] = emulator.arg(1)
            return 0
        return keep

    def noted(value):
        """A setter called on what was just made: its value as the line's fourth."""
        def note(emulator):
            made[-1] = f"{made[-1].rsplit(' ', 1)[0]} {value(emulator)}"
            return 0
        return note

    def faced(emulator):
        made[-1] = f"89 {emulator.s32(emulator.mu.reg_read(UC_X86_REG_ESP) + 8) - AT_X} {emulator.s32(emulator.mu.reg_read(UC_X86_REG_ESP) + 12) - AT_Y} 0"
        return 0

    def paced(emulator):
        now["pace"] = emulator.arg(1)
        return 0

    exe.hook(0x4DA250, noted(lambda emulator: -emulator.s32(emulator.mu.reg_read(UC_X86_REG_ESP) + 16)), 5)
    exe.hook(0x4DA5B0, lambda emulator: noted(lambda e: e.arg(0) * 10000 + now["pace"])(emulator) if now["kind"] == "hit48" else 0, 1)
    exe.stub(0, {0x4DA340: 0, 0x64A2B0: 2})
    exe.stub(15, {0x64A300: 1})
    exe.hook(0x649EF0, faced, 4)
    exe.hook(0x648690, paced, 4)
    exe.hook(0x6487F0, lambda _e: now["time"] % 64, 1)
    exe.hook(0x6488A0, lambda emulator: noted(lambda e: e.arg(1))(emulator) if now["kind"] in ("hit31", "hit56") else 0, 2)
    exe.hook(0x621780, noted(lambda emulator: emulator.arg(1) * 100 + int(made[-1].rsplit(" ", 1)[1])), 2)
    exe.hook(0x4DA1D0, noted(lambda emulator: emulator.arg(3)), 4)
    exe.hook(0x64A3E0, lambda emulator: emulator.r32(unit + 4), 1)
    exe.stub(1, {0x4638A0: 0})                       # a large monster
    exe.stub(0, {0x470390: 6})                       # an overlay on the unit
    exe.stub(100, {0x64B7C0: 5})
    exe.stub(owner, {0x4639D0: 0})
    exe.stub(3, {0x646CA0: 4})
    exe.stub(1, {0x4648F0: 0})                       # a target: no sound
    exe.hook(0x6486C0, lambda _e: 1152 if now["kind"] == "hit48" else 0, 1)
    exe.stub(0, {0x621DC0: 3, 0x648820: 2, 0x4B9A00: 3})
    exe.hook(0x64A570, lambda _e: abs(now["x"]) % 12, 1)
    exe.hook(0x451FE0, lambda _e: kind_row, 0)
    exe.hook(0x46ACE0, lambda _e: rows + 115 * 0x1A4, 0)

    def target(emulator):
        # FUN_004c52e0 (ECX the unit, EDX where x goes, a word where y goes): 1 with a point.
        from unicorn.x86_const import UC_X86_REG_EDX
        own = now["kind"] in THROWN
        emulator.w32(emulator.mu.reg_read(UC_X86_REG_EDX), AT_X + (0 if own else now["x"]))
        emulator.w32(emulator.arg(0), AT_Y + (0 if own else now["y"]))
        return 1

    exe.hook(0x4C52E0, target, 1)
    exe.hook(0x64A510, lambda _e: 181, 1)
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
            exe.w32(unit + 4, MELTS[int(time) % 4] if kind == "hit31" else kinds[kind])
            exe.w32(unit + 0x20, int(low))
            exe.w32(unit + 0x24, int(high))
            exe.w32(unit + 0x2C, path_record)
            if kind == "bone":
                exe.call(0x4F3680, 0, 1, 218, regs={"esi": unit})
            elif kind == "blood":
                exe.mu.mem_write(skills + 0xEA, (18).to_bytes(2, "little"))
                exe.call(0x4C9490, 1, ecx=unit, edx=0)
            elif kind == "gore":
                exe.mu.mem_write(skills + 0xEA, b"".join(number.to_bytes(2, "little") for number in (115, 42, 151)))
                exe.mu.mem_write(kind_row + 5, bytes([(4, 8, 0)[int(time) % 3]]))
                exe.call(0x4F3A60, 1, AT_X + int(way_x), AT_Y + int(way_y), 0, ecx=unit, edx=0)
            elif kind == "fists":
                exe.call(0x4F28A0, 556, AT_X + int(way_x), AT_Y + int(way_y), 4, 0, 1, ecx=unit, edx=AT_X + int(way_x))
            elif kind == "hit50":
                exe.call(0x4D0B90, 10, 15, 456, 423, regs={"eax": unit})
            else:
                exe.call({"do35": 0x4D72C0, "do42": 0x4D66E0, "hit39": 0x4D1EC0, "hit41": 0x4D1F50, "hit48": 0x4D2760, "do4": 0x4D34E0, "do6": 0x4D3630, "do17": 0x4D44B0, "do20": 0x4D47F0, "do21": 0x4D48B0, "do22": 0x4D49F0, "do28": 0x4D5200,
                          "do36": 0x4D7400, "hit3": 0x4CF300, "hit19": 0x4CFC80,
                          "hit1": 0x4CF250, "hit12": 0x4CF500, "hit14": 0x4CF640, "hit31": 0x4D14A0, "hit32": 0x4D06F0, "hit52": 0x4D0E00,
                          "hit55": 0x4D1040, "hit56": 0x4D1110, "hit57": 0x4D11D0, "hit60": 0x4D1240}[kind],
                         ecx=unit, edx=struck if KINDS.index(kind) >= KINDS.index("hit14") and int(way_x) % 2 else 0)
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
