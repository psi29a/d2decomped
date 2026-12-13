# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_005b11f0 (Teleportation MonUMod 26) against Game.exe.

    uv run python teleport_mod.py              # run oracle cases
    uv run python teleport_mod.py --dump       # emit tests/teleport_mod_cases.inc

Runs real Game.exe FUN_005b11f0, FUN_005541b0 (dead check), FUN_005dd220 (mod 26
AI flag 0x20), FUN_00463860 (BaseId), FUN_00457490 (MonStats isMelee flag 1),
FUN_00621f20 (whole-HP %), and FUN_0045c390 (unit seed roll) unhooked.
"""
import random
import sys
from pathlib import Path

import emu

FUNC_TELEPORT_MOD = 0x5B11F0
ADDR_DATA_TABLES_PTR = 0x744304

MONSTATS_STRIDE = 0x1A8
MONSTATS_COUNT = 640

# BaseId classes with hardcoded melee override in FUN_005b11f0 (0x5b1294..0x5b12ab)
BASE_BIGHEAD = 0x0A
BASE_COUNCIL = 0x159
BASE_BAALHIGHPRIEST = 0x22D
BASE_RANGED_OTHER = 0x120

CLS_DIRECT_BIGHEAD = 0x0A
CLS_DIRECT_COUNCIL = 0x159
CLS_DIRECT_BAALPRIEST = 0x22D
CLS_VAR_BAALPRIEST = 560   # BaseId=0x22D, cls != BaseId (tests BaseId vs cls)
CLS_RANGED_NONMELEE = 561  # BaseId=0x120, isMelee=0
CLS_FLAG_MELEE = 562       # BaseId=0x120, isMelee=1


def open_emu():
    """Open Game.exe under emu.data_path(), supporting either bin/game.exe or Game.exe."""
    root = Path(emu.data_path())
    for rel in ("bin/game.exe", "Game.exe"):
        candidate = root / rel
        if candidate.is_file():
            return emu.Emu(str(candidate))
    return emu.Emu()


def d2_roll_fast(seed_low, seed_high, bound=100):
    prod = seed_low * 0x6AC690C5 + seed_high
    new_low = prod & 0xFFFFFFFF
    new_high = (prod >> 32) & 0xFFFFFFFF
    return new_low % bound, new_low, new_high


def expected_case(row):
    (
        alive, has_mod26, unit_cls, dist, cur_hp_pts, max_hp_pts,
        spot_ok, room_ok, is_town, no_heal, level, seed_low, seed_high,
    ) = row
    sl, sh = seed_low, seed_high
    if not alive or not has_mod26:
        return (0, cur_hp_pts << 8, sl, sh)

    r1, sl, sh = d2_roll_fast(sl, sh, 100)
    if r1 >= 40:
        return (0, cur_hp_pts << 8, sl, sh)

    melee = unit_cls in (
        CLS_DIRECT_BIGHEAD, CLS_DIRECT_COUNCIL, CLS_DIRECT_BAALPRIEST,
        CLS_VAR_BAALPRIEST, CLS_FLAG_MELEE,
    )
    pct = (cur_hp_pts * 100) // max_hp_pts if max_hp_pts != 0 else 0
    low = pct < 30
    if not low and (melee or dist >= 10):
        return (0, cur_hp_pts << 8, sl, sh)

    r2, sl, sh = d2_roll_fast(sl, sh, 100)
    if r2 >= 15:
        return (0, cur_hp_pts << 8, sl, sh)

    if not spot_ok or not room_ok or is_town:
        return (0, cur_hp_pts << 8, sl, sh)

    cur_fine = cur_hp_pts << 8
    max_fine = max_hp_pts << 8
    if low:
        r3, sl, sh = d2_roll_fast(sl, sh, 100)
        if r3 < 25 and not no_heal:
            add_fine = level << 8
            if cur_fine + add_fine > max_fine:
                add_fine = max_fine - cur_fine
            cur_fine += add_fine

    return (1, cur_fine, sl, sh)


def find_seed_giving(want_r1=None, want_r2=None, want_r3=None):
    for s in range(1, 50000):
        r1, sl1, sh1 = d2_roll_fast(s, 666, 100)
        if want_r1 is not None and not want_r1(r1):
            continue
        r2, sl2, sh2 = d2_roll_fast(sl1, sh1, 100)
        if want_r2 is not None and not want_r2(r2):
            continue
        r3, _, _ = d2_roll_fast(sl2, sh2, 100)
        if want_r3 is not None and not want_r3(r3):
            continue
        return s, 666
    raise RuntimeError("seed search failed")


def build_edge_cases():
    s_fail40 = find_seed_giving(want_r1=lambda r: r >= 40)
    s_pass40_fail15 = find_seed_giving(want_r1=lambda r: r < 40, want_r2=lambda r: r >= 15)
    s_heal = find_seed_giving(want_r1=lambda r: r < 40, want_r2=lambda r: r < 15, want_r3=lambda r: r < 25)
    s_noheal = find_seed_giving(want_r1=lambda r: r < 40, want_r2=lambda r: r < 15, want_r3=lambda r: r >= 25)

    return [
        # Dead / missing mod26 / first roll >= 40
        (0, 1, CLS_RANGED_NONMELEE, 5, 10, 100, 1, 1, 0, 0, 50, *s_heal),
        (1, 0, CLS_RANGED_NONMELEE, 5, 10, 100, 1, 1, 0, 0, 50, *s_heal),
        (1, 1, CLS_RANGED_NONMELEE, 5, 10, 100, 1, 1, 0, 0, 50, *s_fail40),
        # Hardcoded melee overrides (0xa, 0x159, 0x22d, and variant BaseId=0x22d) at >= 30% HP, close range
        (1, 1, CLS_DIRECT_BIGHEAD, 5, 50, 100, 1, 1, 0, 0, 50, *s_heal),
        (1, 1, CLS_DIRECT_COUNCIL, 5, 50, 100, 1, 1, 0, 0, 50, *s_heal),
        (1, 1, CLS_DIRECT_BAALPRIEST, 5, 50, 100, 1, 1, 0, 0, 50, *s_heal),
        (1, 1, CLS_VAR_BAALPRIEST, 5, 50, 100, 1, 1, 0, 0, 50, *s_heal),
        (1, 1, CLS_FLAG_MELEE, 5, 50, 100, 1, 1, 0, 0, 50, *s_heal),
        # Ranged non-melee at >= 30% HP: dist 9 teleports, dist 10 does not
        (1, 1, CLS_RANGED_NONMELEE, 9, 30, 100, 1, 1, 0, 0, 50, *s_heal),
        (1, 1, CLS_RANGED_NONMELEE, 10, 30, 100, 1, 1, 0, 0, 50, *s_heal),
        # Low HP (< 30%) overrides melee & distance >= 10, triggers heal < 25 unless state 0x34 (no_heal)
        (1, 1, CLS_VAR_BAALPRIEST, 25, 29, 100, 1, 1, 0, 0, 50, *s_heal),
        (1, 1, CLS_VAR_BAALPRIEST, 25, 29, 100, 1, 1, 0, 1, 50, *s_heal),
        (1, 1, CLS_VAR_BAALPRIEST, 25, 29, 100, 1, 1, 0, 0, 50, *s_noheal),
        (1, 1, CLS_VAR_BAALPRIEST, 25, 29, 100, 1, 1, 0, 0, 90, *s_heal),  # capped at max_fine
        # max_hp == 0 -> FUN_00621f20 returns 0 < 30 -> low, heal delta = max_fine - cur_fine (negative clamp or 0)
        (1, 1, CLS_RANGED_NONMELEE, 25, 1, 0, 1, 1, 0, 0, 50, *s_heal),
        # Second roll >= 15
        (1, 1, CLS_RANGED_NONMELEE, 5, 10, 100, 1, 1, 0, 0, 50, *s_pass40_fail15),
        # Spot fail / room fail / town fail
        (1, 1, CLS_RANGED_NONMELEE, 5, 10, 100, 0, 1, 0, 0, 50, *s_heal),
        (1, 1, CLS_RANGED_NONMELEE, 5, 10, 100, 1, 0, 0, 0, 50, *s_heal),
        (1, 1, CLS_RANGED_NONMELEE, 5, 10, 100, 1, 1, 1, 0, 50, *s_heal),
    ]


def build_cases():
    cases = list(build_edge_cases())
    rng = random.Random(20261213)
    classes = (
        CLS_DIRECT_BIGHEAD, CLS_DIRECT_COUNCIL, CLS_DIRECT_BAALPRIEST,
        CLS_VAR_BAALPRIEST, CLS_RANGED_NONMELEE, CLS_FLAG_MELEE,
    )
    seeds = [
        find_seed_giving(want_r1=lambda r: r < 40, want_r2=lambda r: r < 15, want_r3=lambda r: r < 25),
        find_seed_giving(want_r1=lambda r: r < 40, want_r2=lambda r: r < 15, want_r3=lambda r: r >= 25),
        find_seed_giving(want_r1=lambda r: r < 40, want_r2=lambda r: r >= 15),
        find_seed_giving(want_r1=lambda r: r >= 40),
    ]
    for _ in range(180):
        max_hp = rng.choice((100, 100, 200))
        hp_pct = rng.choice((10, 29, 30, 50, 100))
        cur_hp = (max_hp * hp_pct) // 100
        sl, sh = rng.choice(seeds)
        cases.append((
            1 if rng.random() < 0.92 else 0,
            1 if rng.random() < 0.92 else 0,
            rng.choice(classes),
            rng.choice((3, 9, 10, 25)),
            cur_hp,
            max_hp,
            1 if rng.random() < 0.85 else 0,
            1 if rng.random() < 0.85 else 0,
            1 if rng.random() < 0.15 else 0,
            rng.randint(0, 1),
            rng.choice((1, 25, 85)),
            sl,
            sh,
        ))
    return cases


class Harness:
    def __init__(self, machine):
        self.e = machine
        self.game = machine.alloc(0x2000)
        self.tables = machine.alloc(0xC00)
        self.monstats = machine.alloc(MONSTATS_COUNT * MONSTATS_STRIDE)
        self.unit = machine.alloc(0x100)
        self.ai_ctrl = machine.alloc(0x40)
        self.mod_data = machine.alloc(0x40)
        self.room = machine.alloc(0x80)
        self.spot_room = machine.alloc(0x80)

        machine.w32(ADDR_DATA_TABLES_PTR, self.tables)
        machine.w32(self.tables + 0xA78, self.monstats)
        machine.w32(self.tables + 0xA80, MONSTATS_COUNT)

        for row in range(MONSTATS_COUNT):
            machine.mu.mem_write(self.monstats + row * MONSTATS_STRIDE + 0x02, row.to_bytes(2, "little"))
        machine.mu.mem_write(self.monstats + CLS_VAR_BAALPRIEST * MONSTATS_STRIDE + 0x02, BASE_BAALHIGHPRIEST.to_bytes(2, "little"))
        machine.mu.mem_write(self.monstats + CLS_RANGED_NONMELEE * MONSTATS_STRIDE + 0x02, BASE_RANGED_OTHER.to_bytes(2, "little"))
        machine.mu.mem_write(self.monstats + CLS_FLAG_MELEE * MONSTATS_STRIDE + 0x02, BASE_RANGED_OTHER.to_bytes(2, "little"))
        # isMelee is bit 1 of MonStats + 0x0c (byte mask 0x02 via FUN_00457490(cls, 1))
        machine.mu.mem_write(self.monstats + CLS_FLAG_MELEE * MONSTATS_STRIDE + 0x0C, b"\x02")

        self.state = {
            "spot_ok": 1,
            "room_ok": 1,
            "is_town": 0,
            "no_heal": 0,
            "cur_hp_fine": 0,
            "max_hp_fine": 0,
            "level": 1,
            "cast_skill": -1,
        }
        self._install_hooks()

    def _install_hooks(self):
        e = self.e
        st = self.state

        e.hook(0x620BB0, lambda cur: self.room, 1)
        e.hook(0x45ADF0, lambda cur: 20, 0)
        e.hook(0x45AE20, lambda cur: 20, 0)
        e.hook(0x61AD30, lambda cur: self.room, 3)

        def room_free_spot(cur):
            if st["spot_ok"]:
                e.w32(cur.arg(2), 77)
                e.w32(cur.arg(3), 88)
                return 1
            return 0

        e.hook(0x54DC40, room_free_spot, 5)
        e.hook(0x463740, lambda cur: self.spot_room if st["room_ok"] else 0, 1)
        e.hook(0x61AB00, lambda cur: st["is_town"], 1)
        e.hook(0x639DF0, lambda cur: st["no_heal"] if cur.arg(1) == 0x34 else 0, 2)

        def get_stat(cur):
            sid = cur.arg(1)
            if sid == 0x0C:
                return st["level"]
            if sid == 6:
                return st["cur_hp_fine"]
            return 0

        e.hook(0x625480, get_stat, 3)
        e.hook(0x625D10, lambda cur: st["max_hp_fine"], 1)

        def add_stat(cur):
            if cur.arg(1) == 6:
                delta = cur.arg(2)
                delta = delta - (1 << 32) if delta >> 31 else delta
                st["cur_hp_fine"] += delta
            return 0

        e.hook(0x6272B0, add_stat, 4)

        def do_skill(cur):
            st["cast_skill"] = cur.arg(1)
            return 1

        e.hook(0x5DEAD0, do_skill, 5)

    def run_case(self, row):
        (
            alive, has_mod26, unit_cls, dist, cur_hp_pts, max_hp_pts,
            spot_ok, room_ok, is_town, no_heal, level, seed_low, seed_high,
        ) = row
        e = self.e
        e.mu.mem_write(self.unit, b"\x00" * 0x100)
        e.mu.mem_write(self.ai_ctrl, b"\x00" * 0x40)
        e.mu.mem_write(self.mod_data, b"\x00" * 0x40)

        e.w32(self.unit + 0x00, 1)
        e.w32(self.unit + 0x04, unit_cls)
        e.w32(self.unit + 0x10, 1 if alive else 0xC)
        e.w32(self.unit + 0x20, seed_low)
        e.w32(self.unit + 0x24, seed_high)

        e.w32(self.ai_ctrl + 0x00, self.mod_data)
        e.w32(self.ai_ctrl + 0x14, dist)
        e.mu.mem_write(self.mod_data + 0x08, (0x20 if has_mod26 else 0).to_bytes(2, "little"))

        self.state["spot_ok"] = spot_ok
        self.state["room_ok"] = room_ok
        self.state["is_town"] = is_town
        self.state["no_heal"] = no_heal
        self.state["cur_hp_fine"] = cur_hp_pts << 8
        self.state["max_hp_fine"] = max_hp_pts << 8
        self.state["level"] = level
        self.state["cast_skill"] = -1

        ret = e.call(FUNC_TELEPORT_MOD, self.ai_ctrl, ecx=self.game, edx=self.unit) & 0xFFFFFFFF
        return (
            1 if (ret and self.state["cast_skill"] == 0xB8) else 0,
            self.state["cur_hp_fine"],
            e.r32(self.unit + 0x20),
            e.r32(self.unit + 0x24),
        )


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
        out = Path(__file__).resolve().parents[2] / "tests" / "teleport_mod_cases.inc"
        out.write_text("\n".join(inc_lines) + "\n")
        print(f"wrote {len(cases)} cases to {out} ({diffs} differ)")
    else:
        print(f"{len(cases)} cases checked against Game.exe FUN_005b11f0, {diffs} differ")
    sys.exit(1 if diffs else 0)


if __name__ == "__main__":
    main()
