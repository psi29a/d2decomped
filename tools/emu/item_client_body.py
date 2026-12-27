# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004c4c70 of game.exe 1.14d, the client's handler for S->C 0x9d action 0x15.

    cd tools/emu && .venv/bin/python item_client_body.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c4c70

ECX the packet (+3 component, +4 item id, +8 owner type, +9 owner id, the item from +0xd); EAX the item it
built, else 0. It acts for a player unit (type 0) with an inventory, on the header's location byte (+8):
0 (our own only) into a grid page, 1 onto the body, 2 (ours) the grid item to the body's side, 4 (ours)
onto the cursor. Every callee is hooked and records its registers and stack words (item_client_rig.py);
none runs for real. Not covered: what they do, and the 0x9d dispatcher FUN_0045ec70 (read, not run). d2d
reads 0x9d into a map of each owner's items (session/item_reconcile.cpp), so nothing is diffed.
"""
import random
import struct

import emu
import item_client_rig as rig

FUNC = 0x4C4C70
SPECS = rig.pick("parse", "local", "find", "inv_remove", "wielded", "flag_test", "stats_on", "free_id", "ui_d",
                 "owner_value", "owner_stat", "grid_place", "new_in", "place", "usable", "apply", "hand_item",
                 "gfx_a", "wield_leaves", "gfx_b", "place_body", "set_lists", "set_slot", "gfx_d", "set_body",
                 "grid_add", "body_put", "body_refresh", "gfx_c", "hand_glow", "mask", "cursor_set",
                 "cursor_get", "cursor_ui", "player_checks", "mouse", "finish", "anim_a", "drop_in", "room_item",
                 "room_note", "pos_set_x", "pos_set_y", "grid_put", "fail_a", "fail_b", "fail_c", "fail_d",
                 "anim_skill")

MUTATIONS = ("other_player_places", "loc_four_for_others", "loc_zero_keeps_old", "body_category",
             "body_no_cursor_clear", "body_flag_8_ignored", "two_drops_slot", "two_no_stat_flag",
             "four_skips_cursor", "no_finish")


def u16(data, offset):
    """A header field."""
    return struct.unpack_from("<H", data, offset)[0]


def u32(data, offset):
    """A header field."""
    return struct.unpack_from("<I", data, offset)[0]


def checks(m, world, player, item, inventory):
    """The wielded-weapon refresh, the requirement flag test and the item's stats."""
    if world["types"][player] == 0:
        m("wielded", inventory)
    if not m("flag_test", item, 0x100, 0x96, rig.FILE_NAME):
        m("stats_on", player, item)


def free_unit(m, world, unit):
    """Removes a unit from the client's table by its own id and type."""
    m("free_id", world["ids"][unit], world["kinds"][unit])


def built(m, h, world):
    """A new item unit from the packet."""
    return m("new_in", h, world["packet"], 0, 0, 0)


def model(m, world, case):
    """0x4c4c70 as read from the disassembly: the item it built, or 0."""
    h = case["header"]
    m("parse", world["packet"] + 0xD, (case["length"] - 0xD) & 0xFFFFFFFF, 0)
    local = m("local")
    unit = m("find", case["owner"], case["owner_type"])
    if not unit:
        return 0
    inventory = world["inventory"] if case["inventory"] else 0
    if not inventory or world["types"][unit] != 0:
        return 0
    location = h[8]
    if location == 0 and (unit == local or m.bent("other_player_places")):
        item = loc_grid(m, world, case, unit, inventory)
    elif location == 1:
        item = loc_body(m, world, case, unit, local, inventory)
    else:
        if unit != local and not (location == 4 and m.bent("loc_four_for_others")):
            return 0
        if location == 2:
            item = loc_side(m, world, case, unit, inventory)
        elif location == 4:
            item = loc_cursor(m, world, case, inventory)
        else:
            return 0
    return item


def tail(m, item):
    """The end of every path that built an item."""
    if item and not m.bent("no_finish"):
        m("finish", item)
    return item


