# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00488f10 (panel_tab_refresh) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python panel_tab_refresh.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00488f10

`FUN_00488f10` (0x488f10..0x489051) takes no arguments and returns with a
plain RET; ECX at entry is push padding (the epilogue is MOV ESP,EBP):

    mode = DAT_007bcbf0                         # the panel-mode global
    if mode not in 1..4: return                 # EAX keeps the mode
    if hand_item(client_player()[+0x60]): return  # the cursor item gate
    if cursor_state() not in 1, 4 or 7: return  # DAT_007a6af0's getter
    DAT_007bc9e4, DAT_007bc9f8, DAT_007bca0c, DAT_007bca20 = 0
    DAT_007bcbf0 = 1
    reset_cursor_item(hand_item(client_player()[+0x60]))    # FUN_00468070
    idx = DAT_007bcc40
    if 0 <= idx < DAT_00722160:                 # signed compares
        entry = 0x7bc9e8 + idx * 20
        if (u16)entry != 0x276f:
            tabs_select(DAT_007bcc44)           # FUN_00488e10
            DAT_007bcbf0 = (u32)entry + 2
            publish((u32)entry + 2, (u32)entry + 8, 0)    # FUN_00468040
    if store_open(&local):                      # FUN_004b3230, local is [EBP-4]
        unit = client_unit_find(local, 1)       # names.tsv: ECX the id, EDX the type
        if unit:
            x = cursor_x(); y = cursor_y()      # FUN_00468730 / FUN_00468740
            if the grid rectangle 0x7bcb5c..0x7bcb68 holds (x, y):
                item_under_cursor(EAX 0x7bcb58, unit, [unit+0x60], 0, x, y,
                                  (u8)DAT_007bcc04)       # FUN_00487000, six words
                DAT_00721e38 = 0

The rectangle test is inclusive on both bounds (jl/jg against the pairs, so
a point on any of the four edges is in). The tab table entries are 20 bytes:
the type word at +0, the mode value at +2, the publish value at +8; the four
tab-selection dwords sit 4 bytes below entries -1..2, inside the seeded
region the observables read back.

EAX at return is the last callee's answer along the path taken: the mode on
a gate miss, the hand-item pointer when the cursor gate fires, the cursor
state on that gate's miss, the store answer when the hover tail stops there,
0 when no unit is found, y on a rectangle miss and the item-under-cursor
answer after the popup call. The eleven callees are hooked with their own
answers, their bodies belonging to oracles of their own; the store predicate
gets the address of the frame slot in ECX, recorded as a delta against EBP
(the slot is [EBP-4], so the delta is -4).

`--mutation-check` plants one defect per run in the model; a mutant must be
caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP)

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x488F10
NAME = "panel_tab_refresh"

M32 = 0xFFFFFFFF
PANEL_MODE = 0x7BCBF0           # the panel-mode global (menu.md)
MODES = (1, 2, 3, 4)            # the modes the gate lets through

PLAYER = 0x463DD0               # client_player: no argument (names.tsv:668)
HAND_ITEM = 0x63C1E0            # the cursor item getter, one stack word
CURSOR_STATE = 0x468830         # returns DAT_007a6af0 (belt-box-click-handled.md:48)
RESET_CURSOR_ITEM = 0x468070    # re-sets the client's cursor item (collision.md:4169)
TABS_SELECT = 0x488E10          # tabs_select_by_id (names.tsv:1042)
PUBLISH = 0x468040              # publish_mode_seven_eight (names.tsv:713)
STORE_OPEN = 0x4B3230           # the store predicate, the frame slot's address in ECX
UNIT_FIND = 0x463990            # client_unit_find: ECX the id, EDX the type
CURSOR_X = 0x468730             # cursor x (cursor-in-offset-rect.md:35)
CURSOR_Y = 0x468740             # cursor y
ITEM_UNDER_CURSOR = 0x487000    # EAX the grid layout, six stack words below it

TAB_INDEX = 0x7BCC40            # the last tab (inv_tab_last_used)
TAB_LIMIT = 0x722160            # the tab count bound
TAB_SEL = 0x7BCC44              # the value tabs_select gets in EAX
TAB_TABLE = 0x7BC9E8            # 20-byte entries: type word +0, mode +2, publish +8
TAB_STRIDE = 20
TYPE_MARK = 0x276F              # the type word that skips the tab block
REGION = 0x7BC9D4               # the seeded window: entries -1..4 plus the tab dwords
REGION_SIZE = 0x74
TAB_OFF = (0x10, 0x24, 0x38, 0x4C)   # the four tab-selection dwords inside REGION
GRID = 0x7BCB58                  # the layout base the last callee takes in EAX
GRID_BASE = 0x00010000          # the layout word the rig writes at GRID
RECT = (0x7BCB5C, 0x7BCB60, 0x7BCB64, 0x7BCB68)   # x lo, x hi, y lo, y hi
CASE_B = (500, 600, 700, 800)   # the bounds the cases write into the rectangle
PAGE = 0x7BCC04                  # one byte, the last stack word
HOVER_FLAG = 0x721E38            # the white-name hover flag, cleared on the last path

