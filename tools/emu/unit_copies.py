# SPDX-License-Identifier: GPL-3.0-or-later
"""The copies the client draws of a unit under Charge or Whirlwind, in stock game.exe 1.14d.

    cd tools/emu && uv run python unit_copies.py
    uv run python unit_copies.py inc --out ../../tests/unit_copies_cases.inc

# gaps-runs: 004c9990 004c9060 004d8520 004d85c0 004d84c0

Runs FUN_004d8520 (before the unit is drawn) and FUN_004d85c0 (after it) on a player in mode 0x12 whose skill has srvdofunc
67 or 76. Its place on the screen is (0, 0); each FUN_00471ec0 is recorded. The .inc: srvdofunc, the path's way (path
+0x72 / +0x76 >> 11), the copies its skill holds, its frame, its facing; then a copy a group, in the order drawn: before
the unit (1) or after, x, y, frame, facing.
"""
import argparse
import sys

import emu

WAYS = ((32, 0), (0, 32), (-32, 0), (0, -32), (22, 22), (-22, 22), (22, -22), (-22, -22), (30, 11), (-29, 13), (5, -31), (0, 0))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("print", "inc"), default="print")
    parser.add_argument("--out")
    options = parser.parse_args()
    machine = emu.Emu()
    from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
    unit, path, tables, row = machine.alloc(0x200), machine.alloc(0x200), machine.alloc(0x1000), machine.alloc(0x240)
    machine.w32(0x744304, tables)
    machine.w32(tables + 0xB98, row)
    machine.w32(tables + 0xBA0, 1)
    machine.w32(unit + 0x10, 0x12)
    machine.w32(unit + 0x2C, path)
    machine.w32(path + 0x28, 1)
    state = {"count": 0, "facing": 0, "before": 1}
    drawn = []

    def draw(e):
        x, y = e.arg(0), e.arg(1)
        signed = [value - (1 << 32) if value >> 31 else value for value in (x, y)]
        assert e.mu.reg_read(UC_X86_REG_ECX) == unit and e.mu.reg_read(UC_X86_REG_EDX) == 77 and e.arg(3) == 0
        drawn.append((state["before"], *signed, e.r32(unit + 0x44) >> 8, state["facing"]))
        return 1

    def face(e):
        state["facing"] = e.arg(1) & 0xFF
        return 0
    machine.stub(0, {0x620650: 1, 0x6206B0: 1, 0x643CE0: 3, 0x4F51D0: 0})
    machine.stub(1, {0x620250: 1, 0x622D00: 1, 0x6446A0: 1})
    machine.hook(0x644500, lambda e: state["count"], 1)
    machine.hook(0x6487F0, lambda e: state["facing"], 1)
    machine.hook(0x6488A0, face, 2)
    machine.hook(0x471EC0, draw, 4)
    out = "// Stock game.exe 1.14d; tools/emu/unit_copies.py inc.\n// srvdofunc, way x, y, copies held, frame, facing, { before, x, y, frame, facing } a copy\n"
    for skill, counts, frames, facings in ((67, (0, 1, 2), (0, 1, 5), (0,)), (76, (0,), (3,), (0, 21, 40, 63))):
        machine.mu.mem_write(row + 0x2E, skill.to_bytes(2, "little"))
        for way in WAYS if skill == 67 else WAYS[:1]:
            for count in counts:
                for frame in frames:
                    for facing in facings:
                        for offset, value in zip((0x72, 0x76), way):
                            machine.w32(path + offset, value << 11)
                        machine.w32(unit + 0x44, frame << 8)
                        state.update(count=count, facing=facing)
                        drawn.clear()
                        for state["before"], address in ((1, 0x4D8520), (0, 0x4D85C0)):
                            machine.call(address, ecx=unit, edx=77)
                        assert state["facing"] == facing and machine.r32(unit + 0x44) == frame << 8
                        copies = " ".join("{ %d, %d, %d, %d, %d }," % copy for copy in drawn)
                        out += f"{{ {skill}, {way[0]}, {way[1]}, {count}, {frame}, {facing}, {{ {copies} }} }},\n"
    if options.mode == "inc":
        with open(options.out, "w", encoding="utf-8") as cases:
            cases.write(out)
    else:
        sys.stdout.write(out)


if __name__ == "__main__":
    main()
