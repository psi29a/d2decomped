# SPDX-License-Identifier: GPL-3.0-or-later
"""A town NPC's visitor (FUN_005e68f0) and first think (FUN_005e6800), run natively.

    uv run python npc_visitor.py [cases] [seed] [--dump ../../tests/npc_visitor_cases.inc] [--mutation-check]

Random scenes: the NPC and the player it heeds (or none: FUN_005ddf20 then gives the NPC itself), its home, the AI
control's +0x14 (held by a talk) and +0x18 (the greeting's countdown), the interact list and the player busy.
Hooked: FUN_005ddf20 (the pick, rules::npc_visitor_pick's), FUN_00572dc0 / FUN_00572de0 / FUN_00535060 (in a
talk), FUN_00620510 (size 2), the AI commands FUN_0058eef0 / FUN_0058efa0 (10 home, 4 linger), stand
FUN_005de080, the greeting FUN_00553380, the path type FUN_005a6260, the mode FUN_005a7e60, FUN_00649070 and the
set-off FUN_005a7c20 (its spot). Run natively: the gap FUN_005dc380, the home distance FUN_005dc5c0, the turn
home FUN_005e6860, the step toward the player FUN_005de6d0 / FUN_005de4e0 and the walk FUN_005ded90.
A talked-to NPC held over 36 walks to its two scratch words taken as a spot (bugs.md 16): no path gets there, so
the walk is dumped as the stand of 15 (aidel) rules::npc_heed makes of it.
--dump writes the cases tests/monsters/test_npc_visitor.cpp runs through rules::npc_heed and rules::npc_think.
--mutation-check patches a branch or a constant in game.exe and expects the cases to differ.
"""
# gaps-runs: 005e68f0 005e6800 005e6860 005de6d0 005de4e0 005ded90 005dc380 005dc5c0
import random
import sys

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EDX

import emu

SIZE = 2


def install(e, cur):
    """Hooks what FUN_005e68f0 and FUN_005e6800 call outside themselves."""
    def note(**kw):
        """Records what a hook saw."""
        cur["seen"].update(kw)
        return 0
    def heeds(_e):
        """FUN_005ddf20: the player, or the NPC itself."""
        return cur["player" if cur["s"]["visitor"] == "player" else "npc"]
    e.hook(0x5ddf20, heeds, 1)
    e.hook(0x572dc0, lambda _e: int(cur["s"]["listed"]), 0)
    e.hook(0x572de0, lambda _e: int(cur["s"]["inlist"]), 0)
    e.hook(0x535060, lambda _e: int(cur["s"]["busy"]), 0)
    e.hook(0x620510, lambda _e: SIZE, 1)
    e.hook(0x58eef0, lambda _e: cur["home"], 1)
    e.hook(0x58efa0, lambda _e: cur["home"] if _e.arg(0) == 10 else cur["linger"], 2)
    e.hook(0x5de080, lambda _e: note(stand=_e.arg(0)), 1)
    e.hook(0x553380, lambda _e: note(greet=1), 1)
    e.hook(0x5a6260, lambda _e: note(path=_e.mu.reg_read(UC_X86_REG_EDX)), 2)
    e.hook(0x5a7e60, lambda _e: 0, 3)
    e.hook(0x649070, lambda _e: 0, 2)
    def set_off(_e):
        """FUN_005a7c20: keeps the walk's spot."""
        ctx = _e.arg(1)
        return note(walk=(_e.r32(ctx + 0xc), _e.r32(ctx + 0x10))) or 1
    e.hook(0x5a7c20, set_off, 3)


def setup(rng):
    """A random scene for FUN_005e68f0, or for FUN_005e6800's first think."""
    x, y = rng.randint(1000, 5000), rng.randint(1000, 5000)
    near = lambda: rng.choice((0, 1, 2, 3, 4, 5, 6, 7, rng.randint(0, 30)))
    dx, dy = rng.choice((-1, 1)) * near(), rng.choice((-1, 1)) * rng.choice((0, 0, 1, near()))
    home = rng.choice((0, 3, 8, 16, 17, 18, rng.randint(0, 40)))
    talk = rng.random() < 0.3
    return {"x": x, "y": y, "vx": x + dx, "vy": y + dy, "hx": x + rng.choice((-1, 1)) * home, "hy": y + rng.choice((0, 0, 1, -2)),
            "visitor": rng.choice(("player",) * 8 + ("self",)), "listed": talk and rng.random() < 0.5,
            "inlist": talk and rng.random() < 0.5, "busy": talk and rng.random() < 0.6,
            "held": rng.choice((0, 0, 0, 0, -1, -2, 1, 2, 36, 37, 38, 40)), "greeted": rng.choice((0, 0, -1, 1, 2, 30, 60)),
            "first": rng.random() < 0.08}


