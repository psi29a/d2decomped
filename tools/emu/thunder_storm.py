# SPDX-License-Identifier: GPL-3.0-or-later
"""Thunder Storm periodic pulse (FUN_005ca4d0 -> FUN_005c8bc0 -> FUN_0056bd10
-> FUN_0056b7e0 -> 0x56bcd0 -> FUN_005ca470) against Game.exe 1.14d.

    uv run python thunder_storm.py                  # run cases and print summary
    uv run python thunder_storm.py --mutation-check # verify assertions fail on mutations
    uv run python thunder_storm.py --inc > ../../tests/thunder_storm_cases.inc

Native Game.exe functions run unhooked:
- FUN_005ca4d0: Thunder Storm srvdofunc 29 (checks active state + periodic flag,
  reads last_id via FUN_006444a0 and Param7 via FUN_005c8bc0, calls FUN_0056bd10
  with filter_extra = 3, spawns bolt via FUN_005ca470 and strikes via FUN_005adf10,
  stores target->id or resets last_id to -1 on miss via FUN_00644560)
- FUN_005c8bc0: returns skill->param7 (+0x160)
- FUN_0056bd10: ORs 0xA783 onto filter_extra and runs FUN_0056b7e0 with 0x56bcd0
- 0x56bcd0: unsigned ring callback (lowest id > last_id, else lowest id <= last_id)
- FUN_0056b7e0: area walk (radius <= 0 stop, kSkipTownRooms 0x2000, room unit list
  at room +0x74 / unit +0xe8, FUN_006492a0 integer-subtile squared distance, FUN_0056b3e0)
- FUN_0056b770: room bounding-box intersection
- FUN_006492a0: integer-subtile squared distance
- FUN_0056b3e0: aurafilter predicate (0xA783: kEnemies | kSkipTownRooms | kUnitFlag8
  | kClearLine | kNotInTown | kUnitFlag4 | kMonsters | kPlayers)
- FUN_005ca470: bolt spawn gate (rejects caster-in-town and target-in-town via
  FUN_0061ab00(FUN_00620bb0(...)), then calls FUN_0056ede0 at target's subtile)

Hooked (external world inputs and terminal missile delivery only):
- 0x6439f0 (skill record lookup), 0x639df0 (has_state), 0x6444d0 (recast flag = 0)
- 0x6444a0 / 0x644560 / 0x6445a0 (skill record last_id get / set / clear flag)
- 0x620bb0 (unit_room), 0x61ab00 (room_in_town), 0x619790 (near_rooms), 0x619730 (room_rect)
- 0x45adf0 / 0x45ae20 (unit X/Y), 0x6488c0 / 0x648900 (path X/Y)
- 0x63e990 / 0x63e9f0 / 0x63edc0 / 0x451f80 / 0x554010 / 0x554de0 / 0x554200 / 0x64e260
- 0x56ede0 (missile create), 0x5adf10 (bolt hit sink), 0x555600 (missile free), 0x571aa0 (effect packet)
"""
# gaps-runs: 0056b3e0, 0056b770, 0056b7e0, 0056bd10, 005c8bc0, 005ca470, 005ca4d0, 006492a0
import sys
from dataclasses import dataclass

import emu

THUNDER_STORM_DO = 0x5CA4D0
SKILL_ID = 57
SKILL_STRIDE = 0x23C
THUNDER_STORM_STATE = 38
BOLT_MISSILE_ID = 148
ORIGIN_X = 100
ORIGIN_Y = 100


@dataclass(frozen=True)
class TargetSpec:
    unit_id: int
    dx: int
    dy: int
    mode: int = 1      # 1 living (NU), 0 dying (DT), 0xC corpse (DD)
    flags: int = 0xC   # 0x4 | 0x8 targetable
    enemy: int = 1     # 1 hostile enemy, 0 ally
    line: int = 1      # 1 clear line of sight (FUN_0064e260 == 0), 0 wall-blocked
    in_town: int = 0   # 1 in town room, 0 outdoors


@dataclass(frozen=True)
class CaseSpec:
    name: str
    radius: int
    last_id: int          # -1 means 0xFFFFFFFF
    caster_in_town: int
    targets: tuple[TargetSpec, ...]


