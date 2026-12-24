# SPDX-License-Identifier: GPL-3.0-or-later
"""The message a join's refusal shows (S->C 0xb4) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python refuse_reason.py [check | inc] [--out FILE]

# gaps-runs: 0045c850

Runs FUN_0045c850 on [b4, u32 reason] for reasons 0..0x20 and three wild ones
and records the row of the message table (0x70f384) it hands FUN_0044e380.
The wire's reason isn't the row: 1 is row 0, 7 is row 0xa, 0xf is row 0x12
("Game is full"). `inc` writes reason, string id for a C++ test.
"""
import argparse
import struct

import emu

DISPATCH, SHOW, TABLE = 0x45C850, 0x44E380, 0x70F384
REASONS = (*range(0x21), 0xFF, 0x7FFFFFFF, 0xFFFFFFFF)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("check", "inc"), default="check")
    parser.add_argument("--out")
    options = parser.parse_args()
    machine = emu.Emu()
    packet, shown = machine.alloc(8), []
    machine.hook(SHOW, lambda e: shown.append(e.mu.reg_read(emu.UC_X86_REG_ECX)) or 0, 0)
    rows = []
    for reason in REASONS:
        machine.mu.mem_write(packet, struct.pack("<BI", 0xB4, reason))
        shown.clear()
        machine.call(DISPATCH, ecx=packet, edx=5)
        assert len(shown) == 1 and shown[0] <= 0x1C, (reason, shown)
        rows.append((reason, shown[0], struct.unpack("<H", machine.read(TABLE + 2 * shown[0], 2))[0]))
    text = "// Stock game.exe 1.14d, FUN_0045c850; tools/emu/refuse_reason.py inc.\n// S->C 0xb4's reason, the string id shown\n"
    text += "".join(f"{{ {reason:#x}u, {string:#x} }},\n" for reason, _, string in rows)
    if options.mode == "inc":
        if options.out:
            open(options.out, "w", encoding="utf-8").write(text)
        else:
            print(text, end="")
    else:
        for reason, row, string in rows:
            print(f"reason {reason:#x}: row {row:#x}, string {string:#x}")


if __name__ == "__main__":
    main()
