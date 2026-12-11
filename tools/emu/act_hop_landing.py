# SPDX-License-Identifier: GPL-3.0-or-later
"""Where game.exe lands a hero that takes an act-hop NPC's travel packet, from the real entry, on the real act-change arm.

Entry: FUN_0054d750 with the 13-byte C->S 0x38 packet {0x38, kind, npc id, 0x28}. Native: the busy gate FUN_0057eec0, FUN_0054bca0,
FUN_00579d60 (class branch), FUN_0054b830, FUN_0053aec0, FUN_0053acc0 (the act-change arm), FUN_0061b060 (the spawn-index pick
FUN_0066b2b0 -> the tile -> FUN_0064e7b0's free subtile on the real collision of the real DRLG level) and FUN_0064e7e0 (the act arm's
second free-spot search), on a level built by game.exe's own DRLG (drlg.alloc_act) with every room brought up. FUN_005531c0 and
FUN_006221a0 run natively: the unit's +0x14 is the player data, its +0x9c the client block. The client block's +0x1ac is the act of
SRCLEVEL (FUN_006427f0), the act the player stands in, so FUN_0053aec0 compares it with the destination act and takes the arm a
real hop takes (act change when they differ); its +0x3d4 bit 0 and +0x174 make FUN_00537860 return the unit natively; game +0x1d28
points at a block whose flag byte +8 is 0 (FUN_0053fce0 natively 0).

NOT native (stubs, recorded so a reviewer can attack them): FUN_00620bb0 / FUN_0061a1b0 (the player's room and level = SRCLEVEL),
FUN_00537340 (leaves the old act; it gets no index), FUN_00650be0 (room link and unlink of the unit: the 4th and 5th arguments of its
second call ARE the landing), FUN_00554670, FUN_005381f0, FUN_0053b320, FUN_005382e0, FUN_0053abe0, FUN_0064c040, FUN_00575bc0,
FUN_005754b0, FUN_0045ae20, FUN_0045adf0, FUN_005467e0 (act bookkeeping), FUN_00660e00 / FUN_00547f50 / FUN_00660ec0 (waypoint bit).
Quest words: all 0xff, or N random sets with the argument words=rand:N.

    uv run python act_hop_landing.py CLASS SRCLEVEL DESTLEVEL SEED [SEED ...]     # class 264, 75 -> 40 = Meshif Kurast Docks to Lut Gholein
Prints per seed `expect CLASS SEED X Y` (level-relative subtiles; the file act_hop_landing.expect is that output) after the call trace.
"""
import os
import random
import struct
import sys

import drlg

PKT = 0x38


