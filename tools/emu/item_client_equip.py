# SPDX-License-Identifier: GPL-3.0-or-later
"""The client's handlers for equipped items, game.exe 1.14d: FUN_004c23e0, 4c3380, 4c3760, 4c3980 and 4c4740.

    cd tools/emu && .venv/bin/python item_client_equip.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c23e0 004c3380 004c3760 004c3980 004c4740

FUN_004c23e0 (ECX a unit) puts every worn item of its inventory back; FUN_004c3380 (S->C 0x9d action 8),
FUN_004c3760 (action 9, header flag 0x80, from FUN_004c3920), FUN_004c3980 (action 0x17, from
FUN_004c3b00) and FUN_004c4740 (action 0x11) swap or change a worn item. 3760 takes EAX the parsed header and
the packet on the stack, 3980 EAX the packet and the header on the stack (both ret 4); 3380 and 4740 take
ECX the packet. Every callee is hooked and
records its registers and stack words (item_client_rig.py); none runs for real. Not covered: what they
do (the equipment check, set lists, grids), the 0x9d dispatcher FUN_0045ec70 (read, not run) and the other
handlers of the action table. d2d reads 0x9d into maps (session/item_reconcile.cpp), with no unit,
inventory or grid of its own, so nothing is diffed.
"""
import random
import struct

import emu
import item_client_rig as rig

ALL, EQUIPPED, HAND, SWITCH, SWAP = 0x4C23E0, 0x4C3380, 0x4C3760, 0x4C3980, 0x4C4740

COMMON = ("find", "local", "gfx_a", "gfx_b", "wield_leaves", "hand_item", "place_body", "inv_remove", "set_slot",
          "wielded", "flag_test", "stats_on", "set_lists", "player_checks", "gfx_d", "free_id", "new_in",
          "cursor_set", "cursor_get", "cursor_ui", "finish")
SPECS = {
    ALL: rig.pick("gfx_a", "wield_leaves", "inv_remove", "set_slot", "wielded", "flag_test", "stats_on",
                  "set_lists", "player_checks", "usable", "head", "next_node", "node_item", "node_kind",
                  "node_slot", "release"),
    EQUIPPED: rig.pick(*COMMON, "parse", "ui_a", "ui_d", "mask", "place_tail", "set_body", "flag_set"),
    HAND: rig.pick(*COMMON, "ui_d", "mask", "place_tail", "set_body"),
    SWITCH: rig.pick("find", "mask", "gfx_a", "body_free", "hand_item", "new_in", "set_body", "grid_add",
                     "check_slot", "body_refresh", "gfx_c", "apply", "player_checks", "hand_glow", "gfx_d",
                     "mouse", "finish"),
    SWAP: rig.pick(*COMMON, "parse", "ui_d", "mask", "place_tail", "set_body", "owner_value", "owner_stat",
                   "place_check", "grid_add"),
}

MUTATIONS = ("all_skips_body", "all_removed_wrong_kind", "all_lists_first", "equip_lists_old_item",
             "equip_clears_both", "equip_flag_20_ignored", "hand_keeps_lists", "switch_cat_three",
             "switch_refresh_always", "swap_no_clear", "swap_no_requirement_test", "swap_stats_before_wield")


def u16(data, offset):
    """A header field."""
    return struct.unpack_from("<H", data, offset)[0]


def u32(data, offset):
    """A header field."""
    return struct.unpack_from("<I", data, offset)[0]


def lists_on(m, world, player, item, bent=None):
    """The wielded-weapon refresh, the requirement flag test and the item's stats, as the handlers run them."""
    if world["types"].get(player) == 0:
        m("wielded", world["inventory"])
    if not m("flag_test", item, 0x100, 0x96, rig.FILE_NAME):
        m("stats_on", player, item)


def model_all(m, world, case):
    """0x4c23e0: each inventory node's item that is worn, or a usable carried one, is taken out and put back."""
    unit = world["unit"]
    if not unit:
        return
    inventory = world["inventory"] if case["inventory"] else 0
    if not inventory:
        return
    node = m("head", inventory)
    while node:
        following = m("next_node", node)
        item = m("node_item", node)
        if not item:
            m.stop(0xD4F)
        if (m("node_kind", node) == 3 and not m.bent("all_skips_body")) or (
                m("node_kind", node) == 1 and m("usable", item, unit)):
            m("gfx_a", unit)
            m("wield_leaves", inventory, item)
            removed = m("inv_remove", inventory, item)
            if not removed:
                m.stop(0xD5A)
            if removed != item:
                m.stop(0xD5B)
            kind = m("node_kind", node)
            if kind == (1 if m.bent("all_removed_wrong_kind") else 3):
                slot = m("node_slot", inventory, item)
                m("set_slot", inventory, slot)
            if m.bent("all_lists_first"):
                lists_on(m, world, unit, removed)
                m("set_lists", unit, removed, 1, 1)
            else:
                m("set_lists", unit, removed, 1, 1)
                lists_on(m, world, unit, removed)
            m("player_checks", unit)
        node = following
    m("release", inventory)


