# SPDX-License-Identifier: GPL-3.0-or-later
"""Check d2d's char-create class states (rules::kClassAnims) against game.exe 1.14d's class records.

    uv run python class_anims.py

The seven class records at 0x708a00, 0x50 apart, in game.exe's order (Assassin, Druid, Amazon, Necromancer,
Barbarian, Sorceress, Paladin), hold five 0x10-byte state entries (nu1, nu2, fw, nu3, bw): +0 the base DC6's
global, +4 the overlay's (0: none), +8 the overlay's draw mode, +0xc the frame delay. FUN_005005b0 reads them.
Which file an overlay global holds is read off FUN_004326f0's own code: each `push <path string>` is followed
by the call to FUN_004fa9b0, whose result the next `mov [global], eax` keeps. Prints each class's states and diffs them with
components/rules/ui/class_anim.hpp (the screen's order, BA NE PA AM SO DZ AS); exits 1 on a difference.
No MPQs are read.
"""
import argparse
import hashlib
import re
import struct
import sys
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
RECORDS = 0x708A00
RECORD_SIZE = 0x50
GAME_ORDER = ("assassin", "druid", "amazon", "necromancer", "barbarian", "sorceress", "paladin")
SCREEN_ORDER = ("barbarian", "necromancer", "paladin", "amazon", "sorceress", "druid", "assassin")
LOADER = (0x4326F0, 0x433000)
LOAD = 0x4FA9B0                              # the DC6 load whose result each store keeps
HEADER = Path(__file__).resolve().parents[2] / "components" / "rules" / "ui" / "class_anim.hpp"


def require(condition, message):
    """Stop with `message` unless `condition`."""
    if not condition:
        raise SystemExit(f"class_anims: {message}")


def overlay_paths(machine):
    """Each overlay global FUN_004326f0 fills, by the path it formats first: {global: 'sorceress\\\\sofws'}."""
    code = machine.read(LOADER[0], LOADER[1] - LOADER[0])
    found = {}
    require(len(code) == LOADER[1] - LOADER[0], "the loader's code is short")
    for match in re.finditer(rb"\x68(....)", code, re.DOTALL):
        text_at = struct.unpack("<I", match.group(1))[0]
        if not 0x6D0000 <= text_at < 0x6E0000:
            continue
        text = machine.cstr(text_at)
        if "FrontEnd" not in text:
            continue
        call = match.end()
        while 0 <= call <= len(code) - 5 and not (code[call] == 0xE8 and LOADER[0] + call + 5 + struct.unpack("<i", code[call + 1:call + 5])[0] == LOAD):
            call = code.find(b"\xe8", call + 1)
        require(0 <= call <= len(code) - 5, f"no load after the push at {LOADER[0] + match.start():#x}")
        store = code.find(b"\xa3", call + 5)
        require(0 < store <= len(code) - 5, f"no store after the load at {LOADER[0] + call:#x}")
        target = struct.unpack("<I", code[store + 1:store + 5])[0]
        found[target] = text.split("FrontEnd\\", 1)[1].lower()
    return found


def game_states(machine):
    """{class: [(delay, mode, overlay path or ''), ...5]} from the records."""
    paths = overlay_paths(machine)
    out = {}
    for index, name in enumerate(GAME_ORDER):
        states = []
        for state in range(5):
            entry = RECORDS + index * RECORD_SIZE + state * 0x10
            overlay = machine.r32(entry + 4)
            require(overlay == 0 or overlay in paths, f"{name} state {state}: overlay global {overlay:#x} is no file")
            states.append((machine.r32(entry + 0xC), machine.r32(entry + 8), paths.get(overlay, "")))
        out[name] = states
    return out


def d2d_states():
    """{class: [(delay, mode, overlay), ...5]} from kClassAnims, in the screen's order."""
    text = HEADER.read_text()
    body = text.split("kClassAnims[7][kClassAnimStates] = {", 1)[1].split("};", 1)[0]
    rows = re.findall(r"\{ \{.*\} \},", body)
    require(len(rows) == 7, f"{len(rows)} class rows in {HEADER.name}")
    out = {}
    for name, row in zip(SCREEN_ORDER, rows):
        entries = re.findall(r'\{ (\d+), (\d+), (?:R"\((.*?)\)"|"")', row)
        require(len(entries) == 5, f"{name}: {len(entries)} states")
        out[name] = [(int(delay), int(mode), path.lower()) for delay, mode, path in entries]
    return out


def main():
    """Print game.exe's class states and diff them with d2d's."""
    argparse.ArgumentParser(description=__doc__).parse_args()
    exe = Path(emu.data_path()) / "bin" / "game.exe"
    require(hashlib.sha256(exe.read_bytes()).hexdigest() == GAME_SHA256, "requires stock game.exe 1.14d (1.14.3.71)")
    machine = emu.Emu(str(exe))
    game = game_states(machine)
    ours = d2d_states()
    differ = 0
    for name in SCREEN_ORDER:
        print(name, " ".join(f"{delay}/{mode}/{path or '-'}" for delay, mode, path in game[name]))
        if game[name] != ours[name]:
            differ += 1
            print(f"  d2d: {' '.join(f'{delay}/{mode}/{path or chr(45)}' for delay, mode, path in ours[name])}")
    print(f"{len(SCREEN_ORDER)} classes, {differ} differ")
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())
