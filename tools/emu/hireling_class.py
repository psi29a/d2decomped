# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0063ee90 (hireling class predicate) against Game.exe 1.14d.

    uv run python hireling_class.py              # run oracle cases
    uv run python hireling_class.py --dump       # emit tests/hireling_class_cases.inc

Runs real Game.exe FUN_0063ee90 completely unhooked across all five hireling
classes (0x10f, 0x152, 0x167, 0x230, 0x231), boundary neighbors, non-monster
unit types, and null unit pointers.
"""
import random
import sys
from pathlib import Path

import emu

FUNC_HIRELING_KIND = 0x63EE90
HIRELING_CLASSES = {
    0x10F: 1,   # roguehire
    0x152: 2,   # act2hire
    0x167: 3,   # act3hire
    0x230: 4,   # act5hire1
    0x231: 4,   # act5hire2
}


def open_emu():
    """Open Game.exe under emu.data_path(), supporting bin/game.exe or Game.exe."""
    root = Path(emu.data_path())
    for rel in ("bin/game.exe", "Game.exe"):
        candidate = root / rel
        if candidate.is_file():
            return emu.Emu(str(candidate))
    return emu.Emu()


def expected_case(row):
    valid_ptr, unit_type, unit_cls = row
    if not valid_ptr or unit_type != 1:
        return (0, 0)
    kind = HIRELING_CLASSES.get(unit_cls & 0xFFFFFFFF, 0)
    return (kind, 1 if kind != 0 else 0)


def build_cases():
    cases = [
        (0, 1, 0x10F),
        (0, 1, 0x230),
        (1, 0, 0x10F),
        (1, 2, 0x230),
        (1, 3, 0x231),
        (1, 1, 0),
        (1, 1, -1),
    ]
    for cls_id in (
        0x10E, 0x10F, 0x110,
        0x151, 0x152, 0x153,
        0x166, 0x167, 0x168,
        0x22E, 0x22F, 0x230, 0x231, 0x232, 0x233,
    ):
        cases.append((1, 1, cls_id))

    rng = random.Random(20261213)
    hire_pool = (0x10F, 0x152, 0x167, 0x230, 0x231, 0x22F, 0x232, 10, 560, 561)
    for _ in range(96):
        cases.append((
            1 if rng.random() < 0.92 else 0,
            1 if rng.random() < 0.85 else rng.choice((0, 2, 3, 4)),
            rng.choice(hire_pool) if rng.random() < 0.65 else rng.randint(0, 650),
        ))
    return cases


class Harness:
    def __init__(self, machine):
        self.e = machine
        self.unit = machine.alloc(0x40)

    def run_case(self, row):
        valid_ptr, unit_type, unit_cls = row
        e = self.e
        e.mu.mem_write(self.unit, b"\x00" * 0x40)
        if valid_ptr:
            e.w32(self.unit + 0x00, unit_type)
            e.w32(self.unit + 0x04, unit_cls & 0xFFFFFFFF)
        kind = e.call(FUNC_HIRELING_KIND, self.unit if valid_ptr else 0) & 0xFFFFFFFF
        return (kind, 1 if kind != 0 else 0)


def main():
    dump = "--dump" in sys.argv
    e = open_emu()
    harness = Harness(e)
    cases = build_cases()
    diffs = 0
    inc_lines = []
    for i, row in enumerate(cases):
        got = harness.run_case(row)
        want = expected_case(row)
        if got != want:
            diffs += 1
            print(f"DIFFER case {i}: row={row} got={got} want={want}", file=sys.stderr)
        vals = ", ".join(str(x) for x in (*row, *got))
        inc_lines.append(f"    {{{vals}}},")

    if dump:
        out = Path(__file__).resolve().parents[2] / "tests" / "hireling_class_cases.inc"
        out.write_text("\n".join(inc_lines) + "\n")
        print(f"wrote {len(cases)} cases to {out} ({diffs} differ)")
    else:
        print(f"{len(cases)} cases checked against Game.exe FUN_0063ee90, {diffs} differ")
    sys.exit(1 if diffs else 0)


if __name__ == "__main__":
    main()
