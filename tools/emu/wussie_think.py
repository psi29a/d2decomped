# SPDX-License-Identifier: GPL-3.0-or-later
"""The caged prisoner's think (Wussie, MonAI 131, FUN_005ee3c0;
docs/research/re/quests-act5.md).

    uv run python wussie_think.py [cases] [seed] [--dump tests/wussie_think_cases.inc]
    uv run python wussie_think.py --mutation-check

The think runs natively on random scenes, its wander (FUN_005de200) too, down
to the move (FUN_005a7c20). Hooked: its cage's portal (FUN_00588d60), the
player by it (FUN_005ddf20), whether the cage has one gone through
(FUN_00588830 / FUN_00588880), the door (FUN_00588e10), opening the portal
(FUN_005888d0), the cry (FUN_00588dd0) and its help-me line (FUN_005531c0 /
FUN_0053dff0), the list it joins (FUN_005b1990), the walk at the portal
(FUN_005dec80), the stand (FUN_005de080) and, gone through, the calls that
take it off the map. Each case is checked against the rule; `--dump` writes
game.exe's answers for tests/game/test_wussie_think.cpp.
"""
# gaps-runs: FUN_005ee3c0
import random
import sys


import branch_mutants
import emu
from merc import Seed

X = Y = 40                      # its subtile in the d2d test's 80 x 80 level
CUR = {}


def install(e):
    """Hook the think's world calls and record them."""
    cur = CUR
    def out(*item): cur["out"].append(item); return 0
    def portal(e):
        if not cur["s"]["portal"]: return 0
        e.w32(e.arg(0), cur["portal"]); return 1
    e.hook(0x588d60, portal, 1)
    e.hook(0x5ddf20, lambda e: cur["player"] if cur["s"]["player"] else 0, 1)
    e.hook(0x588830, lambda e: int(cur["s"]["left"]), 0)
    e.hook(0x588880, lambda e: out("gone"), 1)
    for addr, nstack in ((0x648730, 1), (0x540e60, 2), (0x61a270, 3), (0x623830, 1), (0x64c370, 1), (0x555600, 0)):
        e.hook(addr, lambda e: 0, nstack)
    e.hook(0x620bb0, lambda e: 0, 1)
    e.hook(0x588e10, lambda e: int(cur["s"]["broken"]), 1)
    e.hook(0x5888d0, lambda e: out("open"), 1)
    e.hook(0x588dd0, lambda e: out("cry"), 1)
    e.hook(0x5531c0, lambda e: out("help", e.arg(0)), 1)
    e.hook(0x53dff0, lambda e: 0, 0)
    e.hook(0x5b1990, lambda e: out("list", e.arg(1)), 2)
    e.hook(0x5dec80, lambda e: out("walk", int(e.arg(0) == cur["portal"]), e.arg(1)), 2)
    e.hook(0x5de080, lambda e: out("stand", e.arg(0)), 1)
    def move(e):                                                     # FUN_005a7c20(ECX game, EDX ctx; &ctx...)
        ctx = e.arg(1)
        out("move", e.r32(ctx + 0xc) & 0xffff, e.r32(ctx + 0x10) & 0xffff)
        return 1
    e.hook(0x5a7c20, move, 3)


def setup(rng):
    """A random scene around the caged prisoner."""
    near = lambda: rng.choice((rng.randint(-4, 4), rng.randint(-15, 15)))
    return {"portal": rng.random() < 0.6, "left": rng.random() < 0.15, "dx": near(), "dy": near(),
            "player": rng.random() < 0.7, "broken": rng.random() < 0.5, "listed": rng.random() < 0.3,
            "seed": (rng.getrandbits(32), rng.getrandbits(32))}


def run_game(e, s):
    """One think through FUN_005ee3c0: its calls and seed."""
    def alloc(n): a = e.alloc(n); e.mu.mem_write(a, bytes(n)); return a
    def unit(kind, x, y):
        u, path = alloc(0x200), alloc(0x80)
        e.w32(u, kind); e.w32(u + 0x2c, path); e.w32(u + 0xc, 7)
        e.w32(path, x << 16 | 0x8000); e.w32(path + 4, y << 16 | 0x8000); e.w32(path + 0x30, u)
        e.w32(path + 0xc, x); e.w32(path + 0x10, y)
        return u
    game = alloc(0x2000)
    me = unit(1, X, Y)
    e.w32(me + 0x20, s["seed"][0]); e.w32(me + 0x24, s["seed"][1])
    e.w32(me + 0xd0, 0 if s["listed"] else 0xb)
    CUR.update(s=s, out=[], portal=unit(2, X + s["dx"], Y + s["dy"]), player=unit(0, X, Y + 2))
    e.call(0x5ee3c0, 0, ecx=game, edx=me, limit=200_000, require_return=True)
    return CUR["out"], (e.r32(me + 0x20), e.r32(me + 0x24))


