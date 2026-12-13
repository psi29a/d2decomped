# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_005fd350 (spawn nest laying-spot clearance) against Game.exe 1.14d.

    uv run python objgroups_nest.py              # run oracle cases
    uv run python objgroups_nest.py --dump       # emit tests/objgroups_nest_cases.inc

Runs real Game.exe FUN_005fd350 unhooked (with FUN_00463740 room holder and
FUN_0064d9b0 shape collision mocked) across all five BaseId nest classes
(0xce, 0xe4, 0x12a, 0x14e, 0x210), variant classes sharing BaseId 0x210,
neighbors 0x20f/0x211, and skip_vilemother flag 0 vs 1 (FUN_005b2a00).
"""
import random
import sys
from pathlib import Path

import emu

FUNC_NEST_CLEAR = 0x5FD350
ADDR_DATA_TABLES_PTR = 0x744304

MONSTATS_STRIDE = 0x1A8
MONSTATS_COUNT = 600

BASE_NEST_A = 0xCE      # 206 -> (0, 3), 0x3c01
BASE_NEST_B = 0xE4      # 228 -> (0, 2), 0x3c01
BASE_VILE = 0x12A       # 298 -> (2, 2), 0x3c01 unless skip_vile != 0
BASE_NEST_C = 0x14E     # 334 -> (-2, -2), 0x1c0
BASE_EVILHUT = 0x210    # 528 -> (2, 4), 0x3c01
BASE_PLAIN = 0x20F      # 527 -> no nest offset check

CLS_VAR_EVILHUT = 540   # BaseId=0x210, cls != BaseId (tests BaseId vs cls)
CLS_OTHER_211 = 0x211   # 529, BaseId=0x211 (tests shifted bin != LoD row)

OFFSETS = {
    BASE_NEST_A: (0, 3, 0x3C01),
    BASE_NEST_B: (0, 2, 0x3C01),
    BASE_VILE: (0, 0, 0x3C01),
    BASE_NEST_C: (-2, -2, 0x1C0),
    BASE_EVILHUT: (2, 4, 0x3C01),
}


def open_emu():
    """Open Game.exe under emu.data_path(), supporting bin/game.exe or Game.exe."""
    root = Path(emu.data_path())
    for rel in ("bin/game.exe", "Game.exe"):
        candidate = root / rel
        if candidate.is_file():
            return emu.Emu(str(candidate))
    return emu.Emu()


def base_of(unit_cls):
    return BASE_EVILHUT if unit_cls == CLS_VAR_EVILHUT else unit_cls


def expected_case(row):
    unit_cls, skip_vile, x, y, room_ok, blocked_mask = row
    spec = OFFSETS.get(base_of(unit_cls))
    if spec is None:
        return (1, 0, 0, 0)
    if base_of(unit_cls) == BASE_VILE and skip_vile:
        return (1, 0, 0, 0)
    dx, dy, mask = spec
    tx, ty = x + dx, y + dy
    if not room_ok:
        return (0, tx, ty, 0)
    if blocked_mask & mask:
        return (0, tx, ty, mask)
    return (1, tx, ty, mask)


def build_cases():
    cases = [
        (BASE_NEST_A, 1, 20, 20, 1, 0),
        (BASE_NEST_A, 1, 20, 20, 1, 0x3C01),
        (BASE_NEST_B, 1, 20, 20, 1, 0x0400),
        (BASE_VILE, 0, 20, 20, 1, 0x0400),
        (BASE_VILE, 1, 20, 20, 1, 0x0400),
        (BASE_NEST_C, 1, 20, 20, 1, 0x01C0),
        (BASE_NEST_C, 1, 20, 20, 1, 0x3000),   # 0x3000 does not overlap 0x01c0
        (BASE_EVILHUT, 1, 20, 20, 1, 0),
        (BASE_EVILHUT, 1, 20, 20, 1, 0x0400),
        (BASE_EVILHUT, 1, 20, 20, 0, 0),
        (CLS_VAR_EVILHUT, 1, 20, 20, 1, 0x0400),
        (CLS_VAR_EVILHUT, 1, 20, 20, 1, 0),
        (BASE_PLAIN, 1, 20, 20, 1, 0x3C01),
        (CLS_OTHER_211, 1, 20, 20, 1, 0x3C01),
    ]
    rng = random.Random(20261213)
    classes = (BASE_NEST_A, BASE_NEST_B, BASE_VILE, BASE_NEST_C, BASE_EVILHUT, CLS_VAR_EVILHUT, BASE_PLAIN, CLS_OTHER_211)
    masks = (0, 0x0001, 0x0040, 0x0100, 0x01C0, 0x0400, 0x3000, 0x3C01)
    for _ in range(90):
        cases.append((
            rng.choice(classes),
            rng.randint(0, 1),
            rng.randint(10, 40),
            rng.randint(10, 40),
            1 if rng.random() < 0.85 else 0,
            rng.choice(masks),
        ))
    return cases


class Harness:
    def __init__(self, machine):
        self.e = machine
        self.tables = machine.alloc(0xC00)
        self.monstats = machine.alloc(MONSTATS_COUNT * MONSTATS_STRIDE)
        self.room = machine.alloc(0x80)
        self.holder_room = machine.alloc(0x80)

        machine.w32(ADDR_DATA_TABLES_PTR, self.tables)
        machine.w32(self.tables + 0xA78, self.monstats)
        machine.w32(self.tables + 0xA80, MONSTATS_COUNT)

        for r in range(MONSTATS_COUNT):
            machine.mu.mem_write(self.monstats + r * MONSTATS_STRIDE + 0x02, r.to_bytes(2, "little"))
        machine.mu.mem_write(
            self.monstats + CLS_VAR_EVILHUT * MONSTATS_STRIDE + 0x02,
            BASE_EVILHUT.to_bytes(2, "little"),
        )

        self.state = {"room_ok": 1, "blocked_mask": 0, "check_x": 0, "check_y": 0, "check_mask": 0}

        def room_holder(cur):
            self.state["check_x"] = cur.mu.reg_read(emu.UC_X86_REG_EDX)
            self.state["check_y"] = cur.arg(0)
            return self.holder_room if self.state["room_ok"] else 0

        def check_shape(cur):
            self.state["check_x"] = cur.arg(1)
            self.state["check_y"] = cur.arg(2)
            mask = cur.arg(4)
            self.state["check_mask"] = mask
            return self.state["blocked_mask"] & mask

        machine.hook(0x463740, room_holder, 1)
        machine.hook(0x64D9B0, check_shape, 5)

    def run_case(self, row):
        unit_cls, skip_vile, x, y, room_ok, blocked_mask = row
        self.state.update(room_ok=room_ok, blocked_mask=blocked_mask, check_x=0, check_y=0, check_mask=0)
        ok = self.e.call(FUNC_NEST_CLEAR, x, y, skip_vile, ecx=unit_cls, edx=self.room) & 0xFFFFFFFF
        return (1 if ok else 0, self.state["check_x"], self.state["check_y"], self.state["check_mask"])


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
        out = Path(__file__).resolve().parents[2] / "tests" / "objgroups_nest_cases.inc"
        out.write_text("\n".join(inc_lines) + "\n")
        print(f"wrote {len(cases)} cases to {out} ({diffs} differ)")
    else:
        print(f"{len(cases)} cases checked against Game.exe FUN_005fd350, {diffs} differ")
    sys.exit(1 if diffs else 0)


if __name__ == "__main__":
    main()
