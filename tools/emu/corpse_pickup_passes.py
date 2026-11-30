# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: FUN_00562f30
"""Multi-pass corpse item pickup oracle: FUN_00562f30 (ItemMode.cpp) and FUN_0055f240.

Runs stock Game.exe's FUN_00562f30 (0x562f30..0x563349) and FUN_0055f240 natively
in Unicorn with simulated player/corpse inventories, dynamic Str/Dex updates on
FUN_0055c2c0, requirement checks (FUN_0062eaf0), body-slot placement (FUN_0055f2d0),
Phase 2 auto-equip (FUN_00562e00), belt placement (FUN_0062bad0 / FUN_0063c790),
and inventory grid capacity (FUN_005600a0).

Modes:
    emu-python corpse_pickup_passes.py                    # verify Game.exe vs Python model
    emu-python corpse_pickup_passes.py --mutation-check   # prove mutations break the diff
    emu-python corpse_pickup_passes.py --inc              # emit tests/corpse_pickup_passes_cases.inc
"""
import argparse
import random
import sys

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ESI

from emu import Emu

FN_TAKE_CORPSE_ITEMS = 0x562F30
FN_OTHER_SIDE = 0x55F240
# Both FUN_00562f30 and FUN_0055f240 run natively in Game.exe (no hook on FUN_0055f240).
# Hooks for FUN_0062eaf0, FUN_0055f2d0, FUN_00562e00, FUN_0062bad0, FUN_0063c790, and
# FUN_005600a0 supply simulated inventory/placement rules; agreement therefore validates
# FUN_00562f30's two-phase pass structure, deferral, and switch-slot mode-4 stat skip
# (plus FUN_0055f240's slot mapping, also verified directly), not the hooked callees.

# Item kinds for compatibility / slot rules.
KIND_ARMOR = 0   # single fixed body slot (head 1, neck 2, torso 3, belt 8, feet 9, gloves 10)
KIND_RING = 1    # slots 6 / 7
KIND_WEAPON = 2  # slots 4 / 5 (switch 11 / 12)
KIND_SHIELD = 3  # slots 4 / 5 (switch 11 / 12)
KIND_BOW = 4     # slots 4 / 5 (switch 11 / 12), incompatible with shield/weapon
KIND_POTION = 5  # beltable (no body slot)

# Fixed body slots per kind/item (0 = none).
# Item tuple: (item_id, corpse_slot, kind, default_slot, req_str, req_dex, add_str, add_dex)
# corpse_slot == 0 means stored on corpse inventory (e.g. cursor item at death).


def other_side(slot):
    pairs = {4: 5, 5: 4, 6: 7, 7: 6, 11: 12, 12: 11}
    return pairs.get(slot, 0)


def corpse_slot(slot, taken, other_taken):
    other = other_side(slot)
    if not taken:
        return slot
    if other == 0:
        return 0
    return -1 if other_taken else other


def hands_ok(kind_a, kind_b):
    if KIND_BOW in (kind_a, kind_b):
        return False
    if kind_a == KIND_WEAPON and kind_b == KIND_WEAPON:
        return False
    if kind_a == KIND_SHIELD and kind_b == KIND_SHIELD:
        return False
    return True


def body_slots_for(item):
    _, _, kind, default_slot, _, _, _, _ = item
    if kind == KIND_RING:
        return (6, 7)
    if kind in (KIND_WEAPON, KIND_SHIELD, KIND_BOW):
        return (4, 5)
    if kind == KIND_ARMOR and 1 <= default_slot <= 10:
        return (default_slot, default_slot)
    return (0, 0)


def auto_equip_slot(player_body, item, cur_str, cur_dex):
    _, _, kind, _, req_str, req_dex, _, _ = item
    if cur_str < req_str or cur_dex < req_dex:
        return -1
    first, second = body_slots_for(item)
    if first == 0:
        return -1
    if first == second:
        return -1 if first in player_body else first
    first_item = player_body.get(first)
    second_item = player_body.get(second)
    if kind == KIND_RING:
        if first_item is None:
            return first
        return second if second_item is None else -1
    if first_item is None:
        return first if (second_item is None or hands_ok(kind, second_item[2])) else -1
    return second if (second_item is None and hands_ok(kind, first_item[2])) else -1


