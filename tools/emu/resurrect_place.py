# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005fd470 (TgtPlaceCheck) and FUN_005ccb10 (Resurrect / Resurrect2 srvdofunc 97) oracle against Game.exe.

    uv run python resurrect_place.py              # run oracle cases
    uv run python resurrect_place.py --dump       # emit tests/resurrect_place_cases.inc

Covers the two corpse-spot gates for monster Resurrect / Resurrect2:
- Think gate FUN_005fd470 (0x5fd4b3..0x5fd506, Skills +8 bit 0 TgtPlaceCheck):
  requires a non-null target with unit flag 0x02 set, then tests FUN_0064d910
  with the target's collision pattern and hardcoded mask 0x3c01.
- Cast gate FUN_005ccb10 (0x5ccb10..0x5ccc71, srvdofunc 97):
  after FUN_00553540 resolves the target, sets caster flag 0x40 (once per
  sequence) regardless of later failure, checks FUN_0063ea40 (dead),
  FUN_0063a320 (not corpse-used / hidden), non-null room, and re-tests
  FUN_0064d910 with the target's collision pattern and mask 0x3c01 (type 1
  monster) before calling FUN_005cc960 to raise the corpse.
"""
import random
import sys
from pathlib import Path

import emu

FUNC_USABLE = 0x5FD470
FUNC_RESURRECT_DO = 0x5CCB10
ADDR_DATA_TABLES_PTR = 0x744304
SKILL_STRIDE = 0x23C
SKILL_COUNT = 260
SKILL_RESURRECT = 228
SRVDO_RESURRECT = 97

# Blocker layouts evaluated in both FUN_0064d910 and C++ tests:
# 0: clear
# 1: terrain wall 0x0400 at (tx, ty)
# 2: terrain wall 0x0400 at (tx + 1, ty)          (plus + box only; clears pattern 0)
# 3: terrain wall 0x0400 at (tx + 1, ty + 1)      (3x3 box only; clears pattern 0 & 1)
# 4: regular unit 0x1000 at (tx, ty)
# 5: owned/merc unit 0x2000 at (tx, ty)           (catches missing 0x3c01 mask on 0x1804 flying corpse)
# 6: owned/merc unit 0x2000 at (tx + 1, ty + 1)   (3x3 box only; clears pattern 0 & 1)
# 7: self corpse at (tx, ty)                      (must not self-block)
BLOCKER_CLEAR = 0
BLOCKER_TERRAIN_CENTER = 1
BLOCKER_TERRAIN_EAST = 2
BLOCKER_TERRAIN_CORNER = 3
BLOCKER_UNIT_1000 = 4
BLOCKER_UNIT_2000 = 5
BLOCKER_UNIT_2000_CORNER = 6
BLOCKER_SELF = 7


def open_emu():
    """Open Game.exe under emu.data_path(), supporting either bin/game.exe or Game.exe."""
    root = Path(emu.data_path())
    for rel in ("bin/game.exe", "Game.exe"):
        candidate = root / rel
        if candidate.is_file():
            return emu.Emu(str(candidate))
    return emu.Emu()


def spot_blocked_by_kind(pattern, mask, blocker_kind):
    """Evaluate collision against mask (0x3c01 for monster corpses) and pattern (0 subtile, 1 plus, 2 box)."""
    if blocker_kind in (BLOCKER_CLEAR, BLOCKER_SELF):
        return 0
    if blocker_kind == BLOCKER_TERRAIN_CENTER:
        return int(bool(mask & 0x0400))
    if blocker_kind == BLOCKER_TERRAIN_EAST:
        return int(pattern >= 1 and bool(mask & 0x0400))
    if blocker_kind == BLOCKER_TERRAIN_CORNER:
        return int(pattern == 2 and bool(mask & 0x0400))
    if blocker_kind == BLOCKER_UNIT_1000:
        return int(bool(mask & 0x1000))
    if blocker_kind == BLOCKER_UNIT_2000:
        return int(bool(mask & 0x2000))
    if blocker_kind == BLOCKER_UNIT_2000_CORNER:
        return int(pattern == 2 and bool(mask & 0x2000))
    raise ValueError(f"unknown blocker_kind {blocker_kind}")


def expected_case(row):
    kind, has_target, dead, used_or_hide, in_room, pattern, blocker_kind = row
    blocked = spot_blocked_by_kind(pattern, 0x3C01, blocker_kind)
    if kind == "tgt":
        want_ok = int(bool(has_target and dead and not blocked))
        return want_ok, 0
    if kind == "srvdo":
        want_once = int(bool(has_target))
        want_ok = int(bool(has_target and dead and not used_or_hide and in_room and not blocked))
        return want_ok, want_once
    raise ValueError(f"unknown kind {kind}")


def build_edge_cases():
    cases = []
    # FUN_005fd470 (TgtPlaceCheck) edge cases
    for pat in (0, 1, 2):
        for blk in range(8):
            cases.append(("tgt", 1, 1, 0, 1, pat, blk))
    cases.append(("tgt", 0, 1, 0, 1, 1, BLOCKER_CLEAR))      # no target
    cases.append(("tgt", 1, 0, 0, 1, 1, BLOCKER_CLEAR))      # target missing flag 0x02

    # FUN_005ccb10 (Resurrect / Resurrect2 srvdofunc 97) edge cases
    for pat in (0, 1, 2):
        for blk in range(8):
            cases.append(("srvdo", 1, 1, 0, 1, pat, blk))
    cases.append(("srvdo", 0, 1, 0, 1, 1, BLOCKER_CLEAR))    # no target -> seq_once remains 0
    cases.append(("srvdo", 1, 0, 0, 1, 1, BLOCKER_CLEAR))    # target alive -> seq_once = 1, raise = 0
    cases.append(("srvdo", 1, 1, 1, 1, 1, BLOCKER_CLEAR))    # corpse used/hidden -> seq_once = 1, raise = 0
    cases.append(("srvdo", 1, 1, 0, 0, 1, BLOCKER_CLEAR))    # no room -> seq_once = 1, raise = 0
    return cases


def build_random_cases(count=440, seed=20261213):
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        kind = rng.choice(("tgt", "srvdo"))
        has_target = int(rng.random() < 0.85)
        dead = int(rng.random() < 0.8)
        used_or_hide = int(rng.random() < 0.25) if kind == "srvdo" else 0
        in_room = int(rng.random() < 0.85) if kind == "srvdo" else 1
        pattern = rng.choice((0, 1, 2))
        blocker_kind = rng.randrange(8)
        cases.append((kind, has_target, dead, used_or_hide, in_room, pattern, blocker_kind))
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

    res_row = e.view("skill", skills + SKILL_RESURRECT * SKILL_STRIDE)
    res_row.flags = 0x01  # Skills +8 bit 0: TgtPlaceCheck
    res_row.srvdo = SRVDO_RESURRECT

    caster = e.alloc(0x200)
    target = e.alloc(0x200)
    caster_path = e.alloc(0x80)
    caster_view = e.view("unit", caster)
    target_view = e.view("unit", target)
    caster_view.type = 1
    caster_view.path = caster_path
    target_view.type = 1
    target_room = e.alloc(0x80)

    cur = {
        "has_target": 1,
        "dead": 1,
        "used_or_hide": 0,
        "in_room": 1,
        "pattern": 1,
        "blocker_kind": BLOCKER_CLEAR,
        "tx": 25,
        "ty": 25,
        "collide_calls": 0,
        "raise_calls": 0,
    }

    def resolve_target(em):
        assert em.arg(0) == game and em.arg(1) == caster
        return target if cur["has_target"] else 0

    def is_dead(em):
        assert em.arg(0) == target
        return 1 if cur["dead"] else 0

    def is_used_or_hide(em):
        assert em.arg(0) == target
        return 1 if cur["used_or_hide"] else 0

    def unit_room(em):
        if em.arg(0) == target and cur["in_room"]:
            return target_room
        return 0

    def get_x(em):
        u = em.mu.reg_read(emu.UC_X86_REG_ECX)
        assert u == target
        return cur["tx"]

    def get_y(em):
        u = em.mu.reg_read(emu.UC_X86_REG_ECX)
        assert u == target
        return cur["ty"]

    def unit_pattern(em):
        assert em.arg(0) == target
        return cur["pattern"]

    def check_collide(em):
        room, qx, qy, pattern, mask = (em.arg(i) for i in range(5))
        assert room == target_room, f"unexpected room {room:#x}"
        assert (qx, qy) == (cur["tx"], cur["ty"]), f"unexpected coords {(qx, qy)}"
        assert pattern == cur["pattern"], f"unexpected pattern {pattern} != {cur['pattern']}"
        assert mask == 0x3C01, f"expected mask 0x3c01, got {mask:#x}"
        cur["collide_calls"] += 1
        return spot_blocked_by_kind(pattern, mask, cur["blocker_kind"])

    def path_set_target(em):
        assert em.arg(0) == caster_path and em.arg(1) == target
        return 0

    def raise_corpse(em):
        assert em.mu.reg_read(emu.UC_X86_REG_ECX) == game
        assert em.mu.reg_read(emu.UC_X86_REG_EDX) == target
        cur["raise_calls"] += 1
        return 1

    e.hook(0x553540, resolve_target, 2)
    e.hook(0x63EA40, is_dead, 1)
    e.hook(0x63A320, is_used_or_hide, 1)
    e.hook(0x620BB0, unit_room, 1)
    e.hook(0x45ADF0, get_x, 0)
    e.hook(0x45AE20, get_y, 0)
    e.hook(0x649180, unit_pattern, 1)
    e.hook(0x64D910, check_collide, 5)
    e.hook(0x648B90, path_set_target, 2)
    e.hook(0x5CC960, raise_corpse, 0)
    e.hook(0x5FD7B0, lambda _em: 1, 0)
    e.hook(0x5A7E60, lambda _em: 0, 3)
    e.hook(0x5A7C20, lambda _em: 0, 3)
    e.hook(0x621E40, lambda _em: 0, 3)

    all_cases = build_edge_cases() + build_random_cases()
    mismatches = 0
    for row in all_cases:
        kind, has_target, dead, used_or_hide, in_room, pattern, blocker_kind = row
        cur.update({
            "has_target": has_target,
            "dead": dead,
            "used_or_hide": used_or_hide,
            "in_room": in_room,
            "pattern": pattern,
            "blocker_kind": blocker_kind,
            "collide_calls": 0,
            "raise_calls": 0,
        })
        caster_view.flags = 0
        target_view.flags = 2 if dead else 0
        want_ok, want_once = expected_case(row)
        if kind == "tgt":
            tgt_ptr = target if has_target else 0
            got_ok = e.call(FUNC_USABLE, SKILL_RESURRECT, tgt_ptr, cur["tx"], cur["ty"], ecx=game, edx=caster)
            got_once = 0
            expect_collide = int(bool(has_target and dead))
            assert cur["collide_calls"] == expect_collide, (
                f"tgt collide_calls {cur['collide_calls']} != {expect_collide} on {row}"
            )
        else:
            got_ok = e.call(FUNC_RESURRECT_DO, SKILL_RESURRECT, 1, ecx=game, edx=caster)
            got_once = int(bool(caster_view.flags & 0x40))
            assert cur["raise_calls"] == want_ok, (
                f"srvdo raise_calls {cur['raise_calls']} != {want_ok} on {row}"
            )
            expect_collide = int(bool(has_target and dead and not used_or_hide and in_room))
            assert cur["collide_calls"] == expect_collide, (
                f"srvdo collide_calls {cur['collide_calls']} != {expect_collide} on {row}"
            )

        if (got_ok, got_once) != (want_ok, want_once):
            mismatches += 1
            print(f"MISMATCH {row}: got={(got_ok, got_once)} want={(want_ok, want_once)}", file=sys.stderr)
        if dump:
            print(f'"{kind} {has_target} {dead} {used_or_hide} {in_room} {pattern} {blocker_kind} {want_ok} {want_once}",')

    if mismatches:
        sys.exit(1)
    if not dump:
        print(f"ok: {len(all_cases)} FUN_005fd470 / FUN_005ccb10 cases, 0 differ")


if __name__ == "__main__":
    main()
