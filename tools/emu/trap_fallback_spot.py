# SPDX-License-Identifier: GPL-3.0-or-later
"""The chest-trap monster's fallback spot search against game.exe 1.14d:
FUN_0064e840 (docs/research/re/objects.md "Trap monsters").

    cd tools/emu && .venv/bin/python trap_fallback_spot.py --exe /path/to/game.exe

FUN_0064e840(ECX room, EDX &{x, y}, size, mask, &out_room), `ret 0xc`: an
expanding square-ring search outward from `{x, y}`, giving up past ring
`0x31`. The chest-trap caller (`FUN_00582420`) always passes `size` 0, so
this runs the "any other size" branch for real; the direct `size == -1`
grid-word branch is exercised too, with a synthetic grid.

Hooked (already-cited leaves, not this claim; see collision.md "Rects and
units" / the grid-split and grid-word notes there): FUN_00619730 (room
rect; a single large rect covering everything, so the search never needs
to cross rooms), FUN_00463740 (room-at-point; always answers the same
room, same reason), FUN_0064ceb0 (collision.md "splits a rect across
rooms"; answers clear/blocked for the "any other size" branch from a
Python-side set of blocked cells), FUN_0061a010 (a synthetic grid's word
array, for the `size == -1` branch).
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x64E840
ROOM = 0x1234  # an opaque "room" id; never dereferenced by the hooks below


class Harness:
    def __init__(self, exe=None):
        self.e = emu.Emu(exe)
        self.log = []
        self.blocked = set()       # (x, y) cells the ceb0 hook refuses, for size >= 0
        self.grid = None           # (x0, y0, w, words-bytes) for size == -1
        self._install_hooks()

    def _install_hooks(self):
        e, log = self.e, self.log

        def rect(h):
            e.mu.mem_write(h.arg(1), b"".join(v.to_bytes(4, "little", signed=True) for v in (-1000, -1000, 2000, 2000)))
            return 0

        e.hook(0x619730, rect, 2)
        e.hook(0x463740, lambda h: log.append(("room_at", h.arg(0))) or ROOM, 1)

        def ceb0(h):
            rect_ptr = e.mu.reg_read(emu.UC_X86_REG_EDX)
            x0, y0, x1, y1 = (e.s32(rect_ptr + off) for off in (0, 4, 8, 0xC))
            clear = not any((x, y) in self.blocked for x in range(x0, x1 + 1) for y in range(y0, y1 + 1))
            log.append(("ceb0", x0, y0, x1, y1, clear))
            return 0 if clear else 1

        e.hook(0x64CEB0, ceb0, 1)

        def a010(h):
            return self.grid[3] if self.grid else 0

        e.hook(0x61A010, a010, 0)

    def run(self, x, y, size, mask, blocked=(), grid=None):
        e = self.e
        self.log.clear()
        self.blocked = set(blocked)
        self.grid = grid
        point = e.alloc(8)
        e.w32(point, x)
        e.w32(point + 4, y)
        out_room = e.alloc(4)
        e.w32(out_room, 0xDEADBEEF)
        e.call(FUNC, size, mask, out_room, ecx=ROOM, edx=point, limit=50000000)
        found_room = e.r32(out_room)
        return found_room, e.s32(point), e.s32(point + 4), list(self.log)


def check(exe):
    """FUN_0064e840's own search: immediate hit, a planted hit nearby, and exhaustion."""
    h = Harness(exe)
    cases = 0

    def ceb0_calls(log):
        return [entry for entry in log if entry[0] == "ceb0"]

    room, fx, fy, log = h.run(5, 5, 0, 1, blocked=())
    calls = ceb0_calls(log)
    if room != ROOM or len(calls) != 1 or not calls[-1][-1]:
        raise AssertionError(f"nothing blocked: expected an immediate hit, got room {room:#x}, calls {calls}")
    cases += 1

    # Covers every cell the ring search can reach before giving up (the exhaustion
    # case below reaches x, y up to ~52 from a start at (5, 5)); only the planted
    # patch is clear within it, so a box reported from outside this range — the
    # leak CodeRabbit found, where an all-clear exterior could pass as a false
    # "hit" — cannot happen. A 6x6 patch, not a single point or its exact 2-wide
    # box (0x64e95a..970): the search's step is 2 cells per try (0x64e995/998),
    # so which parity of cell a given patch aligns a 2-wide box to isn't fixed
    # by eye; wide enough that some reachable box lands inside it regardless.
    bound = range(-65, 75)
    for px, py in ((5, 5), (7, 3), (2, 9)):
        patch = {(x, y) for x in range(px, px + 6) for y in range(py, py + 6)}
        all_near = {(x, y) for x in bound for y in bound} - patch
        room, fx, fy, log = h.run(5, 5, 0, 1, blocked=all_near)
        calls = ceb0_calls(log)
        if room != ROOM:
            raise AssertionError(f"only {patch} clear nearby: expected it found, got room {room:#x}")
        if not calls or not calls[-1][-1] or any(c[-1] for c in calls[:-1]):
            raise AssertionError(f"only {patch} clear nearby: expected a clean search ending on the first "
                                  f"clear try, not skipping or stopping early: {calls}")
        _, x0, y0, x1, y1, _ = calls[-1]
        if (fx, fy) != (x1, y1) or not {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)} <= patch:
            raise AssertionError(f"the hit's box must sit inside the planted patch {patch}, not leak outside it: {calls[-1]}")
        cases += 1

    room, fx, fy, log = h.run(5, 5, 0, 1, blocked={(x, y) for x in bound for y in bound})
    if room != 0 or any(c[-1] for c in ceb0_calls(log)):
        raise AssertionError(f"everything blocked out to the ring bound: expected failure, got room {room:#x}")
    cases += 1

    # The ring/offset formula (objects.md "Trap monsters"): ring r's Y-offsets then X-offsets both
    # ascend over {-r, -r+2, .., r-2}, Y outer / X inner. A transpose pair at ring 3 — {m, i} of
    # {-1, 1} against {1, -1}, equidistant from {x, y} — settles the nesting order: {-1, 1} (Y
    # before X) must win, after exactly 1 + 4 + 6 = 11 ceb0 calls (rings 1 and 2 in full, then
    # ring 3's m = -3 row and its m = -1 row up to the hit).
    def cell(m, i):
        at_x, at_y = 5 + i, 5 + m   # size 0's box is {at_x - 1, at_x} x {at_y - 1, at_y}
        return {(at_x - 1, at_y - 1), (at_x - 1, at_y), (at_x, at_y - 1), (at_x, at_y)}

    patch = cell(-1, 1) | cell(1, -1)
    room, fx, fy, log = h.run(5, 5, 0, 1, blocked={(x, y) for x in bound for y in bound} - patch)
    calls = ceb0_calls(log)
    if (fx, fy) != (6, 4) or len(calls) != 11:
        raise AssertionError(f"Y-outer/X-inner order: expected (6, 4) after 11 ceb0 calls, got {(fx, fy)} after {len(calls)}")
    cases += 1

    # size 2: sz2 = 4, so the box is {at_x - 2 .. at_x + 1} x {at_y - 2 .. at_y + 1}, ring 1's
    # single cell (m = i = -1).
    box = (2, 2, 5, 5)
    patch2 = {(x, y) for x in range(box[0], box[2] + 1) for y in range(box[1], box[3] + 1)}
    room, fx, fy, log = h.run(5, 5, 2, 1, blocked={(x, y) for x in bound for y in bound} - patch2)
    calls = ceb0_calls(log)
    if (fx, fy) != (4, 4) or not calls or calls[-1][1:5] != box:
        raise AssertionError(f"size 2's box: expected point (4, 4), box {box}, got {(fx, fy)}, {calls[-1] if calls else None}")
    cases += 1

    # size == -1: the direct grid-word branch, word[(y - y0) * w - x0 + x] & mask.
    x0, y0, w, h_ = 0, 0, 20, 20
    words = bytearray(2 * w * h_)
    import struct
    for yy in range(h_):
        for xx in range(w):
            struct.pack_into("<H", words, 2 * (yy * w - x0 + xx), 0 if (xx, yy) == (9, 9) else 0xFFFF)
    grid_struct = h.e.alloc(0x24)
    h.e.w32(grid_struct, x0)
    h.e.w32(grid_struct + 4, y0)
    h.e.w32(grid_struct + 8, w)
    words_ptr = h.e.put(bytes(words))
    h.e.w32(grid_struct + 0x20, words_ptr)
    room, fx, fy, log = h.run(9, 9, -1, 0xFFFF, grid=(x0, y0, w, grid_struct))
    if room != ROOM or (fx, fy) != (9, 9):
        raise AssertionError(f"size -1, the start cell clear in the grid word: expected an immediate hit, got {(room, fx, fy)}")
    cases += 1

    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, default=Path(os.environ.get("D2_MPQ_DIR", ".")) / "bin" / "game.exe")
    args = parser.parse_args()
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires the repo's reference game.exe 1.14d")
    print(f"ok: {check(str(args.exe))} trap-fallback spot-search cases (FUN_0064e840)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
