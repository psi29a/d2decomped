# SPDX-License-Identifier: GPL-3.0-or-later
"""Client do 13 (FUN_004d3f10): the row Blizzard's centre picks and where it drops a client shard.

    python client_blizzard.py gen N SEED > cases     # edge grid + N random cases
    python client_blizzard.py game cases > game.tsv  # FUN_004d3f10 natively under the emulator
    python client_blizzard.py inc cases game.tsv > ../../tests/client_blizzard_cases.inc
    test_client_blizzard cases                       # d2d's rules::client_shard_drop, the same lines

Runs next to upstream's tools/emu (emu.py), like sk_ground_blizz.py (the server's FUN_005a9820).

FUN_004d3f10 is the client do function 13 (table 0x72a398 + 4 x 13, blizzardcenter). Native: it, its
callee FUN_004ce320, the seed set FUN_00650e40, the draws FUN_0045c3e0 and the memset. The data table
(the pointer at 0x744304) holds one Missiles.txt row (CltSubMissile1 +0x1e, CltSubMissile2 +0x20) and
one Skills.txt row. Hooked (not the claim): the skill and level FUN_0064a280 / FUN_0064a210, the owner
FUN_004639d0, calc1 / calc2 FUN_00646ca0 (by the row field it's handed), the age FUN_0064a3b0, the room
FUN_00620bb0, the centre's subtile FUN_0045adf0 / FUN_0045ae20, the spot's collision FUN_0064cb30
(always free), the maker FUN_004cd540 (records its params block: row +0x10, x +0x14, y +0x18), and
FUN_004ce420 / FUN_004d30c0 / FUN_004cd390 (nothing).

A case is `id lo hi sub1 sub2 cell_x cell_y age every radius`: the centre's seed {lo, hi}, then the rest.
`game` prints `id row x y lo hi`: the shard's row and spot ('-' for none made) and the seed after.
"""
import os
import sys

sys.path.insert(0, os.getcwd())

MASK = 0xFFFFFFFF


def xorshift(state):
    x = state[0]
    x ^= (x << 13) & MASK
    x ^= x >> 17
    x ^= (x << 5) & MASK
    state[0] = x & MASK
    return state[0]


def gen(n, seed):
    st = [seed & MASK or 1]
    i = 0
    for sub1, sub2 in ((159, 162), (159, -1), (159, 159), (162, 159), (0, 0x7FFF)):
        for radius in (-1, 0, 1, 2, 7, 12):
            for every in (-2, 0, 1, 4):
                for age in (0, 1, 4, 7, 8):
                    print(i, xorshift(st), xorshift(st), sub1, sub2, 25000 + xorshift(st) % 200, 5600 + xorshift(st) % 200, age, every, radius)
                    i += 1
    for _ in range(n):
        sub1 = (159, 159, 0, xorshift(st) % 0x8000)[xorshift(st) % 4]
        sub2 = (162, -1, sub1, xorshift(st) % 0x10000 - 0x8000)[xorshift(st) % 4]
        cell_x = (xorshift(st) % 70000, xorshift(st) - 0x80000000)[xorshift(st) % 8 == 0]
        cell_y = (xorshift(st) % 70000, xorshift(st) - 0x80000000)[xorshift(st) % 8 == 0]
        age = (xorshift(st) % 200, xorshift(st) % 0x80000000)[xorshift(st) % 8 == 0]
        every = (4, 1 + xorshift(st) % 8, xorshift(st) % 21 - 10, xorshift(st) - 0x80000000)[xorshift(st) % 4]
        radius = (7, 1 + xorshift(st) % 30, xorshift(st) % 11 - 5, xorshift(st) - 0x80000000)[xorshift(st) % 4]
        print(i, xorshift(st), xorshift(st), sub1, sub2, cell_x, cell_y, age, every, radius)
        i += 1


def cases(path):
    with open(path) as f:
        for ln in f:
            p = ln.split()
            if len(p) == 10:
                yield tuple(int(v) for v in p)


