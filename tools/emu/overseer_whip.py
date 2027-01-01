# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005d1f70 (OverseerWhip, srvdo 131) -> FUN_005d1e10, FUN_006510c0, FUN_0054da60 oracle against Game.exe.

    uv run python overseer_whip.py              # run oracle cases
    uv run python overseer_whip.py --dump       # emit tests/overseer_whip_cases.inc

Runs real Game.exe FUN_005d1f70, FUN_005d1e10, FUN_006510c0 (TransLvl), FUN_0054da60
(NextInClass chain walk), and FUN_0045c390 (seed roll) unhooked.
"""
# gaps-runs: 0x5d1f70 0x5d1e10 0x6510c0 0x54da60 0x45c390
import random
import struct
import sys
from pathlib import Path

import emu

FUNC_WHIP = 0x5D1F70
ADDR_DATA_TABLES_PTR = 0x744304
ADDR_MONSTATS_PTR = 0x96C6A8
ADDR_MONSTATS_COUNT = 0x96C6B0
SKILL_STRIDE = 0x23C
MONSTATS_STRIDE = 0x1A8
SKILL_COUNT = 140
MONSTATS_COUNT = 32
SKILL_WHIP = 131
CALC_CHANCE = 10
CALC_AURALEN = 11

# Action codes observed from Game.exe:
# 0: none (missing/dead target)
# 1: bloodlust (FUN_005d1d70)
# 2: morph (FUN_005d1e10)
ACT_NONE = 0
ACT_BLOODLUST = 1
ACT_MORPH = 2

BASE_MINION = 0x1C5
BASE_OTHER = 0x10

# Synthetic MonStats layout:
# 1..8: minion1..8 (BaseId=0x1c5, TransLvl=0..7)
# 9: non-minion (BaseId=0x10, TransLvl=2)
# 10..17: suicideminion1..8 (BaseId=10, NextInClass 10->11->...->17->-1)
# 20..21: short suicide chain (BaseId=20, NextInClass 20->21->-1)
MINION_ROWS = range(1, 9)
OTHER_ROW = 9
SUICIDE_BASE = 10
SHORT_SUICIDE_BASE = 20


def open_emu():
    """Open Game.exe under emu.data_path(), supporting either bin/game.exe or Game.exe."""
    root = Path(emu.data_path())
    for rel in ("bin/game.exe", "Game.exe"):
        candidate = root / rel
        if candidate.is_file():
            return emu.Emu(str(candidate))
    return emu.Emu()


def s32(val):
    return val - (1 << 32) if val >> 31 else val


def next_in_class_step(base_row, steps):
    if base_row == SUICIDE_BASE:
        return SUICIDE_BASE + steps if 0 <= steps < 8 else -1
    if base_row == SHORT_SUICIDE_BASE:
        return SHORT_SUICIDE_BASE + steps if 0 <= steps < 2 else -1
    return -1


def d2_roll_fast(seed_low, seed_high, bound=100):
    prod = seed_low * 0x6AC690C5 + seed_high
    new_low = prod & 0xFFFFFFFF
    new_high = (prod >> 32) & 0xFFFFFFFF
    return new_low % bound, new_low, new_high


def expected_case(row):
    has_target, alive, target_cls, summon_base, chance, lusted, sumumod, seed_low, seed_high = row
    if not has_target or not alive:
        return 0, ACT_NONE, -1, -1, 0, seed_low, seed_high
    is_minion = 1 <= target_cls <= 8
    if is_minion:
        roll, new_low, new_high = d2_roll_fast(seed_low, seed_high, 100)
        if roll >= chance and not lusted:
            trans = target_cls - 1
            morph_cls = next_in_class_step(summon_base, trans)
            want_umod = sumumod if 0 < sumumod < 0x2B else 0
            return 1, ACT_MORPH, morph_cls, 15, want_umod, new_low, new_high
        return 1, ACT_BLOODLUST, -1, -1, 0, new_low, new_high
    return 1, ACT_BLOODLUST, -1, -1, 0, seed_low, seed_high


def build_edge_cases():
    cases = [
        (0, 1, 1, SUICIDE_BASE, 65, 0, 33, 12345, 666),                 # no target
        (1, 0, 1, SUICIDE_BASE, 65, 0, 33, 12345, 666),                 # dead target
        (1, 1, OTHER_ROW, SUICIDE_BASE, 0, 0, 33, 12345, 666),          # non-minion -> bloodlust, seed untouched
        (1, 1, 1, SUICIDE_BASE, 100, 0, 33, 12345, 666),                # chance 100 -> always bloodlust, seed rolled
        (1, 1, 3, SUICIDE_BASE, 0, 1, 33, 12345, 666),                  # already lusted -> bloodlust, seed rolled
        (1, 1, 5, SUICIDE_BASE, 0, 0, 0, 12345, 666),                   # sumumod 0 -> no umod
        (1, 1, 5, SUICIDE_BASE, 0, 0, 43, 12345, 666),                  # sumumod 0x2b -> no umod
        (1, 1, 4, SHORT_SUICIDE_BASE, 0, 0, 33, 12345, 666),            # NextInClass chain ends early -> -1, NO bloodlust
    ]
    for minion_cls in MINION_ROWS:
        cases.append((1, 1, minion_cls, SUICIDE_BASE, 0, 0, 33, 0x5EED + minion_cls, 666))
    return cases


def build_random_cases(count=200, seed=20261213):
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        has_target = int(rng.random() < 0.9)
        alive = int(rng.random() < 0.9)
        target_cls = rng.choice(list(MINION_ROWS) * 2 + [OTHER_ROW])
        summon_base = rng.choice((SUICIDE_BASE, SUICIDE_BASE, SHORT_SUICIDE_BASE))
        chance = rng.choice((0, 35, 65, 90, 100))
        lusted = int(rng.random() < 0.25)
        sumumod = rng.choice((0, 33, 33, 43))
        seed_low = rng.randint(1, 0x7FFFFFFF)
        cases.append((has_target, alive, target_cls, summon_base, chance, lusted, sumumod, seed_low, 666))
    return cases


def main():
    dump = "--dump" in sys.argv
    e = open_emu()
    game = e.alloc(0x100)
    tables = e.alloc(0x1000)
    monstats = e.alloc(MONSTATS_COUNT * MONSTATS_STRIDE)
    skills = e.alloc(SKILL_COUNT * SKILL_STRIDE)

    tables_view = e.view("data_tables", tables)
    tables_view.monstats = monstats
    tables_view.spawn_class_count = MONSTATS_COUNT
    tables_view.skills = skills
    tables_view.skill_count = SKILL_COUNT
    tables_view.state_count = 64
    e.w32(ADDR_DATA_TABLES_PTR, tables)
    e.w32(ADDR_MONSTATS_PTR, monstats)
    e.w32(ADDR_MONSTATS_COUNT, MONSTATS_COUNT)

    def set_mon(row_idx, base_id, next_id, trans_lvl):
        base_addr = monstats + row_idx * MONSTATS_STRIDE
        e.mu.mem_write(base_addr + 0x02, struct.pack("<HH", base_id & 0xFFFF, next_id & 0xFFFF))
        e.mu.mem_write(base_addr + 0x4B, struct.pack("<B", trans_lvl & 0xFF))

    for idx in MINION_ROWS:
        set_mon(idx, BASE_MINION, -1, idx - 1)
    set_mon(OTHER_ROW, BASE_OTHER, -1, 2)
    for step in range(8):
        nxt = SUICIDE_BASE + step + 1 if step < 7 else -1
        set_mon(SUICIDE_BASE + step, SUICIDE_BASE, nxt, 0)
    set_mon(SHORT_SUICIDE_BASE, SHORT_SUICIDE_BASE, SHORT_SUICIDE_BASE + 1, 0)
    set_mon(SHORT_SUICIDE_BASE + 1, SHORT_SUICIDE_BASE, -1, 0)

    whip_addr = skills + SKILL_WHIP * SKILL_STRIDE
    whip_row = e.view("skill", whip_addr)
    whip_row.auratargetstate = 10
    whip_row.auralencalc = CALC_AURALEN
    whip_row.calc1 = CALC_CHANCE

    caster = e.alloc(0x200)
    target = e.alloc(0x200)
    caster_view = e.view("unit", caster)
    target_view = e.view("unit", target)
    caster_view.type = 1
    caster_view.id = 1
    target_view.type = 1
    target_view.id = 2

    cur = {
        "has_target": 1,
        "alive": 1,
        "target_cls": 1,
        "summon_base": SUICIDE_BASE,
        "chance": 65,
        "lusted": 0,
        "action": ACT_NONE,
        "morph_cls": -1,
        "toggled": -1,
        "added_umod": 0,
    }

    def resolve_target(em):
        assert em.arg(0) == game and em.arg(1) == caster
        return target if cur["has_target"] else 0

    def is_dead(em):
        u = em.mu.reg_read(emu.UC_X86_REG_ECX)
        assert u == target
        return 0 if cur["alive"] else 1

    def get_base_id(em):
        u = em.mu.reg_read(emu.UC_X86_REG_ECX)
        if u == target:
            return BASE_MINION if 1 <= cur["target_cls"] <= 8 else BASE_OTHER
        return u  # FUN_00463860 -> returns cls, FUN_00463900 forwards BaseId

    def eval_calc(em):
        unit, calc_id, skill_id, lvl = (em.arg(i) for i in range(4))
        assert unit == caster and skill_id == SKILL_WHIP and lvl == 1
        if calc_id == CALC_CHANCE:
            return cur["chance"]
        if calc_id == CALC_AURALEN:
            return 100
        raise AssertionError(f"unexpected calc_id {calc_id}")

    def has_state(em):
        u, state_id = em.arg(0), em.arg(1)
        assert u == target and state_id == 10
        return cur["lusted"]

    def do_bloodlust(em):
        assert em.mu.reg_read(emu.UC_X86_REG_ECX) == target
        assert em.arg(0) == caster
        assert cur["action"] == ACT_NONE
        cur["action"] = ACT_BLOODLUST
        return 1

    def spawn_resolve(em):
        assert em.arg(0) == SKILL_WHIP
        return cur["summon_base"]

    def morph_unit(em):
        assert em.mu.reg_read(emu.UC_X86_REG_ECX) == game
        assert em.mu.reg_read(emu.UC_X86_REG_EDX) == target
        assert cur["action"] == ACT_NONE
        cur["action"] = ACT_MORPH
        cur["morph_cls"] = s32(em.arg(0))
        return 1

    def toggle_ai(em):
        assert em.mu.reg_read(emu.UC_X86_REG_ECX) == game
        assert em.mu.reg_read(emu.UC_X86_REG_EDX) == target
        cur["toggled"] = em.arg(1)
        return 1

    def add_umod(em):
        assert em.mu.reg_read(emu.UC_X86_REG_ECX) == game
        assert em.mu.reg_read(emu.UC_X86_REG_EDX) == target
        cur["added_umod"] = em.arg(0)
        return 1

    e.hook(0x553540, resolve_target, 2)
    e.hook(0x5541B0, is_dead, 0)
    e.hook(0x463860, get_base_id, 0)
    e.hook(0x463900, get_base_id, 0)
    e.hook(0x646CA0, eval_calc, 4)
    e.hook(0x639DF0, has_state, 2)
    e.hook(0x5D1D70, do_bloodlust, 1)
    e.hook(0x56E620, spawn_resolve, 5)
    e.hook(0x574370, morph_unit, 2)
    e.hook(0x5B0E00, toggle_ai, 2)
    e.hook(0x5A7E60, lambda _em: 0, 3)
    e.hook(0x5A7C20, lambda _em: 0, 3)
    e.hook(0x639DB0, lambda _em: 0, 3)
    e.hook(0x6251F0, lambda _em: 0, 5)
    e.hook(0x5A4850, add_umod, 2)

    all_cases = build_edge_cases() + build_random_cases()
    mismatches = 0
    for row in all_cases:
        has_target, alive, target_cls, summon_base, chance, lusted, sumumod, seed_low, seed_high = row
        cur.update({
            "has_target": has_target,
            "alive": alive,
            "target_cls": target_cls,
            "summon_base": summon_base,
            "chance": chance,
            "lusted": lusted,
            "action": ACT_NONE,
            "morph_cls": -1,
            "toggled": -1,
            "added_umod": 0,
        })
        e.mu.mem_write(whip_addr + 0xE4, struct.pack("<H", sumumod & 0xFFFF))
        caster_view.seed_low = seed_low
        caster_view.seed_high = seed_high
        target_view["class"] = target_cls

        got_ret = e.call(FUNC_WHIP, SKILL_WHIP, 1, ecx=game, edx=caster)
        got = (
            got_ret,
            cur["action"],
            cur["morph_cls"],
            cur["toggled"],
            cur["added_umod"],
            caster_view.seed_low,
            caster_view.seed_high,
        )
        want = expected_case(row)
        if got != want:
            mismatches += 1
            print(f"MISMATCH {row}: got={got} want={want}", file=sys.stderr)
        if dump:
            w_ret, w_act, w_cls, w_tog, w_umod, w_sl, w_sh = want
            print(
                f'"{has_target} {alive} {target_cls} {summon_base} {chance} {lusted} {sumumod} '
                f'{seed_low} {seed_high} {w_ret} {w_act} {w_cls} {w_tog} {w_umod} {w_sl} {w_sh}",'
            )

    if mismatches:
        sys.exit(1)
    if not dump:
        print(f"ok: {len(all_cases)} FUN_005d1f70 / FUN_005d1e10 OverseerWhip cases, 0 differ")


if __name__ == "__main__":
    main()
