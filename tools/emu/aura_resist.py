# SPDX-License-Identifier: GPL-3.0-or-later
"""A player's resistance under a curse or a monster's aura (a state's
resistance stat on the player), by game.exe's own code: the lowering goes on
the total, then the penalty, the -100 floor and the cap.

    python aura_resist.py gen N SEED > cases     # boundary grid + N random cases
    python aura_resist.py game cases > game.tsv  # game.exe 1.14d, run natively under the emulator
    test_aura_resist --resist cases > d2d.tsv    # the REAL d2d rules (tests/test_aura_resist.cpp)
    python aura_resist.py cmp cases game.tsv d2d.tsv

Runs next to upstream tools/emu (emu.py, life_apply.py).

A case is `id elem base max v diff exp pen`: elem 0 fire (stat 0x27, its max
0x28), 1 lightning (0x29 / 0x2a), 2 cold (0x2b / 0x2c), 3 poison (0x2d /
0x2e); base = the player's own total of that stat (gear, skills); max = its
max resist stat; v = the state's aurastat value (Conviction's, Lower
Resist's: a lowering; Salvation's: a raise); diff 0..2 and exp 0/1 the game
(a classic game takes -20 / -50 in Nightmare / Hell, 0x57be5f); pen = an
expansion game's DifficultyLevels penalty (the row FUN_0057be00 reads, read
only when exp is 1).

`game` prints `id adj effres`:
  adj    FUN_005c3540(player, stat, v): the value the curse / aura callback
         (FUN_005c35c0 for srvdofunc 30, FUN_005cedc0 for 65 / 66) stores in
         the state's stat list; a player keeps it whole (0x5c356b).
  effres FUN_0057be00 on the descriptor row of table 0x732980 with the
         defender a player (context +0x14 = 0): the total (base + adj, as
         FUN_00625480 sums the state lists) with the penalty, floored at -100
         and capped at 75 + the max stat (95 at most).
Hooked (not the claim): life_apply.Game's hooks and stubs: the stat getter
(FUN_00625480 total: a dict), the setter, the max life and the difficulty row
(FUN_00611d30). None of its stubs is on the player path (0x5c356b jumps past
the hireling test FUN_0063ee90; 0x639df0 / 0x63e990 are on the physical row
only); a hireling keeping v whole rests on reading 0x5c3570, not on this run.

Seeds: xorshift32 on a 32-bit masked state (the C++ side reads the cases, it
draws nothing).
"""
import os
import sys

sys.path.insert(0, os.getcwd())

MASK = 0xFFFFFFFF
STAT = (0x27, 0x29, 0x2B, 0x2D)        # elem -> resist stat; its max is the stat after
DESC = 0x732980


def xorshift(state):
    x = state[0]
    x ^= (x << 13) & MASK
    x ^= x >> 17
    x ^= (x << 5) & MASK
    state[0] = x & MASK
    return state[0]


def gen(n, seed):
    st = [(seed & MASK) or 1]
    cid = 0
    out = []
    for elem in range(4):
        for base in (-120, -100, -30, 0, 40, 75, 76, 90, 110, 150, 180, 250):
            for mx in (0, 5, 20, 30):
                for v in (0, -1, -30, -60, -85, -100, -150, 25):
                    for diff, exp, pen in ((0, 1, 0), (2, 1, -100), (1, 0, 0), (2, 0, 0)):
                        cid += 1
                        out.append(f"{cid} {elem} {base} {mx} {v} {diff} {exp} {pen}")
    for _ in range(n):
        cid += 1
        elem = xorshift(st) % 4
        base = xorshift(st) % 401 - 150
        mx = 0 if xorshift(st) % 3 == 0 else xorshift(st) % 41
        v = 0 if xorshift(st) % 8 == 0 else -(xorshift(st) % 201) + (60 if xorshift(st) % 6 == 0 else 0)
        diff = xorshift(st) % 3
        exp = xorshift(st) % 2
        pen = (0, -40, -100)[diff] if exp else 0
        out.append(f"{cid} {elem} {base} {mx} {v} {diff} {exp} {pen}")
    return out


def parse(path):
    with open(path) as fh:
        for no, line in enumerate(fh, 1):
            f = line.split()
            if not f:
                continue
            if len(f) != 8:
                raise ValueError(f"{path}:{no}: expected 8 fields, got {len(f)}")
            yield tuple(int(x) for x in f)


def s32(v):
    v &= MASK
    return v - (1 << 32) if v >> 31 else v


def game(path):
    import life_apply
    g = life_apply.Game()
    e = g.e
    player = e.alloc(0x100)                                           # type 0: a player (FUN_005c3540 keeps v whole)
    ctx = e.alloc(0x40)
    e.w32(ctx, g.game); e.w32(ctx + 4, g.diffrow); e.w32(ctx + 8, g.attacker); e.w32(ctx + 0xc, player)
    e.w32(ctx + 0x10, 1); e.w32(ctx + 0x14, 0)                       # defender a player
    game_view = e.view("game", g.game)
    rows = {}
    for k in range(12):                                                # the descriptor rows by resist stat (first wins)
        rows.setdefault(e.r32(DESC + 0x2c * k + 4), DESC + 0x2c * k)
    for cid, elem, base, mx, v, diff, exp, pen in parse(path):
        stat = STAT[elem]
        game_view.difficulty, game_view.expansion = diff, exp
        e.w32(g.diffrow, pen & MASK)
        g.stats.clear()
        adj = s32(e.call(0x5c3540, v & MASK, ecx=player, edx=stat))
        g.stats[(player, stat)] = base + adj
        g.stats[(player, stat + 1)] = mx
        eff = s32(e.call(0x57be00, regs={"ebx": rows[stat], "edi": ctx}))
        print(cid, adj, eff)


def cmp(cases, gpath, dpath):
    def rows(path):   # the d2d build may log timestamped lines: keep `id effres`
        out = {}
        with open(path) as fh:
            for line in fh:
                f = line.split()
                if len(f) >= 2 and all(x.lstrip("-").isdigit() for x in f):
                    out[int(f[0])] = int(f[-1])
        return out
    g, d = rows(gpath), rows(dpath)
    n = bad = 0
    for cid, *_ in parse(cases):
        n += 1
        if cid not in g or cid not in d:
            raise SystemExit(f"cmp: id {cid} missing")
        if g[cid] != d[cid]:
            bad += 1
            if bad <= 10:
                print(f"differ {cid}: game {g[cid]} d2d {d[cid]}")
    print(f"cases {n}: {bad} differ")
    sys.exit(1 if bad else 0)


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "gen":
        print("\n".join(gen(int(sys.argv[2]), int(sys.argv[3]))))
    elif what == "game":
        game(sys.argv[2])
    elif what == "cmp":
        cmp(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