@dataclass(frozen=True)
class CaseResult:
    struck_id: int        # -1 if no bolt hit
    bolt_x: int           # 0 if no bolt hit
    bolt_y: int           # 0 if no bolt hit
    last_id_after: int    # -1 if 0xFFFFFFFF


CASES: tuple[CaseSpec, ...] = (
    CaseSpec(
        name="first_pulse_lowest_id",
        radius=17,
        last_id=-1,
        caster_in_town=0,
        targets=(
            TargetSpec(unit_id=30, dx=5, dy=0),
            TargetSpec(unit_id=10, dx=4, dy=0),
            TargetSpec(unit_id=20, dx=6, dy=0),
        ),
    ),
    CaseSpec(
        name="next_id_above_last",
        radius=17,
        last_id=10,
        caster_in_town=0,
        targets=(
            TargetSpec(unit_id=30, dx=5, dy=0),
            TargetSpec(unit_id=10, dx=4, dy=0),
            TargetSpec(unit_id=20, dx=6, dy=0),
        ),
    ),
    CaseSpec(
        name="wrap_around_to_lowest",
        radius=17,
        last_id=30,
        caster_in_town=0,
        targets=(
            TargetSpec(unit_id=30, dx=5, dy=0),
            TargetSpec(unit_id=10, dx=4, dy=0),
            TargetSpec(unit_id=20, dx=6, dy=0),
        ),
    ),
    CaseSpec(
        name="single_target_repeats_self",
        radius=17,
        last_id=42,
        caster_in_town=0,
        targets=(
            TargetSpec(unit_id=42, dx=3, dy=4),
        ),
    ),
    CaseSpec(
        name="no_target_resets_last_id",
        radius=17,
        last_id=20,
        caster_in_town=0,
        targets=(
            TargetSpec(unit_id=10, dx=18, dy=0),
        ),
    ),
    CaseSpec(
        name="radius_zero_skips_and_resets",
        radius=0,
        last_id=15,
        caster_in_town=0,
        targets=(
            TargetSpec(unit_id=10, dx=0, dy=0),
        ),
    ),
    CaseSpec(
        name="radius_boundary_exact_17_in_and_out",
        radius=17,
        last_id=-1,
        caster_in_town=0,
        targets=(
            TargetSpec(unit_id=50, dx=12, dy=13),   # 144 + 169 = 313 > 289 (out)
            TargetSpec(unit_id=100, dx=17, dy=0),   # 289 <= 289 (in)
            TargetSpec(unit_id=200, dx=12, dy=12),  # 288 <= 289 (in)
        ),
    ),
    CaseSpec(
        name="blocked_line_of_sight_skipped",
        radius=17,
        last_id=-1,
        caster_in_town=0,
        targets=(
            TargetSpec(unit_id=10, dx=4, dy=0, line=0),
            TargetSpec(unit_id=20, dx=0, dy=6, line=1),
        ),
    ),
    CaseSpec(
        name="ally_dead_dying_untargetable_skipped",
        radius=17,
        last_id=-1,
        caster_in_town=0,
        targets=(
            TargetSpec(unit_id=10, dx=2, dy=0, enemy=0),
            TargetSpec(unit_id=20, dx=3, dy=0, mode=0xC),
            TargetSpec(unit_id=30, dx=4, dy=0, mode=0),
            TargetSpec(unit_id=40, dx=5, dy=0, flags=0),
            TargetSpec(unit_id=50, dx=6, dy=0),
        ),
    ),
    CaseSpec(
        name="caster_and_target_in_town_skipped",
        radius=17,
        last_id=25,
        caster_in_town=1,
        targets=(
            TargetSpec(unit_id=10, dx=3, dy=0, in_town=1),
        ),
    ),
    CaseSpec(
        name="target_in_town_room_skipped_hits_wild",
        radius=17,
        last_id=-1,
        caster_in_town=0,
        targets=(
            TargetSpec(unit_id=10, dx=3, dy=0, in_town=1),
            TargetSpec(unit_id=20, dx=5, dy=0, in_town=0),
        ),
    ),
    CaseSpec(
        name="caster_in_town_wild_target_blocks_bolt",
        radius=17,
        last_id=-1,
        caster_in_town=1,
        targets=(
            TargetSpec(unit_id=10, dx=3, dy=0, in_town=0),
        ),
    ),
)


