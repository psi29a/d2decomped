# SPDX-License-Identifier: GPL-3.0-or-later
"""Diff our level generator against game.exe's over a range of map seeds.

    uv run python diff_drlg.py 1-3000 [level] [tiles|units|seeds|monsters|objgroups|drops|collision|game|npcs|layout]...     # level defaults to 2 (the Blood Moor)

Runs build/tools/drlg-dump for the range, game.exe's generator in the
emulator for the same seeds, and prints how many match plus the first
differing lines of the first few mismatches. `objgroups` compares each
room's random object groups (objgroups.py, drlg-dump ... objgroups);
`drops` those plus three items dropped at each group object.
`collision` each room's grid with the rooms brought up out of list order
($ORDER: shuffle, the default, reverse or list; drlg.collision_dump).
`units` brings the rooms up in $ORDER first: game.exe's units and warps
come out the same in any order (d2d's are made once, list order).
`game` one game, $LEVELS (default 2,8,4,9; the level argument unused) made
in turn, their rooms brought up in $ORDER and populated, every container
opened: the object seed, the game seed and the drops (objgroups.game_dump).
The rooms alone, `tiles`, `units` and `seeds` build the level at $DIFFICULTY
(0..2, default 0), both sides: a maze's room count is by difficulty (LvlMaze).
`layout` the level's act's outdoor rectangles (act 2: and Lut Gholein's file).
`npcs` the camp's NPCs thinking (level 40: Lut Gholein's) ($THINKS each, default 40; npcs.py).
Several kinds share one emulator boot (sweep.sh); each result line then
starts with its kind. Exit status 1 when any kind mismatches.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import drlg
import emu
import monsters
import npcs
import objgroups


def main():
    first, last = (int(v, 0) for v in sys.argv[1].split("-"))
    lid = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    kinds = sys.argv[3:] or [None]
    env = dict(os.environ)
    env.setdefault("D2_PATCH_INSTALLER", str(Path.home() / "Downloads/Diablo II + LoD/patch/LODPatch_114d.exe"))
    env.setdefault("ORDER", "shuffle")                  # collision, game: the rooms' order, both sides; units: game.exe's
    failed = False
    with tempfile.TemporaryDirectory() as out:
        # Ours, one drlg-dump per kind, runs while game.exe's emulator boots.
        dumps = {}
        for what in kinds:
            Path(out, str(what)).mkdir()
            dumps[what] = subprocess.Popen([str(emu.BUILD / "tools/drlg-dump/drlg-dump"), emu.data_path(), f"{first}-{last}", str(lid), str(Path(out, str(what)))]
                                           + ([what] if what else []), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        e = drlg.boot()
        for what in kinds:
            if dumps[what].wait(): sys.exit(f"drlg-dump {what} failed ({dumps[what].returncode})")
            e, bad = compare(e, first, last, lid, what, Path(out, str(what)), env)
            failed |= bool(bad)
    sys.exit(1 if failed else 0)


def compare(e, first, last, lid, what, ours_dir, env):
    tiles = what in ("tiles", "units", "seeds", "monsters", "objgroups", "drops", "collision", "game", "npcs")
    bad = []
    rooms = [0, 0]                                      # monsters: rooms alike, rooms populated by either
    for seed in range(first, last + 1):
        if e.brk - emu.HEAP > emu.HEAP_SIZE * 7 // 10: e = drlg.boot(fresh=True)   # the bump heap never frees
        if what == "monsters":                          # monsters.py's population, room by room ($DIFFICULTY)
            game = objgroups.quest_stubbed(e, monsters.dump, seed, lid, int(os.environ.get("DIFFICULTY", 0))).splitlines()   # Travincal's council asks a quest
            g, o = ({l.split(":")[0]: l for l in lines} for lines in (game, Path(ours_dir, f"{seed}.txt").read_text().splitlines()))
            rooms[0] += sum(g[k] == o.get(k) for k in g)
            rooms[1] += len(g.keys() | o.keys())
        elif what == "collision":
            game = drlg.collision_dump(e, seed, lid, env["ORDER"]).splitlines()
        elif what == "layout":
            game = drlg.layout_dump(e, seed, lid).splitlines()
        elif what == "npcs":
            game = npcs.dump(e, seed, int(env.get("THINKS", npcs.THINKS)), lid if lid in drlg.TOWNS else 1).splitlines()
        elif what == "game":
            game = objgroups.game_dump(e, seed, [int(v) for v in env.get("LEVELS", objgroups.LEVELS).split(",")], env["ORDER"]).splitlines()
        elif what in ("objgroups", "drops"):
            game = objgroups.quest_stubbed(e, objgroups.dump, seed, lid, what == "drops", int(os.environ.get("DIFFICULTY", 0))).splitlines()   # Travincal reads a quest flag (FUN_00544760)
        else:
            game = drlg.level_dump(e, seed, lid, int(env.get("DIFFICULTY", 0))).splitlines()
        if tiles and what not in ("monsters", "objgroups", "drops", "collision", "game", "npcs"):
            if what == "units": drlg.bring_up(e, drlg._last_level, seed, env["ORDER"])
            t = drlg.tiles_dump(e, drlg._last_level)
            game += (t if what == "tiles" else drlg.units_dump(e, drlg._last_level) if what == "units" else drlg.seeds_dump(e, drlg._last_level)).splitlines()
        ours = Path(ours_dir, f"{seed}.txt").read_text().splitlines()
        if game != ours:
            bad.append(seed)
            if len(bad) <= 3:
                diff = [(i, g, o) for i, (g, o) in enumerate(zip(game, ours)) if g != o][:4]
                print(f"{what} seed {seed}: {len(game)} vs {len(ours)} lines; first diffs:")
                for i, g, o in diff: print(f"  line {i + 1}\n    game: {g}\n    ours: {o}")
    n = last - first + 1
    kind = f"{what} " if what else ""
    if what == "monsters": print(f"{kind}level {lid}: {rooms[0]}/{rooms[1]} populated rooms match game.exe")
    print(f"{kind}level {lid}: {n - len(bad)}/{n} seeds match game.exe" + (f"; mismatches {bad[:20]}" if bad else ""), flush=True)
    return e, bad


if __name__ == "__main__":
    main()
