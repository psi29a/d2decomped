# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_005d21b0 (Impregnate death spawn) -> FUN_005b2490 -> FUN_0063ec70 against Game.exe.

    D2_MPQ_DIR=/game uv run python impregnate_death.py              # verify all cases
    D2_MPQ_DIR=/game uv run python impregnate_death.py --dump       # emit tests/impregnate_death_cases.inc

Runs real Game.exe FUN_005d21b0 (state 0x6e end callback), FUN_005541b0 (dead check),
FUN_005b2490, FUN_0063ec70 (level_monster family/tier selector), and FUN_006510c0 unhooked.
"""
import random
import sys
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

FUNC_IMPREGNATE_DEATH = 0x5D21B0
ADDR_DATA_TABLES_PTR = 0x744304
ADDR_MONSTATS_PTR = 0x96C6A8
ADDR_MONSTATS_COUNT = 0x96C6B0

MONSTATS_STRIDE = 0x1A8
SKILL_STRIDE = 0x23C
MONSTATS_COUNT = 560
SKILL_COUNT = 16

CLS_PAINWORM_BASE = 0x227    # 551..555 chain (Level[0] = 30, 35, 40, 45, 50)
CLS_ALT_BASE = 10            # 10..12 chain (Level[0] = 10, 20, 30)
CLS_UNRELATED = 20           # unrelated row 20 (BaseId=20, Level[0]=15)

SKILL_IMPREGNATE = 5
STATE_IMPREGNATE = 0x6E


def open_emu():
    """Open Game.exe under emu.data_path(), supporting either bin/game.exe or Game.exe."""
    root = Path(emu.data_path())
    for rel in ("bin/game.exe", "Game.exe"):
        candidate = root / rel
        if candidate.is_file():
            return emu.Emu(str(candidate))
    return emu.Emu()


def w16(machine, addr, val):
    machine.mu.mem_write(addr, (val & 0xFFFF).to_bytes(2, "little"))


def w8(machine, addr, val):
    machine.mu.mem_write(addr, bytes([val & 0xFF]))


def s32(val):
    return val - (1 << 32) if val >> 31 else val


MON_CHAINS = {
    CLS_PAINWORM_BASE: [(551, 30), (552, 35), (553, 40), (554, 45), (555, 50)],
    CLS_ALT_BASE: [(10, 10), (11, 20), (12, 30)],
    CLS_UNRELATED: [(20, 15)],
}


def expected_level_monster(base_row, num_mon, mon_list, lvl_ex, cur_row):
    if num_mon == 0:
        return cur_row
    for entry in mon_list[:num_mon]:
        entry_base = CLS_PAINWORM_BASE if 551 <= entry <= 555 else (CLS_ALT_BASE if 10 <= entry <= 12 else (CLS_UNRELATED if entry == 20 else entry))
        if entry_base == base_row:
            return entry
    chain = MON_CHAINS.get(base_row, [])
    top = lvl_ex + 1
    pick = cur_row
    # FUN_0063ec70 walks from monstats[base_row].NextInClass for count steps
    for row_id, row_lvl in chain[1:]:
        if row_lvl > top:
            break
        pick = row_id
    return pick


def expected_case(row):
    """Reference prediction matched against Game.exe FUN_005d21b0 -> FUN_005b2490 -> FUN_0063ec70."""
    (
        has_statlist, skill_id, summon_val, summode_val,
        host_mode, host_dead_flag, room_valid, num_mon, mon0, mon1, lvl_ex,
    ) = row

    worm_cls = CLS_PAINWORM_BASE
    spawn_mode = 1
    if has_statlist and 0 <= skill_id < SKILL_COUNT:
        if 0 < summon_val < MONSTATS_COUNT:
            worm_cls = summon_val
        if 0 <= summode_val < 0x10:
            spawn_mode = summode_val

    dead = host_mode in (0, 12) or host_dead_flag != 0
    if not dead or not room_valid:
        return (1, 0, 0, 0, 0, 0)

    base_row = CLS_PAINWORM_BASE if 551 <= worm_cls <= 555 else (CLS_ALT_BASE if 10 <= worm_cls <= 12 else worm_cls)
    chosen_cls = expected_level_monster(base_row, num_mon, (mon0, mon1), lvl_ex, worm_cls)
    return (1, 1, chosen_cls, spawn_mode, 1, 0)


def build_edge_cases():
    return [
        # (has_statlist, skill_id, summon, summode, host_mode, dead_flag, room_valid, num_mon, mon0, mon1, lvl_ex)
        # 1. Alive host does not spawn (still clears state 0x6e)
        (1, SKILL_IMPREGNATE, CLS_PAINWORM_BASE, 1, 1, 0, 1, 0, 0, 0, 40),
        # 2. Dead via DT (mode 0), DD (mode 12), or unit+0xc6 & 1 dead flag
        (1, SKILL_IMPREGNATE, CLS_PAINWORM_BASE, 1, 0, 0, 1, 0, 0, 0, 40),
        (1, SKILL_IMPREGNATE, CLS_PAINWORM_BASE, 1, 12, 0, 1, 0, 0, 0, 40),
        (1, SKILL_IMPREGNATE, CLS_PAINWORM_BASE, 1, 1, 1, 1, 0, 0, 0, 40),
        # 3. Null statlist / invalid skill_id fall back to (0x227, mode=1 "NU")
        (0, SKILL_IMPREGNATE, CLS_ALT_BASE, 8, 12, 0, 1, 0, 0, 0, 40),
        (1, -1, CLS_ALT_BASE, 8, 12, 0, 1, 0, 0, 0, 40),
        (1, SKILL_COUNT, CLS_ALT_BASE, 8, 12, 0, 1, 0, 0, 0, 40),
        # 4. Out-of-range summon (<= 0 or >= MONSTATS_COUNT) falls back to 0x227; out-of-range summode falls back to 1
        (1, SKILL_IMPREGNATE, 0, 8, 12, 0, 1, 0, 0, 0, 40),
        (1, SKILL_IMPREGNATE, -1, 8, 12, 0, 1, 0, 0, 0, 40),
        (1, SKILL_IMPREGNATE, MONSTATS_COUNT, 8, 12, 0, 1, 0, 0, 0, 40),
        (1, SKILL_IMPREGNATE, CLS_ALT_BASE, -1, 12, 0, 1, 0, 0, 0, 40),
        (1, SKILL_IMPREGNATE, CLS_ALT_BASE, 16, 12, 0, 1, 0, 0, 0, 40),
        # 5. Invalid room skips spawn after state clear
        (1, SKILL_IMPREGNATE, CLS_PAINWORM_BASE, 1, 12, 0, 0, 0, 0, 0, 40),
        # 6. level_monster with NumMon > 0: matches level Mon1..2 family member if listed
        (1, SKILL_IMPREGNATE, CLS_PAINWORM_BASE, 1, 12, 0, 1, 2, CLS_UNRELATED, 554, 15),
        # 7. level_monster NextInClass walk starts from BaseId (painworm3 passed with top=35 -> painworm2)
        (1, SKILL_IMPREGNATE, 553, 8, 12, 0, 1, 1, CLS_UNRELATED, 0, 34),
        # 8. level_monster NextInClass hits Level > top on first link -> keeps passed row
        (1, SKILL_IMPREGNATE, 553, 8, 12, 0, 1, 1, CLS_UNRELATED, 0, 20),
        # 9. level_monster walks full painworm chain when top >= 50
        (1, SKILL_IMPREGNATE, CLS_PAINWORM_BASE, 9, 12, 0, 1, 1, CLS_UNRELATED, 0, 55),
    ]


def build_cases():
    cases = list(build_edge_cases())
    rng = random.Random(20261214)
    summons = (-1, 0, CLS_ALT_BASE, 11, CLS_PAINWORM_BASE, 552, 553, MONSTATS_COUNT)
    modes = (-1, 0, 1, 8, 9, 15, 16)
    mons = (CLS_UNRELATED, 11, 552, 554)
    lvls = (0, 15, 29, 34, 39, 44, 55)
    for _ in range(150):
        has_stat = 1 if rng.random() < 0.85 else 0
        sk_id = rng.choice((-1, SKILL_IMPREGNATE, SKILL_IMPREGNATE, SKILL_IMPREGNATE, SKILL_COUNT))
        host_mode = rng.choice((0, 1, 1, 12))
        dead_flag = 1 if rng.random() < 0.25 else 0
        num_mon = rng.choice((0, 1, 2))
        cases.append((
            has_stat,
            sk_id,
            rng.choice(summons),
            rng.choice(modes),
            host_mode,
            dead_flag,
            1 if rng.random() < 0.88 else 0,
            num_mon,
            rng.choice(mons) if num_mon >= 1 else 0,
            rng.choice(mons) if num_mon >= 2 else 0,
            rng.choice(lvls),
        ))
    return cases


class Harness:
    def __init__(self, machine):
        self.e = machine
        self.game = machine.alloc(0x100)
        self.tables = machine.alloc(0xC00)
        self.monstats = machine.alloc(MONSTATS_COUNT * MONSTATS_STRIDE)
        self.skills = machine.alloc(SKILL_COUNT * SKILL_STRIDE)
        self.host = machine.alloc(0x100)
        self.statlist = machine.alloc(0x40)
        self.room = machine.alloc(0x80)
        self.lvl_rec = machine.alloc(0x200)
        self.dummy_spawn = machine.alloc(0x40)

        view = machine.view("data_tables", self.tables)
        view.monstats = self.monstats
        view.spawn_class_count = MONSTATS_COUNT
        view.skills = self.skills
        view.skill_count = SKILL_COUNT
        machine.w32(ADDR_DATA_TABLES_PTR, self.tables)
        machine.w32(ADDR_MONSTATS_PTR, self.monstats)
        machine.w32(ADDR_MONSTATS_COUNT, MONSTATS_COUNT)

        # Zero-init NextInClass to -1 across table, then populate synthetic monster chains.
        for idx in range(MONSTATS_COUNT):
            base_addr = self.monstats + idx * MONSTATS_STRIDE
            w16(machine, base_addr + 0x02, idx)
            w16(machine, base_addr + 0x04, -1)

        for base_id, entries in MON_CHAINS.items():
            count = len(entries)
            for pos, (row_id, row_lvl) in enumerate(entries):
                addr = self.monstats + row_id * MONSTATS_STRIDE
                nxt = entries[pos + 1][0] if pos + 1 < count else -1
                w16(machine, addr + 0x02, base_id)
                w16(machine, addr + 0x04, nxt)
                w8(machine, addr + 0x4A, count)
                w16(machine, addr + 0xAA, row_lvl)

        self.cur = {
            "skill_id": SKILL_IMPREGNATE,
            "room_valid": 1,
            "state_cleared": 0,
            "spawned": 0,
            "spawn_cls": 0,
            "spawn_mode": 0,
            "spawn_radius": 0,
            "spawn_flags": 0,
        }
        self._install_hooks()

    def _install_hooks(self):
        e = self.e
        st = self.cur

        def clear_state(cur):
            unit, sid, val = cur.arg(0), cur.arg(1), cur.arg(2)
            if unit == self.host and sid == STATE_IMPREGNATE and val == 0:
                st["state_cleared"] = 1
            return 0

        def statlist_skill(cur):
            return st["skill_id"] & 0xFFFFFFFF

        def get_game(cur):
            return self.game

        def unit_room(cur):
            return self.room

        def room_ok(cur):
            return st["room_valid"]

        def room_lvl_id(cur):
            return 111

        def get_lvl_rec(cur):
            return self.lvl_rec

        def spawn_call(cur):
            # ecx=game, edx=host, args: cls, mode, radius, flags
            assert cur.mu.reg_read(UC_X86_REG_ECX) == self.game
            assert cur.mu.reg_read(UC_X86_REG_EDX) == self.host
            st["spawned"] = 1
            st["spawn_cls"] = s32(cur.arg(0))
            st["spawn_mode"] = s32(cur.arg(1))
            st["spawn_radius"] = s32(cur.arg(2))
            st["spawn_flags"] = s32(cur.arg(3))
            return self.dummy_spawn

        e.hook(0x639DB0, clear_state, 3)
        e.hook(0x6260E0, statlist_skill, 1)
        e.hook(0x554010, get_game, 0)
        e.hook(0x620BB0, unit_room, 1)
        e.hook(0x61A1F0, room_ok, 1)
        e.hook(0x61A1B0, room_lvl_id, 1)
        e.hook(0x61DB70, get_lvl_rec, 1)
        e.hook(0x5B23C0, spawn_call, 4)

    def run_case(self, row):
        (
            has_statlist, skill_id, summon_val, summode_val,
            host_mode, host_dead_flag, room_valid, num_mon, mon0, mon1, lvl_ex,
        ) = row

        e = self.e
        u = e.view("unit", self.host)
        u.type = 1
        u["class"] = 453
        u.mode = host_mode
        e.w32(self.host + 0xC4, (host_dead_flag & 1) << 16)

        # Populate Skills row if skill_id is valid in table
        self.cur["skill_id"] = skill_id
        if 0 <= skill_id < SKILL_COUNT:
            sk = self.skills + skill_id * SKILL_STRIDE
            w16(e, sk + 0xBC, summon_val)
            w8(e, sk + 0xBF, summode_val)

        # Populate Levels.bin record (MonLvl1Ex at +0x16, NumMon at +0x33, Mon1..10 at +0x36)
        e.mu.mem_write(self.lvl_rec, b"\x00" * 0x80)
        w16(e, self.lvl_rec + 0x16, lvl_ex)
        w8(e, self.lvl_rec + 0x33, num_mon)
        w16(e, self.lvl_rec + 0x36, mon0)
        w16(e, self.lvl_rec + 0x38, mon1)

        self.cur.update({
            "room_valid": room_valid,
            "state_cleared": 0,
            "spawned": 0,
            "spawn_cls": 0,
            "spawn_mode": 0,
            "spawn_radius": 0,
            "spawn_flags": 0,
        })

        stat_arg = self.statlist if has_statlist else 0
        e.call(FUNC_IMPREGNATE_DEATH, stat_arg, ecx=self.host, edx=STATE_IMPREGNATE)
        return (
            self.cur["state_cleared"],
            self.cur["spawned"],
            self.cur["spawn_cls"],
            self.cur["spawn_mode"],
            self.cur["spawn_radius"],
            self.cur["spawn_flags"],
        )


def main():
    dump = "--dump" in sys.argv
    e = open_emu()
    harness = Harness(e)
    cases = build_cases()
    diffs = 0
    inc_lines = ["// Generated by tools/emu/impregnate_death.py --dump"]
    for i, row in enumerate(cases):
        got = harness.run_case(row)
        want = expected_case(row)
        if got != want:
            diffs += 1
            print(f"DIFFER case {i}: row={row} got={got} want={want}", file=sys.stderr)
        vals = ", ".join(str(x) for x in (*row, *got))
        inc_lines.append(f"    {{{vals}}},")

    if dump:
        if diffs:
            print(f"error: {diffs} diffs; leaving existing fixture unchanged", file=sys.stderr)
            sys.exit(1)
        out = Path(__file__).resolve().parents[2] / "tests" / "impregnate_death_cases.inc"
        out.write_text("\n".join(inc_lines) + "\n")
        print(f"wrote {len(cases)} cases to {out} ({diffs} differ)")
    else:
        print(f"{len(cases)} cases checked against Game.exe FUN_005d21b0, {diffs} differ")
    sys.exit(1 if diffs else 0)


if __name__ == "__main__":
    main()