def loc_grid(m, world, case, unit, inventory):
    """Location 0: the same id's unit leaves, the header's page is cleared and the item placed."""
    h = case["header"]
    old = m("find", case["ident"], 4)
    if old:
        removed = m("inv_remove", inventory, old)
        if removed != old:
            m.stop(0xBF5)
        checks(m, world, unit, removed, inventory)
        if not m.bent("loc_zero_keeps_old"):
            free_unit(m, world, old)
    m("ui_d")
    value = m("owner_value")
    page = u32(h, 0x10)
    stat = m("owner_stat", unit, page, value)
    m("grid_place", rig.FILE_NAME, 0xBFC, inventory, u16(h, 4), u16(h, 6), stat, 1, page)
    if h[0x10] == 0xFF:
        return 0
    item = built(m, h, world)
    m("place", item, u16(h, 4), u16(h, 6), h[0x10], unit)
    if m("usable", item, unit):
        m("apply", 0)
    m("mouse")
    return tail(m, item)


def loc_body(m, world, case, unit, local, inventory):
    """Location 1: the new item goes on the body slot (+0x11), the old one out of it."""
    h = case["header"]
    slot = h[0x11]
    hand = m("hand_item", inventory, slot)
    m("gfx_a", unit)
    if not hand:
        return 0
    m("wield_leaves", inventory, hand)
    m("gfx_b", unit, case["component"])
    m("place_body", unit, inventory, hand, slot)
    old = m("inv_remove", inventory, hand)
    if old != hand:
        m.stop(0xC1E)
    checks(m, world, unit, old, inventory)
    m("set_lists", unit, old, 1, 1)
    m("set_slot", inventory, slot)
    m("gfx_d", unit, 0)
    m("free_id", world["ids"][hand], world["kinds"][hand])
    if unit == local:
        m("ui_d")
        if slot == 4:
            world["clear"].add(rig.LOCAL_X)
        elif slot == 5:
            world["clear"].add(rig.LOCAL_Y)
    item = built(m, h, world)
    m("set_body", item, slot)
    category = 4 if slot in (0xB, 0xC) else 3
    if m.bent("body_category"):
        category = 3
    if not m("grid_add", inventory, item, category):
        return 0
    if not m("body_put", inventory, item, slot):
        return 0
    m("body_refresh", inventory, item)
    m("gfx_c", unit, 0)
    if case["component"] in (0, 1):
        m("gfx_b", unit, case["component"])
    m("gfx_d", unit, 0)
    if unit == local:
        m("hand_glow", item, slot)
        if not m("mask", u32(h, 0xC), 8) or m.bent("body_flag_8_ignored"):
            if not m.bent("body_no_cursor_clear"):
                m("cursor_set", inventory, 0)
                m("cursor_ui", m("cursor_get", inventory))
    m("apply", 0)
    m("player_checks", unit)
    m("player_checks", unit)
    m("mouse")
    return tail(m, item)


def loc_side(m, world, case, unit, inventory):
    """Location 2: the old unit leaves the body's side, the new one goes into its grid place."""
    h = case["header"]
    old = m("find", case["ident"], 4)
    if old:
        removed = m("inv_remove", inventory, old)
        if removed != old:
            m.stop(0xC5E)
        value = m("anim_a", old)
        if not m.bent("two_drops_slot"):
            m("drop_in", inventory, value)
        value = m("anim_a", old)
        m("room_item", value, 0)
        checks(m, world, unit, old, inventory)
        free_unit(m, world, old)
    m("room_note")
    item = built(m, h, world)
    m("pos_set_x", item, u16(h, 4))
    m("pos_set_y", item, u16(h, 6))
    if not m("grid_add", inventory, item, 2):
        m.stop(0xC89)
    value = m("anim_a", item)
    if not m("grid_put", inventory, item, value):
        m("fail_a")
        m("fail_b", 0)
        m("fail_c", 1)
        m("fail_d")
    if m("usable", item, unit):
        m("apply", 0)
    value = m("anim_a", item)
    m("room_item", value, 1)
    m("mouse")
    if m("mask", u32(h, 0xC), 0x400) and not m.bent("two_no_stat_flag"):
        m("anim_skill", item, 0x46, 2, 0, 0, 0, 0, 0)
    return tail(m, item)


def loc_cursor(m, world, case, inventory):
    """Location 4: the item is rebuilt onto the cursor."""
    h = case["header"]
    m("room_note")
    old = m("find", case["ident"], 4)
    if old:
        free_unit(m, world, old)
    item = built(m, h, world)
    m("pos_set_x", item, u16(h, 4))
    m("pos_set_y", item, u16(h, 6))
    if not m.bent("four_skips_cursor"):
        m("cursor_set", inventory, item)
        m("cursor_ui", m("cursor_get", inventory))
    m("mouse")
    return tail(m, item)


