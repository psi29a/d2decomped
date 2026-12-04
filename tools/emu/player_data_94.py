# SPDX-License-Identifier: GPL-3.0-or-later
"""Every access to player data +0x94 in game.exe 1.14d: a field reached through a unit's +0x14 (its data
block) in the 40 instructions after that load. Expected: only the two switch readers' writes, FUN_00623120 at
0x623190 and FUN_006231a0 at 0x623210 (stubs.md, weapon-switch.md).

Run: uv run python player_data_94.py   (from tools/emu)
"""
import re
from pathlib import Path

from capstone import CS_ARCH_X86, CS_MODE_32, Cs

import emu

EXPECTED = {(0x623190, "FUN_00623120"), (0x623210, "FUN_006231a0")}
FUNCTIONS = Path(__file__).resolve().parents[2] / "docs/research/re/game-functions.tsv"


def entries():
    starts = []
    for line in FUNCTIONS.read_text().splitlines():
        fields = line.split("\t")
        try:
            starts.append((int(fields[0], 16), fields[1]))
        except (IndexError, ValueError):
            continue
    return sorted(starts)


def main():
    machine = emu.Emu()
    disasm = Cs(CS_ARCH_X86, CS_MODE_32)
    funcs = entries()
    found = set()
    for index, (start, name) in enumerate(funcs):
        end = funcs[index + 1][0] if index + 1 < len(funcs) else start + 0x100
        if end - start > 0x8000 or start < 0x401000 or start > 0x680000:
            continue
        code = list(disasm.disasm(machine.read(start, end - start), start))
        for at, instruction in enumerate(code):
            loaded = re.match(r"(e\w\w), dword ptr \[e\w\w \+ 0x14\]", instruction.op_str)
            if instruction.mnemonic != "mov" or not loaded:
                continue
            register = loaded.group(1)
            for following in code[at + 1:at + 40]:
                if re.search(r"\[%s \+ 0x94\]" % register, following.op_str):
                    found.add((following.address, name))
                if following.mnemonic.startswith("mov") and following.op_str.startswith(register + ","):
                    break
    for address, name in sorted(found):
        print(f"{address:#x} {name}")
    if found != EXPECTED:
        raise SystemExit("MISMATCH: expected only the switch readers' writes")
    print("OK: player data +0x94 is only written (the switch readers)")


if __name__ == "__main__":
    main()
