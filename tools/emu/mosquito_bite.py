# SPDX-License-Identifier: GPL-3.0-or-later
"""The Mosquito's skill (Skills.txt Mosquito, srvstfunc 55, srvdofunc 107) by game.exe's own code.

    uv run python mosquito_bite.py [N] [SEED] > ../../tests/mosquito_bite_cases.inc

Every data table loaded (drlg.boot). Per case a monster with a random seed (+0x20), life and max life casts the
Mosquito row at a random level:
- the start, FUN_005cd910: its loops, calc1 + a draw below calc2 - calc1 (at least 1) on a seed of {the two unit ids
  summed, 666} (FUN_00650e40), into the skill node (+0x18, FUN_00644560);
- the do, FUN_005cda00, at a target in reach (FUN_00552f60, FUN_00622c40 hooked): the record it lands
  (FUN_0057c6c0 hooked, the record kept) and the mosquito's life after.
Run for real: FUN_005cd910, FUN_005cda00, the skill's damage (FUN_00647bc0 / FUN_00647d00, FUN_0056e170,
FUN_0056e0c0, FUN_00644f20), its calcs (FUN_00646ca0), the draws (FUN_0045c3e0), MulDiv (FUN_00483360), the node's
getters and setters. Hooked: the skill node (FUN_00620250), the target (FUN_00553540, FUN_00552f60, FUN_00622c40),
the stats (FUN_00625480 / FUN_00627260, a dict; FUN_00625d10), the hit (FUN_0057c6c0) and get-hit (FUN_0057cee0),
the frame (FUN_006212c0: logged).
A line is `level seed_low seed_high life max_life caster_id target_id` then `loops physical poison poison_length
mana stamina life_after loops_after frame_set`: the record's +8, +0x28, +0x2c, +0x3c, +0x40 (256ths; the length in
frames), the node's loops after the do (one fewer when over 1, else as it was) and the row it set (-1 none). The first line names this
script; tests/test_mosquito_bite.cpp checks rules::mosquito_loops and rules::mosquito_bite against each.
"""
import random
import sys

import drlg

MOSQUITO = 206


def field(record, offset):
    return int.from_bytes(record[offset:offset + 4], "little", signed=True)


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 20261206)
    e = drlg.boot()
    game, unit, target, node = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200), e.alloc(0x80)
    ctx = e.alloc(0x40)
    stats, kept = {}, {}
    e.hook(0x620250, lambda emulated: node, 1)
    e.hook(0x553540, lambda emulated: ctx, 0)
    e.hook(0x552f60, lambda emulated: target, 0)
    e.hook(0x622c40, lambda emulated: 1, 3)
    e.hook(0x625480, lambda emulated: stats.get((emulated.arg(0), emulated.arg(1)), 0), 3)
    e.hook(0x627260, lambda emulated: stats.__setitem__((emulated.arg(0), emulated.arg(1)), emulated.arg(2)) or 0, 4)
    e.hook(0x625d10, lambda emulated: stats.get((emulated.arg(0), 7), 0), 1)
    e.hook(0x57c6c0, lambda emulated: kept.__setitem__("record", e.read(emulated.arg(2), 0x70)) or 0, 3)
    e.hook(0x57cee0, lambda emulated: 0, 2)
    e.hook(0x6212c0, lambda emulated: kept.__setitem__("frame", emulated.arg(1)) or 0, 2)
    print("// tools/emu/mosquito_bite.py: game.exe's FUN_005cd910 and FUN_005cda00 (the Mosquito's skill), a line each.")
    for _ in range(cases):
        level = rng.choice((1, 1, 2, 3, rng.randint(1, 40)))
        low, high = rng.getrandbits(32), rng.getrandbits(32)
        max_life = rng.randint(1, 400) << 8
        life = rng.randint(1, max_life)
        caster_id, target_id = rng.randint(1, 5000), rng.randint(1, 5000)
        stats.clear(); kept.clear()
        stats[(unit, 6)], stats[(unit, 7)] = life, max_life
        e.mu.mem_write(unit, bytes(0x200)); e.mu.mem_write(node, bytes(0x80))
        e.w32(unit, 1); e.w32(unit + 0xc, caster_id); e.w32(unit + 0x20, low); e.w32(unit + 0x24, high)
        e.w32(target, 0); e.w32(target + 0xc, target_id)
        e.w32(ctx, 0); e.w32(ctx + 0xc, target_id)
        assert e.call(0x5cd910, MOSQUITO, level, ecx=game, edx=unit) == 1
        loops = e.r32(node + 0x18)
        e.call(0x5cda00, MOSQUITO, level, ecx=game, edx=unit)
        record = kept["record"]
        print(f'"{level} {low} {high} {life} {max_life} {caster_id} {target_id} {loops} {field(record, 8)} {field(record, 0x28)} {field(record, 0x2c)} '
              f'{field(record, 0x3c)} {field(record, 0x40)} {stats[(unit, 6)]} {e.r32(node + 0x18)} {kept.get("frame", -1)}",')


if __name__ == "__main__":
    main()