def model_take_corpse(base_str, base_dex, inv_cap, belt_cap, player_worn, corpse_items, bug=None):
    """Python model of FUN_00562f30's pass control flow (sharing the hooks' simulated callee rules)."""
    player_body = {slot: item for slot, item in player_worn}
    cur_str = base_str + sum(it[6] for s, it in player_body.items() if 1 <= s <= 10)
    cur_dex = base_dex + sum(it[7] for s, it in player_body.items() if 1 <= s <= 10)

    corpse_body = {}
    corpse_list = []
    for item in corpse_items:
        corpse_list.append(item)
        if 1 <= item[1] <= 12:
            corpse_body[item[1]] = item

    inv_items = []
    belt_items = []
    wield_enters = []

    def can_wear(item):
        return cur_str >= item[4] and cur_dex >= item[5]

    def put_inv(item):
        if len(inv_items) < inv_cap:
            inv_items.append(item[0])
            return True
        return False

    # Phase 1: repeated passes over body slots 1..12
    passes = 0
    while True:
        passes += 1
        unmoved = 0
        moved_any = False
        for slot in range(1, 13):
            item = corpse_body.get(slot)
            if item is None:
                continue
            unmoved += 1
            if not can_wear(item):
                if bug == "dump_unwearable_pass1":
                    if put_inv(item):
                        del corpse_body[slot]
                        corpse_list.remove(item)
                        unmoved -= 1
                        moved_any = True
                continue
            taken = slot in player_body
            other = other_side(slot)
            other_taken = other != 0 and other in player_body
            to_slot = corpse_slot(slot, taken, other_taken)
            fits = to_slot > 0
            base_slot = slot - 7 if slot >= 11 else slot
            if fits and base_slot in (4, 5):
                paired = player_body.get(other_side(to_slot))
                if paired is not None:
                    fits = hands_ok(item[2], paired[2])
            if fits:
                player_body[to_slot] = item
                if to_slot <= 10 or bug == "switch_grants_stats":
                    wield_enters.append(item[0])
                    cur_str += item[6]
                    cur_dex += item[7]
                del corpse_body[slot]
                corpse_list.remove(item)
                unmoved -= 1
                moved_any = True
            else:
                if put_inv(item):
                    del corpse_body[slot]
                    corpse_list.remove(item)
                    unmoved -= 1
                    moved_any = True
        if bug == "single_pass":
            break
        if unmoved == 0 or not moved_any:
            break

    # Phase 2: leftover items on corpse (auto-equip / belt sub-pass, then inventory sub-pass)
    inv_phase = 1 if bug in ("skip_phase2_autoequip", "phase2_inv_before_autoequip") else 0
    all_moved = 1
    while corpse_list:
        moved = 0
        all_moved = 1
        for item in list(corpse_list):
            if bug != "skip_phase2_autoequip":
                ae = auto_equip_slot(player_body, item, cur_str, cur_dex)
                if ae > 0:
                    player_body[ae] = item
                    wield_enters.append(item[0])
                    cur_str += item[6]
                    cur_dex += item[7]
                    corpse_list.remove(item)
                    if item[1] in corpse_body and corpse_body[item[1]] is item:
                        del corpse_body[item[1]]
                    moved += 1
                    continue
            if bug != "skip_phase2_belt" and item[2] == KIND_POTION and len(belt_items) < belt_cap:
                belt_items.append(item[0])
                corpse_list.remove(item)
                moved += 1
                continue
            if inv_phase != 0:
                if put_inv(item):
                    corpse_list.remove(item)
                    if item[1] in corpse_body and corpse_body[item[1]] is item:
                        del corpse_body[item[1]]
                    moved += 1
                else:
                    all_moved = 0
        if moved == 0:
            if inv_phase != 0:
                break
            inv_phase = 1
            if not corpse_list:
                break

    # Record final placement of each corpse item, checking every item lands in exactly one place.
    inv_pos = {iid: idx for idx, iid in enumerate(inv_items)}
    belt_pos = {iid: idx for idx, iid in enumerate(belt_items)}
    corpse_ids = {item[0] for item in corpse_list}
    eq_slot = {}
    for slot, item in player_body.items():
        if any(c[0] == item[0] for c in corpse_items):
            assert item[0] not in eq_slot, f"duplicate equipped item {item[0]}"
            eq_slot[item[0]] = slot
    placements = []
    for item in corpse_items:
        iid = item[0]
        where = (iid in eq_slot) + (iid in belt_pos) + (iid in inv_pos) + (iid in corpse_ids)
        assert where == 1, f"model item {iid} in {where} destinations"
        if iid in eq_slot:
            placements.append((iid, "eq", eq_slot[iid]))
        elif iid in belt_pos:
            placements.append((iid, "belt", belt_pos[iid]))
        elif iid in inv_pos:
            placements.append((iid, "inv", inv_pos[iid]))
        else:
            placements.append((iid, "corpse", 0))
    return (all_moved, tuple(placements), tuple(wield_enters))


