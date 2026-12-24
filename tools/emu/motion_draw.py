# SPDX-License-Identifier: GPL-3.0-or-later
"""A client missile's motion launch, stepped, and its draw offsets, in stock game.exe 1.14d.

    cd tools/emu && uv run python motion_draw.py [--write ../../tests/motion_draw_cases.inc]
    cd tools/emu && uv run python motion_draw.py --leap [--write ../../tests/motion_leap_cases.inc]
    cd tools/emu && uv run python motion_draw.py --limit [--write ../../tests/motion_limit_cases.inc]
    cd tools/emu && uv run python motion_draw.py --toss [COUNT] [--write ../../tests/motion_toss_cases.inc]

# gaps-runs: 004c8670 004da350 004da5b0 004da250 004da2f0 004da340 004da320 004da2a0 004da6e0

A zeroed motion record (as FUN_004da000 leaves it, flag 8 as FUN_004cd540's
FUN_004da690 leaves it) gets game.exe's own position (FUN_004da1d0) and
velocity (FUN_004da200, shifted), then N steps of FUN_004da350 with the real
FUN_00643290, and its three draw offsets through FUN_004da0b0 / FUN_004da0d0 /
FUN_004da0f0. The launches are Meteor's (FUN_004d39c0: -15 x 59 across,
25 x 59 up), Blizzard's shards (FUN_004ce420) and random ones; each line is
`{ x, y, z, vx, vy, vz, steps, draw_x, draw_y, draw_z }`, read by
tests/test_motion_draw.cpp against rules::motion_draw.

--toss throws it instead: FUN_004da250's pull (raw), FUN_004da2f0's bounces and
the % they keep, FUN_004da5b0's height and ticks, FUN_004da340 where the count
doesn't end it, then the steps; each line is `{ height, frames, pull, ends,
bounces, keep, steps, draw_x, draw_y, draw_z, bounces left }`. COUNT random
cases follow the game's own (0x1e up, Molten Boulder's, Izual's, Leap's).

--limit gives a launch a pull on its height (raw), where it stops (FUN_004da2a0,
whole units) and from which side (FUN_004da6e0): `{ z, vz, pull, limit x, y, z,
over, steps, draw_x, draw_y, draw_z }`.

--leap runs FUN_004c8670 (its distance, velocity and skill data hooked) for each
distance 0..60 at three run velocities: `{ apart, velocity, frames, pull }`.
"""
import argparse
import random

import emu

LEAP = 0x4C8670
SET_POS, SET_VEL, STEP = 0x4DA1D0, 0x4DA200, 0x4DA350
SET_PULL, SET_BOUNCES, THROW, UNCOUNTED, BOUNCES = 0x4DA250, 0x4DA2F0, 0x4DA5B0, 0x4DA340, 0x4DA320
SET_LIMIT, OVER = 0x4DA2A0, 0x4DA6E0
DRAW = (0x4DA0B0, 0x4DA0D0, 0x4DA0F0)


def s32(value):
    """The dword as signed."""
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value >= 1 << 31 else value


def run(e, unit, record, position, velocity, steps):
    """The record's draw offsets after `steps` steps of the launch."""
    e.mu.mem_write(record, bytes(0x4C))
    e.w32(record, 8)
    e.call(SET_POS, unit, *[value & 0xFFFFFFFF for value in position])
    e.call(SET_VEL, unit, *[value & 0xFFFFFFFF for value in velocity], 1)
    for _ in range(steps):
        e.call(STEP, unit)
    return [s32(e.call(getter, unit)) for getter in DRAW]


def toss(e, unit, record, case):
    """The same of a throw, and its bounces left."""
    height, frames, pull, ends, bounces, keep, steps = case
    e.mu.mem_write(record, bytes(0x4C))
    e.w32(record, 8)
    if pull:
        e.call(SET_PULL, unit, 0, 0, pull & 0xFFFFFFFF, 0)
    if bounces:
        e.call(SET_BOUNCES, unit, bounces, keep)
    e.call(THROW, frames, ecx=unit, edx=height)
    if not ends:
        e.call(UNCOUNTED, ecx=unit)
    for _ in range(steps):
        e.call(STEP, unit)
    return [s32(e.call(getter, unit)) for getter in DRAW] + [s32(e.call(BOUNCES, unit))]


def limited(e, unit, record, case):
    """The draw offsets of a launch with a pull and a place to stop."""
    height, speed, pull, *limit, over, steps = case
    e.mu.mem_write(record, bytes(0x4C))
    e.w32(record, 8)
    e.call(SET_POS, unit, 0, 0, height & 0xFFFFFFFF)
    e.call(SET_VEL, unit, 0, 0, speed & 0xFFFFFFFF, 1)
    e.call(SET_PULL, unit, 0, 0, pull & 0xFFFFFFFF, 0)
    e.call(SET_LIMIT, unit, *[value & 0xFFFFFFFF for value in limit], 0)
    e.call(OVER, ecx=unit, edx=over)
    for _ in range(steps):
        e.call(STEP, unit)
    return [s32(e.call(getter, unit)) for getter in DRAW]


