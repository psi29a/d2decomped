# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's inventory cell unit lookup (FUN_0063bd10).

Run: cd tools/emu && .venv/bin/python inventory_unit_at_cell.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0063bd10

FUN_0063bd10 (inventory 0x1020304, col, row, &x_pos, &y_pos, id, page byte;
ret 0x1c = 7 stack words, 156 bytes 0x63bd10..0x63bda9) resolves the unit a
column/row query lands on:

    0063bd1a  TEST EDI, EDI; jne          ; null inventory answers 0 at once
    0063bd27  CMP [inventory], 0x1020304  ; anything else also answers 0
    0063bd2f  ECX = arg5; CALL 0x65c1f0   ; (id, 0, &desc): the record fills a
              24-byte descriptor (ret 0xc; see inventory_queries.py)
    0063bd3e  EAX = byte[arg6] + 2        ; movzx: the page's high bits drop
              CALL 0x63add0(&desc)        ; get-or-create the cell of that slot
              (EDI inventory, ret 4; desc bytes +0/+1 become a new cell's
              width/height)
    then      col < 0 or col > [cell+8] or row < 0 or row > [cell+9] answers 0;
              index = row * width + col into [cell+0xc]; a null entry answers 0
    0063bd82  CALL 0x45adf0               ; ECX the unit, plain RET (its x)
              -> [arg3]
    0063bd8e  CALL 0x45ae20               ; same for its y -> [arg4]
    returns the unit pointer.

Only a found in-bounds entry reaches the two position getters; every fail arm
leaves both out words untouched and answers 0.  d2common_inventory_ui.py
registers this address but hooks it as a callee ("unit_at_cell", its line 76),
so its body never runs there.  Every callee is hooked; no MPQs are read.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP

FUNC = 0x63BD10
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
DIMS, CELL, GET_X, GET_Y = 0x65C1F0, 0x63ADD0, 0x45ADF0, 0x45AE20
TYPE_WORD = 0x1020304          # the inventory block's type word at +0
CALL_LIMIT = 100_000
SENT_X, SENT_Y = 0xA5A50001, 0x5A5A0002   # out-word sentinels a fail must leave


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def fixed_cases():
    """Hand-picked inputs.  Each mutant below diverges on at least one of
    these: the type-word gate, the page byte masked to its low half, the id
    feeding the descriptor instead of the record bytes, each of the two sign
    and bound checks on col and row (both boundaries: col == width passes),
    the row*width + col index order and the two out words' answers."""
    return [
        # A null inventory: no call happens at all.
        {"inv": None, "dims": (3, 2), "arg5": 0x1F4, "arg6": 0xD,
         "cell": {"w": 3, "h": 2, "grid": []}, "col": 1, "row": 1,
         "x_ans": 0x11110001, "y_ans": 0x22220002},
        # The wrong type word: also answers 0 before any call.
        {"type_word": 0x1020305, "dims": (3, 2), "arg5": 0x1F4, "arg6": 0xD,
         "cell": {"w": 3, "h": 2, "grid": []}, "col": 1, "row": 1,
         "x_ans": 0x11110001, "y_ans": 0x22220002},
        # The slot's cell does not exist: the two events happen and then 0.
        {"dims": (3, 2), "arg5": 0x1F4, "arg6": 0xF4,
         "cell": None, "col": 1, "row": 1,
         "x_ans": 0x11110001, "y_ans": 0x22220002},
        # col == -1 with row 0: the signed check fails although a sentinel
        # unit sits one word before the grid (index -1 would find it).
        {"dims": (3, 2), "arg5": 0x1F4, "arg6": 0xD,
         "cell": {"w": 3, "h": 2, "grid": [None] * 6}, "col": -1, "row": 0,
         "x_ans": 0x11110001, "y_ans": 0x22220002},
        # col == width + 1: past the grid even for a permissive reading.
        {"dims": (3, 2), "arg5": 0x1F4, "arg6": 0xD,
         "cell": {"w": 3, "h": 2, "grid": [None] * 8}, "col": 4, "row": 0,
         "x_ans": 0x11110001, "y_ans": 0x22220002},
        # col == width (3) with row 0: index 3; the jg bound lets it through.
        {"dims": (3, 2), "arg5": 0x1F4, "arg6": 0xD,
         "cell": {"w": 3, "h": 2, "grid": [None, None, None, 3]}, "col": 3, "row": 0,
         "x_ans": 0x11110001, "y_ans": 0x22220002},
        # row == height (2) with col 1: index 2 * 3 + 1 = 7.
        {"dims": (3, 2), "arg5": 0x1F4, "arg6": 0xD,
         "cell": {"w": 3, "h": 2, "grid": [None] * 7 + [7]}, "col": 1, "row": 2,
         "x_ans": 0x11110001, "y_ans": 0x22220002},
        # In bounds but empty: index 1 is null although the swapped reading
        # row -> col lands on index 3, which holds a unit.
        {"dims": (3, 2), "arg5": 0x1F4, "arg6": 0xD,
         "cell": {"w": 3, "h": 2, "grid": [None, None, None, 3]}, "col": 1, "row": 0,
         "x_ans": 0x11110001, "y_ans": 0x22220002},
        # The full found path: row * width + col = 1 * 3 + 2 = 5; the swapped
        # reading would use index 7, a different unit.
        {"dims": (3, 2), "arg5": 0x1F4, "arg6": 0xD,
         "cell": {"w": 3, "h": 2, "grid": [None] * 5 + [5, None, 7]}, "col": 2, "row": 1,
         "x_ans": 0x11110001, "y_ans": 0x22220002},
        # The page byte's high bits drop: arg6 0x1F4 still gives slot 0xF6.
        {"dims": (3, 2), "arg5": 0x1F4, "arg6": 0x1F4,
         "cell": {"w": 2, "h": 1, "grid": [None, None]}, "col": 0, "row": 0,
         "x_ans": 0x11110001, "y_ans": 0x22220002},
    ]


