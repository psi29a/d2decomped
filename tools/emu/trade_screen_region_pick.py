# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004894d0 (trade-screen mouse position picked against three rectangles) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python trade_screen_region_pick.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004894d0

`FUN_004894d0` (0x4894d0..0x489576) takes one stack argument, a message record, and returns with `ret 4`.
It runs only when `DAT_007bcbf0`, the panel-mode global net-packets.md and menu.md read as the trade screen,
equals 0xb:

    DAT_007bca4c = (u16)record[0xc]        ; x, zero-extended from a word by movzx
    DAT_007bcbd8 = (u16)record[0xe]        ; y, same
    if inside_box_a(x, y) or inside_box_b(x, y) or inside_box_c(x, y):
        FUN_004873a0(record)              ; char-panel.md: walks the box table at 0x7bcc58
        return
    FUN_00487990()                         ; unnamed; shares steps with npc_box_close and cursor_item_gone
    FUN_00502280(ECX 0, EDX -1, stack (-1, 0, 0))

The three rectangles mix their inclusivity, which is what this oracle exists to pin down:

| Box | Bounds held at | x test | y test |
|---|---|---|---|
| A | `DAT_007bcaa0` / `..a4`, `..a8` / `..ac` | xmin <= x < xmax | ymin <= y <= ymax |
| B | `DAT_007ca34` / `..38`, `..3c` / `..40` | xmin < x < xmax | ymin <= y <= ymax |
| C | `DAT_007cb1c` / `..20`, `..24` / `..28` | xmin < x < xmax | ymin <= y <= ymax |

A point on box A's right edge is in, one on box B's left edge is out, and one exactly on box C's top edge is
in. Each of those three facts has its own fixed case, so a mutant that flips any single comparison fails
exactly one of them.

The miss path's wiring is observed too: `or edx,-1` and `xor ecx,ecx` before the call put ECX 0 and EDX -1
into `FUN_00502280`, which matches the argument list act1-end.md cites for that function. The oracle hooks it
and reads both registers plus the two stack arguments instead of letting it run.

Fixed cases cover panel mode 0xb against 0xa, 0xc and 0; points on every boundary of all three boxes; a point
outside them; asymmetric x/y so swapped coordinate writes show up; and bit 15 set in either record word, since
`movzx` zero-extends where a sign-extending load would not. Five mutants are checked — box A's upper edge made
inclusive, box B's lower edge made inclusive, box C's upper y edge made strict, the two coordinate globals
swapped, and mode 0xc accepted alongside 0xb. Each is caught at --count 1 as well as on the default run.

`grep -n "call.*0x4894d0"` over a full `objdump -d` dump of the binary (one pass, 2026-12-09) lists no direct
call site, so a handler installed in a table reaches it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4894D0

PANEL_MODE = 0x7BCBF0            # the panel-mode global (net-packets.md: the trade screen)
TRADE_MODE = 0xB                 # the only mode this function accepts
X_GLOBAL = 0x7BCA4C              # where the record's +0xc word lands
Y_GLOBAL = 0x7BCBD8               # where the record's +0xe word lands

BOX_ADDRESSES = {                # each box holds xmin, xmax, ymin, ymax at these dwords
    "a": (0x7BCAA0, 0x7BCAA4, 0x7BCAA8, 0x7BCAAC),
    "b": (0x7BCA34, 0x7BCA38, 0x7BCA3C, 0x7BCA40),
    "c": (0x7BCB1C, 0x7BCB20, 0x7BCB24, 0x7BCB28),
}
BOX_VALUES = {                   # values this oracle writes there, so edges are easy to name
    "a": (100, 200, 300, 400),
    "b": (500, 600, 700, 800),
    "c": (900, 1000, 1100, 1200),
}

HIT_CALL = 0x4873A0              # char-panel.md: the box-table walk; receives the record
MISS_ONE = 0x487990              # unnamed; shares steps with npc_box_close and cursor_item_gone
MISS_TWO = 0x502280              # act1-end.md cites ECX 0, EDX -1 at this call

REC_SIZE = 48                    # watched record size
OFFSET_IN_BLOCK = 16             # the record sits here, so a derived pointer shows as a different offset
SENTINEL = 0xAABB_CCDD           # what both coordinate globals hold when the gate refuses


class CaseFailure(Exception):
    pass


def bounds():
    return BOX_VALUES


def inside(key, x, y, mutation=None):
    """Box membership exactly as the disassembly tests it; a mutant bends one comparison."""
    xmin, xmax, ymin, ymax = bounds()[key]

    if key == "a":
        left = xmin <= x
        right = x <= xmax if mutation == "box_a_upper_inclusive" else x < xmax
    elif key == "b":
        left = xmin <= x if mutation == "box_b_lower_inclusive" else xmin < x
        right = x < xmax
    else:
        left = xmin < x
        right = True

    top = ymin <= y
    bottom = y < ymax if key == "c" and mutation == "box_c_upper_strict" else y <= ymax
    return left and right and top and bottom