def limit_cases():
    """The shows' own (the soul's rise, Tyrael's landing, the sun's balls), then random ones."""
    rng = random.Random(0x4DA2A0)
    shows = [((0, 2, 0x100, 0, 0, 0, 0), 40), ((300, -2, 0, 0, 0, 5, 0), 160), ((0, 6, 0, 0, 0, 190, 1), 40), ((190, -6, 0, 0, 0, 20, 0), 40)]
    out = [(*show, steps) for show, last in shows for steps in range(0, last + 1, 3)]
    for _ in range(300):
        out.append((rng.randrange(0, 400), rng.randrange(-20, 21), rng.choice((0, rng.randrange(-900, 900))), rng.choice((0, 0, rng.randrange(-3, 4))),
                    rng.choice((0, 0, rng.randrange(-3, 4))), rng.randrange(0, 400), rng.randrange(2), rng.randrange(0, 90)))
    return out


def leaps(e, unit, record):
    """FUN_004c8670's throw at each distance and velocity."""
    now = {}
    e.w32(unit + 0x2C, 1)
    e.hook(0x6417F0, lambda _e: now["apart"], 3)
    e.hook(0x6486C0, lambda _e: now["velocity"] << 8, 1)
    e.stub(0, {0x6444A0: 1, 0x6444D0: 1, 0x4DA000: 1})
    for velocity in (6, 9, 15):
        for apart in range(61):
            now.update(apart=apart, velocity=velocity)
            e.mu.mem_write(record, bytes(0x4C))
            e.call(LEAP, ecx=unit, edx=1)
            yield apart, velocity, s32(e.r32(record + 0x48)), s32(e.r32(record + 0x24))


def toss_cases(count):
    """The game's own throws at every step of their lives, then `count` random ones."""
    rng = random.Random(0x4DA5B0)
    throws = [((30, 20, 0, 1, 0, 0), 24), ((0, 10, 0, 0, 2, 50), 40), ((0, 15, -4 << 11, 0, 0, 0), 20), ((0, 12, -1224, 1, 0, 0), 16)]
    out = [(*throw, steps) for throw, last in throws for steps in range(last + 1)]
    for _ in range(count):
        bounces = rng.randrange(0, 4)
        out.append((rng.randrange(0, 200), rng.randrange(1, 90), rng.choice((0, -rng.randrange(1, 20000))), rng.randrange(2),
                    bounces, rng.randrange(1, 100) if bounces else 0, rng.randrange(0, 120)))
    return out


def cases():
    """Meteor's and Blizzard's launches at every step of their lives, then random ones."""
    rng = random.Random(0x4DA350)
    launches = [((-15 * 59, 0, 25 * 59), (15, 0, -25), 62), ((-15 * 4, 0, 25 * 4), (15, 0, -25), 6), ((0, 0, 120), (0, 0, -5), 26)]
    out = [(position, velocity, steps) for position, velocity, last in launches for steps in range(last + 1)]
    for _ in range(300):
        position = tuple(rng.randrange(-900, 1500) for _ in range(3))
        velocity = tuple(rng.randrange(-40, 40) for _ in range(3))
        out.append((position, velocity, rng.randrange(0, 80)))
    return out


def main():
    """Run every case; print or write them."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write")
    parser.add_argument("--leap", action="store_true")
    parser.add_argument("--limit", action="store_true")
    parser.add_argument("--toss", type=int, nargs="?", const=300)
    args = parser.parse_args()
    e = emu.Emu()
    unit, gfx, record = e.alloc(0x100), e.alloc(0x40), e.alloc(0x4C)
    e.w32(unit + 0x54, gfx)
    e.w32(gfx + 0x30, record)
    lines = []
    if args.leap:
        lines = [", ".join(str(value) for value in case) for case in leaps(e, unit, record)]
    elif args.limit:
        lines = [", ".join(str(value) for value in (*case, *limited(e, unit, record, case))) for case in limit_cases()]
    elif args.toss is not None:
        for case in toss_cases(args.toss):
            lines.append(", ".join(str(value) for value in (*case, *toss(e, unit, record, case))))
    for position, velocity, steps in cases() if args.toss is None and not args.leap and not args.limit else ():
        drawn = run(e, unit, record, position, velocity, steps)
        lines.append(", ".join(str(value) for value in (*position, *velocity, steps, *drawn)))
    if args.write:
        how, columns = ((" --leap", "apart, velocity, frames, pull") if args.leap
                        else (" --limit", "z, vz, pull, limit x, limit y, limit z, over, steps, draw x, draw y, draw z") if args.limit
                        else ("", "x, y, z, vx, vy, vz, steps, draw x, draw y, draw z") if args.toss is None
                        else (" --toss", "height, frames, pull, ends, bounces, keep, steps, draw x, draw y, draw z, bounces left"))
        routine = "FUN_004c8670" if args.leap else "FUN_004da350"
        with open(args.write, "w", encoding="utf-8") as out:
            out.write(f"// Stock game.exe 1.14d, {routine}; generated by tools/emu/motion_draw.py{how}.\n")
            out.write(f"// {columns}\n")
            out.write("".join(f"    {{ {line} }},\n" for line in lines))
    print(f"ok: {len(lines)} motion draw cases")


if __name__ == "__main__":
    main()
