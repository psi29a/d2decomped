# SPDX-License-Identifier: GPL-3.0-or-later
"""S->C 0x3f's client handler (game.exe 1.14d's FUN_004c4620): when it opens the
inventory (UI flag 1), marks or frees the item (flag 4) and sets the use cursor.

Run: cd tools/emu && uv run python cursor_use_inventory.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c4620

Every packet code 0..255, skill -1 or not, inventory open or shut, item known or
not. The code list (0x727a40) is game.exe's own. Hooked and logged: the panel
test (FUN_00453a90), the panel switch (FUN_00455f20), the item lookup, its flag,
its use mark's end (FUN_004c2180), the use cursor's set and clear.
"""
import argparse
import hashlib
import itertools
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ITEM, UNIT = 0x1234, 0x5678
MUTATIONS = ("never_opens", "closes", "opens_for_any_code", "opens_when_open", "code_2_left_out",
             "no_item_no_open", "no_mark", "clear_opens")


def model(code, book, shut, known, bug=None):
    """The calls FUN_004c4620 makes: codes 0 (identify) and 2 open a shut inventory."""
    clear = not book and code == 0xff
    calls = []
    opens = code in ((0,) if bug == "code_2_left_out" else (0, 2)) and shut
    if bug == "opens_for_any_code":
        opens = shut and not clear
    if bug == "opens_when_open":
        opens = code in (0, 2)
    if bug == "never_opens" or (bug == "no_item_no_open" and not known):
        opens = False
    if bug == "clear_opens" and clear and shut:
        opens = True
    if opens:
        calls.append(("panel", 1, 1 if bug == "closes" else 0, 0))
    if clear:
        return calls + ([("flag", 4, 0), ("mark ends",)] if known else []) + [("cursor off", 0)]
    if known:
        calls += [("flag", 4, 1)] if not book and bug != "no_mark" else []
        calls.append(("cursor", UNIT, code))
    return calls


class Rig:
    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe))
        self.packet = machine.alloc(16)
        read = machine.mu.reg_read

        def stack(index):
            return machine.r32(read(UC_X86_REG_ESP) + 4 + 4 * index)

        def panel_open(_):
            if read(UC_X86_REG_ECX) != 1:
                raise SystemExit("another panel is tested")
            return int(not self.shut)

        def switch(_):
            self.calls.append(("panel", read(UC_X86_REG_ECX), read(UC_X86_REG_EDX), stack(0)))
            self.shut = False
            return 1

        def find(_):
            if (read(UC_X86_REG_ECX), read(UC_X86_REG_EDX)) != (ITEM, 4):
                raise SystemExit("another unit is looked up")
            return UNIT if self.known else 0

        def log(name, *values):
            self.calls.append((name, *(value() for value in values)))
            return 0

        def ecx():
            return read(UC_X86_REG_ECX)

        machine.hook(0x453a90, panel_open, 0)
        machine.hook(0x455f20, switch, 1)
        machine.hook(0x463990, find, 0)
        machine.hook(0x6280d0, lambda _: log("flag", lambda: stack(1), lambda: stack(2)), 3)
        machine.hook(0x4c2180, lambda _: log("mark ends"), 0)
        machine.hook(0x468010, lambda _: log("cursor", ecx, lambda: read(UC_X86_REG_EDX)), 0)
        machine.hook(0x468070, lambda _: log("cursor off", ecx), 0)

    def run(self, code, book, shut, known):
        self.calls, self.shut, self.known = [], shut, known
        skill = 0x00dc if book else 0xffff
        self.machine.mu.mem_write(self.packet, bytes((0x3f, code)) + ITEM.to_bytes(4, "little")
                                  + skill.to_bytes(2, "little"))
        self.machine.call(0x4c4620, ecx=self.packet, limit=5000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("FUN_004c4620 did not return")
        return self.calls


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(exe)
    cases = list(itertools.product(range(256), (False, True), (False, True), (False, True)))
    runs = [rig.run(*case) for case in cases]

    def difference(bug=None):
        return next((f"{case}: game.exe {got}, model {model(*case, bug)}"
                     for case, got in zip(cases, runs) if got != model(*case, bug)), None)

    if found := difference():
        raise SystemExit(f"FAIL {found}")
    print(f"ok: {len(cases)} packets, {sum(('panel', 1, 0, 0) in run for run in runs)} open the inventory")
    if args.mutation_check:
        for bug in MUTATIONS:
            if not (caught := difference(bug)):
                raise SystemExit(f"FAIL mutation {bug} not caught")
            print(f"caught {bug}: {caught}")


if __name__ == "__main__":
    main()