class CorpseOracle:
    """Runs Game.exe's FUN_00562f30 + FUN_0055f240 in Unicorn."""

    def __init__(self):
        self.e = Emu()
        e = self.e
        self.game = e.alloc(0x100)
        self.player = e.alloc(0x100)
        self.corpse = e.alloc(0x100)
        self.player_inv = e.alloc(0x40)
        self.corpse_inv = e.alloc(0x40)
        e.w32(self.player + 0x00, 0)  # player unit type 0
        e.w32(self.player + 0x60, self.player_inv)
        e.w32(self.corpse + 0x60, self.corpse_inv)
        self.item_pool = [e.alloc(0x100) for _ in range(32)]
        self.state = {}
        self._install_hooks()

    def _install_hooks(self):
        e = self.e

        # FUN_0063bde0(inv, slot) -> item_ptr or 0 (2 stack args)
        def h_get_body(em):
            inv, slot = em.arg(0), em.arg(1)
            table = self.state["player_body"] if inv == self.player_inv else self.state["corpse_body"]
            return table.get(slot, 0)

        # FUN_0062eaf0(item, player, 0, 0, 0, 0) -> can_wear (6 stack args)
        def h_can_wear(em):
            item = self.state["items"][em.arg(0)]
            return int(self.state["str"] >= item[4] and self.state["dex"] >= item[5])

        # FUN_0055f2d0(ecx=player, edx=item, &A, &B, &to_slot) -> fits (3 stack args)
        def h_corpse_fit(em):
            item_ptr = em.mu.reg_read(UC_X86_REG_EDX)
            a_item = em.r32(em.arg(0))
            b_item = em.r32(em.arg(1))
            slot_ptr = em.arg(2)
            slot = em.r32(slot_ptr)
            to_slot = corpse_slot(slot, a_item != 0, b_item != 0)
            fits = to_slot > 0
            base_slot = slot - 7 if slot >= 11 else slot
            if fits and base_slot in (4, 5):
                paired_ptr = self.state["player_body"].get(other_side(to_slot), 0)
                if paired_ptr:
                    fits = hands_ok(self.state["items"][item_ptr][2], self.state["items"][paired_ptr][2])
            if fits:
                em.w32(slot_ptr, to_slot)
                return 1
            return 0

        # FUN_005600a0(edi=player, esi=item, game, 0, 0, file, line) -> placed (5 stack args)
        def h_put_inv(em):
            item_ptr = em.mu.reg_read(UC_X86_REG_ESI)
            if len(self.state["inv"]) < self.state["inv_cap"]:
                self.state["inv"].append(self.state["items"][item_ptr][0])
                if item_ptr in self.state["corpse_list"]:
                    self.state["corpse_list"].remove(item_ptr)
                for s, p in list(self.state["corpse_body"].items()):
                    if p == item_ptr:
                        del self.state["corpse_body"][s]
                return 1
            return 0

        # FUN_0063bdb0(player_inv, item, to_slot) -> 1 (3 stack args)
        def h_put_body(em):
            inv, item_ptr, slot = em.arg(0), em.arg(1), em.arg(2)
            if inv == self.player_inv:
                self.state["player_body"][slot] = item_ptr
            return 1

        # FUN_0063b210(player_inv, item, mode) -> 1 (3 stack args)
        def h_inv_add(em):
            _inv, item_ptr, mode = em.arg(0), em.arg(1), em.arg(2)
            if mode == 2:
                self.state["belt"].append(self.state["items"][item_ptr][0])
            if item_ptr in self.state["corpse_list"]:
                self.state["corpse_list"].remove(item_ptr)
            return 1

        # FUN_0063ad90(corpse_inv, item) -> item (2 stack args)
        def h_inv_remove(em):
            item_ptr = em.arg(1)
            if item_ptr in self.state["corpse_list"]:
                self.state["corpse_list"].remove(item_ptr)
            return item_ptr

        # FUN_0063be30(inv, slot) -> 1 (2 stack args)
        def h_clear_body(em):
            inv, slot = em.arg(0), em.arg(1)
            table = self.state["player_body"] if inv == self.player_inv else self.state["corpse_body"]
            table.pop(slot, None)
            return 1

        # FUN_0063d1d0(player_inv, item) -> wield_enters (2 stack args)
        def h_wield_enters(em):
            self.state["wield_enters"].append(self.state["items"][em.arg(1)][0])
            return 0

        # FUN_0055c2c0(ecx=game, edx=item, player, 0) -> apply stats (2 stack args)
        def h_apply_stats(em):
            item = self.state["items"][em.mu.reg_read(UC_X86_REG_EDX)]
            self.state["str"] += item[6]
            self.state["dex"] += item[7]
            return 0

        # FUN_0063b2c0(corpse_inv) -> first node (1 stack arg)
        def h_first_item(_em):
            lst = self.state["corpse_list"]
            return lst[0] if lst else 0

        # FUN_0063dfa0(node) -> next node (1 stack arg)
        def h_next_item(em):
            node = em.arg(0)
            lst = self.state["corpse_list"]
            if node in lst:
                idx = lst.index(node)
                return lst[idx + 1] if idx + 1 < len(lst) else 0
            return 0

        # FUN_0063dfd0(node) -> item (1 stack arg)
        def h_node_item(em):
            return em.arg(0)

        # FUN_00562e00(ecx=game, edx=player, item, 0) -> auto_equip (2 stack args)
        def h_auto_equip(em):
            item_ptr = em.arg(0)
            item = self.state["items"][item_ptr]
            pbody_items = {s: self.state["items"][p] for s, p in self.state["player_body"].items()}
            slot = auto_equip_slot(pbody_items, item, self.state["str"], self.state["dex"])
            if slot > 0:
                self.state["player_body"][slot] = item_ptr
                self.state["wield_enters"].append(item[0])
                self.state["str"] += item[6]
                self.state["dex"] += item[7]
                if item_ptr in self.state["corpse_list"]:
                    self.state["corpse_list"].remove(item_ptr)
                for s, p in list(self.state["corpse_body"].items()):
                    if p == item_ptr:
                        del self.state["corpse_body"][s]
                return 1
            return 0

        # FUN_0062bad0(item) -> beltable (1 stack arg)
        def h_beltable(em):
            return int(self.state["items"][em.arg(0)][2] == KIND_POTION)

        # FUN_0063c790(player_inv, item) -> fits in belt (2 stack args)
        def h_belt_fits(_em):
            return int(len(self.state["belt"]) < self.state["belt_cap"])

        e.hook(0x63BDE0, h_get_body, 2)
        e.hook(0x62EAF0, h_can_wear, 6)
        e.hook(0x55F2D0, h_corpse_fit, 3)
        e.hook(0x5600A0, h_put_inv, 5)
        e.hook(0x63BDB0, h_put_body, 3)
        e.hook(0x63B210, h_inv_add, 3)
        e.hook(0x63AD90, h_inv_remove, 2)
        e.hook(0x63BE30, h_clear_body, 2)
        e.hook(0x63D1D0, h_wield_enters, 2)
        e.hook(0x55C2C0, h_apply_stats, 2)
        e.hook(0x63B2C0, h_first_item, 1)
        e.hook(0x63DFA0, h_next_item, 1)
        e.hook(0x63DFD0, h_node_item, 1)
        e.hook(0x562E00, h_auto_equip, 2)
        e.hook(0x62BAD0, h_beltable, 1)
        e.hook(0x63C790, h_belt_fits, 2)

        e.stub(1, {0x55CC90: 1})
        e.stub(0, {
            0x558530: 0,
            0x558580: 0,
            0x6280D0: 3,
            0x63C180: 2,
            0x627D70: 2,
            0x624690: 2,
            0x628170: 3,
            0x63CC70: 2,
            0x621000: 2,
            0x628280: 2,
            0x55C270: 0,
            0x55C5C0: 0,
            0x543D80: 1,
            0x55C110: 1,
            0x62FF70: 2,
            0x55DBC0: 1,
        })

    def run(self, base_str, base_dex, inv_cap, belt_cap, player_worn, corpse_items):
        e = self.e
        items_by_ptr = {}
        player_body = {}
        corpse_body = {}
        corpse_list = []
        pool_idx = 0

        for slot, item in player_worn:
            ptr = self.item_pool[pool_idx]
            pool_idx += 1
            e.w32(ptr + 0xC4, 0)
            items_by_ptr[ptr] = item
            player_body[slot] = ptr

        corpse_ptrs = {}
        for item in corpse_items:
            ptr = self.item_pool[pool_idx]
            pool_idx += 1
            e.w32(ptr + 0xC4, 0)
            items_by_ptr[ptr] = item
            corpse_ptrs[item[0]] = ptr
            corpse_list.append(ptr)
            if 1 <= item[1] <= 12:
                corpse_body[item[1]] = ptr

        cur_str = base_str + sum(items_by_ptr[p][6] for s, p in player_body.items() if 1 <= s <= 10)
        cur_dex = base_dex + sum(items_by_ptr[p][7] for s, p in player_body.items() if 1 <= s <= 10)

        self.state = {
            "items": items_by_ptr,
            "player_body": player_body,
            "corpse_body": corpse_body,
            "corpse_list": corpse_list,
            "inv": [],
            "belt": [],
            "inv_cap": inv_cap,
            "belt_cap": belt_cap,
            "str": cur_str,
            "dex": cur_dex,
            "wield_enters": [],
        }

        ret = e.call(FN_TAKE_CORPSE_ITEMS, self.corpse, ecx=self.game, edx=self.player, limit=200000)

        inv_pos = {iid: idx for idx, iid in enumerate(self.state["inv"])}
        belt_pos = {iid: idx for idx, iid in enumerate(self.state["belt"])}
        remaining_corpse = set(self.state["corpse_list"])
        eq_slot = {}
        for slot, ptr in self.state["player_body"].items():
            item = items_by_ptr[ptr]
            if item[0] in corpse_ptrs:
                assert item[0] not in eq_slot, f"duplicate equipped item {item[0]}"
                eq_slot[item[0]] = slot
        placements = []
        for item in corpse_items:
            iid = item[0]
            ptr = corpse_ptrs[iid]
            in_corpse = ptr in remaining_corpse
            where = (iid in eq_slot) + (iid in belt_pos) + (iid in inv_pos) + int(in_corpse)
            assert where == 1, f"item {iid} (ptr {ptr:#x}) in {where} destinations (eq={iid in eq_slot}, belt={iid in belt_pos}, inv={iid in inv_pos}, corpse={in_corpse})"
            if iid in eq_slot:
                placements.append((iid, "eq", eq_slot[iid]))
            elif iid in belt_pos:
                placements.append((iid, "belt", belt_pos[iid]))
            elif iid in inv_pos:
                placements.append((iid, "inv", inv_pos[iid]))
            else:
                placements.append((iid, "corpse", 0))
        return (ret, tuple(placements), tuple(self.state["wield_enters"]))

    def verify_other_side(self):
        """Independently exercise Game.exe FUN_0055f240(ecx=slot) across slots 0..15."""
        for slot in range(16):
            got = self.e.call(FN_OTHER_SIDE, ecx=slot, limit=1000)
            exp = other_side(slot)
            assert got == exp, f"FUN_0055f240({slot}): game={got} model={exp}"


