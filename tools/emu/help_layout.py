# SPDX-License-Identifier: GPL-3.0-or-later
"""Print the Help screen's layout as game.exe 1.14d draws it, at 800x600 and at 640x480.

Run: cd tools/emu && .venv/bin/python help_layout.py --exe /path/to/game.exe

# gaps-runs: 004943b0 004944f0 00494680 00494a00 00495410 00495dc0

FUN_004966c0 draws the screen through three functions at each resolution (help.md): the border (FUN_004944f0 at
800x600, FUN_004943b0 at 640x480), the white bullets and their lines (FUN_00494a00, FUN_00494680) and the labels
(FUN_00495410, FUN_00495dc0). This runs each with its draws hooked and prints one line a draw, in call order:

    cel <frame> <x> <bottom>                  FUN_004f6480 (ret 0x18): the cel record's frame, x, bottom
    line <x0> <y0> <x1> <y1> <colour>         FUN_004f6380 (ret 0x18)
    text <id> <x> <baseline> <key>            FUN_00502320 (ECX the text, EDX x, ret 0xc)

A label's text is a string id (FUN_00524a30, ECX the id) the hook answers as "#<id>"; a key name (FUN_00469de0,
ECX the function, EDX the slot) as "@<function>", so a label that takes one shows it after the id. The width
(FUN_00501820) answers 0, so a centred label's x is its centre. help.cpp's tables are these numbers.
"""
import argparse
import re

import emu

CEL, LINE, TEXT = 0x4F6480, 0x4F6380, 0x502320
LOOKUP, WIDTH, FONT, KEY_NAME = 0x524A30, 0x501820, 0x502EF0, 0x469DE0
LAYOUTS = (("800x600", (0x4944F0, 0x494A00, 0x495410)), ("640x480", (0x4943B0, 0x494680, 0x495DC0)))


def signed(value):
    return value - (1 << 32) if value & 0x80000000 else value


def wide(machine, address, limit=0x100):
    raw = machine.read(address, limit * 2)
    text = raw.decode("utf-16-le", "replace")
    return text.split("\0", 1)[0]


def run(machine, function):
    draws = []
    strings = {}

    def put_wide(text):
        if text not in strings:
            strings[text] = machine.put((text + "\0").encode("utf-16-le"))
        return strings[text]

    def cel(inner):
        record = inner.arg(0)
        draws.append(f"cel {inner.r32(record)} {signed(inner.arg(1))} {signed(inner.arg(2))}")
        return 0

    def line(inner):
        draws.append("line " + " ".join(str(signed(inner.arg(i))) for i in range(4)) + f" {inner.arg(4):#x}")
        return 0

    def text(inner):
        shown = wide(inner, inner.mu.reg_read(emu.UC_X86_REG_ECX))
        found = re.match(r"#(\d+)(?:.*?@(\d+))?", shown)
        label = f"{int(found.group(1)):#x} " if found else f"'{shown}' "
        key = found.group(2) if found and found.group(2) else "-"
        draws.append(f"text {label}{signed(inner.mu.reg_read(emu.UC_X86_REG_EDX))} {signed(inner.arg(0))} {key}")
        return 0

    machine.hook(CEL, cel, 6)
    machine.hook(LINE, line, 6)
    machine.hook(TEXT, text, 3)
    machine.hook(LOOKUP, lambda inner: put_wide(f"#{inner.mu.reg_read(emu.UC_X86_REG_ECX)}%s"), 0)
    machine.hook(WIDTH, lambda inner: 0, 0)
    machine.hook(FONT, lambda inner: 0, 0)
    machine.hook(KEY_NAME, lambda inner: put_wide(f"@{inner.mu.reg_read(emu.UC_X86_REG_ECX)}"), 0)
    machine.call(function)
    return draws


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--exe", help="game.exe 1.14d")
    args = parser.parse_args()
    for name, functions in LAYOUTS:
        for function in functions:
            print(f"# {name} FUN_{function:08x}")
            for draw in run(emu.Emu(args.exe), function):
                print(draw)


if __name__ == "__main__":
    main()
