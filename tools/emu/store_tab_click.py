# SPDX-License-Identifier: GPL-3.0-or-later
"""A left press on the store's tabs: game.exe 1.14d's FUN_00491d20 with the page
scan FUN_00487a10 run for real at 800x600 over the vendor's stock, against a model.

Run: cd tools/emu && uv run python store_tab_click.py --exe /path/to/game.exe --mutation-check
     (--count 400 --out ../../tests/store_tab_click_cases.inc writes tests/test_store_clicks.cpp's cases)

# gaps-runs: FUN_00487a10

FUN_00491d20 runs with nothing on the cursor, the press on the tab strip or a few
pixels off it.
Hooked: the belt and close button tests (0), the vendor, its items' list and
their page (FUN_00628250), the sound (FUN_004b9a00), logged.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LEFT, TOP, SWITCH = 80, 60, 6
STRIP = (LEFT, TOP + 1, LEFT + 319, TOP + 31)      # its first and last column and row
MUTATIONS = ("empty_tab_opens", "empty_tab_sounds", "no_sound", "same_tab_sounds", "edge_at_80", "off_the_strip")


def model(case, bug=None):
    """(open tab, sounds): a tab with stock, not the open one, opens with Sounds.txt 6."""
    (tab, pages, x, y) = case
    if not (STRIP[0] <= x <= STRIP[2] and STRIP[1] <= y <= STRIP[3]) and bug != "off_the_strip":
        return tab, []
    want = min(3, (x - LEFT) // 80 if bug == "edge_at_80" else max(0, (x - LEFT - 1) // 80))
    if want == tab:
        return tab, [SWITCH] if bug == "same_tab_sounds" else []
    if want not in pages:
        return (want if bug == "empty_tab_opens" else tab), [SWITCH] if bug == "empty_tab_sounds" else []
    return want, [] if bug == "no_sound" else [SWITCH]


class Rig:
    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe))
        self.vendor, self.message = machine.alloc(0x100), machine.alloc(0x40)
        machine.w32(self.vendor + 0x60, 1)

        def stack(index):
            return machine.r32(machine.mu.reg_read(UC_X86_REG_ESP) + 4 + 4 * index)

        def sound(_):
            self.sounds.append(machine.mu.reg_read(UC_X86_REG_ECX))
            return 1

        for address, answer, count in (
                (0x498dc0, lambda _: 0, 0), (0x486e10, lambda _: 0, 0), (0x4680a0, lambda _: 0, 0),
                (0x4b3230, lambda _: 1, 0), (0x463990, lambda _: self.vendor, 0), (0x4b9a00, sound, 3),
                (0x63b2c0, lambda _: 1 if self.stock else 0, 1), (0x63dfd0, lambda _: stack(0), 1),
                (0x628250, lambda _: self.stock[stack(0) - 1], 1),
                (0x63dfa0, lambda _: stack(0) + 1 if stack(0) < len(self.stock) else 0, 1),
                (0x420290, lambda _: 0, 1), (0x4912a0, lambda _: 0, 1)):
            machine.hook(address, answer, count)

    def call(self, address, argument):
        self.machine.call(address, argument, limit=50000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return")

    def run(self, case):
        (tab, self.stock, x, y) = case
        machine, self.sounds = self.machine, []
        for address, value in ((0x71146c, 800), (0x711470, 600), (0x7a2858, LEFT), (0x7a285c, -TOP),
                               (0x722158, 4), (0x7bcbf0, 1), (0x7bcc08, 0)):
            machine.w32(address, value & 0xffffffff)
        for address in (0x7bcbb0, 0x7bcbb4):                # no stock or buttons under the press: off the strip nothing takes it
            machine.w32(address, 0xffffffff)
        machine.mu.mem_write(0x7bcc05, b"\3")
        self.call(0x487a10, tab)
        if machine.mu.mem_read(0x7bcc04, 1)[0] != tab:
            raise SystemExit("the opening tab isn't the case's")
        machine.mu.mem_write(self.message, bytes(0x40))
        machine.mu.mem_write(self.message + 0xc, x.to_bytes(2, "little") + y.to_bytes(2, "little"))
        self.call(0x491d20, self.message)
        return machine.mu.mem_read(0x7bcc04, 1)[0], self.sounds


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig, rng, cases = Rig(exe), random.Random(args.seed), []
    for _ in range(args.count):
        filled = rng.sample(range(4), rng.randint(1, 4))
        stock = tuple(filled + [rng.choice(filled) for _ in range(rng.randrange(6))])
        cases.append((rng.choice(filled), stock, rng.choice((rng.randrange(76, 404), rng.choice((79, 80, 160, 161, 240, 241, 320, 321, 399, 400)))),
                      rng.choice((rng.randrange(61, 92), rng.randrange(58, 95), rng.choice((60, 61, 91, 92))))))
    runs = [rig.run(case) for case in cases]

    def difference(bug=None):
        return next((f"open {case[0]}, stock pages {sorted(set(case[1]))}, press x {case[2]}: game.exe {got}, model {model(case, bug)}"
                     for case, got in zip(cases, runs, strict=True) if got != model(case, bug)), None)

    if found := difference():
        raise SystemExit(f"FAIL {found}")
    empty = sum(got != model(case, "empty_tab_opens") for case, got in zip(cases, runs, strict=True))
    print(f"ok: {len(runs)} presses, {empty} on an empty tab")
    if args.out:
        rows = [f"// tools/emu/store_tab_click.py --seed {args.seed} --count {args.count} --out: a press on the store's tabs at 800x600",
                "// the open tab, the tabs with stock (bits), x, y, the open tab after, its sounds (Sounds.txt, 0 none)"]
        rows += [f"{{{case[0]}, {sum(1 << page for page in set(case[1]))}, {case[2]}, {case[3]}, {got[0]}, {sum(got[1])}}},"
                 for case, got in zip(cases, runs, strict=True)]
        args.out.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    if args.mutation_check:
        for bug in MUTATIONS:
            if not (caught := difference(bug)):
                raise SystemExit(f"FAIL mutation {bug} not caught")
            print(f"caught {bug}: {caught}")


if __name__ == "__main__":
    main()