def curated_cases():
    """Curated scenarios matching World::take_corpse_items differential tests."""
    # Each case: (name, base_str, base_dex, inv_cap, belt_cap, player_worn, corpse_items)
    # Item: (id, corpse_slot, kind, default_slot, req_str, req_dex, add_str, add_dex)
    return [
        (
            "one_hop_ring_unlocks_armor",
            50, 30, 8, 4,
            [],
            [
                (1, 3, KIND_ARMOR, 3, 70, 0, 0, 0),
                (2, 6, KIND_RING, 6, 0, 0, 25, 0),
            ],
        ),
        (
            "two_hop_boots_armor_helm",
            40, 30, 8, 4,
            [],
            [
                (1, 1, KIND_ARMOR, 1, 80, 0, 0, 0),
                (2, 3, KIND_ARMOR, 3, 60, 0, 20, 0),
                (3, 9, KIND_ARMOR, 9, 0, 0, 20, 0),
            ],
        ),
        (
            "three_hop_str_dex_chain",
            30, 30, 8, 4,
            [],
            [
                (1, 1, KIND_ARMOR, 1, 70, 0, 0, 0),
                (2, 3, KIND_ARMOR, 3, 0, 50, 25, 0),
                (3, 4, KIND_WEAPON, 4, 45, 0, 0, 20),
                (4, 10, KIND_ARMOR, 10, 0, 0, 15, 0),
            ],
        ),
        (
            "still_unwearable_goes_to_inventory",
            40, 30, 8, 4,
            [],
            [
                (1, 3, KIND_ARMOR, 3, 100, 0, 0, 0),
                (2, 6, KIND_RING, 6, 0, 0, 15, 0),
            ],
        ),
        (
            "still_unwearable_full_inv_stays_on_corpse",
            40, 30, 0, 4,
            [],
            [
                (1, 3, KIND_ARMOR, 3, 100, 0, 0, 0),
                (2, 6, KIND_RING, 6, 0, 0, 15, 0),
            ],
        ),
        (
            "phase1_blocked_slot_beats_phase2_unwearable_for_inv",
            40, 30, 1, 4,
            [
                (6, (101, 6, KIND_RING, 6, 0, 0, 0, 0)),
                (7, (102, 7, KIND_RING, 7, 0, 0, 0, 0)),
            ],
            [
                (1, 3, KIND_ARMOR, 3, 100, 0, 0, 0),
                (2, 6, KIND_RING, 6, 0, 0, 0, 0),
            ],
        ),
        (
            "switch_slot_str_does_not_unlock_active_armor",
            40, 30, 8, 4,
            [],
            [
                (1, 3, KIND_ARMOR, 3, 60, 0, 0, 0),
                (2, 11, KIND_WEAPON, 4, 0, 0, 30, 0),
            ],
        ),
        (
            "active_gloves_unlock_weapon_and_switch_slot",
            40, 30, 8, 4,
            [],
            [
                (1, 4, KIND_WEAPON, 4, 60, 0, 0, 0),
                (2, 10, KIND_ARMOR, 10, 0, 0, 25, 0),
                (3, 11, KIND_WEAPON, 4, 60, 0, 0, 0),
            ],
        ),
        (
            "other_side_ring_unlocks_armor",
            40, 30, 8, 4,
            [
                (6, (101, 6, KIND_RING, 6, 0, 0, 0, 0)),
            ],
            [
                (1, 3, KIND_ARMOR, 3, 60, 0, 0, 0),
                (2, 6, KIND_RING, 6, 0, 0, 25, 0),
            ],
        ),
        (
            "bow_blocked_by_worn_shield_goes_to_inventory",
            60, 60, 8, 4,
            [
                (5, (101, 5, KIND_SHIELD, 5, 0, 0, 0, 0)),
            ],
            [
                (1, 4, KIND_BOW, 4, 0, 0, 0, 0),
            ],
        ),
        (
            "cursor_str_ring_autoequips_and_unlocks_armor_in_phase2",
            40, 30, 8, 4,
            [],
            [
                (1, 3, KIND_ARMOR, 3, 60, 0, 0, 0),
                (2, 0, KIND_RING, 6, 0, 0, 25, 0),
            ],
        ),
        (
            "cursor_potion_goes_to_belt_when_room",
            40, 30, 8, 4,
            [],
            [
                (1, 0, KIND_POTION, 0, 0, 0, 0, 0),
            ],
        ),
        (
            "cursor_potion_goes_to_inventory_when_belt_full",
            40, 30, 8, 0,
            [],
            [
                (1, 0, KIND_POTION, 0, 0, 0, 0, 0),
            ],
        ),
        (
            "cursor_helm_blocked_goes_to_inventory",
            60, 30, 8, 4,
            [
                (1, (101, 1, KIND_ARMOR, 1, 0, 0, 0, 0)),
            ],
            [
                (1, 0, KIND_ARMOR, 1, 0, 0, 0, 0),
            ],
        ),
        (
            "self_str_armor_cannot_bootstrap_itself",
            40, 30, 8, 4,
            [],
            [
                (1, 3, KIND_ARMOR, 3, 60, 0, 30, 0),
            ],
        ),
        (
            "blocked_slot_in_phase1_with_full_inv_stays_on_corpse",
            60, 60, 0, 4,
            [
                (1, (101, 1, KIND_ARMOR, 1, 0, 0, 0, 0)),
            ],
            [
                (1, 1, KIND_ARMOR, 1, 0, 0, 0, 0),
            ],
        ),
        (
            "switch_slot_other_side_fallback_11_to_12",
            60, 60, 8, 4,
            [
                (11, (101, 11, KIND_SHIELD, 4, 0, 0, 0, 0)),
            ],
            [
                (1, 11, KIND_WEAPON, 4, 0, 0, 0, 0),
            ],
        ),
        (
            "switch_slot_both_taken_goes_to_inventory",
            60, 60, 8, 4,
            [
                (11, (101, 11, KIND_WEAPON, 4, 0, 0, 0, 0)),
                (12, (102, 12, KIND_SHIELD, 4, 0, 0, 0, 0)),
            ],
            [
                (1, 11, KIND_WEAPON, 4, 0, 0, 0, 0),
            ],
        ),
        (
            "phase2_defers_unwearable_until_cursor_str_ring_equips",
            40, 30, 8, 4,
            [],
            [
                (1, 0, KIND_ARMOR, 3, 60, 0, 0, 0),
                (2, 0, KIND_RING, 6, 0, 0, 25, 0),
            ],
        ),
    ]


