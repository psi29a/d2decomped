# SPDX-License-Identifier: GPL-3.0-or-later
"""The Party screen's name hover in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_name_hover.py
    .venv/bin/python party_name_hover.py inc --out ../../tests/party_name_hover_cases.inc

# gaps-runs: 0049b030 0047a5b0 0047a5e0 0047a610 0047a640 0047a670

Runs FUN_0049b030 for every class, both ways of the hostile (8) and loot (1)
relations, softcore and hardcore; the relations are answered by the hook on
FUN_004dc440, text width is six a character, the box (FUN_0046efd0) and the two
lines (FUN_00502320) are recorded. The .inc: class, our relation bits, theirs,
hardcore, then the box (y, width, height) and each line's string id and colour
(id -1: an empty line).
"""
import argparse

import emu

SELF, OTHER = 1, 2
LINE_IDS = (*range(0x277E, 0x278A),)


def units(machine, address):
    text = bytearray()
    while (unit := machine.read(address + len(text), 2)) != b"\0\0":
        text += unit
    return text.decode("utf-16-le")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("print", "inc"), default="print")
    parser.add_argument("--out")
    options = parser.parse_args()
    machine = emu.Emu()
    machine.crt_init()
    from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
    ecx = lambda: machine.mu.reg_read(UC_X86_REG_ECX)
    edx = lambda: machine.mu.reg_read(UC_X86_REG_EDX)
    player, record, game = machine.alloc(0x200), machine.alloc(0x100), machine.alloc(0x400)
    machine.w32(player + 0xC, SELF)
    machine.w32(record + 0x10, OTHER)
    machine.mu.mem_write(record + 0x66, b"Bo\0")
    machine.w32(0x7A0438, game)
    relations, asked, boxes, lines = {}, [], [], []
    machine.hook(0x463DD0, lambda e: player, 0)
    machine.hook(0x4DC440, lambda e: relations[ecx()] & e.arg(0), 1)

    def string(e):
        asked.append(ecx() & 0xFFFF)
        return strings[ecx() & 0xFFFF]
    texts = {number: units(machine, machine.call(0x524A30, ecx=number)) for number in LINE_IDS}
    strings = {number: machine.put(text.encode("utf-16-le") + b"\0\0") for number, text in texts.items()}
    machine.hook(0x524A30, string, 0)
    machine.hook(0x501820, lambda e: 6 * len(units(e, ecx())), 0)
    machine.hook(0x46EFD0, lambda e: boxes.append((ecx(), edx(), e.arg(0), e.arg(1), e.arg(3))) or 0, 4)
    machine.hook(0x502320, lambda e: lines.append((units(e, ecx()), edx(), e.arg(0), e.arg(1))) or 0, 3)
    out = "// Stock game.exe 1.14d; tools/emu/party_name_hover.py inc.\n// class, ours, theirs, hardcore, box y, width, height, line 1 id, colour, line 2 id, colour\n"
    for player_class in range(7):
        for ours in (0, 1, 8, 9):
            for theirs in (0, 1, 8, 9):
                for hardcore in (0, 1):
                    machine.w32(record + 0x1C, player_class)
                    relations[SELF], relations[OTHER] = ours, theirs
                    machine.mu.mem_write(game + 0x1EF, bytes([4 * hardcore]))
                    asked.clear(), boxes.clear(), lines.clear()
                    machine.call(0x49B030, regs={"eax": record})
                    (left, top, width, height, mode), = boxes
                    first, second = lines
                    assert (left, mode, first[1:3], second[1:3]) == (0x24, 2, (0x29, 0x32), (0x29, 0x41))
                    assert len(asked) == 1 + hardcore and first[0] == texts[asked[0]].replace("%s", "Bo")
                    assert second[0] == (texts[asked[1]].replace("%s", "Bo") if hardcore else "")
                    assert width == max(6 * len(first[0]), 6 * len(second[0])) + 10
                    out += f"    {{ {player_class}, {ours}, {theirs}, {hardcore}, {top:#x}, {width}, {height:#x}, {asked[0]:#x}, {first[3]}, {asked[1] if hardcore else -1}, {second[3]} }},\n"
    if options.mode == "inc":
        with open(options.out, "w", encoding="utf-8") as file:
            file.write(out)
        print(f"{out.count('{')} cases -> {options.out}")
    else:
        print(out, end="")


if __name__ == "__main__":
    main()
