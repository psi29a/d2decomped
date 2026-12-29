# SPDX-License-Identifier: GPL-3.0-or-later
"""A right press with a store open: game.exe 1.14d's FUN_00491ad0 with FUN_004917c0,
FUN_004888c0 and FUN_00487be0 run for real, against a model.

Run: cd tools/emu && uv run python store_right_click.py --exe /path/to/game.exe --mutation-check
     (--count 400 --out ../../tests/store_right_click_cases.inc writes tests/test_store_clicks.cpp's cases)

# gaps-runs: FUN_00491ad0 FUN_004917c0 FUN_00487be0

Panel mode 0x7bcbf0: 1 the plain store, 2 Buy, 3 Sell, 4 Repair toggled on. Given:
the press, what's in hand, the hovered item and whether the buy (FUN_004b3870) and
the use (FUN_00487740) work. The rectangles are made up; their edges are both in.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
PLAIN, BUY, SELL, REPAIR = 1, 2, 3, 4
MIDDLE, RIGHT, TOP, BOTTOM = 400, 720, 60, 492         # vendor half .. MIDDLE, inventory half to RIGHT
STOCK, BAG = (95, 384, 124, 413), (415, 704, 315, 430) # x, x, y, y
SPOTS = {"stock": (200, 200), "stock edge": (95, 413), "vendor": (90, 450), "bag": (500, 350), "bag edge": (704, 430),
         "worn": (500, 200), "world": (760, 520)}
MUTATIONS = ("mode_stays", "sell_buys", "vendor_side_ignored", "bag_keeps_mode", "use_keeps_mode", "buy_ends_mode", "world_keeps_mode")


def model(case, bug=None):
    """(mode after, bought, used)."""
    (mode, spot, hand, hovered, buys, uses) = case
    spot = spot.split()[0]
    bought = used = False
    if spot == "bag":                                  # the use is asked with an item in hand too: FUN_00487740 refuses it
        used, off = True, bug != "bag_keeps_mode" and not (uses and bug == "use_keeps_mode")
    elif hand or mode in (SELL, REPAIR):
        off = not (spot == "world" and bug == "world_keeps_mode")
        bought = bug == "sell_buys" and spot == "stock" and hovered and not hand
    elif spot == "stock" and hovered:
        bought, off = True, bug == "buy_ends_mode" and buys
    else:                                              # Buy: only the vendor's half
        off = spot in ("stock", "vendor") and bug != "vendor_side_ignored"
    return PLAIN if off and mode != PLAIN and bug != "mode_stays" else mode, bought, used


class Rig:
    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe))
        self.player, self.message = machine.alloc(0x100), machine.alloc(0x40)
        machine.w32(self.player + 0x60, 1)

        def act(slot, answer):
            def run(_):
                self.did[slot] = True
                return int(self.case[answer])
            return run

        for address, answer, count in (
                (0x44da30, lambda _: 0, 0), (0x463dd0, lambda _: self.player, 0), (0x463df0, lambda _: 0, 0),
                (0x4835b0, lambda _: 0, 0), (0x498dc0, lambda _: 0, 0), (0x63c1e0, lambda _: int(self.case[2]), 1),
                (0x4b3230, lambda _: 1, 0), (0x463990, lambda _: self.player, 0), (0x4b3870, act(0, 4), 6),
                (0x487740, act(1, 5), 2), (0x420290, lambda _: 0, 1)):
            machine.hook(address, answer, count)

    def run(self, case):
        self.case, self.did, machine = case, [False, False], self.machine
        (mode, spot, hand, hovered, *_) = case
        for address, value in ((0x7BCBF0, mode), (0x7BCBF4, int(hovered)), (0x7A6AF0, 4 if hand else 1),
                               (0x7BCAA0, MIDDLE), (0x7BCAA4, RIGHT), (0x7BCAA8, TOP), (0x7BCAAC, BOTTOM),
                               *((0x7BCB5C + 4 * i, edge) for i, edge in enumerate(STOCK)),
                               *((0x7BCB8C + 4 * i, edge) for i, edge in enumerate(BAG))):
            machine.w32(address, value)
        (x, y) = SPOTS[spot]
        machine.mu.mem_write(self.message + 0xC, x.to_bytes(2, "little") + y.to_bytes(2, "little"))
        machine.call(0x491AD0, self.message, limit=20000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("FUN_00491ad0 did not return")
        return machine.r32(0x7BCBF0), *self.did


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
    rig, rng = Rig(exe), random.Random(args.seed)
    cases = [(rng.choice((PLAIN, BUY, SELL, REPAIR)), rng.choice(list(SPOTS)), rng.random() < 0.2, rng.random() < 0.6,
              rng.random() < 0.7, rng.random() < 0.7) for _ in range(args.count)]
    runs = [rig.run(case) for case in cases]

    def difference(bug=None):
        return next((f"mode {case[0]}, {case[1]}, hand {case[2]}, hovered {case[3]}, buys {case[4]}, uses {case[5]}: "
                     f"game.exe {got}, model {model(case, bug)}" for case, got in zip(cases, runs, strict=True) if got != model(case, bug)), None)

    if found := difference():
        raise SystemExit(f"FAIL {found}")
    print(f"ok: {len(runs)} right presses, {sum(got[0] != case[0] for case, got in zip(cases, runs, strict=True))} turned Buy, Sell or Repair off")
    if args.out:
        rows = [f"// tools/emu/store_right_click.py --seed {args.seed} --count {args.count} --out: a right press with a store open",
                "// mode (1 plain, 2 Buy, 3 Sell, 4 Repair), place (0 stock, 1 vendor, 2 bag, 3 worn, 4 world), in hand, an item hovered, mode after, buys"]
        places = ("stock", "vendor", "bag", "worn", "world")
        rows += [f"{{{case[0]}, {places.index(case[1].split()[0])}, {int(case[2])}, {int(case[3])}, {got[0]}, {int(got[1])}}},"
                 for case, got in sorted({(case[:4], got[:2]) for case, got in zip(cases, runs, strict=True)})]
        args.out.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    if args.mutation_check:
        for bug in MUTATIONS:
            if not (caught := difference(bug)):
                raise SystemExit(f"FAIL mutation {bug} not caught")
            print(f"caught {bug}: {caught}")


if __name__ == "__main__":
    main()
