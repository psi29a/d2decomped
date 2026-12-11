# SPDX-License-Identifier: GPL-3.0-or-later
"""prnext2: how many members does the Gidbinn's guardian pack have, from game.exe's own pack maker FUN_005b9930
(the altar timer FUN_005b9a30's call: ecx = game, edx = the room at the altar's spot), on a real Flayer Jungle (level 78)
of a real booted game, the unit made by game.exe's own maker chain FUN_005a43e0 -> FUN_005a09e0 -> the free-spot search
FUN_0054dc40 -> FUN_005b2f20 -> FUN_005a0760 (champion roll / unique mods) -> FUN_005a2120 -> FUN_005a0c00 (rand(4) + 3).
Nothing is stubbed: the units are made by the game's own code in a real level and its rooms (upstream tools/emu monsters.py's
new_game / act_of, every room brought up with FUN_0061b730). The only hook is a code-address recorder on FUN_00555230 (the unit
maker both the leader and the minions go through) and on FUN_005b2f20, reading its arguments, writing nothing.

    python pn2_gidpack.py [first_seed [last_seed [difficulty]]]    # run from anywhere; chdirs into the upstream emulator checkout

Line: `seed S diff D room R made N leader_class C minions M classes [..] flags F mods [..]`
  made: units FUN_00555230 made during the call; minions: those of class != the leader's.
"""
import os
import struct
import sys

EMU = os.environ.get("D2_UP_EMU", os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, EMU)
os.chdir(EMU)
from unicorn import UC_HOOK_CODE                                # noqa: E402
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP    # noqa: E402
import drlg                                                     # noqa: E402
import monsters                                                 # noqa: E402

JUNGLE = 78
GUARD = 407
MAKE_PACK = 0x5B9930


def run_one(e, seed, diff):
    g = monsters.new_game(e, seed, diff)
    act = monsters.act_of(e, g, JUNGLE, drlg.act_of(JUNGLE))
    lvl = drlg.find_level(e, e.r32(act + 0x48), JUNGLE)
    if not lvl:
        raise SystemExit(f"level {JUNGLE} not built")
    rooms = []
    r = e.r32(lvl + 0x10)
    while r:
        e.call(0x61B730, ecx=r)          # every room up first (tiles, room1 and its grid), level-list order
        rooms.append(r)
        r = e.r32(r + 0x24)
    room1 = e.call(0x61A180, act)         # then the room pass of every room (FUN_0052d160's walk: the act's room1 list, newest first),
    while room1:                          # as the game fills the level before any player stands in it
        if e.r32(room1 + 0x10) in rooms:
            e.call(0x52D0F0, ecx=g, edx=room1)
        room1 = e.r32(room1 + 0x7C)
    # the altar: the object unit (type 2) of class 252 the room pass placed, as the game has it; its spot is what
    # FUN_005b9ae0 / FUN_005b9b40 keep in the record data (+8, +0xc) and FUN_005b9a30 hands to FUN_00619da0
    def units(kind):
        out = {}
        r1 = e.call(0x61A180, act)
        while r1:
            u = e.r32(r1 + 0x74)
            while u:
                if e.r32(u) == kind:
                    out[e.r32(u + 0xC)] = u
                u = e.r32(u + 0xE8)
            r1 = e.r32(r1 + 0x7C)
        return out
    altar = [u for u in units(2).values() if e.r32(u + 4) == 252]
    if len(altar) != 1:
        return None
    path = e.r32(altar[0] + 0x2C)          # the object's path: +0xc x, +0x10 y (subtiles)
    x, y = e.r32(path + 0xC), e.r32(path + 0x10)
    room1 = e.call(0x619DA0, act, x, y)
    before = set(units(1))
    made = []

    def on_make(mu, addr, size, _):      # FUN_00555230(ECX type, EDX class; x, y, ...)
        if mu.reg_read(UC_X86_REG_ECX) == 1:
            made.append(mu.reg_read(UC_X86_REG_EDX))
    seen = {}

    def on_roll(mu, addr, size, _):      # FUN_005a0760 (ECX unit; stack: game, champions flag): the unit seed it rolls on
        sp = mu.reg_read(UC_X86_REG_ESP)
        u = mu.reg_read(UC_X86_REG_ECX)
        seen.setdefault("roll", (e.r32(u + 0x20), e.r32(u + 0x24), e.r32(sp + 8)))
    hooks = [e.mu.hook_add(UC_HOOK_CODE, on_make, begin=0x555230, end=0x555230),
             e.mu.hook_add(UC_HOOK_CODE, on_roll, begin=0x5A0760, end=0x5A0760)]
    e.mu.ctl_remove_cache(0x5A0760, 0x5A0765)     # blocks the room pass already ran are cached: drop it so the hook fires
    gstate = (e.r32(g + 0xD0), e.r32(g + 0xD4))
    data = e.alloc(0x80)
    try:
        e.call(MAKE_PACK, ecx=g, edx=room1, regs={"esi": data}, limit=20000000)
    finally:
        for h in hooks:
            e.mu.hook_del(h)
    after = units(1)
    new = [u for i, u in after.items() if i not in before]
    classes = [e.r32(u + 4) for u in new]
    return room1, (x, y), classes, new, gstate, seen, data, g


def main():
    first = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    last = int(sys.argv[2]) if len(sys.argv) > 2 else first
    diff = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    e = drlg.boot()
    for seed in range(first, last + 1):
        res = run_one(e, seed, diff)
        if res is None:
            print(f"seed {seed} diff {diff} no single altar on the level")
            continue
        room1, spot, classes, new, gstate, seen, data, g = res
        lead = [u for u in new if e.r32(u + 4) == 407]
        md = e.r32(lead[0] + 0x14) if lead else 0
        flags = e.r16(md + 0x16) if md else -1
        mods = [b for b in e.read(md + 0x1C, 9) if b] if md else []
        mins = len(classes) - len(lead)
        print(f"seed {seed} diff {diff} altar {spot} leaders {len(lead)} minions {mins} minion_classes {sorted(set(c for c in classes if c != 407))} "
              f"flags {flags:#x} mods {mods} made_flag {e.read(data + 2, 1)[0]} gamestream {gstate[0]:#x},{gstate[1]:#x} roll_seed {seen['roll'][0]:#x},{seen['roll'][1]:#x} champions_arg {seen['roll'][2]}")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
