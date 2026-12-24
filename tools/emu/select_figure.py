# SPDX-License-Identifier: GPL-3.0-or-later
"""The select screen's figure (FUN_00503ba0) in stock game.exe 1.14d: facing, draw mode, frames.

    cd tools/emu && uv run --no-sync python select_figure.py check

# gaps-runs: FUN_00503ba0 FUN_00503920 FUN_00601840

FUN_00438ad0 stores direction 0 in each figure (FUN_005051a0). FUN_00503ba0 turns it into the
64-step facing (FUN_00503920) of the cel record it hands to FUN_004f6480, and FUN_00601840 takes
the DCC direction from that facing. Hooked: the composite and COF lookups (one layer), the layer's
name (a file, not a rule) and the cel draw, which records facing, frame and mode. `check` compares
with what d2d needs: DCC direction 4 (south) for 8 and 16 directions, mode 1 (half) for a dead
hardcore figure alone, and frame + speed after each draw, 0 again at the last frame.
"""
import sys

import emu

FIGURE_DRAW, CEL_DRAW, TO_DCC = 0x503BA0, 0x4F6480, 0x601840
COMPOSITE_FIND, COF_CHECK, COF_ROW, LAYER_NAME = 0x5035F0, 0x503220, 0x5032B0, 0x503740


def dcc_direction(machine, facing, directions):
    cel = machine.alloc(0x18 + 4 * directions)
    machine.w32(cel, 6)
    machine.w32(cel + 0x10, directions)
    machine.w32(cel + 0x14, 1)
    for index in range(directions):
        machine.w32(cel + 0x18 + 4 * index, 0x1000 + index)
    record = machine.alloc(0x48)
    machine.w32(record + 0x34, cel)
    machine.w32(record + 0x40, facing)
    return machine.call(TO_DCC, record) - 0x1000


def draws(machine, flags, directions, frames, speed, count):
    """Each draw's (row asked of the COF, facing, frame, mode)."""
    seen, rows = [], []
    cof = machine.put(bytes([1]) + bytes(63))                  # one layer
    order = machine.put(bytes(16))
    holder = machine.alloc(0x18)
    machine.w32(holder + 0x14, cof)
    found = machine.alloc(4)
    machine.w32(found, holder)

    def cof_row(e):
        rows.append(e.arg(0))
        return order

    def cel(e):
        record = e.arg(0)
        seen.append((rows[-1], e.r32(record + 0x40), e.r32(record), e.arg(4)))
        return 1

    machine.hook(COMPOSITE_FIND, lambda e: found, 0)
    machine.hook(COF_CHECK, lambda e: cof, 0)
    machine.hook(COF_ROW, cof_row, 2)
    machine.hook(LAYER_NAME, lambda e: 1, 0)
    machine.hook(CEL_DRAW, cel, 6)
    figure = machine.alloc(0x234)
    machine.w32(figure, flags)
    machine.mu.mem_write(figure + 4, bytes([0, directions]))   # FUN_005051a0(figure, 0)
    machine.w32(figure + 0xC, frames)
    machine.w32(figure + 0x10, speed)
    machine.w32(figure + 0x24, 1)
    machine.mu.mem_write(figure + 0x28, b"\xff" * 16)
    machine.w32(figure + 0xB8, 1)
    for _ in range(count):
        machine.call(FIGURE_DRAW, ecx=figure, edx=0xFFFFFFFF)
    return seen


def model_frames(frames, speed, count):
    at, out = 0, []
    for _ in range(count):
        out.append(at >> 8)
        at += speed
        if at >> 8 >= frames - 1:
            at = 0
    return out


def main():
    if sys.argv[1:] != ["check"]:
        raise SystemExit(__doc__)
    machine, runs = emu.Emu(), 0
    for directions in (8, 16):
        for flags, mode in ((0x01, 5), (0x11, 5), (0x21, 5), (0x31, 1)):
            for frames, speed in ((8, 256), (16, 128), (12, 100), (1, 256), (2, 256), (20, 300)):
                seen = draws(machine, flags, directions, frames, speed, 60)
                assert [draw[2] for draw in seen] == model_frames(frames, speed, 60), (frames, speed)
                assert {draw[0] for draw in seen} == {0} and {draw[1] for draw in seen} == {0}
                assert {draw[3] for draw in seen} == {mode}, (flags, seen[0])
                runs += len(seen)
        assert dcc_direction(machine, 0, directions) == 4
    print(f"select_figure: ok, {runs} draws; COF row 0, facing 0, DCC direction 4 (south) of 8 and of 16")


if __name__ == "__main__":
    main()
