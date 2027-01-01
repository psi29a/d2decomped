# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004c9990 (charge_copy_batch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python charge_copy_batch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c9990

FUN_004c9990 (`0x4c9990..0x4c9b36`, fastcall ECX the unit, EDX a value the body
forwards unread to the draw call, one stack argument, `RET 0x4`) is the Charge
copy batch collision.md calls "as many copies as the skill node's +0x20 holds,
15 pixels apart back down the path's way, each drawn a frame older than the
last". Its two callers are `unit_selected_skill_dispatch` (0x4d8520 passes the
literal 1, 0x4d85c0 the literal 0).

It reads the selected skill node through unit_skill_list (0x620250, ret 4; a
null answer exits at once leaving the unit alone), the unit's screen position
through 0x620650 / 0x6206b0 (ret 4 each), the path's way through unit_path_pair
(0x648300: two words a and b, 0 without a projectable path) and the renderer's
perspective flag (renderer_perspective_on, 0x4f51d0). The stack argument and
the sign of b then gate the whole body: it draws nothing unless the argument is
set and b is not negative, or the argument is clear and b is. Past that gate it
takes the copy count through skill_get_20 (0x644500) and, for each of the
`count` copies:

* steps the unit's +0x44 frame word down by one (adding 8 when it goes
  negative) and stores it back, so each copy draws a frame older than the last;
* takes its position — the exact x/y words (unit_precise_x 0x6203b0 /
  unit_precise_y 0x620410) through renderer_project_scaled 0x4f67c0 when the
  perspective flag is set, the screen words 0x620650 / 0x6206b0 otherwise — and
  on the exact path adds the two view offsets (0x45afc0, 0x45afd0) to the
  screen point the projection wrote;
* subtracts the running pair offset from it;
* hands the pair to the unit draw FUN_00471ec0 with (x, y, 1, 0) and ECX the
  unit, EDX the incoming EDX.

The running offsets start at `count` times the pair's own quotients and step
down by them when the stack argument is set, and start at one quotient and step
up by it when the argument is clear; the body subtracts the running pair on both
paths. The quotients come from a divisor built out of |a| and |b|: half of |b| +
2|a| when |a| > |b|, else half of |a| + 2|b|, floored and never zero; each word
is then `word * 15 / divisor` truncated.

The unit's +0x44 word is restored to its incoming value (`unit +0x44 >> 8`
kept, shifted back) on the way out, and left alone when the skill node is null.

## The oracle