class ThunderStormHarness:
    def __init__(self, mutation: str | None = None):
        self.e = emu.Emu()
        self.mutation = mutation
        self.case: CaseSpec | None = None
        self.unit_specs: dict[int, TargetSpec] = {}
        self.unit_rooms: dict[int, int] = {}
        self.path_coords: dict[int, tuple[int, int]] = {}
        self.last_id = 0xFFFFFFFF
        self.bolt_spawned: tuple[int, int] | None = None
        self.struck_id = -1
        self._alloc_arena()
        self._install_hooks()

    def _alloc_arena(self) -> None:
        e = self.e
        self.dt = e.alloc(0xD00)
        self.skills_tbl = e.alloc((SKILL_ID + 2) * SKILL_STRIDE)
        self.game = e.alloc(0x200)
        self.caster = e.alloc(0x100)
        self.caster_path = e.alloc(0x40)
        self.skill_rec = e.alloc(0x40)
        self.missile_unit = e.alloc(0x100)
        self.wild_room = e.alloc(0x80)
        self.town_room = e.alloc(0x80)
        self.room_list = e.alloc(0x10)
        self.monstats_row = e.alloc(0x40)
        self.targets = [e.alloc(0x100) for _ in range(5)]
        self.target_paths = [e.alloc(0x40) for _ in range(5)]

        dt_view = e.view("data_tables", self.dt)
        dt_view.state_count = 200
        dt_view.missile_count = 512
        dt_view.skills = self.skills_tbl
        dt_view.skill_count = SKILL_ID + 2
        e.w32(0x744304, self.dt)

        for room_ptr in (self.wild_room, self.town_room):
            room_view = e.view("room", room_ptr)
            room_view.x = 0
            room_view.y = 0
            room_view.w = 0x7FFF
            room_view.h = 0x7FFF

    def _install_hooks(self) -> None:
        e = self.e

        def unit_room(em):
            return self.unit_rooms.get(em.arg(0), self.wild_room)

        def room_in_town(em):
            if self.mutation == "no_town_room_skip":
                return 0
            return 1 if em.arg(0) == self.town_room else 0

        def near_rooms(em):
            out_ptr = em.arg(1)
            out_cnt = em.arg(2)
            em.w32(self.room_list, self.wild_room)
            em.w32(self.room_list + 4, self.town_room)
            em.w32(out_ptr, self.room_list)
            em.w32(out_cnt, 2)
            return 1

        def room_rect(em):
            out_rect = em.arg(1)
            em.w32(out_rect + 0, 0)
            em.w32(out_rect + 4, 0)
            em.w32(out_rect + 8, 0x7FFF)
            em.w32(out_rect + 12, 0x7FFF)
            return out_rect

        def unit_x(em):
            u = em.mu.reg_read(emu.UC_X86_REG_ECX)
            if u == self.caster:
                return ORIGIN_X
            spec = self.unit_specs[u]
            return ORIGIN_X + spec.dx

        def unit_y(em):
            u = em.mu.reg_read(emu.UC_X86_REG_ECX)
            if u == self.caster:
                return ORIGIN_Y
            spec = self.unit_specs[u]
            return ORIGIN_Y + spec.dy

        def is_enemy(em):
            if self.mutation == "ignore_enemy_flag":
                return 1
            target = em.arg(0)
            spec = self.unit_specs.get(target)
            return 0 if spec is None else spec.enemy

        def line_blocked(em):
            if self.mutation == "no_los_skip":
                return 0
            dst_ptr = em.arg(2)
            mask = em.arg(3)
            if mask != 4:
                raise AssertionError(f"unexpected LOS mask {mask}")
            tx = em.r32(dst_ptr)
            ty = em.r32(dst_ptr + 4)
            for spec in self.unit_specs.values():
                if ORIGIN_X + spec.dx == tx and ORIGIN_Y + spec.dy == ty:
                    return 0 if spec.line else 1
            return 0

        def set_last_id(em):
            val = em.arg(1)
            if self.mutation == "no_reset_last" and val == 0xFFFFFFFF:
                return 0
            self.last_id = val
            return 0

        def create_missile(em):
            bx = em.arg(3)
            by = em.arg(4)
            self.bolt_spawned = (bx, by)
            return self.missile_unit

        def bolt_hit(em):
            target = em.arg(0)
            spec = self.unit_specs[target]
            self.struck_id = spec.unit_id
            return 1

        hooks = (
            (0x6439F0, lambda _e: self.skill_rec, 0),
            (0x639DF0, lambda _e: 1, 2),
            (0x6444D0, lambda _e: 0, 1),
            (0x6444A0, lambda _e: self.last_id, 1),
            (0x644560, set_last_id, 2),
            (0x6445A0, lambda _e: 0, 2),
            (0x620BB0, unit_room, 1),
            (0x61AB00, room_in_town, 1),
            (0x619790, near_rooms, 3),
            (0x619730, room_rect, 2),
            (0x45ADF0, unit_x, 0),
            (0x45AE20, unit_y, 0),
            (0x6488C0, lambda em: self.path_coords[em.arg(0)][0], 1),
            (0x648900, lambda em: self.path_coords[em.arg(0)][1], 1),
            (0x63E990, lambda _e: 0, 1),
            (0x63E9F0, lambda _e: 0, 2),
            (0x63EDC0, lambda _e: 0, 1),
            (0x451F80, lambda _e: self.monstats_row, 0),
            (0x554010, lambda _e: self.game, 0),
            (0x554DE0, lambda _e: 0, 1),
            (0x554200, is_enemy, 1),
            (0x64E260, line_blocked, 4),
            (0x56EDE0, create_missile, 5),
            (0x5ADF10, bolt_hit, 2),
            (0x555600, lambda _e: 0, 0),
            (0x571AA0, lambda _e: 0, 5),
        )
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def run(self, case: CaseSpec) -> CaseResult:
        e = self.e
        self.case = case
        self.unit_specs = {}
        self.unit_rooms = {}
        self.path_coords = {}
        self.last_id = case.last_id & 0xFFFFFFFF
        self.bolt_spawned = None
        self.struck_id = -1

        sk_addr = self.skills_tbl + SKILL_ID * SKILL_STRIDE
        e.mu.mem_write(sk_addr, b"\x00" * SKILL_STRIDE)
        sk = e.view("skill", sk_addr)
        sk.srvmissilea = BOLT_MISSILE_ID
        sk.state = THUNDER_STORM_STATE
        radius = 1 if (self.mutation == "wrong_radius_zero" and case.radius <= 0) else case.radius
        sk.param7 = radius

        e.mu.mem_write(self.caster, b"\x00" * 0x100)
        caster = e.view("unit", self.caster)
        caster.type = 0
        caster.id = 1
        caster.mode = 1
        caster.path = self.caster_path
        caster.flags = 0xC
        self.path_coords[self.caster_path] = (ORIGIN_X, ORIGIN_Y)
        self.unit_rooms[self.caster] = self.town_room if case.caster_in_town else self.wild_room

        wild_units: list[int] = []
        town_units: list[int] = []
        if case.caster_in_town:
            town_units.append(self.caster)
        else:
            wild_units.append(self.caster)

        for idx, spec in enumerate(case.targets):
            u_ptr = self.targets[idx]
            p_ptr = self.target_paths[idx]
            e.mu.mem_write(u_ptr, b"\x00" * 0x100)
            u = e.view("unit", u_ptr)
            u.type = 1
            u["class"] = 10
            u.id = spec.unit_id
            u.mode = spec.mode
            u.path = p_ptr
            u.flags = spec.flags
            self.unit_specs[u_ptr] = spec
            self.path_coords[p_ptr] = (ORIGIN_X + spec.dx, ORIGIN_Y + spec.dy)
            self.unit_rooms[u_ptr] = self.town_room if spec.in_town else self.wild_room
            if spec.in_town:
                town_units.append(u_ptr)
            else:
                wild_units.append(u_ptr)

        for room_ptr, units in ((self.wild_room, wild_units), (self.town_room, town_units)):
            e.view("room", room_ptr).units = units[0] if units else 0
            for i, u_ptr in enumerate(units):
                e.view("unit", u_ptr).room_next = units[i + 1] if i + 1 < len(units) else 0

        ret = e.call(
            THUNDER_STORM_DO,
            SKILL_ID,
            1,
            ecx=self.game,
            edx=self.caster,
        )
        if ret != 1:
            raise AssertionError(f"{case.name}: FUN_005ca4d0 returned {ret}")

        last_signed = -1 if self.last_id == 0xFFFFFFFF else self.last_id
        bx, by = self.bolt_spawned if self.struck_id >= 0 and self.bolt_spawned else (0, 0)
        return CaseResult(
            struck_id=self.struck_id,
            bolt_x=bx,
            bolt_y=by,
            last_id_after=last_signed,
        )