SENTINEL = 0x0C0FFEE0            # what each watched word holds before the call
SENTINEL_WORD = 0xFEE0           # the type word the sentinel fill leaves at +0
INV_OFFSET = 0x60                # [block + 0x60] is the inventory word
FIND_TYPE = 1                    # the type client_unit_find is called with
ITEM_ANSWER = 0x00499900         # what the item-under-cursor hook gives back
STORE_OPEN_DELTA = -4            # the frame slot sits at [EBP-4]
LIMIT = 4000
KEYS = ("trace", "mode", "hover", "region", "eax", "esp")


def dword(value):
    return (value & M32).to_bytes(4, "little")


def word(value):
    return (value & 0xFFFF).to_bytes(2, "little")


def seeded_region(case):
    """The bytes the rig writes into REGION and the model expects back: the
    sentinel fill, then each of the five entries' type word, mode value and
    publish value."""
    type_word, mode_value, publish_value = case[7], case[8], case[9]
    buf = bytearray(dword(SENTINEL) * (REGION_SIZE // 4))
    for index in range(5):
        off = TAB_TABLE - REGION + TAB_STRIDE * index
        buf[off:off + 2] = word(type_word)
        buf[off + 2:off + 6] = dword(mode_value)
        buf[off + 8:off + 12] = dword(publish_value)
    return bytearray(buf)


def in_rect(rect, x, y, drop_lower_x=False, drop_upper_y=False):
    """One rectangle's four compares: x and y at or above their lower bounds
    and at or below their upper ones."""
    x_lo, x_hi, y_lo, y_hi = rect
    low = x_lo + 1 if drop_lower_x else x_lo
    high = y_hi - 1 if drop_upper_y else y_hi
    return low <= x <= x_hi and y_lo <= y <= high


def parse(case, mutation=None):
    """What FUN_00488f10 does with these globals: the hook trace, the panel
    mode, the hover flag, the region bytes, EAX and ESP at the return."""
    (mode, inv, hand, hand2, state, idx, limit, type_word, mode_value,
     publish_value, sel, store, out_id, unit_found, inv_unit, x, y,
     page) = case
    trace = []
    value = mode & M32
    final_mode = mode & M32
    hover = SENTINEL
    went = False
    if mutation == "gate_mode_widened":
        modes = MODES + (0,)
    elif mutation == "gate_mode_drops_four":
        modes = (1, 2, 3)
    else:
        modes = MODES
    if (mode & M32) in modes:
        trace.append(("player",))
        trace.append(("hand_item", inv & M32))
        held = 0 if mutation == "hand_item_ignored" else hand & M32
        if held:
            value = hand & M32
        else:
            trace.append(("cursor_state",))
            if mutation == "cursor_state_widened":
                states = (1, 2, 4, 7)
            elif mutation == "cursor_state_drops_seven":
                states = (1, 4)
            else:
                states = (1, 4, 7)
            if (state & M32) not in states:
                value = state & M32
            else:
                went = True
                trace.append(("player",))
                trace.append(("hand_item", inv & M32))
                if mutation != "reset_cursor_item_dropped":
                    held2 = 0 if mutation == "reset_cursor_item_ecx_zero" \
                        else hand2 & M32
                    trace.append(("reset_cursor_item", held2))
                final_mode = mode & M32 if mutation == "mode_not_reset_one" else 1
                if mutation == "tab_limit_off":
                    run_tab = idx >= 0
                else:
                    run_tab = 0 <= idx < limit
                if run_tab:
                    entry_type = type_word if idx <= 4 else SENTINEL_WORD
                    if mutation == "type_word_ignored" or entry_type != TYPE_MARK:
                        arg = 0 if mutation == "tabs_select_argument_zeroed" \
                            else sel & M32
                        trace.append(("tabs_select", arg))
                        final_mode = mode_value & M32
                        edx = 1 if mutation == "publish_edx_not_zero" else 0
                        trace.append(("publish", mode_value & M32,
                                      publish_value & M32, edx))
                trace.append(("store_open", STORE_OPEN_DELTA))
                value = store & M32
                if value and mutation != "store_test_dropped":
                    ftype = 2 if mutation == "unit_find_type_two" else FIND_TYPE
                    trace.append(("unit_find", out_id & M32, ftype))
                    value = 0
                    if unit_found:
                        trace.append(("cursor_x",))
                        trace.append(("cursor_y",))
                        value = y & M32
                        inside = in_rect(CASE_B, x, y,
                                         drop_lower_x=mutation == "grid_lower_x_exclusive",
                                         drop_upper_y=mutation == "grid_upper_y_exclusive")
                        if inside:
                            trace.append(("item_under_cursor",
                                          4 if mutation == "layout_eax_wrong" else 0,
                                          0, inv_unit & M32,
                                          inv_unit & M32
                                          if mutation == "cursor_arg_not_zero" else 0,
                                          x & M32, y & M32,
                                          0 if mutation == "page_byte_zeroed"
                                          else page & M32))
                            hover = SENTINEL if mutation == "hover_flag_left" else 0
                            value = ITEM_ANSWER
    region = seeded_region(case)
    if went and mutation != "tab_dwords_not_cleared":
        for off in TAB_OFF:
            region[off:off + 4] = b"\x00\x00\x00\x00"
    return {"trace": tuple(trace), "mode": final_mode & M32, "hover": hover,
            "region": bytes(region), "eax": value & M32, "esp": None}


class Rig:
    """One emulator with the eleven callees hooked; each case writes the
    globals, the tab table region and the two blocks."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed)
        self.events = []
        self.answers = {}
        self.hand_calls = 0
        self.player = self.machine.alloc(0x80)
        self.unit = self.machine.alloc(0x80)
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000
        m = self.machine
        m.hook(PLAYER, self.on_player, 0)
        m.hook(HAND_ITEM, self.on_hand_item, 1)
        m.hook(CURSOR_STATE, self.on_cursor_state, 0)
        m.hook(RESET_CURSOR_ITEM, self.on_reset_cursor_item, 0)
        m.hook(TABS_SELECT, self.on_tabs_select, 0)
        m.hook(PUBLISH, self.on_publish, 0)
        m.hook(STORE_OPEN, self.on_store_open, 0)
        m.hook(UNIT_FIND, self.on_unit_find, 0)
        m.hook(CURSOR_X, self.on_cursor_x, 0)
        m.hook(CURSOR_Y, self.on_cursor_y, 0)
        m.hook(ITEM_UNDER_CURSOR, self.on_item_under_cursor, 6)

    def on_player(self, machine):
        self.events.append(("player",))
        return self.player

    def on_hand_item(self, machine):
        self.events.append(("hand_item", machine.arg(0)))
        self.hand_calls += 1
        first, second = self.answers["hand"]
        return first if self.hand_calls == 1 else second

    def on_cursor_state(self, machine):
        self.events.append(("cursor_state",))
        return self.answers["state"]

    def on_reset_cursor_item(self, machine):
        self.events.append(("reset_cursor_item",
                            machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_tabs_select(self, machine):
        self.events.append(("tabs_select", machine.mu.reg_read(UC_X86_REG_EAX)))
        return 0

    def on_publish(self, machine):
        mu = machine.mu
        self.events.append(("publish", mu.reg_read(UC_X86_REG_EAX),
                            mu.reg_read(UC_X86_REG_ECX),
                            mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_store_open(self, machine):
        mu = machine.mu
        ecx = mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("store_open", ecx - mu.reg_read(UC_X86_REG_EBP)))
        machine.w32(ecx, self.answers["out"])
        return self.answers["store"]

    def on_unit_find(self, machine):
        mu = machine.mu
        self.events.append(("unit_find", mu.reg_read(UC_X86_REG_ECX),
                            mu.reg_read(UC_X86_REG_EDX)))
        return self.answers["unit"]

    def on_cursor_x(self, machine):
        self.events.append(("cursor_x",))
        return self.answers["x"]

    def on_cursor_y(self, machine):
        self.events.append(("cursor_y",))
        return self.answers["y"]

    def on_item_under_cursor(self, machine):
        mu = machine.mu
        self.events.append(("item_under_cursor",
                            mu.reg_read(UC_X86_REG_EAX) - GRID,
                            machine.arg(0) - self.unit, machine.arg(1),
                            machine.arg(2), machine.arg(3), machine.arg(4),
                            machine.arg(5)))
        return ITEM_ANSWER

    def run(self, case):
        (mode, inv, hand, hand2, state, idx, limit, type_word, mode_value,
         publish_value, sel, store, out_id, unit_found, inv_unit, x, y,
         page) = case
        machine = self.machine
        mu = machine.mu
        self.events = []
        self.hand_calls = 0
        self.answers = {"hand": (hand & M32, hand2 & M32),
                        "state": state & M32, "store": store & M32,
                        "out": out_id & M32,
                        "unit": self.unit if unit_found else 0,
                        "x": x & M32, "y": y & M32}
        machine.w32(self.player + INV_OFFSET, inv & M32)
        machine.w32(self.unit + INV_OFFSET, inv_unit & M32)
        machine.w32(PANEL_MODE, mode & M32)
        machine.w32(HOVER_FLAG, SENTINEL)
        machine.w32(TAB_INDEX, idx & M32)
        machine.w32(TAB_LIMIT, limit & M32)
        machine.w32(TAB_SEL, sel & M32)
        machine.w32(PAGE, page & 0xFF)
        machine.w32(GRID, GRID_BASE)
        for addr, value in zip(RECT, CASE_B, strict=True):
            machine.w32(addr, value)
        mu.mem_write(REGION, bytes(seeded_region(case)))
        machine.call(FUNC, limit=LIMIT)
        return {
            "trace": tuple(self.events),
            "mode": machine.r32(PANEL_MODE),
            "hover": machine.r32(HOVER_FLAG),
            "region": bytes(mu.mem_read(REGION, REGION_SIZE)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def case(mode=1, inv=0x2222, hand=0, hand2=0x7777, state=7, idx=1, limit=3,
         type_word=0x1234, mode_value=0x1111, publish_value=0x3333, sel=0x44,
         store=1, out_id=0x55, unit_found=1, inv_unit=0x66, x=550, y=750,
         page=0):
    return (mode, inv, hand, hand2, state, idx, limit, type_word, mode_value,
            publish_value, sel, store, out_id, unit_found, inv_unit, x, y,
            page)


def fixed_cases():
    """(the case tuple): both gates and their edges, the cursor-item and
    cursor-state returns, the tab table's three skips, the store predicate,
    a missing unit, the rectangle's edges, the page byte and the mode reset."""
    return [
        case(),                                   # the whole body, popup included
        case(mode=0),                             # the gate rejects mode 0
        case(mode=5),                             # a mode outside the gate
        case(mode=4),                             # the gate's last mode
        case(hand=0x8888),                        # a cursor item: return after it
        case(state=2),                            # the cursor state gate's miss
        case(state=1),                            # another state the gate keeps
        case(idx=3, limit=3),                     # the tab index at the bound
        case(idx=-1),                             # a negative index: signed gate
        case(type_word=TYPE_MARK),                # the type word skips the block
        case(store=0),                            # the store predicate closed
        case(unit_found=0),                       # no unit at the cell
        case(x=499),                              # one left of the rectangle
        case(x=500, y=700),                       # the rectangle's lower corner
        case(y=801),                              # one above the rectangle
        case(x=600, y=800),                       # the rectangle's upper corner
        case(page=128),                           # the page byte
        case(mode=2, idx=3, limit=3),             # the mode reset shows in the global
    ]


MUTATIONS = (
    "gate_mode_widened", "gate_mode_drops_four", "hand_item_ignored",
    "cursor_state_widened", "cursor_state_drops_seven", "mode_not_reset_one",
    "tab_dwords_not_cleared", "tab_limit_off", "type_word_ignored",
    "tabs_select_argument_zeroed", "publish_edx_not_zero",
    "reset_cursor_item_dropped", "reset_cursor_item_ecx_zero",
    "store_test_dropped", "unit_find_type_two", "grid_lower_x_exclusive",
    "grid_upper_y_exclusive", "page_byte_zeroed", "hover_flag_left",
    "cursor_arg_not_zero", "layout_eax_wrong", "esp_off_by_four",
)


def random_case(rng):
    """Random modes, states, indexes and points, with the interesting values
    mixed in; the tab index stays inside the seeded entries."""
    mode = rng.choice([0, 1, 2, 3, 4, 5, 6, 0xE, 0xFFFFFFFF])
    hand = rng.choice([0, 0, rng.getrandbits(32)])
    state = rng.choice([1, 2, 4, 7, 8, 0, 0xFFFFFFFF])
    idx = rng.randint(-2, 4)
    limit = rng.randint(0, 5)
    type_word = rng.choice([TYPE_MARK, 0x1234, SENTINEL_WORD, rng.getrandbits(16)])
    x = rng.choice([rng.randint(0, 900), rng.randint(495, 605)])
    y = rng.choice([rng.randint(0, 900), rng.randint(695, 805)])
    return case(mode=mode, inv=rng.getrandbits(32), hand=hand,
                hand2=rng.getrandbits(32), state=state, idx=idx, limit=limit,
                type_word=type_word, mode_value=rng.getrandbits(32),
                publish_value=rng.getrandbits(32), sel=rng.getrandbits(32),
                store=rng.randrange(2), out_id=rng.getrandbits(32),
                unit_found=rng.randrange(2), inv_unit=rng.getrandbits(32),
                x=x, y=y, page=rng.randrange(256))


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "trace":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"step {index}: got={left!r} want={right!r}"
        return f"{len(got)} steps against {len(want)}"
    if key == "region":
        for index in range(len(want)):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model."""
    rng = random.Random(seed)
    rig.rng.seed(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation)
        want["esp"] = rig.sp_init + (4 if mutation == "esp_off_by_four" else 0)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()