def run(e, cur, s):
    """game.exe's function on scene `s`: what it did and the words it left."""
    mark = e.brk
    def alloc(n):
        """A zeroed block."""
        a = e.alloc(n); e.mu.mem_write(a, bytes(n)); return a
    game, npc, data, path, player, ppath, params, ai, home, linger, extra = (alloc(n) for n in (0x200,) * 11)
    e.w32(npc, 1); e.w32(npc + 0x14, data); e.w32(data + 0x30, extra); e.w32(npc + 0x2c, path)
    e.w32(path, s["x"] << 16 | 0x8000); e.w32(path + 4, s["y"] << 16 | 0x8000); e.w32(path + 0x30, npc)
    e.w32(player, 0); e.w32(player + 0x2c, ppath)
    e.w32(ppath, s["vx"] << 16 | 0x8000); e.w32(ppath + 4, s["vy"] << 16 | 0x8000); e.w32(ppath + 0x30, player)
    e.w32(params, ai); e.w32(ai + 0x14, s["held"]); e.w32(ai + 0x18, s["greeted"])
    if not s["first"]: e.w32(home + 0xc, s["hx"]); e.w32(home + 0x10, s["hy"])
    cur.update(s=s, npc=npc, player=player, home=home, linger=linger, seen={})
    if s["first"]: e.call(0x5e6800, params, ecx=game, edx=npc)
    else: e.call(0x5e68f0, params, ecx=game, edx=npc)
    ret = e.mu.reg_read(UC_X86_REG_EAX)
    seen = cur["seen"]
    walk = seen.get("walk")
    if walk and walk == (s["greeted"] & 0xffffffff, 0):                  # the walk to the scratch words
        walk = None; seen["stand"] = 15
    out = [int(bool(ret)), 1 if walk else 0, -1 if walk or "stand" not in seen else seen["stand"],
           *(walk or (0, 0)), seen.get("path", 0), seen.get("greet", 0), e.s32(ai + 0x14), e.s32(ai + 0x18)]
    if walk or not ret: out[2] = 0
    if s["first"]: out += [e.s32(home + 0xc), e.s32(home + 0x10), 0, 0]
    else: out += [e.s32(linger + k) for k in (0xc, 0x10, 0x14, 0x18)]
    e.brk = mark
    return out


def line(s, out):
    """A case line: the scene as d2d sees it, then game.exe's outcome."""
    scene = [int(s["first"]), s["x"], s["y"], s["vx"], s["vy"], s["hx"], s["hy"], int(s["visitor"] == "player"),
             int(s["listed"] or s["inlist"] or (s["busy"] and s["visitor"] == "player")), s["held"], s["greeted"]]
    return " ".join(map(str, scene)) + " | " + " ".join(map(str, out))


# One-byte patches of FUN_005e68f0: (name, the instruction, the offset of its immediate, the new value).
MUTANTS = (("greet_reset", "c747183c000000", 3, 0x3b),     # the greeting's countdown starts at 59
           ("far_band", "83fa14", 2, 0x13),                # the walk-up band ends a subtile sooner
           ("held_edge", "837f1424", 3, 0x23))             # the walk to the scratch words from 36, not 37


def main():
    """Runs the cases; --dump writes them, --mutation-check patches FUN_005e68f0."""
    args = [a for a in sys.argv[1:] if not a.startswith("--") and not a.endswith(".inc")]
    cases = int(args[0]) if args else 4000
    seed = int(args[1]) if len(args) > 1 else 1
    e = emu.Emu()
    cur = {}
    install(e, cur)
    rng = random.Random(seed)
    scenes = [setup(rng) for _ in range(cases)]
    got = [run(e, cur, s) for s in scenes]
    kinds, lines = {}, {}
    for s, out in zip(scenes, got, strict=True):
        kinds[s["first"], out[0], out[1], out[2]] = kinds.get((s["first"], out[0], out[1], out[2]), 0) + 1
        gap = max(abs(s["vx"] - s["x"]) - SIZE, 0), max(abs(s["vy"] - s["y"]) - SIZE, 0)
        gap = (max(gap) * 2 + min(gap)) // 2
        key = (s["first"], out[0], out[1], out[2], out[5], out[6], s["held"], s["visitor"], (s["greeted"] > 0) - (s["greeted"] < 0),
               (gap > 2) + (gap > 4) + (gap > 23), abs(s["hx"] - s["x"]) > 16)
        if len(lines.setdefault(key, [])) < 1: lines[key].append(line(s, out))
    if "--dump" in sys.argv:
        with open(sys.argv[sys.argv.index("--dump") + 1], "w") as f:
            f.write("// tools/emu/npc_visitor.py --dump: game.exe's visitor and first think (FUN_005e68f0, FUN_005e6800).\n")
            for rows in lines.values(): f.write("".join(f'"{row}",\n' for row in rows))
    print(f"ok: {cases} cases, {len(kinds)} outcomes")
    missed = []
    if "--mutation-check" in sys.argv:
        for name, instruction, offset, value in MUTANTS:
            found = e.read(0x5e68f0, 490).find(bytes.fromhex(instruction))
            if found < 0: raise RuntimeError(f"mutant {name}: {instruction} is not in FUN_005e68f0")
            at = 0x5e68f0 + found + offset
            old = bytes(e.read(at, 1))
            e.mu.mem_write(at, bytes([value])); e.mu.ctl_remove_cache(at - 8, at + 8)
            differ = sum(run(e, cur, s) != out for s, out in zip(scenes, got, strict=True))
            e.mu.mem_write(at, old); e.mu.ctl_remove_cache(at - 8, at + 8)
            print(f"mutant {name}: {differ} cases differ")
            if not differ: missed.append(name)
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