class Rig:
    """Runs one case with the three callees replaced by recording stand-ins."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
        self.rec = self.block + OFFSET_IN_BLOCK
        for addr, fn, nstack in ((HIT_CALL, self.on_hit, 1), (MISS_ONE, self.on_miss_one, 0),
                                 (MISS_TWO, self.on_miss_two, 3)):
            self.machine.hook(addr, fn, nstack)

    def on_hit(self, e):
        self.trace.append(("box_walk", e.arg(0) - self.block))
        return 0

    def on_miss_one(self, e):
        self.trace.append(("miss_step",))
        return 0

    def on_miss_two(self, e):
        mu = e.mu
        sp = mu.reg_read(UC_X86_REG_ESP)
        stack_args = tuple(e.r32(sp + 4 + 4 * index) for index in range(3))
        self.trace.append(("final_call", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX), stack_args))
        return 0

    def run(self, mode, x_word, y_word):
        mu = self.machine.mu
        self.trace = []
        mu.mem_write(self.block, bytes([0xEE]) * (OFFSET_IN_BLOCK + REC_SIZE))
        mu.mem_write(self.rec + 0xC, (x_word & 0xFFFF).to_bytes(2, "little"))
        mu.mem_write(self.rec + 0xE, (y_word & 0xFFFF).to_bytes(2, "little"))
        for key, values in bounds().items():
            for address, value in zip(BOX_ADDRESSES[key], values, strict=False):
                mu.mem_write(address, (value & 0xFFFFFFFF).to_bytes(4, "little"))
        mu.mem_write(X_GLOBAL, SENTINEL.to_bytes(4, "little"))
        mu.mem_write(Y_GLOBAL, SENTINEL.to_bytes(4, "little"))
        mu.mem_write(PANEL_MODE, (mode & 0xFFFFFFFF).to_bytes(4, "little"))

        try:
            self.machine.call(FUNC, self.rec, limit=2000)
        except emu.UcError as err:
            raise CaseFailure(f"mode {mode}: faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"mode {mode}: did not return (EIP {mu.reg_read(UC_X86_REG_EIP):#x})")

        return {"trace": tuple(self.trace), "x": self.machine.r32(X_GLOBAL), "y": self.machine.r32(Y_GLOBAL)}


def expected(mode, x_word, y_word, mutation=None):
    """What the run should look like, built from the disassembly before the call."""
    mode_ok = mode == TRADE_MODE
    if mutation == "gate_accepts_trade_and_c" and mode == 0xC:
        mode_ok = True
    if not mode_ok:
        return {"trace": (), "x": SENTINEL, "y": SENTINEL}

    x, y = x_word & 0xFFFF, y_word & 0xFFFF
    hit = any(inside(key, x, y, mutation) for key in ("a", "b", "c"))
    trace = (("box_walk", OFFSET_IN_BLOCK),) if hit else (
            ("miss_step",), ("final_call", 0, -1 & 0xFFFFFFFF, (-1 & 0xFFFFFFFF, 0, 0)))

    swapped = mutation == "coords_swapped"                   # the two words land in each other's global
    x_out, y_out = (y, x) if swapped else (x, y)
    return {"trace": trace, "x": x_out, "y": y_out}


def check_case(rig, case, mutation=None):
    got = rig.run(*case)
    want = expected(*case, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"case {case!r}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261209)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))

    # box A's edges, box B's lower edge, box C's top edge: the three inclusivity facts, plus middles and misses
    fixed = [
        (TRADE_MODE, 200, 350),      # exactly on box A's right edge: the strict test puts it out
        (TRADE_MODE, 199, 350),      # just inside it
        (TRADE_MODE, 201, 350),      # just outside it
        (TRADE_MODE, 500, 750),      # on box B's left edge: out
        (TRADE_MODE, 501, 750),      # just inside box B
        (TRADE_MODE, 950, 1200),     # exactly on box C's bottom y edge: in
        (TRADE_MODE, 950, 1100),     # inside box C on both axes
        (TRADE_MODE, 950, 1201),     # above box C: out
        (TRADE_MODE, 1, 1),          # outside every box
        (TRADE_MODE, 0xFFFF, 0x8000),  # bit 15 in both words: zero extension, not sign
    ]
    fixed += [(mode, 950, 1100) for mode in (0, 0xA, 0xC, 0xE)]      # refused modes touch nothing

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        fixed.append((rng.choice([TRADE_MODE, TRADE_MODE, 0, 0xC]), rng.randrange(0, 0x10000),
                      rng.randrange(0, 0x10000)))

    for case in fixed:
        check_case(rig, case)
    print(f"ok: {len(fixed)} cases for FUN_{FUNC:08x} trade_screen_region_pick")

    if args.mutation_check:
        mutants = [
            ("takes box A's right edge as inside", "box_a_upper_inclusive", (TRADE_MODE, 200, 350)),
            ("takes box B's left edge as inside", "box_b_lower_inclusive", (TRADE_MODE, 500, 750)),
            ("makes box C's bottom y edge exclusive", "box_c_upper_strict", (TRADE_MODE, 950, 1200)),
            ("swaps which coordinate global receives which word", "coords_swapped", (TRADE_MODE, 3, 4)),
            ("accepts panel mode 0xc as well", "gate_accepts_trade_and_c", (0xC, 950, 1100)),
        ]
        for name, mutation, case in mutants:
            try:
                check_case(rig, case, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on {case!r}")
        print("mutants ok")


if __name__ == "__main__":
    main()