# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00575d90 -> FUN_00575720 -> FUN_00575850 -> FUN_00575c70.

Runs eleven native Game.exe 1.14d PlayerPets functions in Unicorn:
  FUN_00575d90 (pet_add)
  FUN_00575720 (pets_release_group)
  FUN_00575850 (pet_set_max)
  FUN_00575c70 (pet_list_add)
  FUN_005750e0 (pet_remove_by_id)
  FUN_00574850 (pet_list_unlink)
  FUN_005747b0 (pet_head_id)
  FUN_00574a20 (pet_find_row_by_id)
  FUN_00574ec0 (pet_first_unit)
  FUN_00574540 (pet_slot)
  FUN_006221a0 (player_data)

Only the six low-level engine boundaries are hooked:
  0x552f60 (unit lookup by id), 0x5538d0 (client broadcast),
  0x574450 (pet unit release/kill), 0x40b430 / 0x40b480 (node pool alloc/free),
  and 0x575900 (max rebuild when slot.max == 0).

Usage:
  python pet_group_release.py [--exe /path/to/Game.exe] [--mutation-check] [--inc]
"""

import argparse
import sys
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDX

import emu

# Stock 1.14d PetType.txt group column (rows 0..19):
# spiritwolf (11), fenris (12), and grizzly (15) share group 1; all others are 0.
STOCK_GROUPS = (
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 1, 1, 0, 0, 1, 0, 0, 0, 0,
)

# Synthetic 11-row group table exercising positive groups (1 on rows 2..3,
# 2 on rows 4..5), row 0 with group 1, two distinct group 0 rows (6, 8), and
# two negative signed 16-bit group (-1) rows (9, 10). Rows 1 ("single") and
# 7 ("hireable") have hardcoded guards in FUN_00575850 and are left unused.
SYNTH_GROUPS = (1, 0, 1, 1, 2, 2, 0, 0, 0, -1, -1)

PET_TYPE_STRIDE = 0xE0
PET_SLOT_STRIDE = 0x0C
DATA_TABLES_PTR = 0x744304


def make_oracle(exe_path):
    machine = emu.Emu(str(exe_path))
    game = machine.alloc(0x80)
    pool = machine.alloc(0x40)
    owner = machine.alloc(0x100)
    pdata = machine.alloc(0x80)
    pet_list_table = machine.alloc(0x20)
    data_tables = machine.alloc(0xC20)
    max_rows = 32
    pet_types_buf = machine.alloc(max_rows * PET_TYPE_STRIDE)
    pet_slots_buf = machine.alloc(max_rows * PET_SLOT_STRIDE)
    # Fixed pool of unit structs and node blocks reset between scenarios.
    unit_arena = machine.alloc(64 * 0x100)
    node_arena = machine.alloc(256 * 0x20)

    state = {
        "live_units": {},  # pet_id -> unit_addr
        "released": [],
        "broadcasts": [],
        "next_node": 0,
        "next_unit": 0,
        "rebuild_calls": 0,
    }

    def hook_find(cur):
        unit_type = cur.mu.reg_read(UC_X86_REG_EDX)
        unit_id = cur.arg(0)
        if unit_type == 1:
            return state["live_units"].get(unit_id, 0)
        return 0

    def hook_broadcast(cur):
        cb = cur.mu.reg_read(UC_X86_REG_EDX)
        ev_ptr = cur.arg(0)
        pet_id = cur.r32(ev_ptr)
        state["broadcasts"].append((cb, pet_id))
        return 0

    def hook_release(cur):
        pet_id = cur.mu.reg_read(UC_X86_REG_EBX)
        state["released"].append(pet_id)
        state["live_units"].pop(pet_id, None)
        return 0

    def hook_alloc(cur):
        size = cur.mu.reg_read(UC_X86_REG_EDX)
        assert size <= 0x20, f"unexpected node alloc size {size}"
        idx = state["next_node"]
        assert idx < 256, "node arena exhausted"
        state["next_node"] = idx + 1
        return node_arena + idx * 0x20

    def hook_free(_cur):
        return 0

    def hook_rebuild(_cur):
        state["rebuild_calls"] += 1
        return 0

    machine.hook(0x552F60, hook_find, 1)
    machine.hook(0x5538D0, hook_broadcast, 1)
    machine.hook(0x574450, hook_release, 0)
    machine.hook(0x40B430, hook_alloc, 3)
    machine.hook(0x40B480, hook_free, 3)
    machine.hook(0x575900, hook_rebuild, 0)

    machine.w32(DATA_TABLES_PTR, data_tables)
    machine.view("game", game).pool = pool
    machine.view("data_tables", data_tables).pet_types = pet_types_buf
    machine.view("player_data", pdata).pet_lists = pet_list_table
    machine.view("pet_list_table", pet_list_table).slots = pet_slots_buf

    def reset(groups, owner_type=0, null_owner=False):
        count = len(groups)
        assert count <= max_rows
        machine.mu.mem_write(pet_types_buf, bytes(count * PET_TYPE_STRIDE))
        machine.mu.mem_write(pet_slots_buf, bytes(count * PET_SLOT_STRIDE))
        machine.mu.mem_write(owner, bytes(0x100))
        machine.view("data_tables", data_tables).pet_type_count = count
        for i, grp in enumerate(groups):
            row_view = machine.view("pet_type", pet_types_buf + i * PET_TYPE_STRIDE)
            row_view.group = grp & 0xFFFF
            row_view.base_max = 1 if i in (1, 7) else 0
        owner_view = machine.view("unit", owner)
        owner_view.type = owner_type
        owner_view.id = 1
        owner_view.data = pdata
        state["live_units"].clear()
        state["released"].clear()
        state["broadcasts"].clear()
        state["next_node"] = 0
        state["next_unit"] = 0
        state["rebuild_calls"] = 0
        return 0 if null_owner else owner

    def make_pet(pet_id, mon_class=100):
        idx = state["next_unit"]
        assert idx < 64, "unit arena exhausted"
        state["next_unit"] = idx + 1
        addr = unit_arena + idx * 0x100
        machine.mu.mem_write(addr, bytes(0x100))
        u = machine.view("unit", addr)
        u.type = 1
        u["class"] = mon_class
        u.id = pet_id
        u.flags = 0x80000000
        state["live_units"][pet_id] = addr
        return addr

    def snapshot(row_count):
        out = []
        for row in range(row_count):
            slot = machine.view("pet_slot", pet_slots_buf + row * PET_SLOT_STRIDE)
            ids = []
            node_addr = slot.head
            while node_addr:
                node = machine.view("pet_node", node_addr)
                ids.append(node.pet_id)
                node_addr = node.next
            assert len(ids) == slot.count, f"row {row}: list len {len(ids)} != count {slot.count}"
            for pid in ids:
                out.append((row, pid))
        return out

    def run_sequence(groups, steps, owner_type=0, null_owner=False):
        owner_ptr = reset(groups, owner_type=owner_type, null_owner=null_owner)
        for pet_id, row, pet_max in steps:
            pet_ptr = make_pet(pet_id)
            machine.call(0x575D90, pet_ptr, row, pet_max, ecx=game, edx=owner_ptr)
        return snapshot(len(groups)), list(state["released"])

    return run_sequence


def model_sequence(groups, steps, owner_type=0, null_owner=False, mutation=None):
    """Reference model matching FUN_00575d90 -> FUN_00575720 -> FUN_00575850 -> FUN_00575c70."""
    count = len(groups)
    slots = [[] for _ in range(count)]
    maxima = [0] * count
    released = []

    for pet_id, row, pet_max in steps:
        if null_owner or owner_type != 0:
            continue
        if mutation == "allow_row0":
            if row < 0 or row >= count:
                continue
        else:
            if row <= 0 or row >= count:
                continue

        # FUN_00575720: pets_release_group
        grp = groups[row]
        if mutation == "unsigned_neg_group":
            grp = grp & 0xFFFF
        if mutation != "no_group_release":
            trigger = (grp >= 0) if mutation == "group0_releases" else (grp > 0)
            if trigger:
                for other in range(count):
                    if other == row and mutation != "wipe_self_row":
                        continue
                    other_grp = (groups[other] & 0xFFFF) if mutation == "unsigned_neg_group" else groups[other]
                    if other_grp == grp:
                        while slots[other]:
                            released.append(slots[other].pop(0))

        # FUN_00575850: pet_set_max
        if row != 1 or pet_max == 1:
            maxima[row] = pet_max
            if row != 7:
                while len(slots[row]) > pet_max and slots[row]:
                    idx = -1 if mutation == "shed_newest" else 0
                    released.append(slots[row].pop(idx))

        # FUN_00575c70: pet_list_add
        if maxima[row] == 0:
            released.append(pet_id)
            continue
        if len(slots[row]) == maxima[row]:
            idx = -1 if mutation == "shed_newest" else 0
            released.append(slots[row].pop(idx))
        slots[row].append(pet_id)

    surviving = [(r, pid) for r in range(count) for pid in slots[r]]
    return surviving, released


def build_cases():
    """Curated sequences for both stock 1.14d PetType.txt and synthetic group tables."""
    # (name, groups, steps[(pet_id, row, max)], owner_type, null_owner, d2d_case)
    # Note: d2d_case=True marks scenarios replayed through Fight::summon_one
    # (valid player owner; no row-1 max!=1 quirk; max >= 1).
    cases = [
        (
            "stock_spiritwolf_cap_sheds_oldest",
            STOCK_GROUPS,
            [(1, 11, 3), (2, 11, 3), (3, 11, 3), (4, 11, 3)],
            0, False, True,
        ),
        (
            "stock_spiritwolf_to_fenris_releases_all_wolves",
            STOCK_GROUPS,
            [(1, 11, 3), (2, 11, 3), (3, 11, 3), (4, 12, 3)],
            0, False, True,
        ),
        (
            "stock_fenris_to_grizzly_releases_all_dire_wolves",
            STOCK_GROUPS,
            [(1, 12, 3), (2, 12, 3), (3, 12, 3), (4, 15, 1)],
            0, False, True,
        ),
        (
            "stock_grizzly_to_spiritwolf_releases_grizzly",
            STOCK_GROUPS,
            [(1, 15, 1), (2, 11, 3), (3, 11, 3)],
            0, False, True,
        ),
        (
            "stock_druid_full_zoo_preserves_group0_pets",
            STOCK_GROUPS,
            [
                (1, 13, 1),  # totem (Oak Sage, group 0)
                (2, 10, 5),  # raven (group 0)
                (3, 14, 1),  # vine (group 0)
                (4, 11, 3),  # spiritwolf (group 1)
                (5, 11, 3),  # spiritwolf (group 1)
                (6, 15, 1),  # grizzly (group 1) -> releases 4, 5 only
                (7, 10, 5),  # raven (group 0) -> releases nothing
            ],
            0, False, True,
        ),
        (
            "stock_group0_golem_skeleton_coexist_with_group1",
            STOCK_GROUPS,
            [
                (1, 3, 1),   # golem (group 0)
                (2, 4, 3),   # skeleton (group 0)
                (3, 4, 3),   # skeleton (group 0)
                (4, 11, 3),  # spiritwolf (group 1)
                (5, 12, 3),  # fenris (group 1) -> releases 4 only
            ],
            0, False, True,
        ),
        (
            "stock_lower_max_sheds_oldest_then_replaces",
            STOCK_GROUPS,
            [(1, 11, 3), (2, 11, 3), (3, 11, 3), (4, 11, 1)],
            0, False, True,
        ),
        (
            "stock_row0_none_ignored",
            STOCK_GROUPS,
            [(1, 11, 3), (2, 0, 1), (3, 13, 1)],
            0, False, True,
        ),
        (
            "synth_two_positive_groups_independent",
            SYNTH_GROUPS,
            [
                (1, 2, 2),  # group 1
                (2, 2, 2),  # group 1
                (3, 4, 2),  # group 2
                (4, 6, 2),  # group 0
                (5, 5, 2),  # group 2 -> releases 3 only
                (6, 3, 1),  # group 1 -> releases 1, 2 only
            ],
            0, False, True,
        ),
        (
            "synth_negative_group_never_releases",
            SYNTH_GROUPS,
            [(1, 9, 2), (2, 10, 2), (3, 9, 2)],
            0, False, True,
        ),
        (
            "synth_row0_with_group1_still_rejected",
            SYNTH_GROUPS,
            [(1, 2, 2), (2, 0, 1), (3, 2, 2)],
            0, False, True,
        ),
        (
            "synth_group0_never_releases_other_group0",
            SYNTH_GROUPS,
            [(1, 6, 2), (2, 8, 2), (3, 6, 2)],
            0, False, True,
        ),
        # Native-only guard cases for FUN_00575d90:
        (
            "guard_non_player_owner_noop",
            STOCK_GROUPS,
            [(1, 11, 3), (2, 12, 3)],
            1, False, False,
        ),
        (
            "guard_null_owner_noop",
            STOCK_GROUPS,
            [(1, 11, 3), (2, 12, 3)],
            0, True, False,
        ),
        (
            "guard_out_of_range_rows_noop",
            STOCK_GROUPS,
            [(1, 11, 3), (2, -1, 1), (3, 20, 1)],
            0, False, False,
        ),
    ]
    return cases


def emit_inc(run_sequence, cases):
    print("// Generated by tools/emu/pet_group_release.py --inc (Game.exe 1.14d FUN_00575d90/FUN_00575720).")
    print("// Each row: { name, groups, steps{row, max}, expected_rows_in_summon_order }.")
    print("// Only rows with d2d Fight::summon_one parity (player owner, max >= 1) are frozen here.")
    for name, groups, steps, owner_type, null_owner, d2d_case in cases:
        if not d2d_case:
            continue
        surviving, _released = run_sequence(groups, steps, owner_type=owner_type, null_owner=null_owner)
        # Sort surviving by pet_id (creation order = actor->pets order in d2d)
        # Note: row 0 ("none") pets are not stored in Game.exe's PetType lists,
        # whereas d2d keeps untracked summons (like Bone Wall) in actor->pets.
        # Filter out row 0 from expected_tracked in C++ or track only row > 0.
        surviving_by_birth = sorted(surviving, key=lambda pair: pair[1])
        grp_str = ", ".join(str(g) for g in groups)
        step_str = ", ".join(f"{{{r}, {m}}}" for _pid, r, m in steps)
        exp_str = ", ".join(f"{{{r}, {pid}}}" for r, pid in surviving_by_birth)
        print(f'{{"{name}", {{{grp_str}}}, {{{step_str}}}, {{{exp_str}}}}},')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, default=Path("/game/Game.exe"))
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--inc", action="store_true")
    args = parser.parse_args()

    run_sequence = make_oracle(args.exe)
    cases = build_cases()

    if args.inc:
        emit_inc(run_sequence, cases)
        return

    # Deterministic pseudo-random sweep over 120 multi-step sequences.
    extra_cases = []
    seed = 0x575720
    for idx in range(120):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        groups = STOCK_GROUPS if (idx % 2 == 0) else SYNTH_GROUPS
        row_pool = (0, 3, 4, 10, 11, 12, 13, 14, 15) if groups is STOCK_GROUPS else (0, 2, 3, 4, 5, 6, 8, 9, 10)
        steps = []
        for pid in range(1, 10):
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            row = row_pool[seed % len(row_pool)]
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            pet_max = 1 + (seed % 3)
            steps.append((pid, row, pet_max))
        extra_cases.append((f"sweep_{idx}", groups, steps, 0, False, False))

    all_cases = cases + extra_cases
    oracle_results = []
    for name, groups, steps, owner_type, null_owner, _ in all_cases:
        got = run_sequence(groups, steps, owner_type=owner_type, null_owner=null_owner)
        exp = model_sequence(groups, steps, owner_type=owner_type, null_owner=null_owner)
        if got != exp:
            print(f"FAIL {name}: game.exe={got} model={exp}", file=sys.stderr)
            sys.exit(1)
        oracle_results.append((name, groups, steps, owner_type, null_owner, got))

    print(
        f"PASS {len(all_cases)}/{len(all_cases)} "
        "(11 native functions: FUN_00575d90, FUN_00575720, FUN_00575850, "
        "FUN_00575c70, FUN_005750e0, FUN_00574850, FUN_005747b0, "
        "FUN_00574a20, FUN_00574ec0, FUN_00574540, FUN_006221a0; "
        "6 engine boundary hooks)"
    )

    if args.mutation_check:
        mutations = (
            "no_group_release",
            "group0_releases",
            "unsigned_neg_group",
            "wipe_self_row",
            "allow_row0",
            "shed_newest",
        )
        caught = 0
        for mut in mutations:
            hit = False
            for _name, groups, steps, owner_type, null_owner, got in oracle_results:
                if model_sequence(groups, steps, owner_type=owner_type, null_owner=null_owner, mutation=mut) != got:
                    hit = True
                    break
            if not hit:
                print(f"MUTATION SURVIVED: {mut}", file=sys.stderr)
                sys.exit(1)
            caught += 1
        print(f"MUTATION PASS {caught}/{len(mutations)}")


if __name__ == "__main__":
    main()