def rule(s):
    """(what it does, n or x, y, the portal opened, listed, cried, help line, seed after)."""
    seed = Seed(*s["seed"])
    after = lambda: (seed.lo, seed.hi)
    if s["portal"]:
        dx, dy = abs(s["dx"]), abs(s["dy"])
        if not s["left"] and (dx + 2 * dy if dx < dy else dy + 2 * dx) // 2 >= 4:
            if seed.step() % 100 < 0x46: return ("walk", 0, 0, 0, 0, 0, 0, after())
            if seed.rand(100) < 10:
                if seed.step() & 1 == 0: ox, oy = seed.rand(4), 4
                else: ox, oy = 4, seed.rand(4)
                if seed.step() & 1: ox = -ox
                if seed.step() & 1: oy = -oy
                return ("wander", ox, oy, 0, 0, 0, 0, after())
            return ("idle", 10, 0, 0, 0, 0, 0, after())
        return ("gone", 0, 0, 0, 0, 0, 0, after())
    opened = listed = cried = helps = 0
    if s["player"]:
        if s["broken"]: opened, listed = 1, int(not s["listed"])
        else: cried, helps = 1, int(seed.rand(1000) < 100)
    return ("idle", 25, 0, opened, listed, cried, helps, after())


def outcome(s, out, seed):
    """game.exe's calls in the rule's terms."""
    kind, n, x = "none", 0, 0
    opened = listed = cried = helps = 0
    for item in out:
        k = item[0]
        if k == "gone": kind = "gone"
        elif k == "walk" and item[1:] == (1, 7): kind = "walk"
        elif k == "move": kind, n, x = "wander", item[1] - X, item[2] - Y
        elif k == "stand": kind, n = "idle", item[1]
        elif k == "open": opened = 1
        elif k == "list" and item[1] == 8: listed = 1
        elif k == "cry": cried = 1
        elif k == "help" and item[1] == 0x14ff: helps = 1
        else: kind = f"unexpected {item}"
    return (kind, n, x, opened, listed, cried, helps, seed)


KINDS = ("walk", "wander", "idle", "gone")


def differs(e, cases, seed, dumped=None):
    """The first case where game.exe and the rule part, or None."""
    rng, mark = random.Random(seed), e.brk
    for case in range(cases):
        e.brk = mark
        s = setup(rng)
        got = outcome(s, *run_game(e, s))
        want = rule(s)
        want = (want[0], want[1], want[2], *want[3:])
        if got != want: return f"case {case}: {s}\n  game {got}\n  rule {want}"
        if dumped is not None and len(dumped) < 300:
            kind, n, x, *rest, after = got
            dumped.append(" ".join(map(str, (int(s["portal"]), int(s["left"]), s["dx"], s["dy"], int(s["player"]), int(s["broken"]),
                                              int(s["listed"]), *s["seed"], KINDS.index(kind), n, x, *rest, *after))))
    return None


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--") and not a.endswith(".inc")]
    cases = int(args[0]) if args else 3000
    seed = int(args[1]) if len(args) > 1 else 1
    e = emu.Emu()
    install(e)
    if "--mutation-check" in sys.argv:
        return 1 if branch_mutants.check(e, ((0x5ee3c0, 511),), lambda _: differs(e, 300, seed) is not None) else 0
    dumped = [] if "--dump" in sys.argv else None
    if difference := differs(e, cases, seed, dumped):
        print(difference)
        return 1
    if dumped is not None:
        with open(sys.argv[sys.argv.index("--dump") + 1], "w") as f:
            f.write("// tools/emu/wussie_think.py --dump: game.exe's own FUN_005ee3c0 (see the script).\nR\"(\n"
                    + "\n".join(dumped) + "\n)\"\n")
    print(f"ok: {cases} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
