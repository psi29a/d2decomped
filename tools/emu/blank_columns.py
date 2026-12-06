# SPDX-License-Identifier: GPL-3.0-or-later
"""The columns game.exe's loaders ask 1.14d's tables for that the tables
don't have (components/game/gamedata/blank_columns.inc), checked against
your own game.exe and the 1.14d tables.

    uv run python blank_columns.py [--exe PATH]

For each row: the loader's column list (txt_fields.py) names the column,
the shipped .txt has no such column (else the row isn't needed), and the
shipped .bin (what game.exe reads without -txt) holds 0 in the column's
field in every record (or 0xffff, a link to nothing), so game.exe reads
it as blank. Prints `ok` when every row passes.
"""
import os
import re
import struct
import sys
from pathlib import Path

import pefile

import emu
from txt_fields import column_list

INC = Path(__file__).resolve().parents[2] / "components" / "game" / "gamedata" / "blank_columns.inc"
WIDTH = {2: 4, 3: 2, 4: 1}   # a dword, a word, a byte; a bit (0x1a) is tested alone; a link reads as a word


def field_value(record, kind, size, offset):
    if kind == 0x1A:
        return (struct.unpack_from("<I", record, offset)[0] >> size) & 1
    width = WIDTH.get(kind, 2)
    return int.from_bytes(record[offset:offset + width], "little")


def main():
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        if at + 1 == len(args):
            sys.exit(__doc__)
        exe = args[at + 1]
    pe = pefile.PE(exe or os.path.join(emu.data_path(), "bin", "game.exe"), fast_load=True)
    cache = emu.mpq_cache()
    rows = re.findall(r'\{ "([^"]+)", "([^"]+)", 0x([0-9a-f]+) \}', INC.read_text())
    lists, bad = {}, 0
    for file, column, loader in rows:
        loader = int(loader, 16)
        if loader not in lists:
            lists[loader] = {name.lower(): (kind, size, offset) for name, kind, size, offset, _ in column_list(pe, loader)}
        field = lists[loader].get(column.lower())
        head = cache.read("data\\global\\excel\\" + file).decode("latin-1").split("\r\n")[0].lower().split("\t")
        stem = file.rsplit(".", 1)[0]
        problems = []
        if field is None:
            problems.append(f"FUN_{loader:08x}'s list doesn't name it")
        if column.lower() in head:
            problems.append("the .txt has it")
        if field is not None and not all(isinstance(value, int) for value in field):
            problems.append(f"FUN_{loader:08x}'s {column} entry isn't resolved: {field}")
        elif field is not None:
            data = cache.read(f"data\\global\\excel\\{stem}.bin")
            count = struct.unpack_from("<I", data)[0] if len(data) >= 4 else 0
            size = (len(data) - 4) // count if count else 0
            if not count or size * count != len(data) - 4 or field[2] + 4 > size:
                problems.append(f"the .bin isn't {count} whole records holding +{field[2]:#x}")
            else:
                values = {field_value(data[4 + k * size:4 + (k + 1) * size], *field) for k in range(count)}
                if values - {0, 0xFFFF}:
                    problems.append(f"the .bin holds {sorted(values)[:4]}")
        if problems:
            bad += 1
            print(f"{file} {column}: {'; '.join(problems)}")
    print("ok" if not bad else f"{bad} of {len(rows)} rows failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
