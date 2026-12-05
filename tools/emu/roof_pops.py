# SPDX-License-Identifier: GPL-3.0-or-later
"""Roof pops: the zones (FUN_00667970 -> FUN_00666e00) and what a player walking through them hides
(FUN_006671e0 -> FUN_00667060), against d2d's (drlg::pop_zones, game::RoofPops).

    uv run python roof_pops.py <map seed> <level> [x,y x,y ...]

game.exe builds the level (drlg.py) and brings its rooms up (FUN_0061b730). Each preset its rooms
point at (room +0x20 -> +8) lists its zones: +0x40 count, +0x44 ids, +0x48 roof styles, +0x50
rects {x, y, w, h} in act tiles; its PopPad is the LvlPrest record's +0x3c (preset +8). Then the
controlled player stands at each spot of the path (level subtiles; by default each zone's middle,
then three tiles up and left of it) a second apart: FUN_006671e0(room, x, y, its room changed) with
GetTickCount at that second. Each wall tile (room +0x54: count +0x08, 0x30-byte entries at +0x14)
a pop hides is listed then and 600 ms on, as the software path's draws read it: one with flag 0x200
by flag 8, or +0x24 bit 2 once its timer +0x2c has passed (not a roof, 15); any other by +0x24 bit 1
with target alpha +0x2a 0 (FUN_004dea70 / FUN_004df1c0 snap the alpha to it), not a lower wall
(16..19). drlg-dump <data> <seed> <level> pops prints the same for d2d ($POP_PATH); the two must
match line for line, the zones in either order.
"""
import os
import subprocess
import sys

import drlg
import emu


def ours(seed, lid, path):
    env = dict(os.environ, POP_PATH=" ".join(f"{x},{y}" for x, y in path))
    env.setdefault("D2_PATCH_INSTALLER", os.path.expanduser("~/Downloads/Diablo II + LoD/patch/LODPatch_114d.exe"))
    out = subprocess.run([str(emu.BUILD / "tools/drlg-dump/drlg-dump"), emu.data_path(), str(seed), str(lid), "pops"],
                         env=env, capture_output=True, text=True, check=True).stdout
    return [line for line in out.replace("\r", "").splitlines() if line.startswith(("zone ", "at ", " now", " later"))]   # not its log


def zones(e, lvl, rooms):
    """[(id, roof, x, y, w, h, pad)], level tiles, each preset once."""
    x0, y0 = e.s32(lvl + 0x1c), e.s32(lvl + 0x20)
    seen, out = set(), []
    for r in rooms:
        if e.r32(r + 0x48) != 2: continue
        preset = e.r32(e.r32(r + 0x20) + 8)
        if preset in seen: continue
        seen.add(preset)
        pad = e.s32(e.r32(preset + 8) + 0x3c)
        for i in range(e.s32(preset + 0x40)):
            rect = e.r32(preset + 0x50) + 0x10 * i
            out.append((e.s32(e.r32(preset + 0x44) + 4 * i), e.s32(e.r32(preset + 0x48) + 4 * i),
                        e.s32(rect) - x0, e.s32(rect + 4) - y0, e.s32(rect + 8), e.s32(rect + 12), pad))
    return out


def hidden(e, lvl, rooms, now):
    x0, y0 = e.s32(lvl + 0x1c), e.s32(lvl + 0x20)
    found = set()
    for r in rooms:
        tiles = e.r32(r + 0x54)
        if not tiles: continue
        rx, ry = e.s32(r + 0x34) - x0, e.s32(r + 0x38) - y0
        for i in range(e.s32(tiles + 0x08)):
            t = e.r32(tiles + 0x14) + 0x30 * i
            flags, dt1, orient, fade = e.r32(t + 0x14), e.r32(t + 0x18), e.r32(t + 0x1c), e.r32(t + 0x24)
            if not dt1: continue
            if flags & 0x200:
                gone = bool(flags & 8) or (fade & 4 and orient != 15 and now >= e.r32(t + 0x2c))
            else:
                gone = bool(fade & 2) and e.mu.mem_read(t + 0x2a, 1)[0] == 0 and orient < 16
            if gone: found.add(f" {e.s32(t + 8) + rx},{e.s32(t + 12) + ry} o{orient} s{e.r32(dt1 + 0x18)}")
    return "".join(sorted(found))


def theirs(e, seed, lid, path):
    act = drlg.alloc_act(e, drlg.act_of(lid), seed, lid)
    lvl = drlg.find_level(e, act, lid)
    if not lvl: raise SystemExit(f"roof_pops: level {lid} not built")
    rooms = drlg.bring_up(e, lvl, seed, "list")
    found = zones(e, lvl, rooms)
    if path is None:
        path = []
        for _, _, x, y, w, h, _ in found:
            path += [((x + w // 2) * 5 + 2, (y + h // 2) * 5 + 2), (max(x - 3, 0) * 5 + 2, max(y - 3, 0) * 5 + 2)]
    x0, y0 = e.s32(lvl + 0x1c), e.s32(lvl + 0x20)
    clock = [0]
    tick = next(a for a, (name, _) in e.slots.items() if name == "GetTickCount")
    e.slots[tick] = ("GetTickCount", lambda _e: (clock[0], 0))
    out = [f"zone id {i} roof {roof} at {x},{y} size {w}x{h} pad {pad}" for i, roof, x, y, w, h, pad in found]
    last, now = None, 1000
    for sx, sy in path:
        tx, ty = sx // 5, sy // 5
        room = next((r for r in rooms if e.s32(r + 0x34) - x0 <= tx < e.s32(r + 0x34) - x0 + e.s32(r + 0x3c)
                     and e.s32(r + 0x38) - y0 <= ty < e.s32(r + 0x38) - y0 + e.s32(r + 0x40)), 0)
        if room:
            clock[0] = now
            e.call(0x6671e0, (y0 * 5 + sy) & 0xffffffff, int(room != last), ecx=room, edx=(x0 * 5 + sx) & 0xffffffff)
        last = room or last
        out += [f"at {sx},{sy}", f" now{hidden(e, lvl, rooms, now)}", f" later{hidden(e, lvl, rooms, now + 600)}"]
        now += 1000
    return out, path


def main():
    seed, lid = int(sys.argv[1], 0), int(sys.argv[2])
    path = [tuple(int(v) for v in spot.split(",")) for spot in sys.argv[3:]] or None
    game, path = theirs(drlg.boot(), seed, lid, path)
    mine = ours(seed, lid, path)
    zone = lambda lines: sorted(line for line in lines if line.startswith("zone"))
    walk = lambda lines: [line for line in lines if not line.startswith("zone")]
    bad = zone(game) != zone(mine)
    for line in zone(game): print(line)
    if bad: print("zones differ: d2d's\n" + "\n".join(zone(mine)))
    for index, (want, got) in enumerate(zip(walk(game), walk(mine))):
        if want != got:
            bad = True
            print(f"line {index}: game {want!r}\n         d2d  {got!r}")
    if len(walk(game)) != len(walk(mine)): bad = True; print(f"game {len(walk(game))} lines, d2d {len(walk(mine))}")
    print(f"seed {seed} level {lid}: {len(path)} spots, {'DIFFER' if bad else 'match'}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
