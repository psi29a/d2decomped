# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005fd470 (monster skill usable gate) oracle against Game.exe.

    uv run python skill_usable.py              # run oracle cases
    uv run python skill_usable.py --dump       # emit tests/skill_usable_cases.inc

Covers the four non-prison skill-usable branches audited across Acts 2, 3, and 5:
- 0xb8 (MonTeleport, ZakarumPriest): near-room, non-town, dest 0x3c01, line 0xc01
- srvdofunc 77 / 78 (Leap, SandLeaper): alive caster, target present, FUN_0064e7b0
  non-town room, unshifted (2*tx - mx, 2*ty - my) dest 0x3c01, line 0xc01
- srvdofunc 67 (Charge, ClawViper): near-room, non-town, line 0xc01
- 0xcb (DesertTurret): near-room, non-town, line 0x805
"""
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

FUNC_USABLE = 0x5FD470
ADDR_DATA_TABLES_PTR = 0x744304
SKILL_STRIDE = 0x23C
SKILL_COUNT = 260
SKILL_MON_TELEPORT = 0xB8
SKILL_DESERT_TURRET = 0xCB
SKILL_CHARGE = 100
SKILL_LEAP_77 = 101
SKILL_LEAP_78 = 102
SRVDO_CHARGE = 67
SRVDO_LEAP_LOW = 77
SRVDO_LEAP_HIGH = 78

KINDS = (
    ("mon_teleport", SKILL_MON_TELEPORT, 0, 0xC01, True, False),
    ("leap77", SKILL_LEAP_77, SRVDO_LEAP_LOW, 0xC01, True, True),
    ("leap78", SKILL_LEAP_78, SRVDO_LEAP_HIGH, 0xC01, True, True),
    ("charge", SKILL_CHARGE, SRVDO_CHARGE, 0xC01, False, False),
    ("turret", SKILL_DESERT_TURRET, 0, 0x805, False, False),
)


def expected_usable(case):
    kind, caster_alive, has_target, dest_in_room, dest_in_town, dest_blocked, line_blocked = case
    is_leap = kind in ("leap77", "leap78")
    needs_spot = kind in ("mon_teleport", "leap77", "leap78")
    if is_leap and (not caster_alive or not has_target):
        return 0
    if not dest_in_room or dest_in_town:
        return 0
    if needs_spot and dest_blocked:
        return 0
    if line_blocked:
        return 0
    return 1


def build_edge_cases():
    cases = []
    # 0xb8 MonTeleport: clear, no room, town, dest blocked, line blocked
    cases.append(("mon_teleport", 1, 0, 1, 0, 0, 0, 10, 10, 18, 12, 0))
    cases.append(("mon_teleport", 1, 0, 0, 0, 0, 0, 10, 10, 18, 12, 0))
    cases.append(("mon_teleport", 1, 0, 1, 1, 0, 0, 10, 10, 18, 12, 0))
    cases.append(("mon_teleport", 1, 0, 1, 0, 1, 0, 10, 10, 18, 12, 0))
    cases.append(("mon_teleport", 1, 0, 1, 0, 0, 1, 10, 10, 18, 12, 0))
    # Leap 77 / 78: clear, dead caster, no target, no room, town, dest blocked with shifted trap, line blocked
    for name in ("leap77", "leap78"):
        cases.append((name, 1, 1, 1, 0, 0, 0, 10, 10, 12, 11, 0))
        cases.append((name, 0, 1, 1, 0, 0, 0, 10, 10, 12, 11, 0))
        cases.append((name, 1, 0, 1, 0, 0, 0, 10, 10, 12, 11, 0))
        cases.append((name, 1, 1, 0, 0, 0, 0, 10, 10, 12, 11, 0))
        cases.append((name, 1, 1, 1, 1, 0, 0, 10, 10, 12, 11, 0))
        cases.append((name, 1, 1, 1, 0, 1, 0, 10, 10, 12, 11, 1))
        cases.append((name, 1, 1, 1, 0, 0, 1, 10, 10, 12, 11, 0))
    # Charge (srvdofunc 67): clear, no room, town, line blocked
    cases.append(("charge", 1, 1, 1, 0, 0, 0, 10, 10, 20, 10, 0))
    cases.append(("charge", 1, 1, 0, 0, 0, 0, 10, 10, 20, 10, 0))
    cases.append(("charge", 1, 1, 1, 1, 0, 0, 10, 10, 20, 10, 0))
    cases.append(("charge", 1, 1, 1, 0, 0, 1, 10, 10, 20, 10, 0))
    # 0xcb DesertTurret: clear, no room, town, line blocked (mask 0x805)
    cases.append(("turret", 1, 0, 1, 0, 0, 0, 10, 10, 22, 10, 0))
    cases.append(("turret", 1, 0, 0, 0, 0, 0, 10, 10, 22, 10, 0))
    cases.append(("turret", 1, 0, 1, 1, 0, 0, 10, 10, 22, 10, 0))
    cases.append(("turret", 1, 0, 1, 0, 0, 1, 10, 10, 22, 10, 0))
    return cases


def build_random_cases(count=200, seed=20261207):
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        kind, *_ = rng.choice(KINDS)
        mx, my = rng.randint(10, 40), rng.randint(10, 40)
        tx, ty = mx + rng.randint(-6, 6), my + rng.randint(-6, 6)
        cases.append((
            kind,
            int(rng.random() < 0.9),
            int(rng.random() < 0.85),
            int(rng.random() < 0.8),
            int(rng.random() < 0.2),
            int(rng.random() < 0.45),
            int(rng.random() < 0.45),
            mx,
            my,
            tx,
            ty,
            int(kind in ("leap77", "leap78") and rng.random() < 0.35),
        ))
    return cases


def main():
    dump = "--dump" in sys.argv
    e = emu.Emu()
    game = e.alloc(0x100)
    tables = e.alloc(0x1000)
    skills = e.alloc(SKILL_COUNT * SKILL_STRIDE)
    tables_view = e.view("data_tables", tables)
    tables_view.skills = skills
    tables_view.skill_count = SKILL_COUNT
    e.w32(ADDR_DATA_TABLES_PTR, tables)
    for _, skill_id, srvdo, *_ in KINDS:
        row = e.view("skill", skills + skill_id * SKILL_STRIDE)
        row.flags = 0
        row.srvdo = srvdo

    caster = e.alloc(0x200)
    target = e.alloc(0x200)
    caster_view = e.view("unit", caster)
    target_view = e.view("unit", target)
    caster_view.type = 1
    target_view.type = 1

    caster_room = e.alloc(0x80)
    dest_room = e.alloc(0x80)
    cur = {}

    e.hook(0x620BB0, lambda em: caster_room if em.arg(0) == caster else 0, 1)
    e.hook(0x63EA40, lambda em: 0 if (em.arg(0) == caster and cur["caster_alive"]) else 1, 1)
    e.hook(0x620510, lambda _em: 2, 1)
    e.hook(0x649180, lambda _em: 1, 1)

    def get_x(em):
        u = em.mu.reg_read(UC_X86_REG_ECX)
        return cur["mx"] if u == caster else cur["tx"]

    def get_y(em):
        u = em.mu.reg_read(UC_X86_REG_ECX)
        return cur["my"] if u == caster else cur["ty"]

    e.hook(0x45ADF0, get_x, 0)
    e.hook(0x45AE20, get_y, 0)

    def s32(value):
        return value - (1 << 32) if value >> 31 else value

    def find_near_room(em):
        room = em.mu.reg_read(UC_X86_REG_ECX)
        qx = s32(em.mu.reg_read(UC_X86_REG_EDX))
        qy = s32(em.arg(0))
        assert room == caster_room, f"unexpected room {room:#x}"
        assert (qx, qy) == (cur["dest_x"], cur["dest_y"]), f"room query {(qx, qy)} != {(cur['dest_x'], cur['dest_y'])}"
        return dest_room if cur["dest_in_room"] else 0

    e.hook(0x463740, find_near_room, 1)

    def leap_find_spot(em):
        room, spot_ptr, size, mask, _flag = (em.arg(i) for i in range(5))
        assert room == caster_room, f"unexpected leap room {room:#x}"
        assert size == 2 and mask == 0x3C01, f"unexpected leap args {(size, hex(mask))}"
        if not cur["dest_in_room"]:
            return 0
        if cur["shifted_trap"]:
            # Emulate FUN_0064e7b0 nudging [ebp-8]/[ebp-4] to a free neighbor;
            # FUN_005fd470 must still check the exact unshifted coordinates.
            e.w32(spot_ptr, cur["dest_x"] + 1)
            e.w32(spot_ptr + 4, cur["dest_y"])
        return dest_room

    e.hook(0x64E7B0, leap_find_spot, 5)
    e.hook(0x61AB00, lambda em: cur["dest_in_town"] if em.arg(0) == dest_room else 0, 1)

    def check_collide(em):
        room, qx, qy, pattern, mask = (em.arg(i) for i in range(5))
        qx, qy = s32(qx), s32(qy)
        assert room == dest_room and pattern == 1 and mask == 0x3C01
        assert (qx, qy) == (cur["dest_x"], cur["dest_y"]), (
            f"collide checked {(qx, qy)} instead of exact {(cur['dest_x'], cur['dest_y'])}"
        )
        return cur["dest_blocked"]

    e.hook(0x64D910, check_collide, 5)

    def check_sight(em):
        x0, y0, x1, y1, room, mask = (em.arg(i) for i in range(6))
        x0, y0, x1, y1 = s32(x0), s32(y0), s32(x1), s32(y1)
        assert room == dest_room
        assert mask == cur["expect_mask"], f"mask {mask:#x} != {cur['expect_mask']:#x}"
        assert (x0, y0, x1, y1) == (cur["mx"], cur["my"], cur["dest_x"], cur["dest_y"]), (
            f"sight {(x0, y0, x1, y1)} != {(cur['mx'], cur['my'], cur['dest_x'], cur['dest_y'])}"
        )
        return int(not cur["line_blocked"])

    e.hook(0x645910, check_sight, 6)

    kind_map = {name: (skill_id, mask, is_leap) for name, skill_id, _srv, mask, _spot, is_leap in KINDS}
    all_cases = build_edge_cases() + build_random_cases()
    mismatches = 0
    for row in all_cases:
        kind, alive, has_target, in_room, in_town, dest_blk, line_blk, mx, my, tx, ty, trap = row
        skill_id, expect_mask, is_leap = kind_map[kind]
        dest_x = 2 * tx - mx if is_leap else tx
        dest_y = 2 * ty - my if is_leap else ty
        cur.update({
            "caster_alive": alive,
            "dest_in_room": in_room,
            "dest_in_town": in_town,
            "dest_blocked": dest_blk,
            "line_blocked": line_blk,
            "mx": mx,
            "my": my,
            "tx": tx,
            "ty": ty,
            "dest_x": dest_x,
            "dest_y": dest_y,
            "expect_mask": expect_mask,
            "shifted_trap": trap,
        })
        tgt_ptr = target if has_target else 0
        got = e.call(FUNC_USABLE, skill_id, tgt_ptr, dest_x, dest_y, ecx=game, edx=caster)
        want = expected_usable((kind, alive, has_target, in_room, in_town, dest_blk, line_blk))
        if got != want:
            mismatches += 1
            print(f"MISMATCH {row}: got={got} want={want}", file=sys.stderr)
        if dump:
            print(f'"{kind} {alive} {has_target} {in_room} {in_town} {dest_blk} {line_blk} {mx} {my} {tx} {ty} {want}",')

    if mismatches:
        sys.exit(1)
    if not dump:
        print(f"ok: {len(all_cases)} FUN_005fd470 usable cases, 0 differ")


if __name__ == "__main__":
    main()