def fuzz_cases(count=200, seed=56230):
    rng = random.Random(seed)
    armor_slots = [1, 2, 3, 8, 9, 10]
    cases = []
    for idx in range(count):
        base_str = rng.choice([20, 35, 50, 70])
        base_dex = rng.choice([20, 35, 50, 70])
        inv_cap = rng.choice([0, 1, 2, 4, 8])
        belt_cap = rng.choice([0, 1, 4])
        player_worn = []
        used_player = set()
        for _ in range(rng.randint(0, 3)):
            slot = rng.choice([1, 3, 4, 5, 6, 7, 8, 11])
            if slot in used_player:
                continue
            used_player.add(slot)
            if slot in (6, 7):
                kind = KIND_RING
            elif slot in (4, 5, 11):
                kind = rng.choice([KIND_WEAPON, KIND_SHIELD])
            else:
                kind = KIND_ARMOR
            player_worn.append((slot, (100 + len(player_worn), slot, kind, slot if slot <= 10 else 4, 0, 0, rng.choice([0, 10]), 0)))
        corpse_items = []
        used_corpse = set()
        for j in range(rng.randint(1, 6)):
            cslot = rng.choice([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12])
            if cslot != 0 and cslot in used_corpse:
                continue
            if cslot != 0:
                used_corpse.add(cslot)
            if cslot == 0:
                kind = rng.choice([KIND_ARMOR, KIND_RING, KIND_POTION])
                dslot = rng.choice(armor_slots) if kind == KIND_ARMOR else (6 if kind == KIND_RING else 0)
            elif cslot in (6, 7):
                kind, dslot = KIND_RING, cslot
            elif cslot in (4, 5, 11, 12):
                kind = rng.choice([KIND_WEAPON, KIND_SHIELD, KIND_BOW])
                dslot = 4
            else:
                kind, dslot = KIND_ARMOR, cslot
            req_str = 0 if kind == KIND_POTION else rng.choice([0, 30, 45, 60, 75, 95])
            req_dex = 0 if kind == KIND_POTION else rng.choice([0, 30, 50])
            add_str = 0 if kind == KIND_POTION else rng.choice([0, 0, 15, 25])
            add_dex = 0 if kind == KIND_POTION else rng.choice([0, 0, 15, 20])
            corpse_items.append((j + 1, cslot, kind, dslot, req_str, req_dex, add_str, add_dex))
        cases.append((f"fuzz_{idx}", base_str, base_dex, inv_cap, belt_cap, player_worn, corpse_items))
    return cases