def one(machine, memory, hooks, rng, mutation):
    """One random case: run it, run the model on the same answers, compare."""
    ident, owner = rng.randrange(1, 1 << 30), rng.randrange(1, 1 << 30)
    owner_type, component = rng.randrange(6), rng.choice((0, 1, 2, rng.randrange(256)))
    length = rng.choice((0x1F, 0x60, 0xFF, 4))
    data = (bytes([0x9D, 0x15, length, component]) + struct.pack("<I", ident) + bytes([owner_type])
            + struct.pack("<I", owner) + bytes(24))
    packet = memory.packet(data)
    header = rig.header(flags=rng.choice((0, 8, 0x400, 0x408, rng.getrandbits(32))), x=rng.randrange(1 << 16),
                        y=rng.randrange(1 << 16), location=rng.choice((0, 1, 2, 3, 4, 4, 2)),
                        page=rng.choice((0, 3, 0xFF)), slot=rng.choice((0, 1, 4, 5, 6, 11, 12)))
    inventory = machine.alloc(0x40) if rng.random() > 0.05 else 0
    unit_type = rng.choice((0, 0, 0, 0, 1))
    unit = memory.unit(kind=unit_type, ident=owner, inventory=inventory)
    local = unit if rng.random() > 0.3 else memory.unit(kind=0)
    old = memory.unit(kind=4, ident=rng.randrange(1, 999))
    hand = memory.unit(kind=4, ident=rng.randrange(1000, 1999))
    fresh = memory.unit(kind=4, ident=rng.randrange(2000, 2999))
    present = rng.random() > 0.05
    answer_old = rng.choice((0, old, old))
    removed = rng.choice(("same",) * 6 + ("other",))
    world = {"packet": packet, "inventory": inventory, "clear": set(),
             "types": {unit: unit_type, local: machine.r32(local)},
             "ids": {u: machine.r32(u + 0xC) for u in (old, hand, fresh)},
             "kinds": {u: machine.r32(u) for u in (old, hand, fresh)}}
    case = {"header": header, "ident": ident, "owner": owner, "owner_type": owner_type, "component": component,
            "length": length, "inventory": inventory != 0}
    lookups = {(owner, owner_type): unit if present else 0, (ident, 4): answer_old}
    static = {
        "find": lambda key, kind: lookups.get((key, kind), 0), "local": local,
        "hand_item": rng.choice((hand, hand, hand, 0)),
        "inv_remove": lambda _inventory, item: item if removed == "same" else fresh,
        "flag_test": rng.randrange(2), "mask": lambda value, mask: value & mask, "new_in": fresh,
        "cursor_get": 0x7777, "owner_value": 0x55, "owner_stat": 0x66, "anim_a": 0x77,
        "grid_add": rng.choice((1, 1, 1, 0)), "body_put": rng.choice((1, 1, 0)), "grid_put": rng.choice((1, 1, 0)),
        "usable": rng.randrange(2), "assert_line": 0xA55,
    }
    for word in (rig.LOCAL_X, rig.LOCAL_Y):
        machine.mu.mem_write(word, b"\xff\xff")
    got = hooks.run(FUNC, dict(static, parse=rig.parser(machine, header)), ecx=packet)
    want_model = rig.Model(dict(static, parse=0), mutation)
    try:
        want = model(want_model, world, case)
    except rig.Fatal:
        want = None
    cleared = {w for w in (rig.LOCAL_X, rig.LOCAL_Y) if machine.r16(w) == 0}
    rig.check(f"{case}", hooks, want_model, (got, cleared), (want, world["clear"]), None)
    return tuple(event[0] for event in hooks.events)


def run_all(exe, mutation, count, write):
    """Random cases."""
    machine = emu.Emu(exe)
    memory = rig.Memory(machine)
    hooks = rig.Rig(machine, SPECS)
    rng = random.Random(FUNC)
    paths = {one(machine, memory, hooks, rng, mutation) for _ in range(count * 3)}
    if write:
        raise SystemExit("this oracle freezes no cases")
    return f"ok: {count * 3} cases, FUN_004c4c70 as the model; {len(paths)} distinct call paths"


if __name__ == "__main__":
    rig.main(__doc__, run_all, MUTATIONS)