def expected_for(case: CaseSpec) -> CaseResult:
    eligible: list[TargetSpec] = []
    if case.radius > 0:
        for spec in case.targets:
            if spec.in_town:
                continue
            if spec.mode in (0, 0xC):
                continue
            if (spec.flags & 0xC) != 0xC:
                continue
            if not spec.enemy or not spec.line:
                continue
            if spec.dx * spec.dx + spec.dy * spec.dy > case.radius * case.radius:
                continue
            eligible.append(spec)
    if not eligible:
        return CaseResult(struck_id=-1, bolt_x=0, bolt_y=0, last_id_after=-1)
    last_u = case.last_id & 0xFFFFFFFF
    above = [t for t in eligible if (t.unit_id & 0xFFFFFFFF) > last_u]
    pick = min(above, key=lambda t: t.unit_id & 0xFFFFFFFF) if above else min(eligible, key=lambda t: t.unit_id & 0xFFFFFFFF)
    if case.caster_in_town:
        return CaseResult(struck_id=-1, bolt_x=0, bolt_y=0, last_id_after=pick.unit_id)
    return CaseResult(
        struck_id=pick.unit_id,
        bolt_x=ORIGIN_X + pick.dx,
        bolt_y=ORIGIN_Y + pick.dy,
        last_id_after=pick.unit_id,
    )


