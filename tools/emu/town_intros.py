# SPDX-License-Identifier: GPL-3.0-or-later
"""The towns' introductions in acts 1 to 3 in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python town_intros.py
    .venv/bin/python town_intros.py inc --out ../../tests/town_intros_cases.inc

# gaps-runs: 0058fa20 005985d0 005b6e60 0058fb80 0058f8f0 005984c0 005b6d30 0058fad0 0058fa90 0058f870 005983e0 005b6c60 0058f9c0 005b6e30 0058fb50 00572360 005723c0

Has the four record constructors fill in a record, then for every NPC and class
calls its talk (+0xa0) on a character who has heard nothing, its heard callback
(+0xcc) with each line offered, its talk again, and its "!" (+0xec) before and
after. The intro bits, the quest words and the block walk (FUN_00543790) are the
game's own; only a line's node (FUN_006612f0) and the player's data
(FUN_006221a0) are hooked. The .inc: the NPC, the class, the line (-1 none), the
"!" before and after, the save's intro word and quest word 0 after it's heard.
"""
import argparse

import emu

RECORDS = (0x58FB80, 0x58FA20, 0x5985D0, 0x5B6E60)
NPCS = (146, 147, 148, 150, 154, 155, 175, 176, 177, 178, 198, 199, 200, 202, 210, 245, 252, 253, 254, 255, 264, 297)
CLASSES = 7


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("print", "inc"), default="print")
    parser.add_argument("--out")
    options = parser.parse_args()
    machine = emu.Emu()
    game, npc, player, data, holder, inner, intros, words, event = (machine.alloc(0x200) for _ in range(9))
    lines = []
    machine.hook(0x6612F0, lambda e: lines.append((e.arg(1) & 0xFFFF, e.arg(2))) or 0, 3)
    machine.hook(0x6221A0, lambda e: data, 1)
    for difficulty in range(3):
        machine.w32(data + 0x10 + 4 * difficulty, holder)
        machine.w32(data + 0x60 + 4 * difficulty, inner)
    machine.w32(holder, words)
    machine.w32(inner, inner + 0x10)
    machine.w32(inner + 0x10, intros)
    machine.w32(event, game)
    machine.w32(event + 8, npc)
    machine.w32(event + 0xC, player)
    machine.w32(event + 0x14, 0x1000)
    records = []
    for constructor in RECORDS:
        record = machine.alloc(0x100)
        machine.w32(record + 4, game)
        machine.call(constructor, ecx=record)
        records.append(record)

    def talk(npc_id, player_class):
        machine.w32(npc + 4, npc_id)
        machine.w32(player + 4, player_class)
        lines.clear()
        for record in records:
            machine.call(machine.r32(record + 0xA0), ecx=record, edx=event)
        return list(lines)

    def hear(npc_id, string):
        message = machine.alloc(0x20)
        machine.w32(message, game)
        machine.w32(message + 0xC, player)
        machine.w32(message + 0x14, npc_id)
        machine.w32(message + 0x18, string)
        for record in records:
            machine.call(machine.r32(record + 0xCC), ecx=record, edx=message)

    def alert(npc_id):
        return int(any(machine.call(machine.r32(record + 0xEC), player, holder, ecx=record, edx=npc_id) & 0xFF for record in records))

    text = "// Stock game.exe 1.14d; tools/emu/town_intros.py inc.\n// npc, class, line (-1 none), \"!\" before and after hearing it, the intro word and quest word 0 after\n"
    for npc_id in NPCS:
        for player_class in range(CLASSES):
            machine.mu.mem_write(intros, bytes(0x20))
            machine.mu.mem_write(words, bytes(0x60))
            before, said = alert(npc_id), talk(npc_id, player_class)
            assert len(said) <= 1 and all(kind == 0 for _, kind in said), said
            for string, _ in said:
                hear(npc_id, 0x3FFF)
                assert talk(npc_id, player_class) == said
                hear(npc_id, string)
                assert not talk(npc_id, player_class)
            word = int.from_bytes(machine.read(intros, 8), "little")
            text += f"    {{ {npc_id}, {player_class}, {said[0][0] if said else -1}, {before}, {alert(npc_id)}, {word:#x}, {machine.r16(words)} }},\n"
    if options.mode == "inc":
        with open(options.out, "w", encoding="utf-8") as out:
            out.write(text)
        print(f"{len(NPCS) * CLASSES} cases -> {options.out}")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
