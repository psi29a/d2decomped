# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005cb300 (MagottDown, srvdo 86) and FUN_005cc840 (Bestow / ZakarumHeal, srvdo 96) oracle against Game.exe.

    uv run python monster_heals.py              # run oracle cases
    uv run python monster_heals.py --dump       # emit tests/monster_heals_cases.inc

Runs real Game.exe FUN_005cb300, FUN_005cc840, FUN_00483360 (MulDiv), and FUN_0045c3e0 (seed) unhooked.
Hooks only stat accessors (FUN_00625480, FUN_00625d10, FUN_00627260), calc evaluation (FUN_00646ca0),
MagottDown's sequence-frame check (FUN_00621810), and unit target lookup (FUN_00553540).
"""
# gaps-runs: 0045c3e0, 00483360, 005cb300, 005cc840
import random
import sys
from pathlib import Path

import emu

FUNC_MAGOTTDOWN = 0x5CB300
FUNC_BESTOW = 0x5CC840
ADDR_DATA_TABLES_PTR = 0x744304
SKILL_STRIDE = 0x23C
SKILL_COUNT = 120
SKILL_MAGOTTDOWN = 86
SKILL_BESTOW = 96
CALC_MAGOTT_1 = 10
CALC_BESTOW_1 = 20
CALC_BESTOW_2 = 21


def open_emu():
    """Open Game.exe under emu.data_path(), supporting either bin/game.exe or Game.exe."""
    root = Path(emu.data_path())
    for rel in ("bin/game.exe", "Game.exe"):
        candidate = root / rel
        if candidate.is_file():
            return emu.Emu(str(candidate))
    return emu.Emu()


def mul_div(value, times, over):
    """Exact mirror of FUN_00483360 (Game.exe MulDiv, 256ths life arithmetic)."""
    if over == 0:
        return 0
    if value <= 0x100000:
        if times <= 0x10000:
            prod = (value * times) & 0xFFFFFFFF
            if prod & 0x80000000:
                prod -= 1 << 32
            return int(prod / over)
        if over <= (times >> 4):
            return int(times / over) * value
    elif over <= (value >> 4):
        return int(value / over) * times
    return int((value * times) / over)


def d2_roll(seed_low, seed_high, bound):
    """Exact mirror of FUN_0045c3e0."""
    if bound <= 0:
        return 0, seed_low, seed_high
    prod = seed_low * 0x6AC690C5 + seed_high
    new_low = prod & 0xFFFFFFFF
    new_high = (prod >> 32) & 0xFFFFFFFF
    return new_low % bound, new_low, new_high


def expected_case(row):
    kind, has_target, cur_fine, max_fine, calc1, calc2, seed_low, seed_high = row
    if kind == "maggot":
        if calc1 <= 0:
            return cur_fine, 1, seed_low, seed_high
        add = mul_div(cur_fine, calc1, 100)
        new_fine = min(cur_fine + add, max_fine)
        return new_fine, 1, seed_low, seed_high
    if kind == "bestow":
        if not has_target:
            return cur_fine, 0, seed_low, seed_high
        high = min(max(calc2, 0), 100)
        low = min(max(calc1, 0), high)
        roll, new_low, new_high = d2_roll(seed_low, seed_high, high - low)
        pct = roll + low
        add = mul_div(max_fine, pct, 100)
        summed = cur_fine + add
        low_clamped = summed if summed > 1 else 1
        new_fine = max_fine if low_clamped >= max_fine else low_clamped
        return new_fine, 1, new_low, new_high
    raise ValueError(f"unknown kind {kind}")


def build_edge_cases():
    cases = [
        # MagottDown: wounded (current vs max differs!), calc1 <= 0, fractional 256ths, cap, > 0x100000
        ("maggot", 0, 2560, 10240, 25, 0, 123, 666),
        ("maggot", 0, 257, 10240, 25, 0, 123, 666),
        ("maggot", 0, 9000, 10240, 25, 0, 123, 666),
        ("maggot", 0, 2560, 10240, 0, 0, 123, 666),
        ("maggot", 0, 2560, 10240, -10, 0, 123, 666),
        ("maggot", 0, 0x100001, 0x200000, 33, 0, 123, 666),
        ("maggot", 0, 0x123457, 0x200000, 15, 0, 123, 666),
        # Bestow: missing target (no seq_once, seed untouched!), calc bounds, high == low, fractional, > 0x100000
        ("bestow", 0, 2560, 10240, 20, 50, 0x5EED, 666),
        ("bestow", 1, 2560, 10240, 20, 50, 0x5EED, 666),
        ("bestow", 1, 257, 513, 30, 30, 0x5EED, 666),
        ("bestow", 1, 2560, 10240, -5, 150, 0x12345, 666),
        ("bestow", 1, 2560, 10240, 60, 40, 0x99999, 666),
        ("bestow", 1, 9000, 10240, 50, 50, 7, 666),
        ("bestow", 1, 0x100001, 0x180005, 10, 40, 0xCAFE, 666),
        ("bestow", 1, 100, 256, 0, 0, 42, 666),
    ]
    return cases


def build_random_cases(count=220, seed=20261213):
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        kind = rng.choice(("maggot", "bestow"))
        has_target = int(rng.random() < 0.85) if kind == "bestow" else 0
        if rng.random() < 0.2:
            max_fine = rng.randint(0x100001, 0x200000)
        else:
            max_fine = rng.randint(256, 40000)
        cur_fine = rng.randint(1, max_fine)
        calc1 = rng.randint(-10, 110)
        calc2 = rng.randint(-10, 120)
        seed_low = rng.randint(1, 0x7FFFFFFF)
        seed_high = 666
        cases.append((kind, has_target, cur_fine, max_fine, calc1, calc2, seed_low, seed_high))
    return cases


def main():
    dump = "--dump" in sys.argv
    e = open_emu()
    game = e.alloc(0x100)
    tables = e.alloc(0x1000)
    skills = e.alloc(SKILL_COUNT * SKILL_STRIDE)
    tables_view = e.view("data_tables", tables)
    tables_view.skills = skills
    tables_view.skill_count = SKILL_COUNT
    e.w32(ADDR_DATA_TABLES_PTR, tables)

    maggot_row = e.view("skill", skills + SKILL_MAGOTTDOWN * SKILL_STRIDE)
    maggot_row.srvdo = 86
    maggot_row.calc1 = CALC_MAGOTT_1

    bestow_row = e.view("skill", skills + SKILL_BESTOW * SKILL_STRIDE)
    bestow_row.srvdo = 96
    bestow_row.calc1 = CALC_BESTOW_1
    bestow_row.calc2 = CALC_BESTOW_2

    caster = e.alloc(0x200)
    target = e.alloc(0x200)
    caster_view = e.view("unit", caster)
    target_view = e.view("unit", target)
    caster_view.type = 1
    target_view.type = 1

    cur = {
        "kind": "maggot",
        "has_target": 0,
        "cur_fine": 0,
        "max_fine": 0,
        "calc1": 0,
        "calc2": 0,
        "expect_unit": caster,
        "wrote_life": None,
    }

    def frame_query(em):
        unit, out_frame, out_total = (em.arg(i) for i in range(3))
        assert unit == caster
        e.w32(out_frame, 1)
        e.w32(out_total, 2)
        return 0

    def resolve_target(em):
        assert em.arg(0) == game and em.arg(1) == caster
        return target if cur["has_target"] else 0

    def eval_calc(em):
        unit, calc_id, skill_id, lvl = (em.arg(i) for i in range(4))
        assert unit == caster and lvl == 1
        if calc_id == CALC_MAGOTT_1 or calc_id == CALC_BESTOW_1:
            assert skill_id in (SKILL_MAGOTTDOWN, SKILL_BESTOW)
            return cur["calc1"]
        if calc_id == CALC_BESTOW_2:
            assert skill_id == SKILL_BESTOW
            return cur["calc2"]
        raise AssertionError(f"unexpected calc_id {calc_id}")

    def read_stat(em):
        unit, stat_id, layer = (em.arg(i) for i in range(3))
        assert unit == cur["expect_unit"] and stat_id == 6 and layer == 0
        return cur["cur_fine"]

    def read_max_life(em):
        unit = em.arg(0)
        assert unit == cur["expect_unit"]
        return cur["max_fine"]

    def write_stat(em):
        unit, stat_id, value, layer = (em.arg(i) for i in range(4))
        assert unit == cur["expect_unit"] and stat_id == 6 and layer == 0
        cur["wrote_life"] = value
        return 0

    e.hook(0x621810, frame_query, 3)
    e.hook(0x553540, resolve_target, 2)
    e.hook(0x646CA0, eval_calc, 4)
    e.hook(0x625480, read_stat, 3)
    e.hook(0x625D10, read_max_life, 1)
    e.hook(0x627260, write_stat, 4)

    all_cases = build_edge_cases() + build_random_cases()
    mismatches = 0
    for row in all_cases:
        kind, has_target, cur_fine, max_fine, calc1, calc2, seed_low, seed_high = row
        cur.update({
            "kind": kind,
            "has_target": has_target,
            "cur_fine": cur_fine,
            "max_fine": max_fine,
            "calc1": calc1,
            "calc2": calc2,
            "expect_unit": target if kind == "bestow" else caster,
            "wrote_life": cur_fine,
        })
        caster_view.flags = 0
        caster_view.seed_low = seed_low
        caster_view.seed_high = seed_high

        func = FUNC_MAGOTTDOWN if kind == "maggot" else FUNC_BESTOW
        skill_id = SKILL_MAGOTTDOWN if kind == "maggot" else SKILL_BESTOW
        got_ret = e.call(func, skill_id, 1, ecx=game, edx=caster)
        want_ret = 1 if (kind == "maggot" or has_target) else 0
        assert got_ret == want_ret, f"return {got_ret} != {want_ret} on {row}"

        got = (cur["wrote_life"], int(bool(caster_view.flags & 0x40)), caster_view.seed_low, caster_view.seed_high)
        want = expected_case(row)
        if got != want:
            mismatches += 1
            print(f"MISMATCH {row}: got={got} want={want}", file=sys.stderr)
        if dump:
            want_life, want_once, want_sl, want_sh = want
            print(
                f'"{kind} {has_target} {cur_fine} {max_fine} {calc1} {calc2} '
                f'{seed_low} {seed_high} {want_life} {want_once} {want_sl} {want_sh}",'
            )

    if mismatches:
        sys.exit(1)
    if not dump:
        print(f"ok: {len(all_cases)} FUN_005cb300 / FUN_005cc840 cases, 0 differ")


if __name__ == "__main__":
    main()
