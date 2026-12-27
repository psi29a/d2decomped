# SPDX-License-Identifier: GPL-3.0-or-later
"""The client's handlers for items in the world, game.exe 1.14d: S->C 0x9c actions 0, 2, 3, 4 and 0xe, and 0x42.

    cd tools/emu && .venv/bin/python item_client_ground.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c25b0 004c26f0 004c2810 004c2ad0 004c4130 004c2050

FUN_004c25b0 (action 0, a new item on the ground), FUN_004c26f0 (2, dropped), FUN_004c2810 (3, lying
there), FUN_004c2ad0 (4, into a grid), FUN_004c4130 (0xe) and FUN_004c2050 (0x42, the cursor's item is
gone); each takes ECX the packet. Every callee is hooked and records its registers and stack words
(item_client_rig.py): the parser writes the case's header, the lookups answer the case's units, and the
dispatcher FUN_004c1910 is only recorded (item_client_mode.py runs it). Not covered: the callees' work,
and the 0x9c dispatcher FUN_0045eb10 (read, not run). d2d reads these packets into maps
(apps/d2d/netgame.cpp) and has no client item unit, so nothing is diffed here.
"""
import random
import struct

import emu
import item_client_rig as rig

NEW_DROP, DROPPED, LYING, PUT, PICKED, CURSOR_GONE = 0x4C25B0, 0x4C26F0, 0x4C2810, 0x4C2AD0, 0x4C4130, 0x4C2050

SPECS = {
    NEW_DROP: rig.pick("parse", "new_at", "finish", "flag_test", "drop_mode", "drop_sound"),
    DROPPED: rig.pick("parse", "local", "find", "cursor_get", "cursor_set", "cursor_ui", "mask", "free_id",
                      "new_at", "finish", "room_at", "set_mode", "stamp"),
    LYING: rig.pick("parse", "find", "local", "gfx_a", "wield_leaves", "component", "gfx_b", "body_slot",
                    "place_body", "inv_remove", "set_slot", "wielded", "flag_test", "stats_on", "player_checks",
                    "gfx_d", "free_id", "new_at", "finish"),
    PUT: rig.pick("parse", "local", "find", "mask", "inv_remove", "mode_of", "owner_value", "owner_stat", "anim_b",
                  "anim_a", "grid_place", "ui_d", "wielded", "flag_test", "stats_on", "free_id", "new_at",
                  "set_mode", "stamp", "flag_set", "place", "usable", "apply", "mouse", "finish", "ui_b"),
    PICKED: rig.pick("parse", "local", "find", "set_mode", "stamp", "new_at", "pos_set_x", "pos_set_y",
                     "grid_add", "anim_a", "grid_put", "usable", "apply", "flag_set", "cursor_set", "cursor_get",
                     "cursor_ui", "path_x", "room_item", "mouse", "finish", "ui_c"),
    CURSOR_GONE: rig.pick("find", "local", "cursor_get", "cursor_set", "cursor_ui", "free_id", "cursor_gone"),
}

MUTATIONS = ("new_drop_always_flips", "new_drop_flag_wrong", "dropped_no_flip", "dropped_room_ignored",
             "dropped_keeps_cursor", "lying_removes_cursor_item", "lying_no_body_path", "put_page_ignored",
             "put_flag_inverted", "picked_mode_args", "picked_no_quantity_flag", "gone_any_player")


def u16(data, offset):
    """A header field."""
    return struct.unpack_from("<H", data, offset)[0]


def u32(data, offset):
    """A header field."""
    return struct.unpack_from("<I", data, offset)[0]


def parse(m, world, length, data):
    """The header read every handler starts with."""
    m("parse", world["packet"] + data, (length - data) & 0xFFFFFFFF, 0)


