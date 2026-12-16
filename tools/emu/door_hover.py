# SPDX-License-Identifier: GPL-3.0-or-later
"""A door under the cursor, as the oracle: the client's send, the host's reach and its toggle.

    uv run python door_hover.py gen 3000 1 > cases.txt
    uv run python door_hover.py game cases.txt > g.txt
    ../../build/tests/test_door_hover cases.txt > d.txt && diff g.txt d.txt
    uv run python door_hover.py inc 3000 1 > ../../tests/door_hover_cases.inc

Three kinds of case line, each run on stock game.exe 1.14d with its callees
hooked (their work is not claimed):

  send door mode now last   FUN_00466de0 (EAX a type 2 unit, its id 0x1234,
      mode at +0x10, the last send at +0xd4; no unit kept before, 0x7a6a94 0).
      FUN_00621a70 (IsDoor) answers `door`, GetTickCount `now`. Prints
      `send <sent> <+0xd4 after>`: sent is 1 when FUN_00478680 ran with CL
      0x3d and EDX the unit's id, else 0.
  reach type ux uy tx ty range   FUN_00548ef0 (EAX a unit of `type`, EBX
      `range`, stack tx, ty): a type 2 / 4 / 5 unit's place is its static
      path's +0xc / +0x10, any other's FUN_006488c0 / FUN_00648900 (hooked).
      Prints `reach <eax>`: 0 in reach, 1 not.
  toggle mode walk   FUN_005845d0 (ECX the game, stack the object id): the
      object's mode at +0x10, FUN_0064d800 (the doorway, mask 0x8180)
      answers `walk`. Prints `toggle <mode set>`, -1 when FUN_00624690 isn't
      called.

tests/test_door_hover.cpp prints the same lines from rules::door_hover_sends,
rules::in_square_reach and rules::door_hover_mode.
"""
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

SET_UNIT, REACH, TOGGLE = 0x466DE0, 0x548EF0, 0x5845D0
KEPT, KEPT_TYPE, KEPT_ID, BUSY = 0x7A6A94, 0x7A6A8C, 0x7A6A78, 0x7A6A98
UNIT_ID = 0x1234


def cases(count, seed):
    """Random case lines (as tuples) across the three kinds."""
    rng = random.Random(seed)
    edges = (0, 1, 499, 500, 501, 0x7FFFFFFF, 0x80000000, 0xFFFFFE0C, 0xFFFFFFFF)
    for _ in range(count):
        kind = rng.randrange(3)
        if kind == 0:
            last = rng.choice(edges + (rng.getrandbits(32),))
            now = rng.choice((last + rng.choice((0, 1, 499, 500, 501, 502, rng.randint(0, 2000))), rng.getrandbits(32))) & 0xFFFFFFFF
            yield ("send", int(rng.random() < 0.8), rng.choice((0, 1, 2, 3, 4, 5, 6, 7, rng.getrandbits(32))), now, last)
        elif kind == 1:
            near = rng.randint(0, 0xFFFF)

            def coord(base):
                """Mostly near the case's spot (in reach), at times anywhere, a word's edge or 32 bits."""
                spread = rng.randint(-12, 12)
                return rng.choice((base + spread, base + spread, base + spread, spread, base + 0x10000 + spread,
                                   rng.getrandbits(32))) & 0xFFFFFFFF
            range_ = rng.choice((0, 1, 5, 9, 10, 10, 10, 11, 0x32, -1, -0x80000000, rng.getrandbits(32)))
            if rng.random() < 0.7:                               # a play case: all four round one spot
                spots = [(near + rng.randint(-12, 12)) & 0xFFFFFFFF for _ in range(4)]
            else:
                spots = [coord(near) for _ in range(4)]
            yield ("reach", rng.choice((0, 1, 2, 3, 4, 5)), *spots, range_ & 0xFFFFFFFF)
        else:
            yield ("toggle", rng.choice((0, 1, 2, 3, 4, 5, 6, 7, rng.getrandbits(32))), rng.choice((0, 1, 0x8000, 0x10000, 0xFFFF0000, 0xFFFFFFFF)))