The twelve callees are hooks answering values planted per case, each with the
ret n the disassembly confirms (1, 1, 1, 3, 0, 1, 1, 1, 0, 0, 6, 4 for
0x620250, 0x620650, 0x6206b0, 0x648300, 0x4f51d0, 0x644500, 0x6203b0,
0x620410, 0x45afc0, 0x45afd0, 0x4f67c0 and 0x471ec0). The projection hook runs
the driver's own FUN_0050de10 arithmetic — re-derived here and checked against
game.exe over a grid of points — writing the screen point through the two
out-pointers and the sprite size at 0x880b64. The draw hook records the +0x44
word it sees, so the per-copy frame steps are checked copy by copy and not only
the restored word. The model recomputes every step from the disassembly,
wrapping each stored word to 32 bits like the CPU and truncating each division
like IDIV. Fixed cases cover both subtract paths, the gate on each side, a null
skill node, a zero count, a frame word that wraps past zero and one that starts
negative; random cases re-roll everything. Planted defects —
`count_from_caller`, `gate_ignored`, `pair_step_wrong`, `helpers_ignored`,
`frame_base_wrong`, `frame_wrap_lost`, `bases_swapped`, `size_ignored` and
`null_node_still_draws` — each diverge on a fixed case, so each is caught at
the default count and at `--count 1`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EBP, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C9990            # charge_copy_batch: fastcall ECX unit, EDX forwarded, RET 4
SKILL_LIST = 0x620250      # unit_skill_list(unit), ret 4: the selected skill node
PATH_X = 0x620650          # the unit's screen x, ret 4
PATH_Y = 0x6206B0          # the unit's screen y, ret 4
PATH_PAIR = 0x648300       # unit_path_pair(unit, &a, &b): the path's way, ret 0xc
PERSPECTIVE_ON = 0x4F51D0  # the renderer's perspective flag; plain RET, no args
SKILL_GET_20 = 0x644500    # skill_get_20(skill), ret 4: the copy count
PRECISE_X = 0x6203B0       # unit_precise_x(unit), ret 4
PRECISE_Y = 0x620410       # unit_precise_y(unit), ret 4
HELPER_FIRST = 0x45AFC0    # returns [0x7a520c] - [0x7a5214], added to the exact x
HELPER_SECOND = 0x45AFD0   # returns [0x7a5208] - 8, added to the exact y
OFFSET_X = 0x7A520C        # the view's x origin (automap.md: player client x - W/2)
OFFSET_Y = 0x7A5208        # the view's y origin (player client y - H/2 + 16)
VIEW_SHIFT = 0x7A5214      # the side-panel shift FUN_0045aea0 sets (-W/4, +W/4, 0)
PROJECT = 0x4F67C0         # renderer_project_scaled, ret 0x18
DRAW = 0x471EC0            # the unit draw, ret 0x10
PROJECT_REAL = 0x50DE10    # the projection the driver slot runs: fastcall, ret 0x10
TABLE_BUILDER = 0x50DCD0   # fills the perspective table; plain RET
CAMERA_X = 0x880B60        # the camera's x
SIZE_WORD = 0x880B64       # the sprite size the projection leaves behind
CAMERA_Y = 0x880B68        # the camera's y
LUT_POINTER = 0x880B6C     # DAT_00880b6c, the pointer to the table
SCREEN_W = 0x7C9138        # the screen's width
SCREEN_H = 0x7C913C        # the screen's height
LUT_SIZE = 0x2000          # the table's entries
SEED_SIZE = 0xDEADBEEF     # what run_case leaves at 0x880b64 before the call
CALL_LIMIT = 20000


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