def model_equip_head(m, world, case, player, hand_ident):
    """The part 3380 and 4740 share: take the hand's item out, run the equipment's list and stat work."""
    inventory = world["inventory"]
    slot = hand_ident
    m("gfx_a", player)
    m("wield_leaves", inventory, world["hand"])
    m("gfx_b", player, case["component"])
    m("place_body", player, inventory, world["hand"], slot)


def model_equipped(m, world, case):
    """0x4c3380: the item into the body slot, the old one out; our own player's also goes to the cursor."""
    h = case["header"]
    m("parse", world["packet"] + 0xD, (case["length"] - 0xD) & 0xFFFFFFFF, 0)
    local = m("local")
    unit = m("find", case["owner"], case["owner_type"])
    if not unit:
        return
    inventory = world["inventory"] if case["inventory"] else 0
    if not inventory:
        m.stop(0x65C)
    hand = m("hand_item", inventory, h[0x11])
    if not hand:
        return
    model_equip_head(m, world, case, unit, h[0x11])
    old = m("inv_remove", inventory, hand)
    m("set_slot", inventory, h[0x11])
    m("set_lists", unit, hand if m.bent("equip_lists_old_item") else old, 1, 1)
    lists_on(m, world, unit, old)
    m("player_checks", unit)
    m("gfx_d", unit, 0)
    if unit == local:
        m("ui_a", world["ids"][hand])
        m("ui_d")
        if h[0x11] == 4 or m.bent("equip_clears_both"):
            world["clear"].add(rig.LOCAL_X)
        if h[0x11] == 5 or m.bent("equip_clears_both"):
            world["clear"].add(rig.LOCAL_Y)
        if m("mask", u32(h, 0xC), 0x20) and not m.bent("equip_flag_20_ignored"):
            m("free_id", case["ident"], 4)
            return
        if m("mask", u32(h, 0xC), 1):
            m("free_id", case["ident"], 4)
            hand = m("new_in", h, world["packet"], 0, 0, 0)
            if not hand:
                m.stop(0x67E)
        else:
            m("place_tail", hand, 0, 0, h[8], 0, u32(h, 0x10))
        m("set_body", hand, 0)
        m("cursor_set", inventory, hand)
        m("cursor_ui", m("cursor_get", inventory))
        m("player_checks", unit)
        m("player_checks", unit)
        if hand:
            m("finish", hand)
            if m("flag_test", hand, 0x4000, 0x69C, rig.FILE_NAME):
                m("flag_set", hand, 0x4000, 0)
    elif m("find", case["ident"], 4):
        m("free_id", case["ident"], 4)


def model_hand(m, world, case):
    """0x4c3760: the hand slot's item changes (header flag 0x80)."""
    h = case["header"]
    unit = m("find", case["owner"], case["owner_type"])
    if not unit:
        return
    if world["types"][unit] != 0:
        m.stop(0x6ED)
    inventory = world["inventory"] if case["inventory"] else 0
    if not inventory:
        m.stop(0x6EF)
    hand = m("hand_item", inventory, h[0x11])
    m("gfx_a", unit)
    m("wield_leaves", inventory, hand)
    m("gfx_b", unit, case["component"])
    m("place_body", unit, inventory, hand, h[0x11])
    old = m("inv_remove", inventory, hand)
    if not old:
        m.stop(0x6F7)
    if old != hand:
        m.stop(0x6F8)
    lists_on(m, world, unit, old)
    if not m.bent("hand_keeps_lists"):
        m("set_lists", unit, old, 1, 1)
    m("set_slot", inventory, h[0x11])
    if m("mask", u32(h, 0xC), 1):
        m("free_id", case["ident"], 4)
        if unit == m("local"):
            hand = m("new_in", h, world["packet"], 0, 0, 0)
            if not hand:
                m.stop(0x703)
    else:
        m("place_tail", hand, 0, 0, h[8], 0, h[0x10])
    if unit != m("local"):
        return
    m("ui_d")
    m("set_body", hand, 0)
    m("cursor_set", inventory, hand)
    m("cursor_ui", m("cursor_get", inventory))
    m("finish", hand)


