# SPDX-License-Identifier: GPL-3.0-or-later
"""The chat box's last eight lines in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chat_history.py
    .venv/bin/python chat_history.py inc --out ../../tests/chat_history_cases.inc

# gaps-runs: 0047b9c0 0047ba00 0047ba80 0047bca0 0047bd30

From FUN_0047bd30's reset, sends lines (FUN_0047ba00) and presses the up and
down arrows (FUN_0047bca0) in a fixed random order, and reads the box
(0x7bb638) after each. The .inc: the game's number, the step (a line's number
sent, -1 up, -2 down), then the number of the line the box shows (0: none yet,
or the box not touched since the reset).
"""
import argparse
import random

import emu

BOX, UP, DOWN = 0x7BB638, 0x26, 0x28


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("print", "inc"), default="print")
    parser.add_argument("--out")
    options = parser.parse_args()
    machine = emu.Emu()
    message, line = machine.alloc(0x20), machine.alloc(0x210)
    machine.hook(0x420290, lambda e: 0, 1)
    chance = random.Random(1147)
    text = "// Stock game.exe 1.14d; tools/emu/chat_history.py inc.\n// game, step (> 0 a line sent, -1 up, -2 down), the line shown\n"
    for game in range(24):
        machine.mu.mem_write(0x7BB840, bytes(8 * 0x202))
        machine.mu.mem_write(BOX, bytes(0x202))
        machine.call(0x47BD30)
        sent = 0
        for step in range(40):
            if step < game % 10 or chance.random() < 0.2:
                sent += 1
                move = sent
                machine.mu.mem_write(line, bytes([sent, 0]) + bytes(0x200))
                machine.call(0x47BA00, edx=line)
            else:
                move = -chance.choice((1, 1, 2))
                machine.w32(message + 8, UP if move == -1 else DOWN)
                machine.w32(message + 0xC, 0)
                machine.call(0x47BCA0, message)
            text += f"    {{ {game}, {move}, {machine.r16(BOX)} }},\n"
    if options.mode == "inc":
        with open(options.out, "w", encoding="utf-8") as file:
            file.write(text)
        print(f"{text.count('{')} cases -> {options.out}")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
