# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_005d1ab0 (ImpTeleport, srvdofunc 129) against Game.exe.

    uv run python imp_teleport.py              # run all cases against Game.exe
    uv run python imp_teleport.py --dump       # emit tests/imp_teleport_cases.inc

Runs real Game.exe FUN_005d1ab0, FUN_005d18e0 (mount), FUN_005d19d0 (dismount),
FUN_005ccc80 (MonTeleport fallback), FUN_00621f20 (whole-HP life %),
FUN_005541b0 (dead check), FUN_00552fd0 (bound unit lookup), FUN_00541860,
FUN_00648a00, FUN_00648a10, and FUN_00463860 (BaseId lookup) unhooked.
"""
# gaps-runs: 00463860, 00541860, 00552fd0, 005541b0, 005ccc80, 005d18e0, 005d19d0, 005d1ab0
# gaps-runs: 00621f20, 00648a00, 00648a10
import random
import sys
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

FUNC_IMP_TELEPORT = 0x5D1AB0
ADDR_DATA_TABLES_PTR = 0x744304

MONSTATS_STRIDE = 0x1A8
SKILL_STRIDE = 0x23C
MONSTATS_COUNT = 640
SKILL_COUNT = 16
STATES_COUNT = 256

BASE_TOWER = 0x1B3
BASE_SIEGEBEAST = 0x1B9
BASE_IMP = 0x1EC
BASE_OTHER = 0x10
VALID_MOUNT_BASES = (BASE_TOWER, BASE_SIEGEBEAST)

# Synthetic MonStats class indices:
CLS_IMP = 0x1EC
CLS_TOWER = 0x1B3
CLS_BEAST = 0x1B9
CLS_IMP_VAR = 505       # BaseId == 0x1EC (different row id from BaseId)
CLS_TOWER_VAR = 506     # BaseId == 0x1B3
CLS_BEAST_VAR = 507     # BaseId == 0x1B9
CLS_OTHER = 508         # BaseId == 0x10

SKILL_IMP_TP = 129 & 0xF
SKILL_BAD_STATE = 2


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


def s32(val):
    return val - (1 << 32) if val >> 31 else val


def expected_case(row):
    """Reference prediction matched line-for-line against real Game.exe."""
    (
        skill_valid, state_id, riding, caster_cls, has_target, target_dead,
        target_bound, target_cls, bound_cls, cur_hp_pts, cur_hp_frac, max_hp_pts,
        tp0_ok, tp1_ok, flag1_ok,
    ) = row
    if not skill_valid or state_id < 0 or state_id >= STATES_COUNT:
        other_bound = 1 if (riding or (has_target and target_bound)) else 0
        return (0, 1 if riding else 0, 1 if riding else 0, other_bound, 0, -1, 0, 0 if riding else 0xE, 0)

    caster_is_imp = caster_cls in (CLS_IMP, CLS_IMP_VAR)
    mount_bases = (CLS_TOWER, CLS_BEAST, CLS_TOWER_VAR, CLS_BEAST_VAR)

    if riding:
        # Dismount branch: calls FUN_00554ea0(flag=0) ignoring its return value,
        # then calls FUN_005d19d0(caster, bound, skill, lvl).
        moved = 1 if tp0_ok else 0
        if not caster_is_imp or bound_cls not in mount_bases:
            return (1, 1, 1, 1, 0, -1, moved, 0, 0)
        pct = (cur_hp_pts * 100) // max_hp_pts if max_hp_pts != 0 else 0
        if pct < 10:
            return (1, 0, 0, 0, 1, -1, moved, 0, 0)
        return (1, 0, 0, 0, 0, 0, moved, 0xE, 1)

    if not has_target:
        # Tail-calls FUN_005ccc80 (MonTeleport -> FUN_00554ea0(flag=0))
        moved = 1 if tp1_ok else 0
        return (moved, 0, 0, 0, 0, -1, moved, 0xE, 0)

    if target_bound or target_dead or not flag1_ok:
        return (0, 0, 0, 1 if target_bound else 0, 0, -1, 0, 0xE, 0)

    target_is_mount = target_cls in mount_bases
    if caster_is_imp and target_is_mount:
        return (1, 1, 1, 1, 0, 16, 2, 0, 1)
    return (1, 0, 0, 0, 0, -1, 2, 0xE, 0)


def build_edge_cases():
    return [
        # Skill validation & aurastate (+0x80) gate
        (0, 0x8F, 0, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_BEAST, 100, 0, 100, 1, 1, 1),
        (1, -1,   0, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_BEAST, 100, 0, 100, 1, 1, 1),
        (1, STATES_COUNT, 0, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_BEAST, 100, 0, 100, 1, 1, 1),
        # No mount target (MonTeleport fallback: free_spot_near 0x1c09 ok vs blocked)
        (1, 0x8F, 0, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_BEAST, 100, 0, 100, 0, 1, 1),
        (1, 0x8F, 0, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_BEAST, 100, 0, 100, 0, 0, 1),
        # Mount branch gates: already bound target, dead target (DT/DD/0xc6&1), flag=1 tp fail
        (1, 0x8F, 0, CLS_IMP, 1, 0, 1, CLS_BEAST, CLS_BEAST, 100, 0, 100, 1, 1, 1),
        (1, 0x8F, 0, CLS_IMP, 1, 1, 0, CLS_BEAST, CLS_BEAST, 100, 0, 100, 1, 1, 1),
        (1, 0x8F, 0, CLS_IMP, 1, 2, 0, CLS_BEAST, CLS_BEAST, 100, 0, 100, 1, 1, 1),
        (1, 0x8F, 0, CLS_IMP, 1, 3, 0, CLS_BEAST, CLS_BEAST, 100, 0, 100, 1, 1, 1),
        (1, 0x8F, 0, CLS_IMP, 1, 0, 0, CLS_BEAST, CLS_BEAST, 100, 0, 100, 1, 1, 0),
        # Mount branch: valid direct & variant BaseIds (simulates Expansion row shift)
        (1, 0x8F, 0, CLS_IMP, 1, 0, 0, CLS_BEAST, CLS_BEAST, 100, 0, 100, 1, 1, 1),
        (1, 0x8F, 0, CLS_IMP, 1, 0, 0, CLS_TOWER, CLS_TOWER, 100, 0, 100, 1, 1, 1),
        (1, 0x8F, 0, CLS_IMP_VAR, 1, 0, 0, CLS_BEAST_VAR, CLS_BEAST_VAR, 100, 0, 100, 1, 1, 1),
        (1, 0x8F, 0, CLS_IMP_VAR, 1, 0, 0, CLS_TOWER_VAR, CLS_TOWER_VAR, 100, 0, 100, 1, 1, 1),
        # Mount branch: BaseId mismatches still teleport onto target but do not mount
        (1, 0x8F, 0, CLS_OTHER, 1, 0, 0, CLS_BEAST, CLS_BEAST, 100, 0, 100, 1, 1, 1),
        (1, 0x8F, 0, CLS_IMP, 1, 0, 0, CLS_OTHER, CLS_OTHER, 100, 0, 100, 1, 1, 1),
        # Dismount branch: < 10% whole HP dies (including 9 + 255/256 and max_hp == 0)
        (1, 0x8F, 1, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_BEAST, 0, 0, 100, 1, 1, 1),
        (1, 0x8F, 1, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_BEAST, 9, 0, 100, 1, 1, 1),
        (1, 0x8F, 1, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_BEAST, 9, 255, 100, 1, 1, 1),
        (1, 0x8F, 1, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_BEAST, 10, 0, 100, 1, 1, 1),
        (1, 0x8F, 1, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_BEAST, 50, 0, 0, 1, 1, 1),
        # Dismount branch: blocked teleport still dismounts and applies <10% death check
        (1, 0x8F, 1, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_TOWER_VAR, 9, 255, 100, 0, 1, 1),
        (1, 0x8F, 1, CLS_IMP_VAR, 0, 0, 0, CLS_BEAST, CLS_BEAST_VAR, 10, 0, 100, 0, 1, 1),
        # Dismount branch: BaseId mismatches do not unbind or kill
        (1, 0x8F, 1, CLS_OTHER, 0, 0, 0, CLS_BEAST, CLS_BEAST, 5, 0, 100, 1, 1, 1),
        (1, 0x8F, 1, CLS_IMP, 0, 0, 0, CLS_BEAST, CLS_OTHER, 5, 0, 100, 1, 1, 1),
    ]


def build_cases():
    cases = list(build_edge_cases())
    rng = random.Random(20261213)
    classes = (CLS_IMP, CLS_TOWER, CLS_BEAST, CLS_IMP_VAR, CLS_TOWER_VAR, CLS_BEAST_VAR, CLS_OTHER)
    for _ in range(180):
        riding = rng.randint(0, 1)
        has_target = 0 if riding else rng.randint(0, 1)
        hp_mode = rng.choice((0, 9, 10, 11, 50, 100))
        max_hp = rng.choice((0, 50, 100, 200))
        cur_hp = (max_hp * hp_mode) // 100 if max_hp else rng.choice((0, 10))
        cases.append((
            1 if rng.random() < 0.92 else 0,
            rng.choice((0x8F, 0x8F, 0x8F, 0x8F, -1, STATES_COUNT)),
            riding,
            rng.choice((CLS_IMP, CLS_IMP, CLS_IMP_VAR, CLS_OTHER)),
            has_target,
            rng.randint(0, 3) if has_target else 0,
            rng.randint(0, 3) if has_target else 0,
            rng.choice(classes),
            rng.choice((CLS_BEAST, CLS_TOWER, CLS_BEAST_VAR, CLS_TOWER_VAR, CLS_OTHER)),
            cur_hp,
            rng.choice((0, 128, 255)),
            max_hp,
            rng.randint(0, 1),
            rng.randint(0, 1),
            1 if rng.random() < 0.8 else 0,
        ))
    return cases


class Harness:
    def __init__(self, machine):
        self.e = machine
        self.game = machine.alloc(0x2000)
        self.tables = machine.alloc(0xC00)
        self.monstats = machine.alloc(MONSTATS_COUNT * MONSTATS_STRIDE)
        self.skills = machine.alloc(SKILL_COUNT * SKILL_STRIDE)
        self.caster = machine.alloc(0x100)
        self.target = machine.alloc(0x100)
        self.bound = machine.alloc(0x100)
        self.dummy_rider = machine.alloc(0x100)
        self.caster_path = machine.alloc(0x40)
        self.target_path = machine.alloc(0x40)
        self.caster_ai = machine.alloc(0x40)
        self.room = machine.alloc(0x80)

        machine.w32(ADDR_DATA_TABLES_PTR, self.tables)
        machine.w32(self.tables + 0xC4, STATES_COUNT)
        machine.w32(self.tables + 0xA78, self.monstats)
        machine.w32(self.tables + 0xA80, MONSTATS_COUNT)
        machine.w32(self.tables + 0xB98, self.skills)
        machine.w32(self.tables + 0xBA0, SKILL_COUNT)

        # Default BaseId = row id; overridden for variant & other rows
        for row in range(MONSTATS_COUNT):
            w16(machine, self.monstats + row * MONSTATS_STRIDE + 0x02, row)
        w16(machine, self.monstats + CLS_IMP_VAR * MONSTATS_STRIDE + 0x02, BASE_IMP)
        w16(machine, self.monstats + CLS_TOWER_VAR * MONSTATS_STRIDE + 0x02, BASE_TOWER)
        w16(machine, self.monstats + CLS_BEAST_VAR * MONSTATS_STRIDE + 0x02, BASE_SIEGEBEAST)
        w16(machine, self.monstats + CLS_OTHER * MONSTATS_STRIDE + 0x02, BASE_OTHER)

        self.units_by_id = {}
        self.state = {
            "target": 0,
            "tp0_ok": 1,
            "tp1_ok": 1,
            "flag1_ok": 1,
            "cur_hp_fine": 0,
            "max_hp_fine": 0,
            "state_8f": 0,
            "killed": 0,
            "special": -1,
            "teleported": 0,
            "event_cleared": 0,
        }
        self._install_hooks()

    def _install_hooks(self):
        e = self.e
        st = self.state

        def find_unit(cur):
            unit_type = cur.mu.reg_read(UC_X86_REG_EDX)
            guid = cur.arg(0)
            return self.units_by_id.get((unit_type, guid), 0)

        def get_target(cur):
            return st["target"]

        def get_target_xy(cur):
            e.w32(cur.arg(0), 50)
            e.w32(cur.arg(1), 60)
            return 0

        def teleport(cur):
            flag = cur.arg(3)
            room = cur.arg(0)
            if flag == 0:
                if room == 0:
                    ok = st["tp0_ok"]
                else:
                    ok = st["tp1_ok"]
                if ok:
                    st["teleported"] = 1
                return 1 if ok else 0
            if flag == 1:
                if room != 0 and st["flag1_ok"]:
                    st["teleported"] = 2
                    return 1
                return 0
            return 0

        def set_state(cur):
            unit, sid, on = cur.arg(0), cur.arg(1), cur.arg(2)
            if unit == self.caster and sid == 0x8F:
                st["state_8f"] = 1 if on else 0
            return 0

        def bind_unit(cur):
            unit, other = cur.arg(0), cur.arg(1)
            if other != 0:
                e.w32(unit + 0xC8, e.r32(unit + 0xC8) | 0x400)
                e.w32(unit + 0x94, e.r32(other))
                e.w32(unit + 0x98, e.r32(other + 0x0C))
            else:
                e.w32(unit + 0xC8, e.r32(unit + 0xC8) & ~0x400)
                e.w32(unit + 0x94, 0)
                e.w32(unit + 0x98, 0)
            return 0

        def get_stat(cur):
            if cur.arg(0) == self.caster and cur.arg(1) == 6:
                return st["cur_hp_fine"]
            return 0

        def get_max_hp(cur):
            if cur.arg(0) == self.caster:
                return st["max_hp_fine"]
            return 0

        def kill_unit(cur):
            target = cur.mu.reg_read(UC_X86_REG_EDX)
            if target == self.caster:
                st["killed"] = 1
                e.w32(target + 0x10, 0)
            return 0

        def ai_toggle(cur):
            target = cur.mu.reg_read(UC_X86_REG_EDX)
            if target == self.caster:
                st["special"] = cur.arg(1)
            return 0

        def event_clear(cur):
            st["event_cleared"] = 1
            return 0

        def event_file(cur):
            return 0

        def unit_room(cur):
            return self.room

        def near_room(cur):
            return self.room

        def no_room(cur):
            return 0

        def unit_x(cur):
            return 80 if cur.mu.reg_read(UC_X86_REG_ECX) == self.target else 20

        def unit_y(cur):
            return 90 if cur.mu.reg_read(UC_X86_REG_ECX) == self.target else 20

        def nop1(cur):
            return 0

        e.hook(0x552F60, find_unit, 1)
        e.hook(0x553540, get_target, 2)
        e.hook(0x56D2C0, get_target_xy, 2)
        e.hook(0x554EA0, teleport, 5)
        e.hook(0x639DB0, set_state, 3)
        e.hook(0x621CE0, bind_unit, 2)
        e.hook(0x625480, get_stat, 3)
        e.hook(0x625D10, get_max_hp, 1)
        e.hook(0x57CCB0, kill_unit, 2)
        e.hook(0x5B0E00, ai_toggle, 2)
        e.hook(0x540E60, event_clear, 2)
        e.hook(0x541650, event_file, 3)
        e.hook(0x620BB0, unit_room, 1)
        e.hook(0x463740, near_room, 1)
        e.hook(0x58F0D0, no_room, 0)
        e.hook(0x45ADF0, unit_x, 0)
        e.hook(0x45AE20, unit_y, 0)
        e.hook(0x64C040, nop1, 1)

    def _zero(self, addr, size):
        self.e.mu.mem_write(addr, b"\x00" * size)

    def run_case(self, row):
        (
            skill_valid, state_id, riding, caster_cls, has_target, target_dead,
            target_bound, target_cls, bound_cls, cur_hp_pts, cur_hp_frac, max_hp_pts,
            tp0_ok, tp1_ok, flag1_ok,
        ) = row
        e = self.e
        for addr, sz in (
            (self.caster, 0x100), (self.target, 0x100), (self.bound, 0x100),
            (self.dummy_rider, 0x100), (self.caster_path, 0x40), (self.target_path, 0x40),
            (self.caster_ai, 0x40), (self.skills + SKILL_IMP_TP * SKILL_STRIDE, SKILL_STRIDE),
        ):
            self._zero(addr, sz)

        w16(e, self.skills + SKILL_IMP_TP * SKILL_STRIDE + 0x80, state_id & 0xFFFF)

        # Caster setup
        e.w32(self.caster + 0x00, 1)
        e.w32(self.caster + 0x04, caster_cls)
        e.w32(self.caster + 0x0C, 101)
        e.w32(self.caster + 0x10, 1)
        e.w32(self.caster + 0x14, self.caster_ai)
        e.w32(self.caster_ai + 0x28, 7)
        e.w32(self.caster + 0x2C, self.caster_path)
        w16(e, self.caster_path + 0x10, 50)
        w16(e, self.caster_path + 0x12, 60)

        # Mount / target setup (target_dead: 0=alive, 1=DT(0), 2=DD(0xc), 3=+0xc6&1)
        e.w32(self.target + 0x00, 1)
        e.w32(self.target + 0x04, target_cls)
        e.w32(self.target + 0x0C, 202)
        e.w32(self.target + 0x10, 0 if target_dead == 1 else 0xC if target_dead == 2 else 1)
        e.w32(self.target + 0xC4, 0xE)
        if target_dead == 3:
            e.mu.mem_write(self.target + 0xC6, b"\x01")
        e.w32(self.target + 0x2C, self.target_path)

        # Existing bound unit for dismount cases
        e.w32(self.bound + 0x00, 1)
        e.w32(self.bound + 0x04, bound_cls)
        e.w32(self.bound + 0x0C, 303)
        e.w32(self.bound + 0x10, 1)

        # Dummy rider to test target_bound
        e.w32(self.dummy_rider + 0x00, 1)
        e.w32(self.dummy_rider + 0x04, CLS_IMP)
        e.w32(self.dummy_rider + 0x0C, 404)

        self.units_by_id = {
            (1, 101): self.caster,
            (1, 202): self.target,
            (1, 303): self.bound,
            (1, 404): self.dummy_rider,
        }

        if riding:
            e.w32(self.caster + 0xC8, 0x400)
            e.w32(self.caster + 0x94, 1)
            e.w32(self.caster + 0x98, 303)
            e.w32(self.bound + 0xC8, 0x400)
            e.w32(self.bound + 0x94, 1)
            e.w32(self.bound + 0x98, 101)
            e.w32(self.caster + 0xC4, 0)
            self.state["state_8f"] = 1
        else:
            e.w32(self.caster + 0xC4, 0xE)
            self.state["state_8f"] = 0

        if target_bound:
            e.w32(self.target + 0xC8, 0x400)
            e.w32(self.target + 0x94, 1)
            e.w32(self.target + 0x98, 404)

        self.state["target"] = self.target if has_target else 0
        self.state["tp0_ok"] = tp0_ok
        self.state["tp1_ok"] = tp1_ok
        self.state["flag1_ok"] = flag1_ok
        self.state["cur_hp_fine"] = (cur_hp_pts << 8) | cur_hp_frac
        self.state["max_hp_fine"] = max_hp_pts << 8
        self.state["killed"] = 0
        self.state["special"] = -1
        self.state["teleported"] = 0
        self.state["event_cleared"] = 0

        skill_arg = SKILL_IMP_TP if skill_valid else SKILL_COUNT + 1
        ret = e.call(FUNC_IMP_TELEPORT, skill_arg, 1, ecx=self.game, edx=self.caster) & 0xFFFFFFFF

        caster_bound = 1 if (e.r32(self.caster + 0xC8) & 0x400) else 0
        other_bound_addr = self.bound if riding else self.target
        target_now_bound = 1 if (e.r32(other_bound_addr + 0xC8) & 0x400) else 0
        flags_0e = e.r32(self.caster + 0xC4) & 0xE
        return (
            1 if ret else 0,
            self.state["state_8f"],
            caster_bound,
            target_now_bound,
            self.state["killed"],
            self.state["special"],
            self.state["teleported"],
            flags_0e,
            self.state["event_cleared"],
        )


def main():
    dump = "--dump" in sys.argv
    e = open_emu()
    harness = Harness(e)
    cases = build_cases()
    diffs = 0
    inc_lines = ["// Generated by tools/emu/imp_teleport.py --dump"]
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
        out = Path(__file__).resolve().parents[2] / "tests" / "imp_teleport_cases.inc"
        out.write_text("\n".join(inc_lines) + "\n")
        print(f"wrote {len(cases)} cases to {out} ({diffs} differ)")
    else:
        print(f"{len(cases)} cases checked against Game.exe FUN_005d1ab0, {diffs} differ")
    sys.exit(1 if diffs else 0)


if __name__ == "__main__":
    main()
