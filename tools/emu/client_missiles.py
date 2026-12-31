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
And of the ones the server's functions run too (SHARED), whose rows hold the same values in both sets of columns, each
at level time % 30 + 1, its aim (way_x, way_y):
    do3     0x4d3460 with FUN_004ce050 (row 221) on a new subtile; its loops, CltCalc1 being over 0 when way_x is odd
    do16    FUN_004d43a0 (row 180; 1 unlit), on a new subtile when way_x is odd
    do19    FUN_004d46d0 (CltParam1 2, 2 19; row 261); time: age; its next way
    do49    FUN_004d5ba0 with FUN_004ced20 (CltParam1 9, row 472); time: age
    do50    FUN_004d5c10 with FUN_004cdc30 (CltParams 3, 4, 2, 128, 30, row 481); time: age; its height, and the next seed
    do52    FUN_004d5f80 (row 518), on a new subtile when way_x is odd
    do56    FUN_004d6130 (CltParams 25, 3, 45; rows 654, 655), way_x's size further on; time: age
    hit2    FUN_004cefe0 by 0x4cf2b0 (cHitPars time % 4, way_x's size % 4, 3; row 44, Params 20 and 14); velocity and loops
    hit16   FUN_004cf800 (cHitPar1 10), time % 3 hops left, one other unit at the aim; its hops
    hit25   FUN_004cfe30 with FUN_004cfd70 (cHitPars 9, 2; row 207), units at the aim, at half of it and at (2, 1), in one room
    hit28   FUN_004d02e0 with FUN_004d01d0 (cHitPar1 time % 4; row 50, Param1 20); velocity and loops
    hit29   FUN_004d0380 as Grim Ward's start (row 250), then as the client's totem that makes (251); the Range of each
    hit30   FUN_004d04d0 (cHitPar1 4, row 262), each one's way kept
    hit47   FUN_004d0a80 with FUN_004c7700 (cHitPars 8, 2: that many a level more; rows 412, 413)
    hit62   FUN_004d2af0 (cHitPar1 10, row 656), way_x's size further on
Hooked, not the claim: the row, owner, skill, level, age, frames, position and data getters, the room and line tests
(all free), the standard step and the maker FUN_004cd540, whose request block is what's compared. Each prints
`id kind | row dx dy extra ... | seed_lo seed_hi`: every request in order, its subtile (or its target's) off the
missile's, `extra` the flag, start frame, Range or throw the kind sets, and the seed after.
"""
# gaps-runs: 004c7700, 004c9490, 004cc910, 004cdc30, 004cddb0, 004ce050, 004ce140, 004ced20, 004ced60, 004cef50, 004cefe0, 004cf250
# gaps-runs: 004cf2b0, 004cf300, 004cf500, 004cf640, 004cf800, 004cfc80, 004cfd70, 004cfe30, 004d01d0, 004d02e0, 004d0380, 004d04d0
# gaps-runs: 004d06f0, 004d0a80, 004d0b90, 004d0e00, 004d1040, 004d1110, 004d11d0, 004d1240, 004d1300, 004d14a0, 004d1ec0, 004d1f50
# gaps-runs: 004d2760, 004d2af0, 004d3460, 004d34e0, 004d3630, 004d43a0, 004d44b0, 004d46d0, 004d47f0, 004d48b0, 004d49f0, 004d5200
# gaps-runs: 004d5ba0, 004d5c10, 004d5f80, 004d6130, 004d66e0, 004d72c0, 004d7400, 004f28a0, 004f3680, 004f3a60, 006492a0
import sys

MASK = 0xFFFFFFFF
KINDS = ("do4", "do6", "do17", "do20", "do21", "do22", "do28", "do36", "hit1", "hit3", "hit12", "hit19", "bone", "blood", "gore", "fists",
         "do35", "do42", "hit39", "hit41", "hit48", "hit50", "hit14", "hit31", "hit32", "hit52", "hit55", "hit56", "hit57", "hit60",
         "do3", "do16", "do19", "do49", "do50", "do52", "do56", "hit2", "hit16", "hit25", "hit28", "hit29", "hit30", "hit47", "hit62")
SHARED = {"do3": 0x4D3460, "do16": 0x4D43A0, "do19": 0x4D46D0, "do49": 0x4D5BA0, "do50": 0x4D5C10, "do52": 0x4D5F80, "do56": 0x4D6130,
          "hit2": 0x4CF2B0, "hit16": 0x4CF800, "hit25": 0x4CFE30, "hit28": 0x4D02E0, "hit29": 0x4D0380, "hit30": 0x4D04D0, "hit47": 0x4D0A80,
          "hit62": 0x4D2AF0}
CASTS = ("bone", "blood", "gore", "fists")
THROWN = ("do35", "do42", "hit39", "hit41", "hit48", "hit50", "hit14", "hit31", "hit52", "hit55", "hit56", "hit60")
MELTS = (272, 273, 274, 417)
AT_X, AT_Y = 60, 70
SKILLS = 40                                              # the skills a SHARED kind may name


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
            time = {"do49": time % 27, "do50": time % 50 * 3, "do56": time % 50 * 3}.get(kind, time)
            reach = 9 if kind == "hit16" else 30
            print(number, kind, xorshift(state), xorshift(state), time, xorshift(state) % (2 * reach + 1) - reach, xorshift(state) % (2 * reach + 1) - reach)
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
    kinds.update({
        "do3": row(20, [(0x1E, 221)]), "do16": row(179, [(0x1E, 180)]), "do19": row(260, [(0x1E, 261)], [(0x58, 2), (0x5C, 19)]),
        "do49": row(471, [(0x1E, 472)], [(0x58, 9)]), "do50": row(479, [(0x1E, 481)], [(0x58, 3), (0x5C, 4), (0x60, 2), (0x64, 128), (0x68, 30)]),
        "do52": row(517, [(0x1E, 518)]), "do56": row(546, [(0x1E, 654), (0x20, 655)], [(0x58, 25), (0x5C, 3), (0x60, 45)]),
        "hit2": row(43, [(0x2C, 44)]), "hit16": row(93, [], [(0x6C, 10)]), "hit25": row(206, [(0x2C, 207)], [(0x6C, 9), (0x70, 2)]),
        "hit28": row(239, [(0x2C, 50)]), "hit29": row(249, [(0x2C, 250)]), "hit30": row(260 + 40, [(0x2C, 262)], [(0x6C, 4)]),
        "hit47": row(411, [(0x2C, 412), (0x2E, 413)], [(0x6C, 8), (0x70, 2)]), "hit62": row(654, [(0x2C, 656)], [(0x6C, 10)]),
    })
    row(250, [(0x2C, 251)])
    row(44, [], [(0x38, 20), (0x3C, 14)])
    row(50, [], [(0x38, 20)])
    struck = exe.alloc(0x200)                        # a monster (type 1)
    exe.w32(struck, 1)
    row(379, [(0x96, 200)], [(0x38, 25), (0x3C, 150)])
    child, child_path = exe.alloc(0x200), exe.alloc(0x200)
    exe.w32(child + 0x2C, child_path)
    row(265, [], [(0x17C, 5)])
    row(69, [(0x96, 90)])
    row(181)
    row(115, [(0x18, 20), (0x1A, 21)])
    skills, kind_row = exe.alloc(SKILLS * 0x23C), exe.alloc(0x200)
    exe.w32(table + 0xB98, skills)
    exe.w32(table + 0xBA0, 1)
    exe.w32(skills + 0x114, 0x3333)                  # cltcalc1's marker: Sacrifice's 3

    now, made = {}, []

    def shared(emulator, block, flags):
        """A SHARED kind's request: its row, its aim off its start (always the missile's subtile) and what the kind adds."""
        kind, field = now["kind"], lambda at: emulator.s32(block + 4 * at)
        assert field(0xC) == now["level"] and (kind == "hit29" or field(0xB) == now["skill"])
        assert not flags & 1 or (field(5), field(6)) == (AT_X, AT_Y)
        to_x, to_y = (field(7), field(8)) if flags & 2 else (field(7) - AT_X - now["shift"], field(8) - AT_Y) if flags & 0x20 and (field(7) or field(8)) else (0, 0)
        if kind == "hit62" and to_x == to_y == 0:
            to_x = to_y = 1                              # one with a velocity sent at its own subtile: the maker's
        pace = field(0xA) * 75 // 100                    # the maker's (0x4cd6f2)
        extra = {"do3": field(0xD) if flags & 8 else 0, "do16": 1 if flags & 0x4000 else 0, "do50": field(9), "hit2": pace * 100 + (field(0xD) if flags & 8 else 0),
                 "hit28": pace * 100 + (field(0xD) if flags & 8 else 0), "hit29": field(0x13) if flags & 0x8000 else 0}.get(kind, 0)
        if kind == "hit29":
            now["made_skill"] = field(0xB)
        made.append(f"{field(4)} {to_x} {to_y} {extra}")
        return child

    def make(emulator):
        block = emulator.mu.reg_read(UC_X86_REG_ECX)
        flags = emulator.r32(block)
        if now["kind"] in SHARED:
            return shared(emulator, block, flags)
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
            if emulator.arg(0) == child:                 # what it made keeps its own way: the aim it was sent on, or its hops
                aim = made[-1].split(" ")
                value = emulator.s32(emulator.mu.reg_read(UC_X86_REG_ESP) + 8)
                if now["kind"] == "hit16":
                    made[-1] = " ".join([*aim[:3], str(value)])
                else:
                    assert int(aim[1 if which == "x" else 2]) == value
                return 0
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
    exe.hook(0x64B7C0, lambda _e: now["x"] % 2 if now["kind"] == "do3" else 100, 5)
    exe.stub(owner, {0x4639D0: 0})
    exe.hook(0x646CA0, lambda emulator: ((emulator.arg(2) * 7 + 3) % 23 - 2) & MASK if now["kind"] == "hit29" else 3, 4)
    exe.stub(1, {0x4648F0: 0})                       # a target: no sound
    exe.hook(0x6486C0, lambda _e: 1152 if now["kind"] == "hit48" else 0, 1)
    exe.stub(0, {0x621DC0: 3, 0x648820: 2, 0x4B9A00: 3})
    exe.hook(0x64A570, lambda _e: abs(now["x"]) % 12, 1)
    exe.hook(0x451FE0, lambda _e: kind_row, 0)
    exe.hook(0x46ACE0, lambda _e: rows + 115 * 0x1A4, 0)

    def target(emulator):
        # FUN_004c52e0 (ECX the unit, EDX where x goes, a word where y goes): 1 with a point.
        from unicorn.x86_const import UC_X86_REG_EDX
        own = now["kind"] in THROWN                      # SHARED ones have the case's aim
        emulator.w32(emulator.mu.reg_read(UC_X86_REG_EDX), AT_X + (0 if own else now["x"]))
        emulator.w32(emulator.arg(0), AT_Y + (0 if own else now["y"]))
        return 1

    exe.hook(0x4C52E0, target, 1)
    exe.hook(0x64A510, lambda _e: 181, 1)
    exe.hook(0x64A280, lambda _e: now["skill"], 1)
    exe.hook(0x64A210, lambda _e: now["level"], 1)
    exe.stub(0, {0x4DA150: 1, 0x4D30C0: 0, 0x4CD390: 0, 0x476A80: 2, 0x649970: 3, 0x648AD0: 3, 0x61AB00: 1, 0x64E260: 4,
                 0x6203B0: 1, 0x620410: 1, 0x6489A0: 2, 0x6489B0: 2})
    exe.stub(0x5000, {0x620BB0: 1})
    exe.hook(0x463740, lambda _e: 0x6000, 1)
    exe.hook(0x6488C0, lambda emulator: AT_X + (now["other"][0] if emulator.arg(0) == other_path else now["shift"]), 1)
    exe.hook(0x648900, lambda emulator: AT_Y + (now["other"][1] if emulator.arg(0) == other_path else 0), 1)
    exe.hook(0x45ADF0, lambda emulator: AT_X + (now["other"][0] if emulator.mu.reg_read(UC_X86_REG_ECX) == other else now["shift"]), 0)
    exe.hook(0x45AE20, lambda emulator: AT_Y + (now["other"][1] if emulator.mu.reg_read(UC_X86_REG_ECX) == other else 0), 0)
    exe.stub(0, {0x4D2D70: 1, 0x64A400: 2})              # do 56 sets what it made off; hit 16's last unit
    exe.hook(0x64A380, lambda _e: now["time"], 1)
    exe.hook(0x64A3B0, lambda _e: now["time"], 1)
    exe.hook(0x6505C0, lambda _e: 1 if now["kind"] in ("do6", "do3") or now["kind"] in SHARED and now["x"] % 2 else 0, 1)

    def data(_emulator):
        kind = now["kind"]
        return 0 if kind == "do21" else abs(now["x"]) if kind == "do19" else now["time"] % 3 if kind == "hit16" else now["x"] & MASK

    def nearest(emulator):
        # FUN_004c5eb0 (ECX the owner, EDX x; y, radius, filter, the struck unit's id, 0): the other unit, within the radius.
        assert (emulator.arg(0), emulator.arg(2)) == (AT_Y, 0x88583)
        return other if now["x"] ** 2 + now["y"] ** 2 <= emulator.arg(1) ** 2 else 0

    def walk(emulator):
        # FUN_004c5c40 (ECX the owner, EDX x; y, radius, filter, callback, its context, a flag): what it's asked for.
        assert (emulator.arg(0), emulator.arg(2), emulator.arg(3)) == (AT_Y, 0xA783, 0x4CFD70)
        now["walk"] = emulator.arg(1), emulator.read(emulator.arg(4), 0x18)
        return 0

    other, other_path, context, scan = exe.alloc(0x200), exe.alloc(0x200), exe.alloc(0x20), exe.alloc(0x20)
    exe.w32(other, 1)
    exe.w32(other + 0x2C, other_path)
    exe.hook(0x4C5EB0, nearest, 5)
    exe.hook(0x4C5C40, walk, 6)
    exe.hook(0x64A730, data, 1)
    exe.hook(0x64A780, lambda _e: now["y"] & MASK, 1)
    exe.hook(0x64A710, way("x"), 2)
    exe.hook(0x64A760, way("y"), 2)
    exe.hook(0x4CD540, make, 0)

    with open(path, encoding="ascii") as lines:
        for line in lines:
            number, kind, low, high, time, way_x, way_y = line.split()
            made.clear()
            now.update(kind=kind, time=int(time), x=int(way_x), y=int(way_y), other=(int(way_x), int(way_y)), level=0, skill=0,
                       shift=abs(int(way_x)) if kind in ("do56", "hit62") else 0)
            exe.w32(table + 0xBA0, SKILLS if kind in SHARED else 1)
            exe.w32(unit, 3)
            exe.w32(unit + 4, MELTS[int(time) % 4] if kind == "hit31" else kinds[kind])
            exe.w32(unit + 0x20, int(low))
            exe.w32(unit + 0x24, int(high))
            exe.w32(unit + 0x2C, path_record)
            if kind in SHARED:
                now.update(level=int(time) % 30 + 1, skill=5)
                if kind == "do19":
                    now["x"] = abs(now["x"])
                if kind == "hit2":
                    for at, value in ((0x6C, int(time) % 4), (0x70, abs(int(way_x)) % 4), (0x74, 3)):
                        exe.w32(rows + 43 * 0x1A4 + at, value)
                elif kind == "hit28":
                    exe.w32(rows + 239 * 0x1A4 + 0x6C, int(time) % 4)
                exe.call(SHARED[kind], 0, ecx=unit, edx=struck if kind == "hit16" else 0)
                if kind == "hit29":                      # the totem it made ends in its turn
                    exe.w32(unit + 4, 250)
                    now["skill"] = now["made_skill"]
                    exe.call(SHARED[kind], 0, ecx=unit, edx=0)
                elif kind == "hit25":
                    radius, block = now["walk"]
                    exe.mu.mem_write(context, block)
                    exe.w32(scan + 8, context)
                    count = 0
                    for spot in ((int(way_x), int(way_y)), (int(int(way_x) / 2), int(int(way_y) / 2)), (2, 1)):
                        now["other"] = spot
                        if spot[0] ** 2 + spot[1] ** 2 <= radius ** 2:
                            exe.w32(scan + 4, count)
                            count += exe.call(0x4CFD70, ecx=scan, edx=other)
                elif kind == "do19":
                    made.append(f"way {now['x']} 0 0")
            elif kind == "bone":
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
            drawn = kind in ("do56", "hit62")               # its seed set anew from where it is, d2d's a passing one
            print(number, kind, "|", " ".join(made), "|", 0 if drawn else exe.r32(unit + 0x20), 0 if drawn else exe.r32(unit + 0x24))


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
