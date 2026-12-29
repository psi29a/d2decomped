# SPDX-License-Identifier: GPL-3.0-or-later
"""A left press on the store's four buttons: game.exe 1.14d's FUN_00491d20 with the
buttons FUN_00487ed0 lays out for the vendor run for real at 800x600, against a model.

Run: cd tools/emu && uv run python store_button_press.py --exe /path/to/game.exe --mutation-check
     (--out ../../tests/store_button_press_cases.inc writes tests/test_store_clicks.cpp's cases)

# gaps-runs: FUN_00487ed0

Every vendor, plain and gambling, each button's art, and none or one button held down
(Buy, Sell or Repair toggled on). Hooked: the vendor, the player, the belt and close button
tests (0), what's in hand (nothing), the cursor and the sound (FUN_004b9a00), logged.
"""
import argparse
import hashlib
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
VENDORS = (0x93, 0x94, 0x9a, 0xb1, 0xb2, 0xca, 0xfc, 0xfd, 0xff, 0x101, 0x195, 0x1ff, 0x200, 0x201)
REPAIRERS = (0x9a, 0xb2, 0xfd, 0x101, 0x1ff)
BUTTON_X, LEFT, PASS = (116, 169, 221, 273), 80, 1          # Sounds.txt cursor_pass
MUTATIONS = ("silent", "empty_slot_sounds", "held_is_silent", "repair_all_silent")


def model(case, bug=None):
    """The sound: every button that is one makes it, pressed on or off; the empty slot none."""
    (vendor, gamble, button, held) = case
    repairer = vendor in REPAIRERS and not gamble
    live = button != 2 or repairer or bug == "empty_slot_sounds"
    if bug == "silent" or (bug == "held_is_silent" and button == held) or (bug == "repair_all_silent" and repairer and button == 3):
        return []
    return [PASS] if live else []


class Rig:
    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe))
        self.unit, self.message = machine.alloc(0x100), machine.alloc(0x40)
        machine.w32(self.unit + 0x60, 1)

        def sound(_):
            self.sounds.append(machine.mu.reg_read(UC_X86_REG_ECX))
            return 1

        for address, answer, count in (
                (0x4b3500, lambda _: int(self.gamble), 0), (0x4b3230, lambda _: 1, 0), (0x463990, lambda _: self.unit, 0),
                (0x463dd0, lambda _: self.unit, 0), (0x63c1e0, lambda _: 0, 1), (0x468070, lambda _: 0, 0),
                (0x498dc0, lambda _: 0, 0), (0x486e10, lambda _: 0, 0), (0x4680a0, lambda _: 0, 0),
                (0x4b9a00, sound, 3), (0x420290, lambda _: 0, 1)):
            machine.hook(address, answer, count)

    def call(self, address, *arguments):
        self.machine.call(address, *arguments, limit=50000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return")

    def run(self, case):
        (vendor, self.gamble, button, held) = case
        machine, self.sounds = self.machine, []
        x, y = LEFT + BUTTON_X[button] + 15, 460
        machine.w32(self.unit + 4, vendor)
        for address, value in ((0x71146c, 800), (0x711470, 600), (0x7a2858, LEFT), (0x7a285c, -60), (0x7bcbf0, 1),
                               (0x7bcbb0, 80), (0x7bcbb4, 400), (0x7bcbb8, 60), (0x7bcbbc, 492), (0x7bca4c, x), (0x7bcbd8, y)):
            machine.w32(address, value & 0xffffffff)
        self.call(0x487ed0)
        if held is not None:
            machine.w32(0x7bc9e4 + 0x14 * held, 1)
        machine.mu.mem_write(self.message, bytes(0x40))
        machine.mu.mem_write(self.message + 0xc, x.to_bytes(2, "little") + y.to_bytes(2, "little"))
        self.call(0x491d20, self.message)
        return self.sounds


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(exe)
    cases = [(vendor, gamble, button, held) for vendor in VENDORS for gamble in (False, True) for button in range(4) for held in (None, 0, 1, 2)]
    runs = [rig.run(case) for case in cases]

    def difference(bug=None):
        return next((f"vendor {case[0]:#x}, gamble {case[1]}, button {case[2]}, held {case[3]}: game.exe {got}, model {model(case, bug)}"
                     for case, got in zip(cases, runs, strict=True) if got != model(case, bug)), None)

    if found := difference():
        raise SystemExit(f"FAIL {found}")
    print(f"ok: {len(runs)} presses, {sum(map(bool, runs))} with cursor_pass")
    if args.out:
        rows = ["// tools/emu/store_button_press.py --out: a press on a store's button",
                "// the vendor's class, the button from the left, its sound (Sounds.txt, 0 none)"]
        rows += [f"{{{case[0]}, {case[2]}, {sum(got)}}}," for case, got in zip(cases, runs, strict=True) if not case[1] and case[3] is None]
        args.out.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    if args.mutation_check:
        for bug in MUTATIONS:
            if not (caught := difference(bug)):
                raise SystemExit(f"FAIL mutation {bug} not caught")
            print(f"caught {bug}: {caught}")


if __name__ == "__main__":
    main()
