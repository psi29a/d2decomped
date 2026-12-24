# SPDX-License-Identifier: GPL-3.0-or-later
"""Which hand's stat list a blow is built with (FUN_00535d10, put back by FUN_00535e20; game.exe 1.14d).

    uv run python kick_lists.py check

# gaps-runs: FUN_00535d10 FUN_00535e20 FUN_00535bc0

Every class, weapsel 0..4, one weapon or two, a kick's call (EDX 1) or another's (0). Real: the two functions and the
hand picker FUN_00535bc0. FUN_00627910 (a unit, an item, on) is logged as the lists' state.
"""
import argparse
import itertools

import emu

WIELDED, OTHER = 1, 2


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("mode", choices=("check",))
    parser.add_argument("--exe")
    e = emu.Emu(parser.parse_args().exe)
    unit, row, items = e.alloc(0x200), e.alloc(0x240), {WIELDED: e.alloc(0x100), OTHER: e.alloc(0x100)}
    names = {address: hand for hand, address in items.items()} | {0: 0}
    e.w32(unit + 0x60, 1)
    case = {}
    lists = {}
    hand = lambda which: items[which] if which in case["hands"] else 0
    e.hook(0x63BEF0, lambda _: hand(WIELDED), 1)
    e.hook(0x63BF90, lambda _: hand(OTHER), 1)
    e.hook(0x625820, lambda _: 1, 2)
    e.hook(0x627910, lambda _: lists.__setitem__(names[e.arg(1)], e.arg(2)) or 0, 3)
    e.hook(0x63C9B0, lambda _: e.w32(e.arg(1), hand(WIELDED)), 4)
    e.hook(0x620250, lambda _: 1, 1)
    e.hook(0x644140, lambda _: row, 0)
    e.hook(0x63C050, lambda _: hand(WIELDED if e.arg(1) == 5 else OTHER), 2)
    e.hook(0x629BB0, lambda _: int(e.arg(0) != 0), 2)
    e.hook(0x62A4E0, lambda _: 1, 1)
    e.hook(0x6446A0, lambda _: 0, 1)
    for cls, weapsel, hands, kick in itertools.product((3, 4, 6), (0, 1, 3, 4), ((WIELDED,), (WIELDED, OTHER)), (0, 1)):
        case.update(hands=hands)
        lists.clear(); lists.update({which: 1 if which == WIELDED else 0 for which in hands})
        e.w32(unit + 4, cls); e.w32(unit + 0x38, 0)
        e.mu.mem_write(row + 0x168, bytes([weapsel]))
        e.call(0x535D10, ecx=unit, edx=kick)
        during = dict(lists)
        e.call(0x535E20, ecx=unit, edx=kick)
        dual = cls in (4, 6)
        if kick and not dual: want = {which: 0 for which in hands}
        elif not dual: want = {which: 1 if which == WIELDED else 0 for which in hands}
        elif weapsel == 1 and OTHER in hands: want = {WIELDED: 0, OTHER: 1}
        else: want = {which: 1 if which == WIELDED else 0 for which in hands}
        if weapsel == 4 or not kick:
            print(f"class {cls} weapsel {weapsel} hands {len(hands)} edx {kick}: wielded {during.get(1)} other {during.get(2)}, after {lists}", "" if during == want else f"MODEL {want}")
            if during != want: raise SystemExit("the model is wrong")


if __name__ == "__main__":
    main()