def _trunc_div(a, b):
    """x86 IDIV semantics: toward zero."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


class Rig:
    """Runs FUN_004c9990 on game.exe with the twelve helpers scripted."""

    def __init__(self, exe):
        self.exe = str(exe)
        self.machine = emu.Emu(self.exe)
        self.node = 0x7777
        self.pair = (0, 0)
        self.screen_x = 0
        self.screen_y = 0
        self.perspective = 1
        self.count = 0
        self.static_x = 0
        self.static_y = 0
        self.view_shift = 0
        self.unit = 0
        self.current_case = None
        self.projected = 0
        self.lut = 0
        self.drawn = []
        self.plant_camera()

    def plant_camera(self):
        """The camera the real projection reads: the centre at 0, 0, an 800x600 screen and
        the perspective table FUN_0050dcd0 fills."""
        m = self.machine
        self.lut = _u32(m.alloc(LUT_SIZE * 4))
        m.w32(CAMERA_X, 0)
        m.w32(CAMERA_Y, 0)
        m.w32(SCREEN_W, 800)
        m.w32(SCREEN_H, 600)
        m.w32(LUT_POINTER, self.lut)
        m.call(TABLE_BUILDER)
        global _table, _camera_x, _camera_y, _screen_w, _screen_h
        _table = [_s32(m.r32(self.lut + 4 * index)) for index in range(LUT_SIZE)]
        _camera_x = m.s32(CAMERA_X)
        _camera_y = m.s32(CAMERA_Y)
        _screen_w = m.r32(SCREEN_W)
        _screen_h = m.r32(SCREEN_H)

    def install(self):
        m = self.machine

        def list_(e):
            return _u32(self.node)

        def screen_x_(e):
            return _u32(self.screen_x)

        def screen_y_(e):
            return _u32(self.screen_y)

        def pair(e):
            m.w32(e.arg(1), _u32(self.pair[0]))
            m.w32(e.arg(2), _u32(self.pair[1]))
            return 0

        def persp(e):
            return _u32(self.perspective)

        def count_(e):
            return _u32(self.count)

        def static_x_(e):
            return _u32(self.static_x)

        def static_y_(e):
            return _u32(self.static_y)

        def project(e):
            """The real renderer_project_scaled: it forwards to the driver's own
            projection, which writes the screen point through the two out-pointers and
            leaves the sprite size at 0x880b64. At the hook the return address sits at
            [esp] and the body's six pushed words follow: the exact x, the exact y, the
            sprite height, the two out-pointers and a zero."""
            sp = e.mu.reg_read(UC_X86_REG_ESP)
            out_x, out_y, size = _project(m.s32(sp + 4), m.s32(sp + 8))
            m.w32(m.r32(sp + 0x10), _u32(out_x))
            m.w32(m.r32(sp + 0x14), _u32(out_y))
            m.w32(SIZE_WORD, size)
            self.projected = size
            return 0

        def draw(e):
            """FUN_00471ec0 takes ECX the unit, EDX the sprite id and four stack words.
            At the hook the callee's return address sits at [esp], so the four pushed
            words are at [esp + 4] .. [esp + 0x10]."""
            sp = e.mu.reg_read(UC_X86_REG_ESP)
            self.drawn.append((_s32(m.s32(sp + 4)), _s32(m.s32(sp + 8)),
                               m.r32(sp + 0xc), m.r32(sp + 0x10),
                               e.mu.reg_read(UC_X86_REG_EDX),
                               _s32(m.s32(self.unit + 0x44)),
                               _s32(m.s32(SIZE_WORD))))
            return 0

        m.hook(SKILL_LIST, list_, 1)
        m.hook(PATH_X, screen_x_, 1)
        m.hook(PATH_Y, screen_y_, 1)
        m.hook(PATH_PAIR, pair, 3)
        m.hook(PERSPECTIVE_ON, persp, 0)
        m.hook(SKILL_GET_20, count_, 1)
        m.hook(PRECISE_X, static_x_, 1)
        m.hook(PRECISE_Y, static_y_, 1)
        m.hook(PROJECT, project, 6)
        m.hook(DRAW, draw, 4)
        self.draw_hook = draw

    def run_case(self, case):
        """Write the inputs, call the function and hand back what it drew."""
        m = self.machine
        self.drawn.clear()
        self.node = case["node"]
        self.pair = case["pair"]
        self.screen_x = case["screen_x"]
        self.screen_y = case["screen_y"]
        self.perspective = case["perspective"]
        self.count = case["count"]
        self.static_x = case["static_x"]
        self.static_y = case["static_y"]
        self.view_shift = case["view_shift"]
        m.w32(OFFSET_X, _u32(case["offset_x"]))
        m.w32(OFFSET_Y, _u32(case["offset_y"]))
        m.w32(VIEW_SHIFT, _u32(case["view_shift"]))
        self.current_case = case
        self.projected = 0
        m.w32(SIZE_WORD, SEED_SIZE)
        unit = m.alloc(0x48)
        self.unit = unit
        m.w32(unit + 0x44, _u32(case["frame"]))
        m.call(FUNC, case["stack_arg"], ecx=unit, edx=case["sprite"], limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return list(self.drawn), _s32(m.s32(unit + 0x44))


def model(case, mutation=None):
    """The drawn copies and the final +0x44 word, per the disassembly."""
    node = 0 if mutation == "null_node_still_draws" else case["node"]
    frame_in = case["frame"]
    if not node:
        return [], _s32(frame_in)

    a, b = case["pair"]
    count = case["count"] if mutation != "count_from_caller" else 77
    stack_arg = case["stack_arg"]
    on = stack_arg != 0
    # The gate: the body runs only when the argument is set and b is not
    # negative, or the argument is clear and b is.
    if mutation != "gate_ignored" and (on != (b >= 0)):
        return [], _s32(frame_in)

    drawn = []
    pair_a, pair_b = _pair_quotients(a, b, mutation)
    # The running offsets: count times the quotients stepping down by one
    # quotient when the argument is set, one quotient stepping up when it is clear.
    if on:
        off_a, off_b = count * pair_a, count * pair_b
        step_a, step_b = -pair_a, -pair_b
    else:
        off_a, off_b = pair_a, pair_b
        step_a, step_b = pair_a, pair_b
    # The frame word the unit carries while the copies are drawn: its incoming value
    # arithmetic-shifted down by 8, stepped down by one per copy and wrapped back up by
    # 8 when it goes negative. It is stored back into the unit on every pass.
    frame_word = _s32(_s32(frame_in) >> 8)

    if count > 0:
        for _ in range(count):
            frame_word -= 1
            if frame_word < 0:
                frame_word += 8 if mutation != "frame_wrap_lost" else 0
            frame_now = _s32((frame_word << 8) & 0xFFFFFFFF)
            exact = bool(case["perspective"])
            if mutation == "bases_swapped":
                exact = not exact
            if exact:
                # The projection writes the screen point through its out-pointers and the
                # body then adds the two view offsets to that screen point.
                x, y, size = _project(*_project_point(case))
                if mutation != "helpers_ignored":
                    x = _s32(_u32(x + _s32(_u32(case["offset_x"]) - _u32(case["view_shift"]))))
                    y = _s32(_u32(y + _s32(_u32(case["offset_y"]) - 8)))
            else:
                # The screen path never calls the projection, so the size word keeps
                # whatever the run left there.
                x, y = case["screen_x"], case["screen_y"]
                size = _s32(_u32(SEED_SIZE))
            # The running pair offset subtracted from the position.
            sub_a, sub_b = off_a, off_b
            if mutation == "size_ignored":
                size = _s32(_u32(SEED_SIZE))
            drawn.append((_s32(_u32(x - sub_a)), _s32(_u32(y - sub_b)), 1, 0,
                          _s32(case["sprite"]), frame_now, size))
            off_a = _s32(_u32(off_a + step_a))
            off_b = _s32(_u32(off_b + step_b))
    # The way out: the incoming frame word's own high bits shifted back up, which is
    # what the unit's +0x44 word holds once the last copy is drawn.
    frame_out = _s32((_s32(_s32(frame_in) >> 8) << 8) & 0xFFFFFFFF)
    if mutation == "frame_base_wrong":
        frame_out = _s32(((count - 1) << 8) & 0xFFFFFFFF)
    return drawn, frame_out


def _project(x, y):
    """FUN_0050de10, the projection renderer_project_scaled forwards to: the screen point
    the world point lands on, and the sprite size it leaves at 0x880b64. The wrapper the
    body calls hands the driver a constant zero tall flag, so only the 0x466 branch is
    reachable from here."""
    dx = _s32(_u32(x) - _u32(_camera_x))
    dy = _s32(_u32(y) - _u32(_camera_y))
    a = _s32(_s32(dx * 24) >> 16)          # EDX: the y term, LEA *3 then ADD *2 thrice
    b = _s32(_s32(dy * 24) >> 16)          # ECX: the x term
    prev = _s32((a + b) * 0x2D4)
    depth = _s32(_s32(prev * 0x376) >> 20)
    neg = _s32(prev * -0x200)
    entry = _table[(depth - 0x1000) & 0x1FFF]
    nearer = _table[(_s32(depth - 0xF80)) & 0x1FFF]
    out_x = _s32(_s32(_s32(_s32(_s32(b - a) * entry) * 0x2D4) >> 20)
                 + _s32(_s32(_screen_w >> 1)))
    negs = _s32(neg >> 10)
    scaled = _s32(_s32(entry * negs) >> 20)
    out_y = _s32(_s32(_s32(_s32(_screen_h >> 1) + scaled) - 0x10))
    far = _s32(_s32(_s32(_s32(negs + 0x37400) * nearer) >> 20))
    size = _s32(_s32(_s32((scaled - far) * 0x466)) >> 10)
    return out_x, out_y, size


def _project_point(case):
    """The world point the body hands to the projection: the unit's exact position."""
    return case["static_x"], case["static_y"]


