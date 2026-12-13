# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004889d0 (a panel message picks the unit under the mouse) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python panel_cell_unit_pick.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004889d0

`FUN_004889d0` (0x4889d0..0x488afc) takes one stack argument, a message record, and returns with `ret 4`:

    mode = DAT_007bcbf0                        ; menu.md: the panel-mode global
    if mode not in 0..4: return                ; the body never runs, EAX keeps the mode
    x = (u16)record[0xc]; y = (u16)record[0xe]
    DAT_007bca4c = x; DAT_007bcbd8 = y         ; written whatever the tests answer
    if client_cursor_item() and box A holds (x, y):
        return                                 ; EAX stays that cursor pointer
    if mode == 0 or FUN_004b3230(&record) == 0:
        FUN_004873a0(record)                   ; char-panel.md: walks the box table at 0x7bcc58
        return
    unit = client_unit_find(record, 1)         ; names.tsv: ECX the id, EDX the type
    if unit == 0:
        FUN_004873a0(record); return
    if box A holds (x, y):                     ; the same four globals, tested a second time
        record[0x18] = 1; record[0x1c] = 0
        if the grid rectangle inside DAT_007bcb58 holds (x, y):
            FUN_00487000(EAX DAT_007bcb58, [unit+0x60], 0, x, y, DAT_007bcc04)
            record[0x18] = 1; record[0x1c] = 0; DAT_00721e38 = 0
        else:
            FUN_004873a0(record)
    else:
        FUN_004873a0(record)

All three rectangle tests are inclusive on both bounds: `jl`/`jg` against the lower x and lower y pair and
`jle`/`jg` against the upper ones, so a point sitting exactly on DAT_007bcbb4 or DAT_007bcb68 is inside. Box
A is `DAT_007bcbb0 <= x <= DAT_007bcbb4` with `DAT_007bcbb8 <= y <= DAT_007bcbbc`; the grid rectangle is
`DAT_007bcb5c <= x <= DAT_007bcb60` with `DAT_007bcb64 <= y <= DAT_007bcb68`, and `DAT_007bcb58` is the
layout base those four bounds sit inside. That same address goes to `FUN_00487000` in EAX
(d2common-items.md: the grid layout, then unit, inventory, cursor item, mouse x, mouse y and page on the
stack, the cursor item pushed as 0 here).

`FUN_004b3230` gets the address of the argument slot, `lea ecx,[ebp+8]`, so it reads the record pointer back
off the stack; the trace records that pointer and where the slot sits under the frame. The five callees are
hooked with their own return values, their bodies belonging to oracles of their own.

ECX is left out of the readings: it holds whatever the last callee left, and the hooked ones set it from
their stub rather than from game.exe.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, \
    UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4889D0
NAME = "panel_cell_unit_pick"

PANEL_MODE = 0x7BCBF0           # the panel-mode global (menu.md)
MODES = (0, 1, 2, 3, 4)         # the five the gate lets through

CURSOR_ITEM = 0x4680A0          # client_cursor_item: no argument
STORE_OPEN = 0x4B3230           # the NPC predicate, the argument slot's address in ECX
UNIT_FIND = 0x463990            # client_unit_find: ECX the id, EDX the type
BOX_TABLE = 0x4873A0            # one stack argument: the record
ITEM_UNDER_CURSOR = 0x487000    # EAX the grid layout, six stack words below it

RECT_A = (0x7BCBB0, 0x7BCBB4, 0x7BCBB8, 0x7BCBBC)      # x lo, x hi, y lo, y hi
GRID = 0x7BCB58                                       # the layout base the last callee takes in EAX
RECT_B = (0x7BCB5C, 0x7BCB60, 0x7BCB64, 0x7BCB68)     # the grid rectangle inside that layout
PAGE = 0x7BCC04                                       # one byte, the last stack word
GRID_BASE = 0x00010000                                # the layout word the rig writes at GRID

CASE_A = (100, 600, 300, 800)                         # the bounds the cases write into box A
CASE_B = (500, 600, 700, 800)                         # and into the grid rectangle, a corner of A