def game(path, exe=None):
    import emu
    from unicorn.x86_const import UC_X86_REG_ECX
    e = emu.Emu(exe) if exe else emu.Emu()
    cur = {}
    made = []
    table, row, skill, unit = e.alloc(0x1000), e.alloc(0x1a4), e.alloc(0x23c), e.alloc(0x200)
    e.w32(0x744304, table)
    e.w32(table + 0xB64, row)
    e.w32(table + 0xB6C, 1)
    e.w32(table + 0xB98, skill)
    e.w32(table + 0xBA0, 1)
    e.w32(skill + 0x138, 0x1111)                     # calc1's marker
    e.w32(skill + 0x13C, 0x2222)                     # calc2's
    e.w32(unit, 3)                                   # a missile unit, its class (+4) row 0

    def ret(v):
        return lambda _e: v
    e.hook(0x64a280, ret(0), 1)
    e.hook(0x64a210, ret(1), 1)
    e.hook(0x4639d0, ret(0x5000), 0)
    e.hook(0x646ca0, lambda e_: cur["radius"] if e_.arg(1) == 0x1111 else cur["every"], 4)
    e.hook(0x64a3b0, lambda _e: cur["age"], 1)
    e.hook(0x620bb0, ret(0x6000), 1)
    e.hook(0x45adf0, lambda _e: cur["cell_x"], 0)
    e.hook(0x45ae20, lambda _e: cur["cell_y"], 0)
    e.hook(0x64cb30, ret(0), 4)

    def on_make(e_):
        p = e_.mu.reg_read(UC_X86_REG_ECX)
        made.append((e_.s32(p + 0x10), e_.s32(p + 0x14), e_.s32(p + 0x18)))
        return 0                                     # nothing made: FUN_004ce420 not called
    e.hook(0x4cd540, on_make, 0)
    e.hook(0x4ce420, ret(0), 0)
    e.hook(0x4d30c0, ret(0), 0)
    e.hook(0x4cd390, ret(0), 0)
    for cid, lo, hi, sub1, sub2, cell_x, cell_y, age, every, radius in cases(path):
        cur.update(age=age & MASK, cell_x=cell_x & MASK, cell_y=cell_y & MASK, every=every & MASK, radius=radius & MASK)
        made.clear()
        e.mu.mem_write(row + 0x1E, (sub1 & 0xFFFF).to_bytes(2, "little") + (sub2 & 0xFFFF).to_bytes(2, "little"))
        e.w32(unit + 0x20, lo)
        e.w32(unit + 0x24, hi)
        e.call(0x4d3f10, ecx=unit)
        after = (e.r32(unit + 0x20), e.r32(unit + 0x24))
        if made:
            print(cid, made[0][0], made[0][1], made[0][2], after[0], after[1])
        else:
            print(cid, "-", "-", "-", after[0], after[1])


def inc(cpath, gpath):
    print("// Stock game.exe 1.14d, FUN_004d3f10 (client do 13) -> FUN_004ce320; generated by tools/emu/client_blizzard.py")
    print("// (gen 3000 1, game, inc): case inputs, then made (0: none), the row, x, y and the seed after.")
    print("// lo, hi, sub1, sub2, cell_x, cell_y, age, every, radius, made, row, x, y, lo after, hi after")
    want = {}
    with open(gpath) as f:
        for ln in f:
            p = ln.split()
            if len(p) == 6 and p[0].isdigit():
                want[int(p[0])] = p[1:]
    for case in cases(cpath):
        got = want[case[0]]
        made = got[0] != "-"
        values = list(case[1:]) + [int(made)] + [int(g) if made else 0 for g in got[:3]] + [int(g) for g in got[3:]]
        print("    { " + ", ".join(str(v) + ("u" if k in (0, 1, 13, 14) else "") for k, v in enumerate(values)) + " },")


def main():
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if len(args) == 3 and args[0] == "gen":
        gen(int(args[1]), int(args[2]))
    elif len(args) == 2 and args[0] == "game":
        game(args[1], exe)
    elif len(args) == 3 and args[0] == "inc":
        inc(args[1], args[2])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
