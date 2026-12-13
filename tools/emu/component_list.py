# SPDX-License-Identifier: GPL-3.0-or-later
"""A MonStats2 look list (HDv..S8v) as game.exe 1.14d's own FUN_00657010 parses it.

# gaps-runs: FUN_00657010 FUN_00687740

    uv run python component_list.py gen [N] [SEED] > cases.txt   # synthetic lists (default 2000)
    uv run python component_list.py game cases.txt > game.txt    # game.exe's answers (no MPQ read)
    uv run python component_list.py inc cases.txt game.txt > ../../tests/component_list_cases.inc

tests/test_component_list.cpp runs d2d's split_variants on the same lists
against the .inc. A case: `index hex`, the list's bytes in hex (quotes, commas,
empty entries, codes of 0..6 characters, up to 15 entries).

Game side: FUN_00657010(ECX text, EDX a zeroed MonStats2 record image; stack
layer 0 and three unread dwords) runs for real, the C runtime's strchr
(FUN_00687740) too. Hooked (not the claim): GetClassIdFromName FUN_006bd130
(stdcall: link, 4-character code, flag), which logs the code it was given.

Output `index | count codes`: the record's count byte (+0x15) and the logged
codes, trailing pad spaces dropped, joined by `,` (`-` for none).
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PARSE, CLASS_ID = 0x657010, 0x6BD130
LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789"


def gen(n, seed):
    rng = random.Random(seed)
    for i in range(n):
        entries = []
        for _ in range(rng.choice((0, 1, 2, 3, 5, 9, 11, 12, 13, 15))):
            size = rng.choice((0, 1, 2, 3, 3, 3, 4, 5, 6)) if rng.random() < 0.15 else rng.choice((1, 2, 3, 3, 3, 4))
            entries.append("".join(rng.choice(LETTERS) for _ in range(size)))
        text = ",".join(entries)
        roll = rng.random()
        if roll < 0.15: text += ","                                    # a trailing comma (1.14d's act2male S1v)
        elif roll < 0.25 and text:
            cut = rng.randrange(len(text))
            text = text[:cut] + '"' + text[cut:]                       # a quote inside ends the list
        if rng.random() < 0.5: text = '"' + text + ('"' if rng.random() < 0.8 else "")
        print(i, text.encode().hex() or "-")


def read(path):
    for line in open(path):
        fields = line.split()
        if fields: yield fields


def game(path):
    import emu
    machine = emu.Emu()
    codes = []

    def class_id(current):
        codes.append(current.arg(1))
        return len(codes)

    machine.hook(CLASS_ID, class_id, 3)
    record = machine.alloc(0x100)
    for fields in read(path):
        text = b"" if fields[1] == "-" else bytes.fromhex(fields[1])
        codes.clear()
        machine.mu.mem_write(record, b"\0" * 0x100)
        machine.call(PARSE, 0, 0, 0, 0, ecx=machine.put(text + b"\0\0\0\0\0"), edx=record)
        count = machine.mu.mem_read(record + 0x15, 1)[0]
        names = [code.to_bytes(4, "little").decode("latin-1").rstrip(" ") for code in codes]
        print(fields[0], "|", count, ",".join(names) or "-")


def inc(cases_path, game_path):
    answers = {fields[0]: fields[2:] for fields in read(game_path)}
    print("// tools/emu/component_list.py inc: game.exe 1.14d's FUN_00657010 on each list (see the script)")
    print("// {list, count, codes joined by ','}")
    for fields in read(cases_path):
        count, names = answers[fields[0]]
        text = "" if fields[1] == "-" else bytes.fromhex(fields[1]).decode()
        quoted = text.replace("\\", "\\\\").replace('"', '\\"')
        print(f'{{ "{quoted}", {count}, "{"" if names == "-" else names}" }},')


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "gen": gen(int(sys.argv[2]) if len(sys.argv) > 2 else 2000, int(sys.argv[3]) if len(sys.argv) > 3 else 20261212)
    elif mode == "game": game(sys.argv[2])
    elif mode == "inc": inc(sys.argv[2], sys.argv[3])
    else: sys.exit(__doc__)
