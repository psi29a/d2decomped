# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048ba50 (hover scan over the DAT_007bcd38 box table) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hire_box_hover_scan.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0048ba50

FUN_0048ba50 is a thiscall-shaped routine of RET 0x4 that pushes ECX and a zero
and then reads neither: the object arrives in ECX and is dropped, and the one
stack argument is used only to clear its +0x18.  The body

  - takes the client player through FUN_00463dd0 and its pet-list entry of
    type 7 through FUN_00478f20(player, 7, 0), then the unit that entry names
    through FUN_00463990(id, 1).  A -1 from the pet lookup and a null unit both
    run the internal-error line FUN_00455f20(0x24, 2, 0) and return with EAX
    whatever that call left.
  - clears the stack argument's +0x18, then goes on only while
    0 <= x <= half(W) and 0 <= y <= H - 0x31, with x and y from
    FUN_00468730 / FUN_00468740 and W, H at DAT_0x71146c / DAT_00711470.
    half(W) is (W - sign(W)) >> 1, the CDQ / SUB / SAR pair at 0x48baaa.
  - with DAT_0x7bcea0 set, tests the cursor against the panel box
    {[DAT_0x7a2858] + 0x110 .. + 0x130} x {[DAT_0x7a285c] + H - 0x5f .. -0x3f}
    through cursor_in_rect (FUN_0048a790) and clears DAT_0x7bcea0 on a miss.
  - reads the unit's inventory at +0x60, resets the hover globals through
    FUN_00487990 (six dwords 0x721e3c..0x721e50 to -1, DAT_0x7bcbe4,
    0x7bcbe8, 0x7bcbf4 and 0x7bcbf8 to 0), and returns when the cursor already
    holds an item (FUN_0063c1e0 on the player's own +0x60).
  - walks the 11 records at DAT_007bcd38, stride 0x14, {left, right, top,
    bottom, unused}.  A record whose left is not positive is skipped; the rest
    go to cursor_in_rect(left, top, right, bottom).  A hit takes the slot item
    through FUN_0063bde0(inventory, index), sets DAT_0x7bcbe8 to 1, and when
    that item differs from DAT_0x7bcbf8 stores it at DAT_0x7bcbf4 and
    DAT_0x7bcbf8 and writes the box centre, the signed sum left + right divided
    by 2 truncating toward zero ((left + right - sign) >> 1, where sign is -1
    for a negative sum and 0 otherwise), to DAT_0x721e3c and 0x721e44 with the
    top and bottom at 0x721e40 / 0x721e48.

EAX is whatever the last write left: the error return on the two bail-outs, the
cursor y on a bounds miss, the cursor item on a held item, the box bottom on a
store, the left edge of the last record when the walk ends on a skipped one,
and the last helper's return otherwise.  The walk has no break, so later
records still run after a store.

The harness drives DAT_0x71146c, DAT_0x711470, DAT_0x7bcea0, DAT_0x7a2858,
DAT_0x7a285c and the box table directly, poisons each output dword, and hooks
only the four helpers whose real bodies walk game state the harness does not
build (FUN_00478f20, FUN_00463990, FUN_00455f20, FUN_0063bde0).  cursor_in_rect
(FUN_0048a790), the reset (FUN_00487990), the inventory read (FUN_0063c1e0) and
both global getters run as game.exe wrote them.  Mutants: drop or invert each
guard, shift the half-width rounding, move the height bias, skip or keep the
flag box, read the inventory at +0x5c, swap the box rect axes, treat left as
unsigned, skip the hover flag, shift the centre unsigned, swap the highlight top
and bottom, walk ten records, and mis-report EAX; each must fail a case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x48BA50

PET_FIND = 0x478F20                 # fastcall (player, 7) over the list at 0x7bb5bc
UNIT_FIND = 0x463990                # fastcall (id, 1) over the buckets at 0x7a5e70
ERROR_LINE = 0x455F20               # internal-error line, one stack arg
SLOT_ITEM = 0x63BDE0                # (inventory, index); ret 0x8

PLAYER_GLOBAL = 0x7A6A70
CURSOR_X_GLOBAL = 0x7A6AB0
CURSOR_Y_GLOBAL = 0x7A6AAC
WIDTH = 0x71146C
HEIGHT = 0x711470
PANEL_X = 0x7A2858
PANEL_Y = 0x7A285C
SELECTED_UNIT = 0x7BCEA0
BOX_TABLE = 0x7BCD38
BOX_STRIDE = 0x14
BOX_COUNT = 11
OUT_GLOBS = (0x721E3C, 0x721E40, 0x721E44, 0x721E48, 0x721E4C, 0x721E50)
CTRL_GLOBS = (0x7BCBE4, 0x7BCBE8, 0x7BCBF4, 0x7BCBF8)
HIT_FLAG = 0x7BCBE8
PREV_ITEM = 0x7BCBF8
ITEM_TAG = 0x1020304
SLOT_MAX = 12
MAX_SLOTS = 13
POISON = 0x5EEDC0DE
SENTINEL = 0x5A5A5A5A
ERROR_CODE = 0x24
ERROR_ARG = 2


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def poison(address):
    return (POISON + address) & 0xFFFFFFFF


def in_rect(x, y, lo_x, hi_x, lo_y, hi_y):
    """cursor_in_rect: one failing signed compare zeroes EAX."""
    return int(lo_x <= x <= hi_x and lo_y <= y <= hi_y)


def model(case, mutation):
    """The reading of FUN_0048ba50; returns the EAX, globals and calls it must leave."""
    width, height = s32(case["width"]), s32(case["height"])
    x, y = s32(case["x"]), s32(case["y"])
    boxes = case["boxes"]
    seen = {"reset": False, "error": 0, "slot": []}
    globs = {a: poison(a) for a in OUT_GLOBS + CTRL_GLOBS}
    arg18, eax = SENTINEL, 0
    flag = case["flag"] & 0xFFFFFFFF

    def bail():
        return {"eax": eax, "globs": globs, "arg18": arg18, "flag": flag, "seen": seen}

    def error_bail():
        seen["error"] = 1
        return {"eax": case["error_return"], "globs": globs, "arg18": arg18,
                "flag": flag, "seen": seen}

    if case["pet"] == 0xFFFFFFFF:
        return error_bail()
    if case["unit"] == 0:
        return error_bail()
    arg18 = 0

    half = (width - (-1 if width < 0 else 0)) >> 1
    if mutation == "width_round_drop":
        half = width >> 1
    low_y = height - 0x31
    if mutation == "height_bias_0x32":
        low_y = height - 0x32
    eax = y & 0xFFFFFFFF
    low_x_fails = (x & 0xFFFFFFFF) < 0 if mutation == "x_lower_unsigned" else x < 0
    low_y_fails = (y & 0xFFFFFFFF) < 0 if mutation == "y_lower_unsigned" else y < 0
    if low_x_fails or x > half or low_y_fails or y > low_y:
        return bail()

    if flag and mutation != "flag_rect_dropped":
        hit = in_rect(x, y,
                      s32(case["panel_x"] + 0x110), s32(case["panel_x"] + 0x130),
                      s32(case["panel_y"] + height - 0x5F), s32(case["panel_y"] + height - 0x3F))
        eax = hit
        if hit == 0 and mutation != "flag_never_cleared":
            flag = 0

    inventory = 0 if mutation == "unit_inv_offset_0x5c" else case["unit_inv"]
    if inventory == 0:
        return bail()

    for address in OUT_GLOBS:
        globs[address] = 0xFFFFFFFF
    for address in CTRL_GLOBS:
        globs[address] = 0
    seen["reset"] = True
    eax = 0

    cursor_item = case["cursor_item"]
    holds = bool(cursor_item)
    if mutation == "cursor_item_test_inverted":
        holds = not holds
    if holds:
        return {"eax": cursor_item, "globs": globs, "arg18": arg18, "flag": flag, "seen": seen}

    limit = BOX_COUNT - 1 if mutation == "loop_ten_boxes" else BOX_COUNT
    for index in range(limit):
        left, right, top, bottom, _unused = (s32(v) for v in boxes[index])
        if mutation == "box_left_unsigned":
            skip = (left & 0xFFFFFFFF) <= 0
        else:
            skip = left <= 0
        if skip:
            eax = left & 0xFFFFFFFF        # 0x48bb52 loads the left edge before the test
            continue
        if mutation == "box_rect_axes_swapped":
            hit = in_rect(x, y, left, bottom, top, right)
        else:
            hit = in_rect(x, y, left, right, top, bottom)
        if hit == 0:
            eax = 0
            continue
        slot = 0 if index > SLOT_MAX else case["slots"][index]
        seen["slot"].append((case["unit_inv"], index))
        eax = slot
        if slot == 0:
            continue
        if mutation != "hover_flag_not_set":
            globs[HIT_FLAG] = 1
        if slot == globs[PREV_ITEM]:
            continue
        total = s32((left + right) & 0xFFFFFFFF)
        if mutation == "highlight_centre_unsigned":
            centre = ((left + right) & 0xFFFFFFFF) >> 1
        else:
            centre = (total - (-1 if total < 0 else 0)) >> 1
        globs[0x721E3C] = centre & 0xFFFFFFFF
        globs[0x721E44] = centre & 0xFFFFFFFF
        if mutation == "highlight_top_bottom_swapped":
            globs[0x721E40] = bottom & 0xFFFFFFFF
            globs[0x721E48] = top & 0xFFFFFFFF
        else:
            globs[0x721E40] = top & 0xFFFFFFFF
            globs[0x721E48] = bottom & 0xFFFFFFFF
        globs[0x7BCBF4] = slot
        globs[PREV_ITEM] = slot
        eax = slot if mutation == "eax_bottom_is_item" else bottom & 0xFFFFFFFF

    if mutation == "reset_not_modelled":
        globs = {a: poison(a) for a in OUT_GLOBS + CTRL_GLOBS}
    if mutation == "arg18_not_cleared":
        arg18 = SENTINEL
    return {"eax": eax, "globs": globs, "arg18": arg18, "flag": flag, "seen": seen}


def blank_case():
    return {"width": 640, "height": 480, "x": 100, "y": 100, "flag": 0,
            "panel_x": 80, "panel_y": -60, "pet": 5, "unit": 1, "unit_inv": 1,
            "cursor_item": 0, "error_return": 0x77,
            "slots": [0] * MAX_SLOTS, "boxes": [(0, 0, 0, 0, 0)] * BOX_COUNT}


def boxes(*hits):
    """Eleven records, empty except the indices named in hits: (index, left, right, top, bottom)."""
    table = [(0, 0, 0, 0, 0)] * BOX_COUNT
    for index, left, right, top, bottom in hits:
        table[index] = (left, right, top, bottom, 0)
    return table


FIXED = (
    ("pet lookup fails", dict(pet=0xFFFFFFFF)),
    ("unit lookup empty", dict(unit=0)),
    ("one box under the cursor", dict(
        x=50, y=60, boxes=boxes((3, 10, 90, 20, 100)), slots=[0, 0, 0, 0x0BEE0003] + [0] * 9)),
    ("cursor left of the view", dict(x=-1, y=60, boxes=boxes((3, 10, 90, 20, 100)),
                                     slots=[0, 0, 0, 0x0BEE0003] + [0] * 9)),
    ("cursor past half the width", dict(x=321, y=60)),
    ("cursor above the view", dict(x=50, y=-1)),
    ("cursor on the control panel", dict(x=50, y=431, boxes=boxes((3, 10, 90, 400, 431)))),
    ("cursor one past the height bias", dict(x=50, y=432)),
    ("flag set, cursor outside the panel box", dict(
        flag=1, x=50, y=60, panel_x=80, panel_y=-60,
        boxes=boxes((3, 10, 90, 20, 100)), slots=[0, 0, 0, 0x0BEE0003] + [0] * 9)),
    ("flag set, cursor inside the panel box", dict(
        flag=1, x=200, y=390, panel_x=80, panel_y=-60)),
    ("negative width", dict(width=-1, x=0, y=0)),
    ("unit without an inventory", dict(unit_inv=0)),
    ("cursor holds an item", dict(cursor_item=0x0BEE0009)),
    ("each box left is zero", dict(x=50, y=60)),
    ("a negative left edge", dict(x=50, y=60, boxes=boxes((3, -1, 90, 20, 100)),
                                   slots=[0, 0, 0, 0x0BEE0003] + [0] * 9)),
    ("a hit with no item in the slot", dict(x=50, y=60, boxes=boxes((3, 10, 90, 20, 100)))),
    ("two boxes holding the same item", dict(
        x=50, y=60, boxes=boxes((1, 10, 90, 20, 100), (5, 30, 70, 40, 80)),
        slots=[0, 0x0BEE0007, 0, 0, 0, 0x0BEE0007] + [0] * 7)),
    ("two boxes hit in one walk", dict(
        x=50, y=60, boxes=boxes((1, 10, 90, 20, 100), (5, 30, 70, 40, 80)),
        slots=[0, 0x0BEE0001, 0, 0, 0, 0x0BEE0005] + [0] * 7)),
    ("the last record is the hit", dict(
        x=50, y=60, boxes=boxes((10, 10, 90, 20, 100)),
        slots=[0] * 10 + [0x0BEE000A])),
    ("a box whose edges overflow their sum", dict(
        width=0x7FFFFFFF, x=0x30000000, y=10,
        boxes=boxes((2, 0x20000000, 0x60000000, 5, 20)),
        slots=[0, 0, 0x0BEE0002] + [0] * 10)),
    ("a box whose edges overflow to an odd negative sum", dict(
        width=0x7FFFFFFF, x=0x30000000, y=10,
        boxes=boxes((2, 0x20000001, 0x60000000, 5, 20)),
        slots=[0, 0, 0x0BEE0002] + [0] * 10)),
)


def draw_cases(rng, count):
    cases = []
    for _ in range(count):
        width = rng.choice((640, 800, 0, -1, -3, 641))
        height = rng.choice((480, 600, 100, 64))
        half = (width - (-1 if width < 0 else 0)) >> 1
        low_y = height - 0x31
        x = rng.choice((0, 1, half - 1, half, half + 1, -1, rng.randrange(0, max(1, half + 1)),
                        0x7FFFFFFF, -0x80000000))
        y = rng.choice((0, 1, low_y - 1, low_y, low_y + 1, -1, rng.randrange(0, max(1, low_y + 1)),
                        0x7FFFFFFF))
        table = []
        for _index in range(BOX_COUNT):
            left = rng.choice((0, -1, 1, rng.randrange(-40, 40)))
            right = left + rng.choice((-2, -1, 0, 1, 2, rng.randrange(0, 60)))
            top = rng.choice((0, -1, 1, rng.randrange(-40, 40)))
            bottom = top + rng.choice((-2, -1, 0, 1, 2, rng.randrange(0, 60)))
            table.append((left, right, top, bottom, rng.randrange(0, 4)))
        slots = [0] * MAX_SLOTS
        for index in range(MAX_SLOTS):
            if rng.randrange(4) == 0:
                slots[index] = 0x0BEE0000 + index
        case = blank_case()
        case.update(width=width, height=height, x=x, y=y,
                    flag=rng.choice((0, 1)), panel_x=rng.choice((80, 0, -16)),
                    panel_y=rng.choice((-60, 0, 32)),
                    pet=rng.choice((0xFFFFFFFF, 0, 1, 5, 7)),
                    unit=rng.choice((0, 1)), unit_inv=rng.choice((0, 1)),
                    cursor_item=rng.choice((0, 0, 0x0BEE00FF)),
                    slots=slots, boxes=table)
        cases.append(case)
    return cases


MUTATIONS = ("x_lower_unsigned", "y_lower_unsigned", "width_round_drop", "height_bias_0x32",
             "flag_rect_dropped", "flag_never_cleared", "unit_inv_offset_0x5c",
             "cursor_item_test_inverted", "box_left_unsigned", "box_rect_axes_swapped",
             "hover_flag_not_set", "highlight_centre_unsigned", "highlight_top_bottom_swapped",
             "loop_ten_boxes", "eax_bottom_is_item", "reset_not_modelled", "arg18_not_cleared")


def run_case(machine, st, case, mutation):
    st["pet_value"] = case["pet"] & 0xFFFFFFFF
    st["unit_value"] = case["unit"]
    st["error_return"] = case["error_return"] & 0xFFFFFFFF
    st["slot_values"] = list(case["slots"])
    for index, box in enumerate(case["boxes"]):
        base = BOX_TABLE + index * BOX_STRIDE
        for field, value in enumerate(box):
            machine.w32(base + 4 * field, value & 0xFFFFFFFF)
    machine.w32(PLAYER_GLOBAL, st["player"])
    machine.w32(CURSOR_X_GLOBAL, case["x"] & 0xFFFFFFFF)
    machine.w32(CURSOR_Y_GLOBAL, case["y"] & 0xFFFFFFFF)
    machine.w32(WIDTH, case["width"] & 0xFFFFFFFF)
    machine.w32(HEIGHT, case["height"] & 0xFFFFFFFF)
    machine.w32(PANEL_X, case["panel_x"] & 0xFFFFFFFF)
    machine.w32(PANEL_Y, case["panel_y"] & 0xFFFFFFFF)
    machine.w32(SELECTED_UNIT, case["flag"] & 0xFFFFFFFF)
    machine.view("inventory", st["player_inv"]).cursor = case["cursor_item"]
    machine.view("unit", st["unit"]).inventory = case["unit_inv"]
    for address in OUT_GLOBS + CTRL_GLOBS:
        machine.w32(address, poison(address))
    machine.w32(st["arg"] + 0x18, SENTINEL)
    st["pet"].clear()
    st["unit_calls"].clear()
    st["errors"].clear()
    st["slot_calls"].clear()

    result = machine.call(ADDR, st["arg"], limit=20000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit("FUN_0048ba50 did not return within the budget")

    want = model(case, mutation)
    problems = []
    got = result & 0xFFFFFFFF
    if got != want["eax"]:
        problems.append(f"eax {got:#x} want {want['eax']:#x}")
    for address in OUT_GLOBS + CTRL_GLOBS:
        seen = machine.r32(address)
        if seen != want["globs"][address]:
            problems.append(f"[{address:08x}] {seen:#x} want {want['globs'][address]:#x}")
    arg18 = machine.r32(st["arg"] + 0x18)
    if arg18 != want["arg18"]:
        problems.append(f"arg +0x18 {arg18:#x} want {want['arg18']:#x}")
    selected = machine.r32(SELECTED_UNIT)
    if selected != want["flag"]:
        problems.append(f"[{SELECTED_UNIT:08x}] {selected:#x} want {want['flag']:#x}")
    if len(st["errors"]) != want["seen"]["error"]:
        problems.append(f"error line {len(st['errors'])} want {want['seen']['error']}")
    elif st["errors"] and st["errors"][0] != (ERROR_CODE, ERROR_ARG, 0):
        problems.append(f"error line args {st['errors'][0]} want ({ERROR_CODE:#x}, {ERROR_ARG}, 0)")
    if len(st["pet"]) != 1 or st["pet"][0] != (st["player"], 0):
        problems.append(f"pet lookup {st['pet']} want [({st['player']:#x}, 0)]")
    if case["pet"] != 0xFFFFFFFF:
        if len(st["unit_calls"]) != 1 or st["unit_calls"][0] != (case["pet"], 1):
            problems.append(f"unit lookup {st['unit_calls']} want [({case['pet']}, 1)]")
    elif st["unit_calls"]:
        problems.append(f"unit lookup {st['unit_calls']} want []")
    if st["slot_calls"] != want["seen"]["slot"]:
        problems.append(f"slot lookups {st['slot_calls']} want {want['seen']['slot']}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    st = {"pet": [], "unit_calls": [], "errors": [], "slot_calls": []}

    machine.hook(PET_FIND, lambda e: (st["pet"].append((e.mu.reg_read(UC_X86_REG_ECX), e.arg(0))),
                                      st["pet_value"])[1], 1)
    machine.hook(UNIT_FIND, lambda e: (st["unit_calls"].append((e.mu.reg_read(UC_X86_REG_ECX),
                                                                e.mu.reg_read(UC_X86_REG_EDX))),
                                       st["unit_value"])[1], 0)
    machine.hook(ERROR_LINE, lambda e: (st["errors"].append((e.mu.reg_read(UC_X86_REG_ECX),
                                                             e.mu.reg_read(UC_X86_REG_EDX),
                                                             e.arg(0))),
                                        st["error_return"])[1], 1)

    def slot_item(e):
        inventory, index = e.arg(0), e.arg(1)
        st["slot_calls"].append((inventory, index))
        if inventory == 0 or e.view("inventory", inventory).magic != ITEM_TAG:
            return 0
        if index > SLOT_MAX:
            return 0
        return st["slot_values"][index] if index < len(st["slot_values"]) else 0

    machine.hook(SLOT_ITEM, slot_item, 2)

    st["player"] = machine.alloc(0x80)
    st["player_inv"] = machine.alloc(0x40)
    st["unit"] = machine.alloc(0x80)
    st["unit_inv"] = machine.alloc(0x40)
    st["arg"] = machine.alloc(0x40)
    machine.view("inventory", st["player_inv"]).magic = ITEM_TAG
    machine.view("inventory", st["unit_inv"]).magic = ITEM_TAG
    machine.view("unit", st["player"]).inventory = st["player_inv"]

    drawn = draw_cases(rng, max(0, args.count - len(FIXED)))
    cases = []
    for label, over in FIXED:
        case = blank_case()
        case.update(over)
        cases.append((label, case))
    for number, case in enumerate(drawn):
        cases.append((f"drawn {number}", case))

    resolved = []
    for label, case in cases:
        case["unit"] = st["unit"] if case["unit"] else 0
        case["unit_inv"] = st["unit_inv"] if case["unit_inv"] else 0
        resolved.append((label, case))

    for label, case in resolved:
        problems = run_case(machine, st, case, None)
        if problems:
            raise SystemExit(f"{label}: " + "; ".join(problems))
    print(f"ok: {len(resolved)} cases of FUN_0048ba50 (hire_box_hover_scan)")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = None
            for label, case in resolved:
                problems = run_case(machine, st, case, mutation)
                if problems:
                    caught = (label, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[0]} — {caught[1]}")


if __name__ == "__main__":
    main()