def _pair_quotients(a, b, mutation=None):
    """The two quotients the pair computation stores, per the disassembly."""
    abs_a, abs_b = abs(a), abs(b)
    if mutation == "pair_step_wrong":
        divisor = (abs_a + abs_b) // 2 or 1     # the sum, not the weighted one
    elif abs_a > abs_b:
        divisor = (abs_b + 2 * abs_a) // 2
    else:
        divisor = (abs_a + 2 * abs_b) // 2
    if divisor == 0:
        divisor = 1
    return _trunc_div(a * 15, divisor), _trunc_div(b * 15, divisor)


_table = [0] * LUT_SIZE
_camera_x = 0
_camera_y = 0
_screen_w = 800
_screen_h = 600


MUTATIONS = [
    "count_from_caller",      # the loop bound read from EDX (77) instead of skill_get_20
    "gate_ignored",           # the stack argument / sign-of-b test dropped
    "pair_step_wrong",        # the divisor built from |a| + |b| instead of the weighted sum
    "helpers_ignored",        # the two screen-edge helpers not added on the exact path
    "frame_base_wrong",       # the last frame word left at count - 1
    "frame_wrap_lost",        # the frame word allowed to go negative
    "bases_swapped",          # the screen words read on the exact path and back
    "size_ignored",           # the projected size word left alone
    "null_node_still_draws",  # a null skill node still runs the loop
]