CURSOR_WORDS = (0x7BCA4C, 0x7BCBD8)                   # the two words the point goes to
HOVER_FLAG = 0x721E38                                 # cleared on the last path only

BOX_TABLE_ANSWER = 0x5A5A0000                         # what the box-table hook gives back
INVENTORY = 0x60                                      # [unit + 0x60] is the inventory word
FIND_TYPE = 1                                         # the type client_unit_find is called with
UNIT_VALUE = 0x1234                                   # the inventory word the rig writes
IN_BLOCK = 16                                         # the record sits here in its block
REC_SIZE = 48                                         # the watched record size
SENTINEL = 0x0C0FFEE0                                 # what each watched word holds before the call
LIMIT = 4000
SLOT_ABOVE_FRAME = 24                                 # [EBP+8] under the frame the callee sees

KEYS = ("trace", "words", "hover", "block", "eax", "esp")


def dword(value):
    return (value & 0xFFFFFFFF).to_bytes(4, "little")


def filled(size):
    """The fill the rig writes and the model expects back where the body writes nothing."""
    return SENTINEL.to_bytes(4, "little") * (size // 4)


def inside(rect, x, y, drop_lower_x=False, drop_upper_y=False):
    """One rectangle's four compares: x and y at or above their lower bounds and at or below their
    upper ones."""
    x_lo, x_hi, y_lo, y_hi = rect
    low = x_lo + 1 if drop_lower_x else x_lo
    high = y_hi - 1 if drop_upper_y else y_hi
    return low <= x <= x_hi and y_lo <= y <= high


def block_of(x, y, handled, low):
    """The block the call should leave: the fill, the two coordinate words, then the record's own."""
    block = bytearray(filled(IN_BLOCK + REC_SIZE))
    block[IN_BLOCK + 0xC:IN_BLOCK + 0x10] = dword(x & 0xFFFF)     # the rig's two writes, the
    block[IN_BLOCK + 0xE:IN_BLOCK + 0x12] = dword(y & 0xFFFF)     # second over the first's top
    if handled:
        block[IN_BLOCK + 0x18:IN_BLOCK + 0x1C] = dword(1)
        block[IN_BLOCK + 0x1C:IN_BLOCK + 0x20] = dword(low)
    return bytes(block)


def parse(case, answers, mutation=None):
    """What FUN_004889d0 does with these globals: the hook trace, the words it stores, the block it
    leaves behind and the EAX it returns."""
    mode, x, y, cursor, store, unit, page = case
    trace = []
    hover = SENTINEL
    words = (SENTINEL, SENTINEL)
    value = mode
    handled = False
    low = SENTINEL
    modes = MODES[1:] if mutation == "gate_drops_zero" else (MODES if mutation != "gate_widened"
                                                             else MODES + (5,))
    if mode in modes:
        trace.append(("cursor_item",))
        early = cursor and inside(CASE_A, x, y) and mutation != "cursor_over_a_returns"
        if early:
            return {"trace": tuple(trace), "words": (x, y), "hover": hover,
                    "block": block_of(x, y, handled, low), "eax": answers["cursor_item"],
                    "esp": None}
        words = (y, x) if mutation == "words_swapped" else (x, y)
        run_box = mode == 0
        if not run_box:
            trace.append(("store_open", 0, SLOT_ABOVE_FRAME))
            run_box = (not store) if mutation != "store_test_dropped" else False
        if not run_box:
            trace.append(("unit_find", FIND_TYPE, 0))
            run_box = (not unit) if mutation != "unit_find_dropped" else False
        if run_box:
            if mutation != "box_table_dropped":
                trace.append(("box_table", 0))
            value = answers["box_table"]
        else:
            strict = inside(CASE_A, x, y, drop_lower_x=mutation == "box_a_lower_x_exclusive",
                            drop_upper_y=mutation == "box_a_upper_y_exclusive")
            if strict:
                handled = True
                low = 0
                grid = inside(CASE_B, x, y, drop_lower_x=mutation == "grid_lower_x_exclusive",
                              drop_upper_y=mutation == "grid_upper_y_exclusive")
                if grid:
                    if mutation != "box_table_dropped":
                        trace.append(("item_under_cursor",
                                      4 if mutation == "layout_argument_shifted" else 0, 0,
                                      UNIT_VALUE,
                                      SENTINEL if mutation == "cursor_arg_is_record" else 0,
                                      x, y, 0 if mutation == "page_word_zeroed" else page))
                    handled = True
                    low = SENTINEL if mutation == "record_low_left" else 0
                    hover = SENTINEL if mutation == "hover_flag_left" else 0
                    value = 0
                elif mutation != "box_table_dropped":
                    trace.append(("box_table", 0))
                    value = answers["box_table"]
            elif mutation != "box_table_dropped":
                trace.append(("box_table", 0))
                value = answers["box_table"]
    if mutation == "handled_fields_left":
        handled = False
    return {"trace": tuple(trace), "words": words, "hover": hover,
            "block": block_of(x, y, handled, low), "eax": value, "esp": None}


class Rig:
    """One emulator with the five callees hooked; each case writes the globals and the record."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed)
        self.events = []
        self.answers = {"box_table": BOX_TABLE_ANSWER, "cursor_item": 0, "store_open": 0,
                        "unit_find": 0}
        self.unit = self.machine.alloc(INVENTORY + 8)
        self.block = self.machine.alloc(IN_BLOCK + REC_SIZE)
        self.rec = self.block + IN_BLOCK
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000
        self.machine.hook(CURSOR_ITEM, self.on_cursor_item, 0)
        self.machine.hook(STORE_OPEN, self.on_store_open, 0)
        self.machine.hook(UNIT_FIND, self.on_unit_find, 0)
        self.machine.hook(BOX_TABLE, self.on_box_table, 1)
        self.machine.hook(ITEM_UNDER_CURSOR, self.on_item_under_cursor, 6)

    def on_cursor_item(self, machine):
        self.events.append(("cursor_item",))
        return self.answers["cursor_item"]

    def on_store_open(self, machine):
        mu = machine.mu
        ecx = mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("store_open", machine.r32(ecx) - self.rec,
                            ecx - mu.reg_read(UC_X86_REG_ESP)))
        return self.answers["store_open"]

    def on_unit_find(self, machine):
        mu = machine.mu
        self.events.append(("unit_find", mu.reg_read(UC_X86_REG_EDX),
                            mu.reg_read(UC_X86_REG_ECX) - self.rec))
        return self.answers["unit_find"]

    def on_box_table(self, machine):
        self.events.append(("box_table", machine.arg(0) - self.rec))
        return self.answers["box_table"]

    def on_item_under_cursor(self, machine):
        mu = machine.mu
        self.events.append(("item_under_cursor", mu.reg_read(UC_X86_REG_EAX) - GRID,
                            machine.arg(0) - self.unit, machine.arg(1), machine.arg(2),
                            machine.arg(3), machine.arg(4), machine.arg(5)))
        return self.answers["box_table"]

    def run(self, case, bounds):
        mode, x, y, cursor, store, unit, page = case
        machine = self.machine
        mu = machine.mu
        rect_a, rect_b = bounds
        self.events = []
        self.answers = {"box_table": BOX_TABLE_ANSWER, "store_open": store,
                        "unit_find": self.unit if unit else 0,
                        "cursor_item": self.unit + 0x40 if cursor else 0}
        machine.w32(self.unit + INVENTORY, UNIT_VALUE)
        mu.mem_write(self.block, filled(IN_BLOCK + REC_SIZE))
        machine.w32(self.rec + 0xC, x & 0xFFFF)          # the body reads these two as words
        machine.w32(self.rec + 0xE, y & 0xFFFF)
        for addr in list(CURSOR_WORDS) + [HOVER_FLAG]:
            machine.w32(addr, SENTINEL)
        machine.w32(PANEL_MODE, mode & 0xFFFFFFFF)
        machine.w32(PAGE, page)
        for addr, value in zip(RECT_A, rect_a, strict=False):
            machine.w32(addr, value)
        machine.w32(GRID, GRID_BASE)
        for addr, value in zip(RECT_B, rect_b, strict=False):
            machine.w32(addr, value)
        machine.call(FUNC, self.rec, limit=LIMIT)
        return {
            "trace": tuple(self.events),
            "words": tuple(machine.r32(addr) for addr in CURSOR_WORDS),
            "hover": machine.r32(HOVER_FLAG),
            "block": bytes(mu.mem_read(self.block, IN_BLOCK + REC_SIZE)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """(mode, x, y, cursor, store, unit, page): the gate, both rectangles and their edges."""
    return [
        (0, 150, 350, 0, 0, 0, 0),                       # mode 0: the box table, no panel body
        (0, 50, 100, 1, 0, 0, 0),                        # a cursor item outside box A
        (1, 550, 750, 0, 1, 1, 3),                       # the whole body: the item under the cursor
        (2, 150, 350, 0, 0, 1, 0),                       # the store predicate closed
        (3, 550, 750, 0, 1, 0, 1),                       # no unit at the cell
        (4, 50, 100, 1, 1, 1, 255),                      # a cursor item outside box A
        (5, 550, 750, 1, 1, 1, 0),                       # a mode outside the gate
        (0xE, 550, 750, 1, 1, 1, 0),                     # the cube's own mode
        (1, 550, 750, 1, 1, 1, 0),                       # a cursor item inside box A
        (1, 100, 300, 0, 1, 1, 0),                       # box A's lower corner, second test
        (1, 600, 800, 0, 1, 1, 0),                       # box A's upper corner, in the grid too
        (1, 99, 350, 0, 1, 1, 0),                        # one below box A's x
        (1, 601, 350, 0, 1, 1, 0),                       # one above it
        (1, 150, 299, 0, 1, 1, 0),                       # one below box A's y
        (1, 150, 801, 0, 1, 1, 0),                       # one above it
        (1, 500, 700, 0, 1, 1, 0),                       # the grid rectangle's lower corner
        (1, 499, 750, 0, 1, 1, 0),                       # one left of the grid
        (1, 550, 699, 0, 1, 1, 0),                       # one below the grid
        (1, 550, 750, 0, 1, 1, 128),                     # the page byte
        (2, 550, 750, 1, 1, 0, 7),                       # a unit that is not there
    ]


MUTATIONS = (
    "gate_widened", "gate_drops_zero", "cursor_over_a_returns", "box_a_lower_x_exclusive",
    "box_a_upper_y_exclusive", "grid_lower_x_exclusive", "grid_upper_y_exclusive",
    "store_test_dropped", "unit_find_dropped", "box_table_dropped", "page_word_zeroed",
    "cursor_arg_is_record", "record_low_left", "hover_flag_left", "handled_fields_left",
    "words_swapped", "layout_argument_shifted", "cleanup_off",
)


def random_case(rng):
    mode = rng.choice(MODES + (5, 0xA, 0xE, 0xFFFFFFFF))
    x = rng.choice([rng.randint(0, 900), rng.randint(95, 605), rng.randint(495, 605)])
    y = rng.choice([rng.randint(0, 900), rng.randint(295, 805), rng.randint(695, 805)])
    return (mode, x, y, rng.randrange(2), rng.randrange(2), rng.randrange(2), rng.randrange(256))


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "trace":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"step {index}: got={left!r} want={right!r}"
        return f"{len(got)} steps against {len(want)}"
    if key == "block":
        for index in range(len(want)):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, bounds, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    rig.rng.seed(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case, bounds)
        want = parse(case, rig.answers, mutation)
        want["esp"] = rig.sp_init + (4 if mutation == "cleanup_off" else 0)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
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
    bounds = (CASE_A, CASE_B)
    difference = check(rig, args.seed, args.count, bounds)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, bounds, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()