def model_new_drop(m, world, case):
    """0x4c25b0: build the item, and a new one on the ground starts its drop."""
    h = case["header"]
    parse(m, world, case["length"], 8)
    item = m("new_at", h, world["packet"], u32(h, 4), u32(h, 6), 0)
    if not item:
        m.stop(0x384)
    m("finish", item)
    mode = world["modes"].get(item, 0)
    if mode == 3 and not m.bent("new_drop_always_flips"):
        if m("flag_test", item, 0x1000 if m.bent("new_drop_flag_wrong") else 0x2000, 0x388, rig.FILE_NAME):
            m("drop_mode", item, 5)
            m("drop_sound", item)
    elif mode == 3:
        m("drop_mode", item, 5)
        m("drop_sound", item)


def model_dropped(m, world, case):
    """0x4c26f0: the item (kept or rebuilt) is put in mode 5 at the header's spot."""
    h = case["header"]
    parse(m, world, case["length"], 8)
    player = m("local")
    item = m("find", case["ident"], 4)
    fresh = item == 0
    if item:
        inventory = world["inventory"]
        cursor = m("cursor_get", inventory)
        if cursor and cursor == item and not m.bent("dropped_keeps_cursor"):
            m("cursor_set", inventory, 0)
            m("cursor_ui", m("cursor_get", inventory))
        if m("mask", u32(h, 0xC), 1):
            m("free_id", case["ident"], 4)
            fresh = True
    if fresh:
        item = m("new_at", h, world["packet"], u32(h, 4), u32(h, 6), 0)
    del player
    if not item:
        m.stop(0x3CF)
    m("finish", item)
    x, y = u16(h, 4), u16(h, 6)
    room = m("room_at", x, y) if (x or y) and not m.bent("dropped_room_ignored") else 0
    m("set_mode", item, room, x, y, 3 if m.bent("dropped_no_flip") else 5, 0)
    m("stamp", item, h[0x10])


def model_lying(m, world, case):
    """0x4c2810: a unit already there leaves its place (from the body of a mode 1 unit), then the item is rebuilt."""
    h = case["header"]
    parse(m, world, case["length"], 8)
    unit = m("find", case["ident"], 4)
    if unit:
        mode = world["modes"].get(unit, 0)
        if mode == 0:
            m.stop(0x3FD)
        if mode == 1 and not m.bent("lying_no_body_path"):
            player = m("local")
            if not player:
                m.stop(0x3E9)
            inventory = world["inventory"]
            m("gfx_a", player)
            m("wield_leaves", inventory, unit)
            comp = m("component", player, unit)
            m("gfx_b", player, comp & 0xFF)
            slot = m("body_slot", unit) & 0xFF
            m("place_body", player, inventory, unit, slot)
            item = m("inv_remove", inventory, unit)
            if item:
                m("set_slot", inventory, slot)
                if world["player_type"] == 0:
                    m("wielded", inventory)
                if not m("flag_test", item, 0x100, 0x96, rig.FILE_NAME):
                    m("stats_on", player, item)
            m("player_checks", player)
            m("gfx_d", player, 0)
        m("free_id", case["ident"], 4)
    if unit and m.bent("lying_removes_cursor_item"):
        m("finish", unit)
    built = m("new_at", h, world["packet"], u32(h, 4), u32(h, 6), 0)
    if not built:
        m.stop(0x405)
    m("finish", built)