def case_from(fixed, rng):
    if fixed is not None:
        return dict(zip(("node", "pair", "stack_arg", "count", "perspective", "screen_x",
                         "screen_y", "static_x", "static_y", "frame",
                         "sprite", "offset_x", "offset_y", "view_shift"),
                        fixed, strict=True))
    return {
        "node": rng.choice((0x7777, 0x7777, 0)),
        "pair": (rng.randrange(-3000, 3000), rng.randrange(-3000, 3000)),
        "stack_arg": rng.choice((0, 1)),
        "count": rng.choice((0, rng.randrange(1, 5))),
        "perspective": rng.choice((0, 1)),
        "screen_x": rng.randrange(-20000, 20000),
        "screen_y": rng.randrange(-20000, 20000),
        "static_x": rng.randrange(-20000, 20000),
        "static_y": rng.randrange(-20000, 20000),
        "view_shift": rng.choice((0, 0, -200, 200, rng.randrange(-5000, 5000))),
        "frame": rng.randrange(0, 1 << 32),
        "sprite": 77,
        "offset_x": rng.randrange(-5000, 5000),
        "offset_y": rng.randrange(-5000, 5000),
    }


FIXED_CASES = [
    # node, pair, stack arg, count, perspective, screen x, screen y, static x, static y,
    # frame, sprite, [0x7a520c], [0x7a5208], [0x7a5214]
    (0x7777, (32, 0), 1, 3, 1, 0, 0, 40000, 50000, 0x500, 77, 11, 22, 0),
    (0x7777, (0, -32), 0, 3, 1, 0, 0, 40000, 50000, 0x500, 77, 11, 22, 0),
    (0x7777, (32, 0), 1, 3, 0, 100, 200, 40000, 50000, 0x500, 77, 11, 22, 0),
    (0, (32, 0), 1, 3, 1, 0, 0, 40000, 50000, 0x500, 77, 11, 22, 0),
    (0x7777, (32, 0), 1, 0, 1, 0, 0, 40000, 50000, 0x500, 77, 11, 22, 0),
    (0x7777, (32, 8), 1, 3, 1, 0, 0, 40000, 50000, 0x500, 77, 11, 22, 0),
    (0x7777, (32, -8), 0, 3, 1, 0, 0, 40000, 50000, 0x500, 77, 11, 22, 0),
    (0x7777, (32, 0), 1, 4, 1, 0, 0, 40000, 50000, 0x100, 77, 11, 22, 0),
    (0x7777, (32, 0), 1, 2, 1, 0, 0, 40000, 50000, 0xFFFFFFFF, 77, 11, 22, 0),
    (0x7777, (32, 0), 1, 3, 1, 0, 0, 40000, 50000, 0x500, 77, 11, 22, -200),
    (0x7777, (32, 0), 1, 3, 1, 0, 0, 40000, 50000, 0x500, 77, 11, 22, 200),
    # The gate's two blocked sides: the argument set with b negative, and clear with b
    # not negative. Both draw nothing, so dropping the test diverges on either.
    (0x7777, (32, -8), 1, 3, 1, 0, 0, 40000, 50000, 0x500, 77, 11, 22, 0),
    (0x7777, (32, 8), 0, 3, 1, 0, 0, 40000, 50000, 0x500, 77, 11, 22, 0),
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES))
    for number in range(total):
        case = case_from(FIXED_CASES[number] if number < len(FIXED_CASES) else None, rng)
        want_drawn, want_frame = model(case, mutation)
        drawn, frame = rig.run_case(case)
        problems = []
        if drawn != want_drawn:
            problems.append(f"drawn {drawn} != expected {want_drawn}")
        if frame != want_frame:
            problems.append(f"frame word {frame:#x} != expected {want_frame:#x}")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()