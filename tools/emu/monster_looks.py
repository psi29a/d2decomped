# SPDX-License-Identifier: GPL-3.0-or-later
"""A vulture's height, a Vile Child's facing and a catapult's ball, in stock game.exe 1.14d.

    cd tools/emu && uv run python monster_looks.py
    uv run python monster_looks.py --out ../../tests/monster_looks_cases.inc

# gaps-runs: 004afce0 004ae7b0 004ae400 004da350

FUN_004afce0 (EAX the command, ESI the unit) at 0xc takes off and at 0xe lands; the motion record and its steps
(FUN_004da350) are game.exe's own. Each flight: frames up, frames after the landing starts, frames after a second
take-off, and the height drawn at each. FUN_004ae7b0 (ECX the child, EDX the mother) for each facing of hers and each
spot up to 4 off: its answer (the reach test FUN_006416d0, sizes from MonStats2, returns 1 here). FUN_004ae400 (ESI the
unit) for some seeds: the missile row.
"""
import argparse
import sys

import emu

DRAW_Z, STEP = 0x4DA0F0, 0x4DA350


def signed(value):
    """The dword as signed."""
    return value - (1 << 32) if value >> 31 else value


def make_unit(machine, row):
    """A monster unit with a path, a gfx record and a motion record."""
    unit, path, gfx, record = machine.alloc(0x200), machine.alloc(0x200), machine.alloc(0x40), machine.alloc(0x4C)
    machine.w32(unit, 1)
    machine.w32(unit + 4, row)
    machine.w32(unit + 0x2C, path)
    machine.w32(unit + 0x54, gfx)
    machine.w32(gfx + 0x30, record)
    return unit, path, record


def flights(machine):
    """The height after each leg of a flight."""
    unit, _, record = make_unit(machine, 110)
    machine.stub(0, {0x620BB0: 1, 0x64CBE0: 4, 0x64CB90: 4, 0x649190: 2, 0x648CE0: 2})
    for legs in ((0, 0, 0), (1, 1, 1), (40, 3, 5), (40, 60, 10), (79, 10, 2), (80, 19, 4), (200, 20, 90), (200, 21, 1), (90, 5, 40)):
        machine.mu.mem_write(record, bytes(0x4C))
        heights = []
        for command, steps in zip((0xC, 0xE, 0xC), legs, strict=True):
            machine.call(0x4AFCE0, regs={"eax": command, "esi": unit})
            for _ in range(steps):
                machine.call(STEP, unit)
            heights.append(-signed(machine.call(DRAW_Z, unit)))
        yield f"{{ {{ {', '.join(map(str, legs))} }}, {{ {', '.join(map(str, heights))} }} }},"


def children(machine):
    """The child's facing, where it isn't 0."""
    mother, mother_path, _ = make_unit(machine, 298)
    child, child_path, _ = make_unit(machine, 301)
    tables = machine.r32(0x744304)
    if not tables:
        tables = machine.alloc(0xD00)
        machine.w32(0x744304, tables)
    rows = machine.alloc(0x1A8 * 302)
    machine.mu.mem_write(rows + 298 * 0x1A8 + 2, (298).to_bytes(2, "little"))
    machine.w32(tables + 0xA78, rows)
    machine.w32(tables + 0xA80, 302)
    machine.stub(1, {0x6416D0: 0})
    machine.mu.mem_write(mother_path + 2, (100).to_bytes(2, "little"))
    machine.mu.mem_write(mother_path + 6, (100).to_bytes(2, "little"))
    for facing in range(64):
        machine.hook(0x6487F0, lambda _e, now=facing: now, 1)
        for off_x in range(-4, 5):
            for off_y in range(-4, 5):
                machine.mu.mem_write(child_path + 2, (100 + off_x).to_bytes(2, "little"))
                machine.mu.mem_write(child_path + 6, (100 + off_y).to_bytes(2, "little"))
                if turned := machine.call(0x4AE7B0, ecx=child, edx=mother) & 0xFF:
                    yield f"{{ {facing}, {off_x}, {off_y}, {turned} }},"


def balls(machine):
    """The missile row each seed's step picks."""
    from unicorn.x86_const import UC_X86_REG_EDX
    unit, _, _ = make_unit(machine, 497)
    laid = []

    def lay(e):
        laid.append(e.mu.reg_read(UC_X86_REG_EDX))
        return 0
    machine.hook(0x4CDB40, lay, 4)
    for seed in range(1, 21):
        machine.w32(unit + 0x20, seed)
        machine.w32(unit + 0x24, 666)
        machine.call(0x4AE400, regs={"esi": unit})
        yield f"{{ {seed}, {laid.pop()} }},"


def main():
    """Print the cases, or write them."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out")
    options = parser.parse_args()
    parts = (("FLIGHTS", flights), ("CHILDREN", children), ("BALLS", balls))
    text = "// Stock game.exe 1.14d; tools/emu/monster_looks.py --out.\n"
    for name, cases in parts:
        text += f"#ifdef {name}\n" + "\n".join(cases(emu.Emu())) + "\n#endif\n"
    if options.out:
        with open(options.out, "w", encoding="utf-8") as out:
            out.write(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