def format_inc(rows: list[tuple[CaseSpec, CaseResult]]) -> str:
    lines = [
        "// Generated by tools/emu/thunder_storm.py --inc — do not edit by hand.",
        "// Fields: name, radius, last_id, caster_in_town, target_count,",
        "//   targets[5] = {id, dx, dy, mode, flags, enemy, line, in_town},",
        "//   want_struck_id, want_bolt_x, want_bolt_y, want_last_id_after.",
    ]
    for case, res in rows:
        padded = list(case.targets) + [TargetSpec(0, 0, 0, 0, 0, 0, 0, 0)] * (5 - len(case.targets))
        t_str = ", ".join(
            f"{{{t.unit_id}, {t.dx}, {t.dy}, {t.mode}, {t.flags}, {t.enemy}, {t.line}, {t.in_town}}}"
            for t in padded
        )
        lines.append(
            f'{{"{case.name}", {case.radius}, {case.last_id}, {case.caster_in_town}, {len(case.targets)}, '
            f"{{{t_str}}}, {res.struck_id}, {res.bolt_x}, {res.bolt_y}, {res.last_id_after}}},"
        )
    return "\n".join(lines) + "\n"


def run_all(
    harness: ThunderStormHarness | None = None,
    mutation: str | None = None,
) -> list[tuple[CaseSpec, CaseResult]]:
    if harness is None:
        harness = ThunderStormHarness(mutation=mutation)
    else:
        harness.mutation = mutation
    rows: list[tuple[CaseSpec, CaseResult]] = []
    for case in CASES:
        got = harness.run(case)
        want = expected_for(case)
        if got != want:
            raise AssertionError(f"{case.name}: got {got}, want {want}")
        rows.append((case, got))
    return rows


def main() -> int:
    harness = ThunderStormHarness()
    if "--inc" in sys.argv:
        sys.stdout.write(format_inc(run_all(harness)))
        return 0
    rows = run_all(harness)
    print(f"PASS {len(rows)}/{len(CASES)}")
    if "--mutation-check" in sys.argv:
        mutations = (
            "no_los_skip",
            "no_reset_last",
            "no_town_room_skip",
            "ignore_enemy_flag",
            "wrong_radius_zero",
        )
        for mut in mutations:
            try:
                run_all(harness, mutation=mut)
            except AssertionError:
                continue
            raise AssertionError(f"mutation {mut!r} was not caught!")
        print(f"MUTATION PASS {len(mutations)}/{len(mutations)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
