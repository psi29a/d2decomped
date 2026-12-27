# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004c1910 (an item unit's mode change) and FUN_004c1bc0 (check a unit's equipment) of game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_client_mode.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c1910 004c1bc0

FUN_004c1910 takes ECX the item, EDX a room and (x, y, mode, create) on the stack, RET 0x10: mode 3 lies on
the ground (flag 2, targetable, set), mode 5 is dropping (flag 2 clear, drop sound FUN_004c18b0), modes 0, 1,
2, 4 and 6 are off the ground. A non-zero `create` adds the new item's stat list and socket properties.
FUN_004c1bc0 (ECX a packet: +1 unit type, +3 unit id) runs the equipment check FUN_004c1350 on that unit.
Every callee is hooked and records its arguments (item_client_rig.py); none runs for real, so what they do
(FUN_004c1350, equipment_check.py; the sound, queue_item_sound.py) is not covered. d2d has no client item
unit: a ground item is a list entry there (render/ground_arrival.hpp), so nothing is diffed.
"""
import random
import struct

import emu
import item_client_rig as rig

MODE, CHECK_UNIT = 0x4C1910, 0x4C1BC0
SPECS = rig.pick("find", "player_checks")
SPECS.update({
    "leave": rig.Spec(0x623830, 1, 0),
    "anim": rig.Spec(0x64C450, 1, 0),
    "pos_room": rig.args(0x620AE0, 4),
    "pos": rig.args(0x620A70, 4),
    "link": rig.args(0x64C350, 2),
    "rate": rig.Spec(0x624390, 1, 0),
    "drop_sound": rig.SPECS["drop_sound"],
    "cursor_sound": rig.Spec(0x4B9A00, 3, "ecx", "edx", 0, 1, 2),
    "flag_set": rig.args(0x6280D0, 3),
    "stat_clear": rig.args(0x626D40, 4),
    "new_list": rig.args(0x6251F0, 5),
    "add_socket_props": rig.args(0x626E10, 3),
    "is_socketable": rig.Spec(0x629900, 1, 0),
    "new_inventory": rig.args(0x63ABD0, 2),
})

MUTATIONS = ("leave_when_grounded", "mode_three_no_target", "drop_is_targetable", "drop_without_sound",
             "cursor_without_sound", "mask_not_applied", "create_ignored", "inventory_always", "seven_is_a_mode")
ROOM = 0x1234


def model(m, world, case):
    """0x4c1910 as read from the disassembly; answers the item's final (mode, flags)."""
    item, mode, flags = world["item"], case["mode"], case["flags"]
    signed = mode - (1 << 32) if mode >> 31 else mode
    old = case["old"]
    if signed >= 7 and not m.bent("seven_is_a_mode"):
        return old, flags
    if old in (5, 3) and (mode not in (5, 3) or m.bent("leave_when_grounded")):
        m("leave", item)
    m("anim", item)
    x, y = case["x"], case["y"]
    if mode in (3, 5):
        m("pos_room", item, ROOM, x, y)
        m("pos", item, ROOM, x, y)
        m("link", item, ROOM)
        grounded = mode == 3 and not m.bent("mode_three_no_target") or mode == 5 and m.bent("drop_is_targetable")
        flags = flags | 2 if grounded else flags & ~2
        m("rate", item)
        if mode == 5 and not m.bent("drop_without_sound"):
            m("drop_sound", item)
    elif mode == 4:
        if not m.bent("cursor_without_sound"):
            m("cursor_sound", 0xEB, 0, 0, 0, 0)
        flags &= ~2
    elif mode in (0, 1, 2, 6):
        flags &= ~2
    else:
        return mode, flags
    if not m.bent("mask_not_applied"):
        flags = (flags & ~0xC) | 0x20
    if case["create"] and not m.bent("create_ignored"):
        m("flag_set", item, 0x10, 1)
        m("stat_clear", item, 0, 0, 0)
        value = m("new_list", 0, 0x40, 0, 4, case["ident"])
        m("add_socket_props", item, value, 1)
        if (m("is_socketable", item) and not world["socket"]) or m.bent("inventory_always"):
            m("new_inventory", 0, item)
    return mode, flags & 0xFFFFFFFF


def run_all(exe, mutation, count, write):
    """Run every case in game.exe and the model: each old mode into each new one, then random ones."""
    machine = emu.Emu(exe)
    memory = rig.Memory(machine)
    hooks = rig.Rig(machine, SPECS)
    rng = random.Random(0x1910)
    modes = (0, 1, 2, 3, 4, 5, 6, 7, 8, 0x40000000, 0xFFFFFFFF)
    cases = [(old, new, create) for old in range(7) for new in modes for create in (0, 1)]
    cases += [(rng.randrange(7), rng.choice(modes), rng.randrange(2)) for _ in range(count)]
    total = 0
    for old, mode, create in cases:
        flags = rng.getrandbits(32)
        socket, socketable = rng.choice((0, 0x99)), int(rng.random() > 0.4)
        item = memory.unit(mode=old, ident=rng.randrange(1, 1000), inventory=socket)
        machine.w32(item + 0xC4, flags)
        case = {"old": old, "mode": mode, "create": create, "flags": flags, "x": rng.randrange(1 << 16),
                "y": rng.randrange(1 << 16), "ident": machine.r32(item + 0xC)}
        world = {"item": item, "socket": socket}
        answers = lambda socketable=socketable: {"new_list": 0x4444, "is_socketable": socketable}
        hooks.run(MODE, answers(), ecx=item, stack=(case["x"], case["y"], mode, create), regs={"edx": ROOM})
        want = rig.Model(answers(), mutation)
        mode_after, flags_after = model(want, world, case)
        got = (machine.r32(item + 0x10), machine.r32(item + 0xC4))
        rig.check(f"{old}->{mode:#x} create {create}", hooks, want, got, (mode_after, flags_after), None)
        total += 1
    for _ in range(200):
        kind, ident, found = rng.randrange(6), rng.getrandbits(32), rng.random() > 0.4
        packet = memory.packet(bytes([rng.randrange(256), kind, rng.randrange(256)]) + struct.pack("<I", ident))
        unit = memory.unit(kind=kind, ident=ident)
        answers = lambda unit=unit, found=found: {"find": unit if found else 0}
        hooks.run(CHECK_UNIT, answers(), ecx=packet)
        want = rig.Model(answers(), mutation)
        if want("find", ident, kind):
            want("player_checks", unit)
        rig.check(f"1bc0 {kind} {ident:#x}", hooks, want, None, None, None)
        total += 1
    return f"ok: {total} cases, FUN_004c1910 and FUN_004c1bc0 as the models"


if __name__ == "__main__":
    rig.main(__doc__, run_all, MUTATIONS)
