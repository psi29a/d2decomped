# SPDX-License-Identifier: GPL-3.0-or-later
"""Baal's Vile Effigy, FUN_005fc860 (docs/research/re/monster-ai.md "Baal").

    uv run python vile_effigy.py [cases] [seed] [--dump tests/vile_effigy_cases.inc]
    uv run python vile_effigy.py --mutation-check

The body runs natively on random Baals (ESI; the game and his AI control on
the stack). Hooked: the walk that counts living effigies (FUN_0058f380, its
count from the case), his linked unit and whether it's dying (FUN_00552fd0 /
FUN_005541b0), the class lookup (FUN_0063efa0), the unit he's at
(FUN_00553540) and a path's spot (FUN_006488c0 / FUN_00648900), the room and
whether the spot has one (FUN_00620bb0 / FUN_00463740), the spawn
(FUN_005b2f20), the stats (FUN_00625d10 / FUN_00625480 / FUN_00627260), the
first think (FUN_005de0f0), the group, link and flag calls (FUN_0058f030 /
FUN_0058f100 / FUN_00621ce0 / FUN_00553380). Each case is checked against the
rule: none with a living effigy, a live linked unit or no room; else the spot
is two draws of his seed % 24 - 12 about the unit he's at (himself without
one), a third of his max life and life, no regen, unit flags 0x4020000, a
think 15 frames on, AI control +0x18 up by one. `--dump` writes the made ones
for tests/game/test_vile_effigy.cpp, which runs d2d's vile_effigy on them.
"""
# gaps-runs: FUN_005fc860
import random
import sys

from unicorn.x86_const import UC_X86_REG_EDX

import branch_mutants
import emu
from merc import Seed

CUR = {}


