# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004c2970 of game.exe 1.14d, the client's put-into-a-grid step, and d2d's transmute_flash_item.

    cd tools/emu && .venv/bin/python item_client_place.py --exe /path/to/game.exe --mutation-check [--write]

# gaps-runs: 004c2970

ECX the item unit, AX its x, stack (y, page byte, owner unit), RET 0xc. FUN_004c4c70, FUN_004c2ad0 and
FUN_004c3c00 call it. It writes the position, adds the item to the owner's inventory, places it on the
page's grid and, for the client's own player, plays the drop sound (page 1) or clears the cursor, then
starts the Transmute flash (FUN_0048a540) when the page is 3 and the item's row code (+0x80) is `hst `
or `qf2 `. Every callee is hooked and records its arguments (item_client_rig.py); none runs for real.
`--write` freezes which codes start the flash for tests/game/test_transmute_flash_item.cpp.
Not covered: the callees' own work, and when the callers reach this step.
"""
import random

import emu
import item_client_rig as rig

FUNC = 0x4C2970
OUT = "transmute_flash_item_cases.inc"
CODES = ("hst", "qf2", "qf1", "hfh", "qey", "qbr", "qhr", "msf", "vip", "box", "hs", "hsta", "qf3", "tbk", "ibk",
         "isc", "leg", "gld", "rin", "jav")

SPECS = rig.pick("pos_set_x", "pos_set_y", "grid_add", "place_check", "owner_value", "owner_stat", "local",
                 "cursor_get", "cursor_set", "cursor_ui", "path_x", "path_y")
SPECS.update({
    "row": rig.Spec(0x6335F0, 1, 0),
    "drop_sound": rig.Spec(0x4C1D60, 0, "ecx"),
    "play": rig.Spec(0x4B9A00, 3, "ecx", "edx", 0, 1, 2),
    "flash": rig.Spec(0x48A540, 0),
})

MUTATIONS = ("flash_any_page", "flash_any_owner", "flash_only_staff", "flash_on_fail", "page_one_clears_cursor",
             "static_uses_path", "x_y_swapped", "no_inventory_returns")


def model(m, world, case):
    """0x4c2970 as read from the disassembly."""
    item, owner, x, y, page = world["item"], world["owner"], case["x"], case["y"], case["page"]
    m("pos_set_x", item, y if m.bent("x_y_swapped") else x)
    m("pos_set_y", item, x if m.bent("x_y_swapped") else y)
    inventory = world["inventory"] if case["inventory"] else 0
    if not inventory:
        if m.bent("no_inventory_returns"):
            return
        m.stop(0x413)
    if not m("grid_add", inventory, item, 1) and not m.bent("flash_on_fail"):
        return
    kind, path = case["kind"], world["path"] if case["path"] else 0
    static = kind == 2 or 3 < kind < 6
    if m.bent("static_uses_path"):
        static = False
    if static:
        ypos = world["static_y"]
    else:
        ypos = m("path_y", path) if path else 0
    if static:
        xpos = world["static_x"]
    else:
        xpos = m("path_x", path) if path else 0
    value = m("owner_value")
    stat = m("owner_stat", owner, case["page_word"], value)
    if not m("place_check", inventory, item, xpos, ypos, stat, 1, case["page_word"]):
        return
    mine = m("local") == owner
    if mine:
        if page == 1 and not m.bent("page_one_clears_cursor"):
            sound = m("drop_sound", item)
            m("play", sound, 0, 0, 0, 0)
        else:
            m("cursor_set", inventory, 0)
            m("cursor_ui", m("cursor_get", inventory))
    mine = m("local") == owner or m.bent("flash_any_owner")
    if mine and (page == 3 or m.bent("flash_any_page")):
        m("row", case["cls"])
        code = case["code"]
        if code == "hst" or (code == "qf2" and not m.bent("flash_only_staff")):
            m("flash")


def build(machine, memory, case):
    """The units, path and row this case sees."""
    path = machine.alloc(0x40)
    machine.w32(path + 0xC, 0x111)
    machine.w32(path + 0x10, 0x222)
    inventory = machine.alloc(0x40)
    item = memory.unit(kind=case["kind"], cls=case["cls"], path=path if case["path"] else 0)
    owner = memory.unit(kind=0, inventory=inventory if case["inventory"] else 0)
    row = machine.alloc(0x200)
    machine.mu.mem_write(row + 0x80, case["code"].ljust(4).encode()[:4])
    return {"item": item, "owner": owner, "path": path, "inventory": inventory, "row": row,
            "static_x": 0x111, "static_y": 0x222, "other": memory.unit(kind=0)}


def cases(count):
    """Every code on page 3 for the local player, then random cases."""
    base = dict(kind=4, cls=5, path=True, inventory=True, x=3, y=1, page=3, code="hst", add=1, check=1, mine=True)
    for code in CODES:
        yield dict(base, code=code)
    rng = random.Random(0x2970)
    for _ in range(count):
        kind = rng.choice((0, 1, 2, 3, 4, 5, 6))
        # a path-less static unit (2, 4, 5) reads through a null pointer in game.exe, so those keep theirs
        yield dict(base, kind=kind, cls=rng.randrange(700), path=kind in (2, 4, 5) or rng.random() > 0.2,
                   inventory=rng.random() > 0.05, x=rng.randrange(0x10000), y=rng.randrange(0x10000),
                   page=rng.choice((0, 1, 2, 3, 3, 4, 0xFF)), code=rng.choice(CODES + ("hst", "qf2") * 8),
                   add=int(rng.random() > 0.15), check=int(rng.random() > 0.15), mine=rng.random() > 0.25)


def run_all(exe, mutation, count, write):
    """Run every case in game.exe and the model."""
    machine = emu.Emu(exe)
    memory = rig.Memory(machine)
    hooks = rig.Rig(machine, SPECS)
    flashed, total = {}, 0
    for case in cases(count):
        case["page_word"] = case["page"] | 0x5500
        world = build(machine, memory, case)

        def answers(recorded_world=world, c=case):
            """This case's answers: the same for game.exe and the model."""
            return {"grid_add": c["add"], "place_check": c["check"],
                    "local": recorded_world["owner"] if c["mine"] else recorded_world["other"],
                    "owner_value": 0x55, "owner_stat": 0x66, "path_x": 0x333, "path_y": 0x444,
                    "cursor_get": 0x77, "drop_sound": 0x88, "row": recorded_world["row"], "assert_line": 0xA55}

        hooks.run(FUNC, answers(), ecx=world["item"], stack=(case["y"], case["page_word"], world["owner"]),
                  regs={"eax": case["x"]})
        want = rig.Model(answers(), mutation)
        try:
            model(want, world, case)
        except rig.Fatal:
            pass
        rig.check(f"{case}", hooks, want, None, None, None)
        total += 1
        if case["page"] == 3 and case["mine"] and case["add"] and case["check"] and case["inventory"]:
            flashed[case["code"]] = any(event[0] == "flash" for event in hooks.events)
    if write:
        (emu.ROOT / "tests" / OUT).write_text(
            "// Generated by tools/emu/item_client_place.py --write from game.exe 1.14d's FUN_004c2970.\n"
            "// { row code, starts the Transmute flash when it lands in the client player's Cube }\n"
            + "".join(f'{{ "{code}", {"true" if flashed[code] else "false"} }},\n' for code in CODES))
    return f"ok: {total} cases, FUN_004c2970 as the model; flash for {sorted(c for c, f in flashed.items() if f)}"


if __name__ == "__main__":
    rig.main(__doc__, run_all, MUTATIONS)