def model_put(m, world, case):
    """0x4c2ad0: the item leaves where it was (flag bit 0: rebuilt) or is moved, then goes into the page."""
    h = case["header"]
    parse(m, world, case["length"], 8)
    player = m("local")
    item = m("find", case["ident"], 4)
    if item:
        flags = u32(h, 0xC)
        rebuild = bool(m("mask", flags, 1)) != m.bent("put_flag_inverted")
        if rebuild:
            inventory = world["inventory"]
            if m("inv_remove", inventory, item):
                page = m("mode_of", item) & 0xFF
                value = m("owner_value")
                stat = m("owner_stat", player, page, value)
                anim_b = m("anim_b", item)
                anim_a = m("anim_a", item)
                m("grid_place", rig.FILE_NAME, 0x456, inventory, anim_a, anim_b, stat, 1, page)
                m("ui_d")
                if world["player_type"] == 0:
                    m("wielded", inventory)
                if not m("flag_test", item, 0x100, 0x96, rig.FILE_NAME):
                    m("stats_on", player, item)
            m("free_id", case["ident"], 4)
            item = m("new_at", h, world["packet"], 0, 0, 0)
            if not item:
                return
        else:
            m("set_mode", item, 0, u16(h, 4), u16(h, 6), h[8], 0)
            m("stamp", item, h[0x10])
            m("flag_set", item, 0xFFFFFFFF, 0)
            m("flag_set", item, flags, 1)
    else:
        item = m("new_at", h, world["packet"], 0, 0, 1)
    page = h[0x10]
    if page == 0xFF and not m.bent("put_page_ignored"):
        return
    m("place", item, u16(h, 4), u16(h, 6), page, player)
    if m("usable", item, player):
        m("apply", 0)
    m("mouse")
    m("finish", item)
    m("ui_b", world["ids"].get(item, 0) if item else 0xFFFFFFFF)


def model_picked(m, world, case):
    """0x4c4130: the item goes into the player's inventory at the header's spot."""
    h = case["header"]
    parse(m, world, case["length"], 8)
    player = m("local")
    if not player:
        m.stop(0x8EF)
    item = m("find", case["ident"], 4)
    if item:
        mode = 3 if m.bent("picked_mode_args") else h[8]
        m("set_mode", item, 0, 0, 0, mode, 0)
        m("stamp", item, h[0x10])
    else:
        item = m("new_at", h, world["packet"], 0, 0, 1)
    m("pos_set_x", item, u16(h, 4))
    m("pos_set_y", item, u16(h, 6))
    inventory = world["player_inventory"] if case["inventory"] else 0
    if not inventory:
        m.stop(0x8FF)
    if m("grid_add", inventory, item, 2):
        value = m("anim_a", item)
        m("grid_put", inventory, item, value)
    if m("usable", item, player):
        m("apply", 0)
    if u32(h, 0xC) & 0x400 and not m.bent("picked_no_quantity_flag"):
        m("flag_set", item, 0x400, 1)
    m("cursor_set", inventory, 0)
    m("cursor_ui", m("cursor_get", inventory))
    kind, path = world["kinds"].get(item, 0), world["paths"].get(item, 0)
    if kind == 2 or 3 < kind < 6:
        x = 0x111
    else:
        x = m("path_x", path) if path else 0
    m("room_item", x, 1)
    m("mouse")
    m("finish", item)
    m("ui_c", world["ids"].get(item, 0))


def model_gone(m, world, case):
    """0x4c2050: the client player's cursor item is freed."""
    unit = m("find", case["ident"], case["kind"])
    if unit and (m("local") == unit or m.bent("gone_any_player")):
        inventory = world["inventory"]
        cursor = m("cursor_get", inventory)
        if cursor:
            m("cursor_set", inventory, 0)
            m("cursor_ui", m("cursor_get", inventory))
            m("free_id", world["ids"][cursor], world["kinds"][cursor])
            m("cursor_gone", world["ids"][cursor])


MODELS = {NEW_DROP: model_new_drop, DROPPED: model_dropped, LYING: model_lying, PUT: model_put,
          PICKED: model_picked, CURSOR_GONE: model_gone}