def install(e):
    """Hook what stands in for spawning, stats and links."""
    cur = CUR
    def reg(r):
        """A register's value."""
        return e.mu.reg_read(r)
    def count(e):                                                    # FUN_0058f380(ECX him, EDX &him; &count, fn)
        """The live effigies the gate counts."""
        e.w32(e.arg(0), cur["s"]["alive"]); return 0
    e.hook(0x58f380, count, 2)
    e.hook(0x552fd0, lambda e: cur["linked"] if cur["s"]["linked"] else 0, 0)
    e.hook(0x5541b0, lambda e: int(cur["s"]["linked_dying"]), 0)
    e.hook(0x63efa0, lambda e: 0, 7)
    e.hook(0x553540, lambda e: cur["target"] if cur["s"]["target"] else 0, 2)
    e.hook(0x6488c0, lambda e: cur["paths"][e.arg(0)][0], 1)
    e.hook(0x648900, lambda e: cur["paths"][e.arg(0)][1], 1)
    e.hook(0x620bb0, lambda e: cur["room"], 1)
    e.hook(0x463740, lambda e: int(cur["s"]["room"]), 1)
    def spawn(e):                                                    # FUN_005b2f20(ECX game, EDX room; x, y, class, mode, -1, 0)
        """The spawn: record where, answer the new unit."""
        cur["log"].append(("spawn", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return cur["clone"] if cur["s"]["spawns"] else 0
    e.hook(0x5b2f20, spawn, 6)
    e.hook(0x625d10, lambda e: cur["s"]["max_life"], 1)
    e.hook(0x625480, lambda e: cur["s"]["life"], 3)
    e.hook(0x627260, lambda e: cur["log"].append(("stat", e.arg(1), e.arg(2))) or 0, 4)
    e.hook(0x5de0f0, lambda e: cur["log"].append(("wait", e.arg(0), reg(UC_X86_REG_EDX) == cur["clone"])) or 0, 1)
    e.hook(0x58f030, lambda e: 0, 4)
    e.hook(0x58f100, lambda e: 0, 1)
    e.hook(0x621ce0, lambda e: 0, 2)
    e.hook(0x553380, lambda e: 0, 1)


def setup(rng):
    """A random scene for one effigy."""
    spot = lambda: (rng.randint(100, 30000), rng.randint(100, 30000))
    s = {"alive": int(rng.random() < 0.15), "linked": rng.random() < 0.25, "linked_dying": rng.random() < 0.5,
         "target": rng.random() < 0.75, "target_type": rng.choice((0, 1, 2, 4)), "room": rng.random() < 0.9,
         "spawns": rng.random() < 0.95, "self": spot(), "foe": spot(), "seed": (rng.getrandbits(32), rng.getrandbits(32)),
         "max_life": rng.choice((rng.randint(0, 1000), rng.randint(0, 2_000_000))) * rng.choice((1, 256)),
         "count": rng.randint(0, 3)}
    s["life"] = rng.randint(0, s["max_life"])
    return s


def run_game(e, s):
    """One case through game.exe's FUN_005fc860."""
    def alloc(n):
        """Zeroed emulator memory."""
        a = e.alloc(n); e.mu.mem_write(a, bytes(n)); return a
    data, game, ctrl = alloc(0x1000), alloc(0x100), alloc(0x40)
    e.w32(0x744304, data); e.w32(data + 0xa80, 0x2c0)
    paths = {}
    def unit(kind, pos):
        """A unit with its path at a spot."""
        u, path = alloc(0x200), alloc(0x80)
        e.w32(u, kind); e.w32(u + 0x2c, path)
        if kind in (2, 4): e.w32(path + 0xc, pos[0]); e.w32(path + 0x10, pos[1])
        paths[path] = pos
        return u
    baal = unit(1, s["self"])
    e.w32(baal + 0x20, s["seed"][0]); e.w32(baal + 0x24, s["seed"][1])
    clone = alloc(0x200)
    e.w32(ctrl + 0x18, s["count"])
    CUR.update(s=s, log=[], paths=paths, room=alloc(0x40), clone=clone, linked=alloc(0x200), target=unit(s["target_type"], s["foe"]))
    made = e.call(0x5fc860, game, ctrl, regs={"ESI": baal}, limit=100_000, require_return=True) & 0xff
    return (made, CUR["log"], e.r32(clone + 0xc4), e.r32(ctrl + 0x18), (e.r32(baal + 0x20), e.r32(baal + 0x24)))


def rule(s):
    """What the effigy should be, from the scene."""
    seed = Seed(*s["seed"])
    if s["alive"] or (s["linked"] and not s["linked_dying"]): return (0, [], 0, s["count"], s["seed"])
    at = s["foe"] if s["target"] else s["self"]
    x = at[0] + seed.step() % 24 - 12
    y = at[1] + seed.step() % 24 - 12
    after = (seed.lo, seed.hi)
    if not s["room"]: return (0, [], 0, s["count"], after)
    log = [("spawn", x, y, 0x23a, 1)]
    if not s["spawns"]: return (0, log, 0, s["count"], after)
    log += [("wait", 15, True), ("stat", 7, s["max_life"] // 3), ("stat", 6, s["life"] // 3), ("stat", 0x4a, 0)]
    return (1, log, 0x4020000, s["count"] + 1, after)


def differs(e, cases, seed, dumped=None):
    """The first case game.exe answers differently from the rule, or None."""
    rng, mark = random.Random(seed), e.brk
    for case in range(cases):
        e.brk = mark
        s = setup(rng)
        got, want = run_game(e, s), rule(s)
        if got != want: return f"case {case}: {s}\n  game {got}\n  rule {want}"
        # d2d keeps whole points; its Baal has at least one.
        if dumped is not None and got[0] and s["max_life"] >= 256 and s["life"] >= 256 and len(dumped) < 200:
            (_, x, y, _, _), top, now = got[1][0], got[1][2][2], got[1][3][2]
            dumped.append(" ".join(map(str, (*s["seed"], int(s["target"]), *s["self"], *s["foe"], s["max_life"] >> 8, s["life"] >> 8,
                                              x, y, *got[4], top >> 8, now >> 8))))
    return None


def main():
    """Check, dump or mutation-check."""
    args = [a for a in sys.argv[1:] if not a.startswith("--") and not a.endswith(".inc")]
    cases = int(args[0]) if args else 5000
    seed = int(args[1]) if len(args) > 1 else 1
    e = emu.Emu()
    install(e)
    if "--mutation-check" in sys.argv:
        return 1 if branch_mutants.check(e, ((0x5fc860, 761),), lambda _: differs(e, 300, seed) is not None) else 0
    dumped = [] if "--dump" in sys.argv else None
    if difference := differs(e, cases, seed, dumped):
        print(difference)
        return 1
    if dumped is not None:
        with open(sys.argv[sys.argv.index("--dump") + 1], "w") as f:
            f.write("// tools/emu/vile_effigy.py --dump: game.exe's own FUN_005fc860 (see the script).\nR\"(\n"
                    + "\n".join(dumped) + "\n)\"\n")
    print(f"ok: {cases} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