def random_case(rng):
    """A random inventory word (rarely none or a wrong one), descriptor bytes,
    id and page words with their high bits set, a cell (usually) whose size,
    entries and col/row straddle the bounds."""
    inv = rng.choice([True] * 8 + [None, False])
    case = {"inv": inv, "type_word": TYPE_WORD if rng.random() < 0.9 else rng.getrandbits(32),
            "dims": (rng.randrange(256), rng.randrange(256)),
            "arg5": rng.getrandbits(32), "arg6": rng.getrandbits(32),
            "col": rng.randrange(-3, 7), "row": rng.randrange(-3, 5),
            "x_ans": rng.getrandbits(32), "y_ans": rng.getrandbits(32)}
    if inv is None:
        case["cell"] = {"w": 1, "h": 1, "grid": []}
        return case
    if rng.random() < 0.25:
        case["cell"] = None
        return case
    width, height = rng.randrange(6), rng.randrange(4)
    size = max(width, 1) * max(height, 1) + width + height + 4
    grid = [rng.choice([None] * 3 + list(range(size))) for _ in range(size)]
    case["cell"] = {"w": width, "h": height, "grid": grid}
    return case


class Rig:
    """One emulator; each case builds the inventory block, the scripted cell
    and its grid, then calls FUN_0063bd10 with 7 stack words.  The four
    callees log and answer from the case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []
        self.dims_bytes = b""
        self.cell_answer = 0
        self.x_answer = 0
        self.y_answer = 0

        def record_dims(current):
            """FUN_0065c1f0(id, 0, &desc) (ret 0xc): the record's bytes."""
            self.events.append(("dims", current.arg(0)))
            current.mu.mem_write(current.arg(2), self.dims_bytes)
            return 0

        def cell_for_slot(current):
            """FUN_0063add0(&desc): slot index in EAX, EDI the inventory
            (ret 4)."""
            slot = current.mu.reg_read(UC_X86_REG_EAX)
            desc = current.arg(0) & 0xFFFFFFFF
            first, second = current.read(desc, 2)
            self.events.append(("cell", slot, first, second))
            return self.cell_answer

        def unit_x(current):
            """FUN_0045adf0: ECX the unit, plain RET."""
            self.events.append(("x", current.mu.reg_read(UC_X86_REG_ECX)))
            return self.x_answer

        def unit_y(current):
            """FUN_0045ae20: same for the y."""
            self.events.append(("y", current.mu.reg_read(UC_X86_REG_ECX)))
            return self.y_answer

        machine.hook(DIMS, record_dims, 3)
        machine.hook(CELL, cell_for_slot, 1)
        machine.hook(GET_X, unit_x, 0)
        machine.hook(GET_Y, unit_y, 0)

    def run(self, case):
        machine = self.machine
        del self.events[:]
        machine.alloc(16)                    # pad: keeps index -1 mapped below the grid
        inv = None if case.get("inv", True) is None else machine.alloc(16)
        if inv is not None and case.get("inv") is not False:
            machine.w32(inv, case.get("type_word", TYPE_WORD))
        self.dims_bytes = bytes(case.get("dims", (4, 3)))
        out_x, out_y = machine.alloc(4), machine.alloc(4)
        machine.w32(out_x, SENT_X)
        machine.w32(out_y, SENT_Y)
        self.x_answer = case.get("x_ans", 0x11110001)
        self.y_answer = case.get("y_ans", 0x22220002)
        units = {}
        cell_spec = case.get("cell")
        if cell_spec is not None:
            grid_entries = [g for g in cell_spec["grid"] if g is not None]
            span = max(grid_entries + [0]) + 1
            sentinel = machine.alloc(8)
            grid = machine.alloc(span * 4 + 16)
            machine.w32(grid - 4, sentinel)          # index -1 for a negative col mutant
            units[-1] = sentinel
            for index in grid_entries:
                unit = machine.alloc(8)
                machine.w32(grid + 4 * index, unit)
                units[index] = unit
            cell = machine.alloc(0x10)
            machine.mu.mem_write(cell + 8, bytes([cell_spec["w"], cell_spec["h"]]))
            machine.w32(cell + 0xC, grid)
            self.cell_answer = cell
        else:
            self.cell_answer = 0
        case["_grid_units"] = units
        ret = machine.call(FUNC, inv or 0, case["col"], case["row"], out_x, out_y,
                           case.get("arg5", 0x1234), case.get("arg6", 0xD), limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        return {"events": list(self.events), "eip": eip, "ret": ret & 0xFFFFFFFF,
                "out_x": machine.r32(out_x), "out_y": machine.r32(out_y)}


def model(case, mutation=None):
    """The events, the answer and the two out words game.exe should produce.
    Mutants bend one detail each."""
    dims = case.get("dims", (4, 3))
    arg5, arg6 = case.get("arg5", 0x1234), case.get("arg6", 0xD)
    inv = case.get("inv", True)
    empty = {"ret": 0, "out_x": SENT_X, "out_y": SENT_Y}
    if inv is None:
        return {"events": [], **empty}
    word = 0 if inv is False else case.get("type_word", TYPE_WORD)
    if word != TYPE_WORD and mutation != "type_check_skipped":
        return {"events": [], **empty}
    events = [("dims", arg5)]
    slot = (arg6 + 2) if mutation == "slot_full_dword" else (arg6 & 0xFF) + 2
    first = (arg5 & 0xFF) if mutation == "desc_source_wrong" else dims[0]
    events.append(("cell", slot, first, dims[1]))
    cell_spec = case.get("cell")
    if cell_spec is None:
        return {"events": events, **empty}
    width, height = cell_spec["w"], cell_spec["h"]
    col, row = case["col"], case["row"]
    col_low_ok = col >= 0 or mutation == "neg_col_ok"
    col_hi = (width - 1) if mutation == "col_bound_off_by_one" else width
    row_hi = (height - 1) if mutation == "row_bound_off_by_one" else height
    if not col_low_ok or col > col_hi or row < 0 or row > row_hi:
        return {"events": events, **empty}
    index = (col * width + row) if mutation == "index_col_row_swapped" else (row * width + col)
    unit = case["_grid_units"].get(index, 0)
    if not unit:
        return {"events": events, **empty}
    events.extend([("x", unit), ("y", unit)])
    out_x = case["y_ans"] if mutation == "out_words_crossed" else case.get("x_ans", 0x11110001)
    return {"events": events, "ret": unit, "out_x": out_x, "out_y": case.get("y_ans", 0x22220002)}


MUTATIONS = ("type_check_skipped", "slot_full_dword", "desc_source_wrong",
             "neg_col_ok", "col_bound_off_by_one", "row_bound_off_by_one",
             "index_col_row_swapped", "out_words_crossed")


def describe(got, want):
    """A short line naming the first difference."""
    for index in range(max(len(got), len(want))):
        left = got[index] if index < len(got) else None
        right = want[index] if index < len(want) else None
        if left != right:
            return f"first difference at event {index}: got={left!r} want={right!r}"
    return ""


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        message = describe(got["events"], want["events"])
        if message:
            return f"case {number} FUN_{FUNC:08x}: {message}"
        for field in ("ret", "out_x", "out_y"):
            got_value = got[field]
            if got_value != want[field]:
                return (f"case {number} FUN_{FUNC:08x}: {field} got=0x{got_value:x} "
                        f"want=0x{want[field]:x}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} inventory_unit_at_cell ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()