def one(machine, memory, hooks, address, rng, mutation):
    """One random case of one handler: run it, run the model on the same answers, compare."""
    ident, length = rng.randrange(1, 1 << 30), rng.choice((0x1F, 0x40, 0xFF, 4))
    owner_kind = rng.randrange(6)
    if address == CURSOR_GONE:
        data = bytes([0x42, owner_kind]) + struct.pack("<I", ident)
    else:
        data = bytes([0x9C, rng.randrange(20), length, rng.randrange(256)]) + struct.pack("<I", ident) + bytes(24)
    packet = memory.packet(data)
    header = rig.header(flags=rng.choice((0, 1, 0x400, 0x401, rng.getrandbits(32))),
                        x=rng.choice((0, rng.randrange(1 << 16))), y=rng.choice((0, rng.randrange(1 << 16))),
                        location=rng.randrange(7), page=rng.choice((0, 1, 3, 4, 0xFF)), slot=rng.randrange(13))
    player_inventory = machine.alloc(0x40)
    path = machine.alloc(0x40)
    machine.w32(path + 0xC, 0x111)
    static_kind = rng.choice((2, 4, 5))
    kind = rng.choice((0, 1, 3, 6, static_kind))
    has_path = kind in (2, 4, 5) or rng.random() > 0.3
    item = memory.unit(kind=kind, ident=rng.randrange(1, 999), mode=rng.randrange(6), path=path if has_path else 0)
    built = memory.unit(kind=4, ident=rng.randrange(1000, 1999), mode=rng.choice((3, 3, 0, 1, 4, 5)), path=path)
    cursor = memory.unit(kind=4, ident=rng.randrange(2000, 2999))
    player_type = rng.choice((0, 0, 1))
    player = memory.unit(kind=player_type, inventory=player_inventory if rng.random() > 0.05 else 0)
    other = memory.unit(kind=0)
    has_inventory = machine.r32(player + 0x60) != 0
    world = {"packet": packet, "inventory": machine.r32(player + 0x60), "player_inventory": player_inventory,
             "player_type": player_type,
             "modes": {u: machine.r32(u + 0x10) for u in (item, built)},
             "ids": {u: machine.r32(u + 0xC) for u in (item, built, cursor)},
             "kinds": {u: machine.r32(u) for u in (item, built, cursor)},
             "paths": {u: machine.r32(u + 0x2C) for u in (item, built, cursor)}}
    present = rng.random() > 0.35
    unit = item
    if address == CURSOR_GONE:
        unit = rng.choice((player, player, other, 0))
        world["inventory"] = machine.r32(unit + 0x60) if unit else 0
    case = {"header": header, "length": length, "ident": ident, "kind": owner_kind, "inventory": has_inventory}
    cursor_value = rng.choice((0, cursor, item))
    local = rng.choice((player, player, player, 0 if address in (LYING, PICKED) else player))
    mask_bits = lambda value, mask: value & mask
    answers_data = {
        "local": local, "find": unit if present or address == CURSOR_GONE else 0, "new_at": rng.choice((built, built, built, 0 if address != PICKED else built)),   # 0xe reads a zero one: it faults
        "mask": mask_bits, "flag_test": rng.randrange(2), "cursor_get": cursor_value, "room_at": 0x5151,
        "component": 0x3405, "body_slot": 0x2204, "inv_remove": rng.choice((item, 0x7777, 0)), "usable": rng.randrange(2),
        "grid_add": rng.randrange(2), "mode_of": 0x1103, "owner_value": 0x55, "owner_stat": 0x66, "anim_a": 0x77,
        "anim_b": 0x88, "path_x": 0x111, "assert_line": 0xA55,
    }

    def answers():
        """A fresh answers dict with the parser writing this case's header."""
        return dict(answers_data, parse=rig.parser(machine, header))

    hooks.run(address, answers(), ecx=packet)
    want = rig.Model(dict(answers_data, parse=0), mutation)
    try:
        MODELS[address](want, world, case)
    except rig.Fatal:
        pass
    rig.check(f"{address:#x} {case}", hooks, want, None, None, None)
    return tuple(event[0] for event in hooks.events)


def run_all(exe, mutation, count, write):
    """Random cases for each handler; every assert line and the usual paths must be reached."""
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