def main():
    argv = [a for a in sys.argv[1:] if not a.startswith("words=")]
    words = next((a[6:] for a in sys.argv[1:] if a.startswith("words=")), os.environ.get("WORDS", "ff"))
    cls, src, dest = int(argv[0]), int(argv[1]), int(argv[2])
    e = drlg.boot()
    game = e.alloc(0x2000)
    player, ppath = e.alloc(0x200), e.alloc(0x40)
    npc, npath, ndata, nlist = e.alloc(0x200), e.alloc(0x40), e.alloc(0x100), e.alloc(16)
    pcdata, packet = e.alloc(0x400), e.alloc(16)
    qobj, qbuf = e.alloc(16), e.alloc(0x60)
    client = e.alloc(0x400)
    gflags = e.alloc(0x40)
    wrapper = e.alloc(0x100)
    e.mu.mem_write(qobj, struct.pack("<I", qbuf))
    e.w32(game + 0x1dc4, 0)
    e.w32(game + 0x1d28, gflags)                                  # +8 flag byte 0: FUN_0053fce0 -> 0
    e.w32(player, 0); e.w32(player + 0xc, 1); e.w32(player + 0x10, 1); e.w32(player + 0x2c, ppath)
    e.w32(player + 0x14, pcdata)                                  # FUN_006221a0 native
    e.w32(pcdata + 0x9c, client)                                  # FUN_005531c0 native
    e.mu.mem_write(client + 0x3d4, bytes([1])); e.w32(client + 0x174, player)   # FUN_00537860 native
    e.w32(npc, 1); e.w32(npc + 0xc, 900); e.w32(npc + 0x14, ndata); e.w32(npc + 4, cls)
    e.w32(ndata + 0x30, nlist); e.w32(npc + 0x2c, npath)
    e.w32(e.r32(0x6e10e0 + 4) + game + (900 & 0x7f) * 4, npc)
    for d in range(3):
        e.w32(pcdata + 0x10 + 4 * d, qobj)
    e.mu.mem_write(ppath + 2, struct.pack("<H", 100)); e.mu.mem_write(ppath + 6, struct.pack("<H", 100))
    e.mu.mem_write(npath + 2, struct.pack("<H", 100)); e.mu.mem_write(npath + 6, struct.pack("<H", 100))
    out = []
    e.hook(0x620bb0, lambda _e: 0x1000, 1)
    e.hook(0x61a1b0, lambda _e: src, 1)
    e.hook(0x5467e0, lambda _e: 0, 3)
    e.hook(0x660e00, lambda _e: _e.w32(_e.arg(1), 7) or 1, 2)
    e.hook(0x547f50, lambda _e: 0x4444, 0)
    e.hook(0x660ec0, lambda _e: 0, 2)
    e.hook(0x554ea0, lambda _e: out.append(("SAMEACT-move", _e.arg(0), _e.arg(1), _e.arg(2))) or 1, 5)
    e.hook(0x537340, lambda _e: out.append(("537340(lvl,dest)", _e.arg(0), _e.arg(1))) or 0, 2)
    e.hook(0x650be0, lambda _e: out.append(("650be0(path,unit,room,x,y)", _e.arg(0), _e.arg(1), _e.arg(2), _e.arg(3), _e.arg(4))) or 1, 5)
    for a, n in ((0x554670, 1), (0x5381f0, 0), (0x53b320, 0), (0x5382e0, 0), (0x53abe0, 0), (0x64c040, 1),
                 (0x575bc0, 0), (0x5754b0, 2), (0x45ae20, 0), (0x45adf0, 0)):
        e.hook(a, (lambda a: lambda _e: out.append((f"{a:x}",)) or 0)(a), n)
    from unicorn import UC_HOOK_CODE
    from unicorn.x86_const import UC_X86_REG_ESP

    def entry(name, addr, nargs):
        def cb(mu, _addr, _size, _user):
            sp = mu.reg_read(UC_X86_REG_ESP)
            out.append((name, *(e.r32(sp + 4 + 4 * i) for i in range(nargs))))
        e.mu.hook_add(UC_HOOK_CODE, cb, begin=addr, end=addr)
    entry("54b830(level,index)", 0x54b830, 2)
    entry("53aec0(level,index)", 0x53aec0, 2)
    entry("53acc0(level,index)", 0x53acc0, 2)
    entry("61b060(act,level,index)", 0x61b060, 3)
    entry("64e7e0(room,&pos,size,mask,n)", 0x64e7e0, 5)
    srcact = e.call(0x6427f0, src) & 0xff
    rng = random.Random(1234)
    for arg in argv[3:]:
        seed = int(arg, 0)
        act = drlg.alloc_act(e, drlg.act_of(dest), seed, dest)
        lvl = drlg.find_level(e, act, dest)
        r = e.r32(lvl + 0x10)
        while r:
            e.call(0x61b730, ecx=r)
            r = e.r32(r + 0x24)
        actno = e.call(0x6427f0, dest) & 0xff
        rand_words = words.startswith("rand")
        reps = int(words.split(":")[1]) if rand_words else 1
        e.w32(wrapper + 0x48, act)
        for k in range(4):
            e.w32(game + 0xbc + 4 * k, 0)
        e.w32(game + 0xbc + 4 * actno, wrapper)
        ox, oy = e.s32(lvl + 0x1c), e.s32(lvl + 0x20)
        lands = set()
        for _ in range(reps):
            e.mu.mem_write(qbuf, bytes(rng.getrandbits(8) for _ in range(0x60)) if rand_words else b"\xff" * 0x60)
            e.mu.mem_write(client + 0x1ac, bytes([srcact]))       # the player's own act: it stands in SRCLEVEL
            e.mu.mem_write(game + 0x6d, bytes([0]))
            e.mu.mem_write(packet, bytes([PKT]) + struct.pack("<III", 0, 900, 0x28))
            out.clear()
            e.call(0x54d750, packet, 13, ecx=game, edx=player)
            if reps == 1:
                print(f"seed {seed} class {cls} src {src} (act {srcact}) dest {dest} (act {actno}): origin {ox},{oy}")
                for c in out:
                    print("   ", c[0], " ".join(hex(v) if v > 0xffff else str(v) for v in c[1:]))
            pl = [c for c in out if c[0].startswith("650be0") and c[3]]
            mv = [c for c in out if c[0] == "SAMEACT-move"]
            if pl:
                lands.add(("actarm", pl[-1][4] - 5 * ox, pl[-1][5] - 5 * oy))
            elif mv:
                lands.add(("sameact", mv[0][2] - 5 * ox, mv[0][3] - 5 * oy))
            else:
                lands.add(("none",))
        for land in sorted(lands):
            if land[0] == "none":
                print(f"result {cls} {seed} NO-MOVE (words {words})")
            else:
                print(f"result {cls} {seed} {land[0]} {land[1]} {land[2]} (words {words})")
                if reps == 1:
                    print(f"expect {cls} {seed} {land[1]} {land[2]}")


main()
