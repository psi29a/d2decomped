# SPDX-License-Identifier: GPL-3.0-or-later
"""What the client puts on a monster as it's born, in stock game.exe 1.14d.

    cd tools/emu && uv run python monster_births.py
    uv run python monster_births.py inc --out ../../tests/monster_births_cases.inc

# gaps-runs: 004656c0 004ae4f0 004ae400 004da000 004da1d0 004da200 004da2a0 004da350

FUN_004656c0 (EAX the MonStats row, ESI the unit) lays overlays (FUN_00470390) and motion records; FUN_004ae4f0 (EAX the row,
ECX the unit) turns it or lays missiles on it. Runs both for every row and prints the ones that do something. The motion
record is game.exe's own (FUN_004da000 and its setters run for real), then stepped by FUN_004da350. The .inc: the row;
overlay kind, first row, the row it turns into; motion position, velocity z, limit z; the missile (-1 none; the
catapults' by the four steps of the seed's low word mod 5, first one here); where it's drawn after 1, 30 and 120 steps.
"""
import argparse
import sys

import emu


def give_motion(machine, unit):
    """A gfx record with a motion record in it, so FUN_004da000 clears that one."""
    gfx, record = machine.alloc(0x40), machine.alloc(0x4C)
    machine.w32(unit + 0x54, gfx)
    machine.w32(gfx + 0x30, record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("print", "inc"), default="print")
    parser.add_argument("--out")
    options = parser.parse_args()
    machine = emu.Emu()
    from unicorn.x86_const import UC_X86_REG_EDX
    unit, path, player = machine.alloc(0x200), machine.alloc(0x200), machine.alloc(0x200)
    edx = lambda: machine.mu.reg_read(UC_X86_REG_EDX)
    did = {}

    def signed(value):
        return value - (1 << 32) if value >> 31 else value

    def note(key, make):
        def run(e):
            did[key] = make(e)
            return 1
        return run
    machine.hook(0x470390, note("overlay", lambda e: (e.arg(0), edx() & 0xFFFF, e.arg(2))), 6)
    machine.hook(0x46BFF0, note("throne", lambda e: 1), 0)
    machine.stub(0, {0x621CE0: 2, 0x465BF0: 0})
    record = give_motion(machine, unit)
    machine.hook(0x463DD0, lambda e: player, 0)
    machine.hook(0x620C10, note("faces_player", lambda e: 1), 2)
    machine.hook(0x6488A0, note("random_way", lambda e: 1), 2)
    machine.stub(0, {0x649030: 2, 0x649190: 2, 0x648CE0: 2, 0x45ADF0: 0, 0x45AE20: 0, 0x6488C0: 1, 0x648900: 1})
    missile = machine.alloc(0x200)
    give_motion(machine, missile)

    def lay(e):
        did["missile"] = edx()
        return missile
    machine.hook(0x4CDB40, lay, 4)
    out = "// Stock game.exe 1.14d; tools/emu/monster_births.py inc.\n// row, { overlay kind, first, then }, { x, y, z }, vel z, limit z, missile, drawn after 1, 30 and 120 steps\n"
    for row in range(735):
        did.clear()
        machine.mu.mem_write(record, bytes(0x4C))
        machine.w32(unit, 1)
        machine.w32(unit + 4, row)
        machine.w32(unit + 0x2C, path)
        machine.w32(unit + 0x20, 1)
        machine.w32(unit + 0x24, 0)
        machine.call(0x4656C0, regs={"eax": row, "esi": unit})
        machine.call(0x4AE4F0, ecx=unit, regs={"eax": row})
        place = [signed(machine.r32(record + at)) >> 11 for at in (0x4, 0x8, 0xC)]
        rise, rise_to = signed(machine.r32(record + 0x18)) >> 11, signed(machine.r32(record + 0x30))
        moves = any((*place, rise, rise_to))
        if not did and not moves:
            continue
        drawn = []
        for steps in (1, 29, 90):
            for _ in range(steps):
                machine.call(0x4DA350, unit)
            drawn.append("{ " + ", ".join(str(signed(machine.call(getter, unit))) for getter in (0x4DA0B0, 0x4DA0D0, 0x4DA0F0)) + " }")
        kind, first, then = did.get("overlay", (0, 0, 0))
        x, y, z = place
        others = " ".join(key for key in ("throne", "faces_player", "random_way") if key in did)
        if not moves and not {"overlay", "missile"} & did.keys():
            out += f"// {row}: {others}\n"
            continue
        note_text = f"   // {others}" if others else ""
        out += f"{{ {row}, {{ {kind}, {first}, {then} }}, {{ {x}, {y}, {z} }}, {rise}, {rise_to}, {did.get('missile', -1)}, {{ {', '.join(drawn)} }} }},{note_text}\n"
    if options.mode == "inc":
        with open(options.out, "w", encoding="utf-8") as cases:
            cases.write(out)
    else:
        sys.stdout.write(out)


if __name__ == "__main__":
    main()
