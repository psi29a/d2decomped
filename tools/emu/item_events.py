# SPDX-License-Identifier: GPL-3.0-or-later
"""The item stats' unit-event handlers, as the oracle (rules/items/item_events.hpp).

    uv run python item_events.py game [--exe game.exe]   # each case line + game.exe's answer
    uv run python item_events.py inc [--exe game.exe] > ../../tests/item_events_cases.inc

Ten handlers from the table 0x7325b0 run for real on 500 generated cases
each (seed 1), ECX the game, EDX the event, then wearer, other, hit record
and key (stat << 16 | layer) on the stack. Hooked: the stat reads
(0x625500 the key's value, 0x625480 life 6 / mana 8 / level 12),
the maxima (0x625d10 life, 0x625d60 mana), the stat write (0x627260), the
overlay (0x621e40), the demon test (0x63e940), the boss mask
(0x5a0180), the skill row (0x45c4b0: its +7 byte holds ItemTgtDo), the hit
(0x57c6c0: the record's freeze +0x34 kept), stupidity's Dim Vision
(0x5c39c0: its unit and level kept), Howl's run (0x5ddd00), the
cast helpers (0x5fdca0, 0x5fdd60) and the spot's x / y (0x648a00, 0x648a10).
The seeds (+0x20 / +0x24), FUN_00472210, FUN_0045c3e0, FUN_00483360 and the
memset run for real. The data tables' shift (+0xc6c) and mask (+0xc70) for
a layer's skill and level are set at run time: the oracle sets them to
FUN_0065f470's packing (6, 0x3f), the value d2d assumes. The Skills table's
count (+0xba0) is set to 1.14d's 357 rows, its base (+0xb98) to a block.

A row is `function, inputs[8], outputs[6]`:
  0 FUN_005c0130 mana after kill: wearer type, other, value, mana, max
    -> result, mana written (-1 none), overlay
  1 FUN_005c0260 heal after demon kill: other, demon, value, life, max
    -> result, life written (-1 none), overlay
  2 FUN_005bfbb0 damage to mana: wearer type, record, total, value, mana, max
    -> result, mana written (-1 none), overlay
  3 FUN_005bfc60 freeze: event, value, wearer level, other level, seed lo, hi
    -> result, freeze length (-1 no hit), seed lo after
  4 FUN_005bfa10 howl: other type, boss mask answer, value, seed lo, hi
    -> result, Howl's run (1 / 0), its other, skill, length, seed lo after
  5 FUN_005c0470 skill on attack / kill / hit: other, record, hit flags,
    layer, value, row, ItemTgtDo, seed lo
    -> result, helper (0 none, 1 on a unit, 2 at a spot), caster (0 wearer,
       1 other), skill, level, last argument; then a 2nd row: seed lo after
  6 FUN_005c05a0 skill when struck: other, record, result flags, layer, value,
    row, seed lo -> as 5
  8 FUN_005c01d0 heal after kill: other, value, life, max
    -> result, life written (-1 none), overlay
  9 FUN_005c0670 skill on death / level-up: other, layer, value, seed lo
    -> as 5; then a 7 row: seed lo after
  10 FUN_005bfaa0 stupidity: event, wearer, other type, value, wearer level,
    other level, seed lo -> result, Dim Vision's level (-1 none: FUN_005c39c0
    not called), its unit the other (1 / 0), seed lo after
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CASES = 500
GAME = 0x1000
HIGH = 666   # every unit seed's high word starts at 666 (FUN_00650e40)
SKILL_ROWS = 357   # 1.14d's Skills.txt rows: the bound FUN_005c0670 tests


def signed(value):
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value >> 31 else value


def rig(machine):
    wearer, other, record, row, tables = machine.alloc(0x100), machine.alloc(0x100), machine.alloc(0x80), machine.alloc(0x40), machine.alloc(0x1000)
    machine.w32(0x744304, tables)
    machine.w32(tables + 0xC6C, 6)
    machine.w32(tables + 0xC70, 0x3F)
    machine.w32(tables + 0xB98, machine.alloc(0x40))
    machine.w32(tables + 0xBA0, SKILL_ROWS)
    state = {}

    def stat(current):
        unit, number = current.arg(0), current.arg(1)
        return state["stats"].get((unit, number), 0) & 0xFFFFFFFF

    def write(current):
        state["written"] = signed(current.arg(2))
        return 0

    def overlay(current):
        state["overlay"] = 1
        return 0

    def hit(current):
        state["freeze"] = signed(machine.r32(current.arg(2) + 0x34))
        return 0

    def run_away(current):
        state["howl"] = (1, int(current.arg(0) == other), current.arg(1), current.arg(3))
        return 0

    def on_unit(current):
        from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
        state["cast"] = (1, int(current.mu.reg_read(UC_X86_REG_ECX) == other), current.mu.reg_read(UC_X86_REG_EDX), current.arg(0), current.arg(2))
        return 1

    def at_spot(current):
        from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
        state["cast"] = (2, int(current.mu.reg_read(UC_X86_REG_ECX) == other), current.mu.reg_read(UC_X86_REG_EDX), current.arg(0), current.arg(3))
        return 1

    def dim_vision(current):
        state["dim"] = (signed(current.arg(1)), int(current.arg(0) == other))
        return 0

    machine.hook(0x625500, lambda current: state["value"] & 0xFFFFFFFF, 3)
    machine.hook(0x625480, stat, 3)
    machine.hook(0x625D10, lambda current: state["most"] & 0xFFFFFFFF, 1)
    machine.hook(0x625D60, lambda current: state["most"] & 0xFFFFFFFF, 1)
    machine.hook(0x627260, write, 4)
    machine.hook(0x621E40, overlay, 3)
    machine.hook(0x63E940, lambda current: state["demon"], 1)
    machine.hook(0x5A0180, lambda current: state["boss"], 0)
    machine.hook(0x45C4B0, lambda current: row if state["row"] else 0, 0)
    machine.hook(0x57C6C0, hit, 3)
    machine.hook(0x5C39C0, dim_vision, 2)
    machine.hook(0x5DDD00, run_away, 4)
    machine.hook(0x5FDCA0, on_unit, 3)
    machine.hook(0x5FDD60, at_spot, 4)
    machine.hook(0x648A00, lambda current: 0x1234, 1)
    machine.hook(0x648A10, lambda current: 0x5678, 1)
    return wearer, other, record, row, state


def reset(state, **values):
    state.update(value=0, stats={}, most=0, demon=0, boss=0, row=0, written=-1, overlay=0, freeze=-1, howl=(0, 0, 0, 0), cast=(0, 0, 0, 0, 0),
                 dim=(-1, 0))
    state.update(values)


def seeded(machine, unit, low, high=HIGH):
    machine.w32(unit + 0x20, low)
    machine.w32(unit + 0x24, high)


def value_of(rng):
    return rng.choice((0, 0, -rng.randrange(1, 50), rng.randrange(1, 10), rng.randrange(1, 120), rng.randrange(1, 1 << 24)))


def pool_of(rng):
    most = rng.choice((0, rng.randrange(1, 2000), rng.randrange(1, 1 << 20))) << 8
    pool = rng.choice((most, most - 1, rng.randrange(0, most + 1) if most else 0, -rng.randrange(1, 300)))
    return pool, most


def run(machine):
    wearer, other, record, row, state = rig(machine)
    rng = random.Random(1)
    for _ in range(CASES):   # FUN_005c0130
        kind, has_other, value = rng.choice((0, 0, 0, 1)), rng.choice((1, 1, 1, 0)), value_of(rng)
        mana, most = pool_of(rng)
        reset(state, value=value, most=most, stats={(wearer, 8): mana})
        machine.w32(wearer, kind)
        result = machine.call(0x5C0130, wearer, other if has_other else 0, 0, 138 << 16, 0, ecx=GAME, edx=9)
        yield 0, (kind, has_other, value, mana, most), (result, state["written"], state["overlay"])
    for _ in range(CASES):   # FUN_005c0260
        has_other, demon, value = rng.choice((1, 1, 1, 0)), rng.choice((1, 1, 0)), value_of(rng)
        life, most = pool_of(rng)
        reset(state, value=value, most=most, demon=demon, stats={(wearer, 6): life})
        machine.w32(wearer, rng.randrange(2))
        result = machine.call(0x5C0260, wearer, other if has_other else 0, 0, 139 << 16, 0, ecx=GAME, edx=9)
        yield 1, (has_other, demon, value, life, most), (result, state["written"], state["overlay"])
    for _ in range(CASES):   # FUN_005bfbb0
        kind, has_record, value = rng.choice((0, 0, 0, 1)), rng.choice((1, 1, 1, 0)), value_of(rng)
        total = rng.choice((0, -rng.randrange(1, 5000), rng.randrange(1, 5000), rng.randrange(1, 1 << 30)))
        mana, most = pool_of(rng)
        reset(state, value=value, most=most, stats={(wearer, 8): mana})
        machine.w32(wearer, kind)
        machine.w32(record + 0x4C, total)
        result = machine.call(0x5BFBB0, wearer, other, record if has_record else 0, 114 << 16, 0, ecx=GAME, edx=13)
        yield 2, (kind, has_record, total, value, mana, most), (result, state["written"], state["overlay"])
    for _ in range(CASES):   # FUN_005bfc60
        event, value = rng.choice((5, 6)), value_of(rng)
        wearer_level, other_level = rng.choice((rng.randrange(1, 100), rng.randrange(-200, 200))), rng.choice((rng.randrange(1, 100), rng.randrange(-200, 200)))
        low = rng.randrange(1 << 32)
        reset(state, value=value, stats={(wearer, 12): wearer_level, (other, 12): other_level})
        seeded(machine, wearer, low)
        result = machine.call(0x5BFC60, wearer, other, 0, 134 << 16, 0, ecx=GAME, edx=event)
        yield 3, (event, value, wearer_level, other_level, low, HIGH), (result, state["freeze"], machine.r32(wearer + 0x20))
    for _ in range(CASES):   # FUN_005bfa10
        kind, boss, value, low = rng.choice((1, 1, 1, 0)), rng.choice((0, 0, 0, 1)), value_of(rng), rng.randrange(1 << 32)
        reset(state, value=value, boss=boss)
        machine.w32(other, kind)
        seeded(machine, wearer, low)
        result = machine.call(0x5BFA10, wearer, other, 0, 112 << 16, 0, ecx=GAME, edx=5)
        yield 4, (kind, boss, value, low, HIGH), (result, *state["howl"], machine.r32(wearer + 0x20))
    for function, address, stat in ((5, 0x5C0470, 198), (6, 0x5C05A0, 201)):
        for _ in range(CASES):   # FUN_005c0470 / FUN_005c05a0
            has_other, has_record = rng.choice((1, 1, 0)), rng.choice((1, 1, 0))
            flags = rng.choice((0, 0x20, 0x4, 0x24, rng.randrange(1 << 16)))
            layer = rng.randrange(1 << 16)
            value, has_row, tgt_do, low = value_of(rng), rng.choice((1, 1, 1, 0)), rng.choice((0, 0, 0, 1)), rng.randrange(1 << 32)
            reset(state, value=value, row=has_row)
            machine.w32(row + 4, (0x20 << 24) if tgt_do else 0)
            machine.w32(record, flags if function == 5 else 0)
            machine.w32(record + 4, flags if function == 6 else 0)
            seeded(machine, wearer, low)
            result = machine.call(address, wearer, other if has_other else 0, record if has_record else 0, stat << 16 | layer, 0, ecx=GAME, edx=5)
            cast = state["cast"]
            yield function, (has_other, has_record, flags, layer, value, has_row, tgt_do, low), (result, *cast)
            yield 7, (function,), (machine.r32(wearer + 0x20),)
    for _ in range(CASES):   # FUN_005c01d0
        has_other, value = rng.choice((1, 1, 1, 0)), value_of(rng)
        life, most = pool_of(rng)
        reset(state, value=value, most=most, stats={(wearer, 6): life})
        machine.w32(wearer, rng.randrange(2))
        result = machine.call(0x5C01D0, wearer, other if has_other else 0, 0, 86 << 16, 0, ecx=GAME, edx=9)
        yield 8, (has_other, value, life, most), (result, state["written"], state["overlay"])
    for _ in range(CASES):   # FUN_005c0670
        layer = rng.choice((rng.randrange(1 << 16), rng.randrange(SKILL_ROWS << 6), rng.randrange(SKILL_ROWS << 6)))
        has_other, value, low = rng.choice((1, 1, 0)), value_of(rng), rng.randrange(1 << 32)
        event, stat = rng.choice(((10, 197), (12, 199)))
        reset(state, value=value)
        seeded(machine, wearer, low)
        result = machine.call(0x5C0670, wearer, other if has_other else 0, 0, stat << 16 | layer, 0, ecx=GAME, edx=event)
        yield 9, (has_other, layer, value, low), (result, *state["cast"])
        yield 7, (9,), (machine.r32(wearer + 0x20),)
    for _ in range(CASES):   # FUN_005bfaa0
        event, has_wearer, kind, value = rng.choice((5, 6)), rng.choice((1, 1, 1, 0)), rng.choice((1, 1, 1, 0, 2)), value_of(rng)
        wearer_level, other_level = rng.choice((rng.randrange(1, 100), rng.randrange(-200, 200))), rng.choice((rng.randrange(1, 100), rng.randrange(-200, 200)))
        low = rng.randrange(1 << 32)
        reset(state, value=value, stats={(wearer, 12): wearer_level, (other, 12): other_level})
        machine.w32(other, kind)
        seeded(machine, wearer, low)
        result = machine.call(0x5BFAA0, wearer if has_wearer else 0, other, 0, 113 << 16, 0, ecx=GAME, edx=event)
        yield 10, (event, has_wearer, kind, value, wearer_level, other_level, low), (result, *state["dim"], machine.r32(wearer + 0x20))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("game", "inc"))
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    machine = emu.Emu(str(exe))
    if args.mode == "inc":
        print(f"// Stock game.exe 1.14d; generated by tools/emu/item_events.py inc ({CASES} cases a function, seed 1).")
        print("// function, inputs[8], outputs[6] (tools/emu/item_events.py has each function's columns); a 7 row is the seed after the row before.")
    for fn, inputs, outputs in run(machine):
        ins = [signed(value) for value in inputs] + [0] * (8 - len(inputs))
        outs = [signed(value) for value in outputs] + [0] * (6 - len(outputs))
        if args.mode == "game":
            print(fn, *ins, "|", *outs)
        else:
            print("    { %d, { %s }, { %s } }," % (fn, ", ".join(map(str, ins)), ", ".join(map(str, outs))))


if __name__ == "__main__":
    main()