def emit_inc(oracle):
    """Emit frozen Game.exe outcomes for C++ differential testing."""
    place_code = {"eq": 0, "belt": 1, "inv": 2, "corpse": 3}
    print("// Generated by tools/emu/corpse_pickup_passes.py --inc from Game.exe FUN_00562f30 (0x562f30).")
    print("// Do not edit by hand; re-run the generator to refresh.")
    print("// Each entry: name, base_str, base_dex, inv_cap, belt_cap, ret, player_worn, corpse_items, expected_placements.")
    print("// ItemSpec: {id, corpse_slot, kind, default_slot, req_str, req_dex, add_str, add_dex}.")
    print("// Placement: {id, dest (0=eq, 1=belt, 2=inv, 3=corpse), slot_or_order}.")
    for name, bstr, bdex, icap, bcap, pworn, citems in curated_cases():
        ret, placements, _wields = oracle.run(bstr, bdex, icap, bcap, pworn, citems)
        model_ret, model_place, _ = model_take_corpse(bstr, bdex, icap, bcap, pworn, citems)
        assert (ret, placements) == (model_ret, model_place), f"{name}: game={(ret, placements)} model={(model_ret, model_place)}"
        pw_s = ", ".join(
            f"{{{it[0]}, {s}, {it[2]}, {it[3]}, {it[4]}, {it[5]}, {it[6]}, {it[7]}}}"
            for s, it in pworn
        )
        ci_s = ", ".join(
            f"{{{it[0]}, {it[1]}, {it[2]}, {it[3]}, {it[4]}, {it[5]}, {it[6]}, {it[7]}}}"
            for it in citems
        )
        pl_s = ", ".join(
            f"{{{iid}, {place_code[dest]}, {val}}}"
            for iid, dest, val in placements
        )
        print(f'{{"{name}", {bstr}, {bdex}, {icap}, {bcap}, {ret}, {{{pw_s}}}, {{{ci_s}}}, {{{pl_s}}}}},')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mutation-check", action="store_true")
    ap.add_argument("--inc", action="store_true")
    args = ap.parse_args()

    oracle = CorpseOracle()
    oracle.verify_other_side()
    if args.inc:
        emit_inc(oracle)
        return

    all_cases = curated_cases() + fuzz_cases()
    game_results = []
    for case in all_cases:
        name, bstr, bdex, icap, bcap, pworn, citems = case
        got = oracle.run(bstr, bdex, icap, bcap, pworn, citems)
        exp = model_take_corpse(bstr, bdex, icap, bcap, pworn, citems)
        if got != exp:
            print(f"FAIL {name}: game={got} model={exp}", file=sys.stderr)
            sys.exit(1)
        game_results.append((case, got))
    print(
        f"PASS {len(game_results)}/{len(game_results)} cases "
        "(native: FUN_00562f30 + FUN_0055f240 [16/16 direct]; "
        "simulated hooks: FUN_0062eaf0/0055f2d0/00562e00/0062bad0/0063c790/005600a0)"
    )

    if args.mutation_check:
        mutations = [
            "single_pass",
            "dump_unwearable_pass1",
            "switch_grants_stats",
            "skip_phase2_autoequip",
            "phase2_inv_before_autoequip",
            "skip_phase2_belt",
        ]
        for mut in mutations:
            caught = 0
            for case, got in game_results:
                _, bstr, bdex, icap, bcap, pworn, citems = case
                bad = model_take_corpse(bstr, bdex, icap, bcap, pworn, citems, bug=mut)
                if bad != got:
                    caught += 1
            if caught == 0:
                print(f"MUTATION SURVIVED: {mut}", file=sys.stderr)
                sys.exit(1)
            print(f"  mutation {mut}: caught by {caught}/{len(game_results)} cases")
        print(f"MUTATION PASS {len(mutations)}/{len(mutations)}")


if __name__ == "__main__":
    main()