def model_switch(m, world, case):
    """0x4c3980: a weapon switch: the unit and the slot's old items freed, the new item made and worn."""
    h = case["header"]
    unit = m("find", case["owner"], case["owner_type"])
    if not unit:
        return
    if world["types"][unit] != 0:
        m.stop(0x750)
    inventory = world["inventory"] if case["inventory"] else 0
    if not inventory:
        m.stop(0x753)
    if not m("mask", u32(h, 0xC), 1):
        m.stop(0x755)
    m("gfx_a", unit)
    current = m("find", case["ident"], 4)
    if current:
        m("body_free", unit, current)
    slot = h[0x11]
    worn = m("hand_item", inventory, slot)
    if worn:
        m("body_free", unit, worn)
    new = m("new_in", h, world["packet"], 0, 0, 0)
    if not new:
        m.stop(0x765)
    m("set_body", new, slot)
    category = 4 if slot in (0xB, 0xC) else 3
    if m.bent("switch_cat_three"):
        category = 3
    if not m("grid_add", inventory, new, category):
        return
    if not m("check_slot", inventory, new, slot):
        return
    if slot in (4, 5) or m.bent("switch_refresh_always"):
        m("body_refresh", inventory, new)
        m("gfx_c", unit, 0)
        m("apply", 0)
        m("player_checks", unit)
        m("player_checks", unit)
        m("hand_glow", new, slot)
        m("gfx_d", unit, 0)
    else:
        m("player_checks", unit)
        m("player_checks", unit)
    m("mouse")
    m("finish", new)


def model_swap(m, world, case):
    """0x4c4740: the worn item swaps with the incoming one; our own player then takes it on the cursor."""
    h = case["header"]
    m("parse", world["packet"] + 0xD, (case["length"] - 0xD) & 0xFFFFFFFF, 0)
    unit = m("find", case["owner"], case["owner_type"])
    if not unit:
        return
    value = m("owner_value")
    stat = m("owner_stat", unit, 0, value)
    inventory = world["inventory"] if case["inventory"] else 0
    if not inventory:
        m.stop(0xAA7)
    hand = m("hand_item", inventory, h[0x11])
    if not hand:
        m.stop(0xAA9)
    model_equip_head(m, world, case, unit, h[0x11])
    old = m("inv_remove", inventory, hand)
    if not old:
        m.stop(0xAAF)
    if old != hand:
        m.stop(0xAB0)
    if m.bent("swap_stats_before_wield"):
        m("set_lists", unit, old, 1, 1)
        lists_on(m, world, unit, old)
    else:
        lists_on(m, world, unit, old)
        m("set_lists", unit, old, 1, 1)
    m("finish", old)
    m("set_slot", inventory, h[0x11])
    m("gfx_d", unit, 0)
    if m("mask", u32(h, 0xC), 1) or m.bent("swap_no_requirement_test"):
        m("free_id", case["ident"], 4)
        if unit == m("local"):
            hand = m("new_in", h, world["packet"], 0, 0, 0)
            if not hand:
                m.stop(0xABD)
    else:
        m("place_tail", hand, 0, 0, h[8], 0, u32(h, 0x10))
    if unit != m("local"):
        return
    m("ui_d")
    if h[0x11] == 4 and not m.bent("swap_no_clear"):
        world["clear"].add(rig.LOCAL_X)
    elif h[0x11] == 5 and not m.bent("swap_no_clear"):
        world["clear"].add(rig.LOCAL_Y)
    if not m("place_check", inventory, hand, u16(h, 4), u16(h, 6), stat, 1, 0):
        m.stop(0xADF)
    if m("grid_add", inventory, hand, 1):
        m("set_body", hand, 0)
        m("cursor_set", inventory, 0)
        m("cursor_ui", m("cursor_get", inventory))
        m("player_checks", unit)
        m("player_checks", unit)
        m("finish", hand)


MODELS = {ALL: model_all, EQUIPPED: model_equipped, HAND: model_hand, SWITCH: model_switch, SWAP: model_swap}