def run(rows):
    """Each case on game.exe: the line it prints."""
    e = emu.Emu()
    state = {"now": 0, "door": 0, "walk": 0, "sent": None, "mode": -1, "obj": 0, "x": 0, "y": 0}
    for addr, (name, _) in list(e.slots.items()):
        if name == "GetTickCount":
            e.slots[addr] = (name, lambda e: (state["now"], 0))

    def sent(e):
        state["sent"] = (e.mu.reg_read(UC_X86_REG_ECX) & 0xFF, e.mu.reg_read(UC_X86_REG_EDX))
        return 0
    e.stub(0, {0x4A0000: 0, 0x49DA50: 0, 0x6823FD: 0})
    e.hook(0x466870, lambda e: 1, 2)                                 # the hit test passes
    e.hook(0x621A70, lambda e: state["door"], 1)
    e.hook(0x478680, sent, 0)
    e.hook(0x6488C0, lambda e: state["x"], 1)
    e.hook(0x648900, lambda e: state["y"], 1)
    e.hook(0x552F60, lambda e: state["obj"], 1)
    e.stub(0, {0x620BB0: 1, 0x620510: 1, 0x6205A0: 1})
    e.hook(0x620870, lambda e: 0, 2)
    e.hook(0x64D800, lambda e: state["walk"], 6)

    def mode(e):
        state["mode"] = e.arg(1)
        return 0
    e.hook(0x624690, mode, 2)
    unit = e.alloc(0x100)
    path = e.alloc(0x40)
    for row in rows:
        if row[0] == "send":
            _, door, mode_now, now, last = row
            for addr in (KEPT, KEPT_TYPE, KEPT_ID, BUSY):
                e.w32(addr, 0)
            e.w32(unit, 2)
            e.w32(unit + 0xC, UNIT_ID)
            e.w32(unit + 0x10, mode_now)
            e.w32(unit + 0xD4, last)
            state.update(now=now, door=door, sent=None)
            e.call(SET_UNIT, regs={"eax": unit})
            ok = state["sent"] == (0x3D, UNIT_ID)
            assert state["sent"] is None or ok, state["sent"]
            yield f"send {int(ok)} {e.r32(unit + 0xD4)}"
        elif row[0] == "reach":
            _, kind, ux, uy, tx, ty, range_ = row
            e.w32(unit, kind)
            e.w32(unit + 0x2C, path)
            e.w32(path + 0xC, ux)
            e.w32(path + 0x10, uy)
            state.update(x=ux, y=uy)
            yield f"reach {e.call(REACH, tx, ty, regs={'eax': unit, 'ebx': range_})}"
        else:
            _, mode_now, walk = row
            e.w32(unit + 0x10, mode_now)
            state.update(obj=unit, walk=walk, mode=-1)
            e.call(TOGGLE, UNIT_ID, ecx=0x5000)
            yield f"toggle {state['mode']}"


def read(path):
    """Case lines back from a `gen` file."""
    for line in open(path):
        name, *values = line.split()
        yield (name, *map(int, values))


def gen(count, seed):
    for row in cases(count, seed):
        print(*row)


def game(path):
    for line in run(read(path)):
        print(line)


def inc(count, seed):
    rows = list(cases(count, seed))
    kinds = {"send": 0, "reach": 1, "toggle": 2}
    print(f"// tools/emu/door_hover.py inc {count} {seed}: kind (0 send, 1 reach, 2 toggle), its inputs (gen's), then game.exe's answer")
    for row, line in zip(rows, run(rows)):
        inputs = [*row[1:]] + [0] * (6 - len(row[1:]))
        answer = line.split()[1:]
        if row[0] != "send":
            answer.append("0")
        values = ", ".join(f"{value}u" for value in (*inputs, *(int(part) & 0xFFFFFFFF for part in answer)))
        print(f"{{ {kinds[row[0]]}u, {values} }},")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) == 3 and sys.argv[1] == "game":
        game(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == "inc":
        inc(int(sys.argv[2]), int(sys.argv[3]))
    else:
        sys.exit(__doc__)