def build(machine, memory, hooks, address, rng):
    """One random world, header, packet and answers for a handler."""
    ident, owner, owner_type = rng.randrange(1, 1 << 30), rng.randrange(1, 1 << 30), rng.randrange(6)
    component, length = rng.randrange(256), rng.choice((0x1F, 0x60, 0xFF, 4))
    data = (bytes([0x9D, rng.randrange(24), length, component]) + struct.pack("<I", ident)
            + bytes([owner_type]) + struct.pack("<I", owner) + bytes(24))
    packet = memory.packet(data)
    header = rig.header(flags=rng.choice((0, 1, 0x20, 0x21, 0x80, rng.getrandbits(32))), x=rng.randrange(1 << 16),
                        y=rng.randrange(1 << 16), location=rng.randrange(7), page=rng.randrange(256),
                        slot=rng.choice((0, 1, 4, 5, 6, 11, 12)))
    inventory = machine.alloc(0x40) if rng.random() > 0.05 else 0
    unit_type = rng.choice((0, 0, 0, 1))
    unit = memory.unit(kind=unit_type, ident=owner, inventory=inventory)
    local = unit if rng.random() > 0.35 else memory.unit(kind=0)
    hand = memory.unit(kind=4, ident=rng.randrange(1, 999))
    fresh = memory.unit(kind=4, ident=rng.randrange(1000, 1999))
    nodes = [machine.alloc(0x10) for _ in range(rng.randrange(0, 4))]
    kinds = {n: rng.choice((0, 1, 1, 3, 3)) for n in nodes}
    items = {n: (memory.unit(kind=4) if rng.random() > 0.03 else 0) for n in nodes}
    head = nodes[0] if nodes else 0
    following = {n: (nodes[i + 1] if i + 1 < len(nodes) else 0) for i, n in enumerate(nodes)}
    removed_bad = rng.choice(("same", "same", "same", "same", "other", "none"))

    def removed(_inventory, item):
        """FUN_0063ad90's answer: the item, another one or none."""
        return item if removed_bad == "same" else (0 if removed_bad == "none" else fresh)

    present = rng.random() > 0.08
    world = {"unit": unit, "inventory": inventory, "hand": hand, "packet": packet,
             "types": {unit: unit_type, local: machine.r32(local)},
             "ids": {hand: machine.r32(hand + 0xC)}, "clear": set()}
    case = {"header": header, "ident": ident, "owner": owner, "owner_type": owner_type, "component": component,
            "length": length, "inventory": inventory != 0}
    lookups = {(owner, owner_type): unit if present else 0, (ident, 4): rng.choice((0, fresh))}
    static = {
        "find": lambda key, kind: lookups.get((key, kind), 0), "local": local,
        "hand_item": rng.choice((hand, hand, hand, 0)) if address != HAND else hand,
        "inv_remove": removed, "flag_test": rng.randrange(2), "mask": lambda value, mask: value & mask,
        "new_in": rng.choice((fresh, fresh, fresh, 0)), "cursor_get": 0x7777, "owner_value": 0x55,
        "owner_stat": 0x66, "place_check": rng.choice((1, 1, 0)), "grid_add": rng.choice((1, 1, 0)),
        "check_slot": rng.choice((1, 1, 0)), "usable": rng.randrange(2), "head": head,
        "next_node": lambda node: following[node], "node_item": lambda node: items[node],
        "node_kind": lambda node: kinds[node], "node_slot": lambda _inventory, _item: 0x1203, "assert_line": 0xA55,
    }
    return world, case, static


def one(machine, memory, hooks, address, rng, mutation):
    """One case of one handler: run it, run the model on the same answers, compare."""
    world, case, static = build(machine, memory, hooks, address, rng)
    header, packet, unit = case["header"], world["packet"], world["unit"]
    for word in (rig.LOCAL_X, rig.LOCAL_Y):
        machine.mu.mem_write(word, b"\xff\xff")
    parsed = machine.put(header)

    def answers():
        """A fresh answers dict, the parser writing this case's header."""
        return dict(static, parse=rig.parser(machine, header))

    if address == ALL:
        hooks.run(address, answers(), ecx=unit)
    elif address == HAND:
        hooks.run(address, answers(), stack=(packet,), regs={"eax": parsed})
    elif address == SWITCH:                      # the other way round: the header on the stack
        hooks.run(address, answers(), stack=(parsed,), regs={"eax": packet})
    else:
        hooks.run(address, answers(), ecx=packet)
    want = rig.Model(dict(static, parse=0), mutation)
    try:
        MODELS[address](want, world, case)
    except rig.Fatal:
        pass
    cleared = {w for w in (rig.LOCAL_X, rig.LOCAL_Y) if machine.r16(w) == 0}
    rig.check(f"{address:#x} {case}", hooks, want, cleared, world["clear"], None)
    return tuple(event[0] for event in hooks.events)


def run_all(exe, mutation, count, write):
    """Random cases for each handler."""
    reached, total = {}, 0
    for address, specs in SPECS.items():
        machine = emu.Emu(exe)
        memory = rig.Memory(machine)
        hooks = rig.Rig(machine, specs)
        rng = random.Random(address)
        paths = set()
        for _ in range(count):
            paths.add(one(machine, memory, hooks, address, rng, mutation))
            total += 1
        reached[address] = len(paths)
    if write:
        raise SystemExit("this oracle freezes no cases")
    return f"ok: {total} cases; distinct call paths " + ", ".join(f"{a:#x}: {n}" for a, n in reached.items())


if __name__ == "__main__":
    rig.main(__doc__, run_all, MUTATIONS)
