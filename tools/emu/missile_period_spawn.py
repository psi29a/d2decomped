# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004d7930 (missile frame callback: period row, seeded offsets, effect frames)
in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_period_spawn.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004d7930

FUN_004d7930 is a missile frame callback. It takes ECX (the missile) and consumes no
stack slots; its one reference is the data word at 0x72a498 in the frame table.

It asks FUN_004639d0 whether the missile may act; with no answer it runs the standard
step FUN_004d30c0 and returns. Otherwise it takes the frame from FUN_0064a380 and scans
the four rows at 0x6db908 (threshold, divisor, flag) for the first row whose threshold
is below the frame, falling back to the word pair at 0x6db938 (0, 64, 0) when the frame
is at or below 420. A frame that divides by the row's divisor with a set flag walks the
missile's 64-bit seed pair (low * 0x6ac690c5 + high) three times, zeroes a 0x5c byte
scratch, and keeps two offsets of (value % 40) - 20. It fills a spawn descriptor with
the constant 2, the answer, the missile, 0x272, the two offsets and the two path words
FUN_0064a280 and FUN_0064a210 return, hands it to FUN_004cd540, and stores the missile's
+0xc word into the new object's data 0x28 through FUN_0064a710.

The frame then picks data 0x28 of the missile itself: 2 below 0xd2, 1 at or above. Four
frames in the window 0x145..0x1c2 (0x145, 0x177, 0x1a9, 0x1c2) reach a body that reads
the missile's path x and y, either from the path words +0xc and +0x10 for types 2, 4 and
5 or from FUN_006488c0 and FUN_00648900 otherwise, takes the two path getters, adds one
to both on frame 0x1c2, and calls FUN_004cdb40 with the answer, the effect id (0x27a,
0x279, 0x278, 0x277 in frame order), x, y and the two getter words.

The tail asks FUN_0064a780 whether the missile has a target; with one it looks up the
room unit through FUN_00620bb0 and FUN_0065a620 (class 0x209), walks the seed pair twice
for two offsets of (value % 10) - 5, adds the unit's path x to the first, and calls
FUN_004d2520 with the missile in EAX. The step FUN_004d30c0 closes both exits.

The oracle hooks each callee, records the call sequence with its arguments, and checks
it plus the missile's final seed pair against the model below; the claims cover the
period row scan, the remainder and flag gates, the seed walk, the descriptor fields, the
data 0x28 choice, the effect window and its arguments, and the tail chain.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4D7930
READY = 0x4639D0
STEP = 0x4D30C0
FRAME_GET = 0x64A380
MEMSET = 0x681EF0
GET_Y = 0x64A280
GET_X = 0x64A210
SPAWN = 0x4CD540
SET_D28 = 0x64A710
ROOM = 0x620BB0
FIND = 0x65A620
TARGET_Y = 0x64A780
PATH_Y = 0x648900
PATH_X = 0x6488C0
SPAWN4 = 0x4CDB40
SPAWN1 = 0x4D2520
LIMIT = 2_000_000
M32 = 0xFFFFFFFF
M64 = 0xFFFFFFFFFFFFFFFF
LCG_MUL = 0x6AC690C5
DESC_SIZE = 0x5C
# (threshold, divisor, flag) at 0x6db908; the loop lands on (0, 64, 0) when no row is below
PERIODS = ((420, 64, 0), (435, 20, 1), (470, 8, 1), (270, 5, 1))
FALLBACK = (0, 64, 0)
# frame -> effect id; the byte table at 0x4d7d80 answers 4 for the other frames of the window
EFFECT_IDS = {0x145: 0x27A, 0x177: 0x279, 0x1A9: 0x278, 0x1C2: 0x277}
DIRECT_KINDS = (2, 4, 5)
FRAMES = (0, 1, 4, 64, 128, 192, 210, 256, 269, 270, 271, 320, 325, 375,
          400, 419, 420, 421, 425, 435, 450, 470, 471, 500)


class CaseFailure(Exception):
    pass


def _u32(value):
    return value & M32


def _u64(value):
    return value & M64


def _s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


def _trem(a, b):
    r = abs(a) % abs(b)
    return -r if a < 0 else r


def reg(emu_obj, name):
    return emu_obj.mu.reg_read(name)


def advance(state, claim=None):
    lo = state & M32
    hi = (state >> 32) & M32
    if claim == "lcg_hi_dropped":
        return _u64(lo * LCG_MUL)
    if claim == "lcg_halves_swapped":
        return _u64(hi * LCG_MUL + lo)
    return _u64(lo * LCG_MUL + hi)


def period_row(frame, claim=None):
    for row in PERIODS:
        hit = row[0] <= frame if claim == "period_row_ge" else row[0] < frame
        if hit:
            return row
    if claim == "period_row_last":
        return PERIODS[-1]
    return FALLBACK


def path_offset(kind, has_path, field, value, tag, trace, pointer, claim, direct, null):
    """The x or y word of a path: the direct fields for types 2/4/5, the getter otherwise."""
    if kind in DIRECT_KINDS and claim != direct:
        return field
    if has_path or claim == null:
        trace.append((tag, pointer))
        return value
    return 0


def expected(cfg, ptr, claim=None):
    """The call trace, the missile's final seed pair and the returned dword."""
    trace = []
    state = _u64(cfg["state"])
    unit = ptr["unit"]
    trace.append(("ready", unit))
    if not cfg["ready_ok"] and claim != "ready_gate_ignored":
        if claim != "early_step_dropped":
            trace.append(("step", unit))
        return trace, state, cfg["step_answer"]

    frame = _s32(cfg["frame"])
    trace.append(("frame", unit))
    row = period_row(frame, claim)
    if claim == "period_flag_forced":
        row = (row[0], row[1], 1)
    divisor = row[1]
    if claim == "remainder_gate_ignored":
        divides = True
    else:
        divides = _trem(frame, divisor) == 0
    if divides and row[2] != 0:
        state = advance(state, claim)
        trace.append(("memset", DESC_SIZE if claim != "memset_size_short" else DESC_SIZE - 4))
        state = advance(state, claim)
        span, bias = 40, 20
        if claim == "seed_span_32":
            span = 32
        if claim == "seed_bias_dropped":
            bias = 0
        dx = (state & M32) % span - bias
        state = advance(state, claim)
        dy = (state & M32) % span - bias
        get_y, get_x = cfg["get_y"], cfg["get_x"]
        if claim == "seed_getter_order":
            trace.append(("get_x", unit))
            trace.append(("get_y", unit))
            get_y, get_x = get_x, get_y
        else:
            trace.append(("get_y", unit))
            trace.append(("get_x", unit))
        kind = 1 if claim == "seed_desc_kind" else 2
        owner = 0 if claim == "seed_owner_dropped" else unit
        ident = 0x273 if claim == "seed_desc_id" else 0x272
        desc = (kind, ptr["ready"] if cfg["ready_ok"] else 0, owner, 0, ident, 0, 0,
                dx, dy, 0, 0, get_y, get_x)
        trace.append(("spawn", desc + (0,) * 10))
        if cfg["spawn_ok"]:
            value = -1 if claim == "seed_d28_negative" else _s32(cfg["field_c"])
            trace.append(("set_d28", ptr["spawned"], value))

    if claim == "frame_d28_flip":
        trace.append(("set_d28", unit, 1 if frame < 0xD2 else 2))
    elif claim == "frame_d28_le":
        trace.append(("set_d28", unit, 2 if frame <= 0xD2 else 1))
    else:
        trace.append(("set_d28", unit, 2 if frame < 0xD2 else 1))

    key = frame + 1 if claim == "effect_window_shift" else frame
    if key in EFFECT_IDS:
        ident = EFFECT_IDS[key]
        if claim == "effect_id_shift":
            ident += 1
        y = path_offset(cfg["kind"], cfg["has_path"], cfg["path_y_field"],
                        cfg["path_y_value"], "path_y", trace, ptr["path"], claim,
                        "effect_direct_ignored", "effect_null_path_called")
        x = path_offset(cfg["kind"], cfg["has_path"], cfg["path_x_field"],
                        cfg["path_x_value"], "path_x", trace, ptr["path"], claim,
                        "effect_direct_ignored", "effect_null_path_called")
        trace.append(("get_x", unit))
        trace.append(("get_y", unit))
        if key == 0x1C2 and claim != "effect_increments_dropped":
            x += 1
            y += 1
        if claim == "effect_xy_swapped":
            x, y = y, x
        get_y, get_x = cfg["get_y"], cfg["get_x"]
        if claim == "effect_getter_swap":
            get_y, get_x = get_x, get_y
        trace.append(("spawn4", ptr["ready"] if cfg["ready_ok"] else 0, ident, x, y, get_y, get_x))

    trace.append(("target_y", unit))
    if cfg["target_y"] or claim == "tail_gate_ignored":
        trace.append(("room", unit))
        flag, klass = 1, 0x209
        if claim == "tail_find_flag":
            flag = 2
        if claim == "tail_find_class":
            klass = 0x208
        trace.append(("find", ptr["roomed"], flag, klass))
        if cfg["find_ok"] or claim == "tail_null_called":
            state = advance(state, claim)
            span, bias = 10, 5
            if claim == "tail_span_40":
                span, bias = 40, 20
            if claim == "tail_bias_dropped":
                bias = 0
            dx = (state & M32) % span - bias
            state = advance(state, claim)
            dy = (state & M32) % span - bias
            ox = path_offset(cfg["unit_kind"], cfg["unit_has_path"], cfg["unit_path_x_field"],
                             cfg["unit_path_x_value"], "path_x", trace, ptr["upath"], claim,
                             "tail_unit_direct_ignored", "tail_unit_null_path")
            oy = path_offset(cfg["unit_kind"], cfg["unit_has_path"], cfg["unit_path_y_field"],
                             cfg["unit_path_y_value"], "path_y", trace, ptr["upath"], claim,
                             "tail_unit_direct_ignored", "tail_unit_null_path")
            total = dx + ox
            if claim == "tail_offset_dropped":
                total = dx
            if claim == "tail_offsets_swapped":
                total = dy + oy
            trace.append(("spawn1", unit, total))

    trace.append(("step", unit))
    return trace, state, cfg["step_answer"]


def fixed_cases():
    """Edge fixtures: the no-answer exit, the period boundaries, the four effect frames."""
    base = dict(kind=1, frame=300, ready_ok=True, state=0x0000000100000002, field_c=0x1234,
                has_path=True, path_x_field=-3, path_y_field=7, path_x_value=11,
                path_y_value=-13, get_x=5, get_y=-6, spawn_ok=True, target_y=1,
                find_ok=True, unit_kind=3, unit_has_path=True, unit_path_x_field=2,
                unit_path_y_field=-4, unit_path_x_value=8, unit_path_y_value=9,
                step_answer=0x77)
    out = []
    for frame in FRAMES:
        out.append(dict(base, frame=frame))
    out.append(dict(base, ready_ok=False))
    out.append(dict(base, kind=2, frame=0x145))
    out.append(dict(base, kind=4, frame=0x177))
    out.append(dict(base, kind=5, frame=0x1A9))
    out.append(dict(base, kind=3, has_path=False, frame=0x1C2))
    out.append(dict(base, kind=0, has_path=False, frame=0x145))
    out.append(dict(base, spawn_ok=False, frame=325))
    out.append(dict(base, target_y=0))
    out.append(dict(base, find_ok=False, frame=375))
    out.append(dict(base, unit_has_path=False, frame=425))
    out.append(dict(base, unit_kind=4, frame=450))
    out.append(dict(base, state=0, frame=325))
    out.append(dict(base, state=0xFFFF0000DEADBEEF, frame=0x145))
    return out


def random_case(rng):
    kind = rng.choice((0, 1, 2, 3, 4, 5, 6))
    has_path = True if kind in DIRECT_KINDS else rng.random() < 0.7
    unit_kind = rng.choice((0, 1, 2, 3, 4, 5, 6))
    return dict(
        kind=kind,
        frame=rng.choice(FRAMES) if rng.random() < 0.6 else rng.randrange(-8, 700),
        ready_ok=rng.random() < 0.7,
        state=rng.getrandbits(64),
        field_c=rng.randrange(-0x4000, 0x4000),
        has_path=has_path,
        path_x_field=rng.randrange(-64, 64),
        path_y_field=rng.randrange(-64, 64),
        path_x_value=rng.randrange(-64, 64),
        path_y_value=rng.randrange(-64, 64),
        get_x=rng.randrange(-64, 64),
        get_y=rng.randrange(-64, 64),
        spawn_ok=rng.random() < 0.7,
        target_y=rng.random() < 0.6,
        find_ok=rng.random() < 0.7,
        unit_kind=unit_kind,
        unit_has_path=True if unit_kind in DIRECT_KINDS else rng.random() < 0.7,
        unit_path_x_field=rng.randrange(-64, 64),
        unit_path_y_field=rng.randrange(-64, 64),
        unit_path_x_value=rng.randrange(-64, 64),
        unit_path_y_value=rng.randrange(-64, 64),
        step_answer=rng.randrange(0, 0x10000),
    )


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.ptr = {}
        self.ready = 0
        self.frame = 0
        self.get_x = 0
        self.get_y = 0
        self.path_x = 0
        self.path_y = 0
        self.unit_path_x = 0
        self.unit_path_y = 0
        self.spawned = 0
        self.spawn_result = 0
        self.target_y = 0
        self.roomed = 0
        self.find_result = 0
        self.step_answer = 0
        self.misses = []

    def install(self):
        m = self.machine

        def on_ready(e):
            self.trace.append(("ready", _u32(reg(e, UC_X86_REG_ECX))))
            return _u32(self.ready)

        def on_step(e):
            self.trace.append(("step", _u32(reg(e, UC_X86_REG_ECX))))
            return _u32(self.step_answer)

        def on_frame(e):
            self.trace.append(("frame", _u32(e.arg(0))))
            return _s32(self.frame)

        def on_memset(e):
            pointer, value, count = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
            m.mu.mem_write(pointer, bytes([value & 0xFF]) * count)
            self.trace.append(("memset", count))
            return pointer

        def make_get(tag, attr):
            def on_get(e):
                self.trace.append((tag, _u32(e.arg(0))))
                return _s32(getattr(self, attr))
            return on_get

        def on_spawn(e):
            pointer = _u32(reg(e, UC_X86_REG_ECX))
            data = m.read(pointer, DESC_SIZE)
            desc = tuple(_s32(int.from_bytes(data[i:i + 4], "little"))
                         for i in range(0, DESC_SIZE, 4))
            self.trace.append(("spawn", desc))
            return _u32(self.spawn_result)

        def on_set_d28(e):
            self.trace.append(("set_d28", _u32(e.arg(0)), _s32(e.arg(1))))
            return 0

        def on_room(e):
            self.trace.append(("room", _u32(e.arg(0))))
            return _u32(self.roomed)

        def on_find(e):
            self.trace.append(("find", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return _u32(self.find_result)

        def on_target_y(e):
            self.trace.append(("target_y", _u32(e.arg(0))))
            return _u32(self.target_y)

        def make_path(tag, xside):
            def on_path(e):
                pointer = _u32(e.arg(0))
                self.trace.append((tag, pointer))
                if pointer == self.ptr["upath"]:
                    return _s32(self.unit_path_x if xside else self.unit_path_y)
                return _s32(self.path_x if xside else self.path_y)
            return on_path

        def on_spawn4(e):
            self.trace.append(("spawn4", _u32(reg(e, UC_X86_REG_ECX)), _u32(reg(e, UC_X86_REG_EDX)),
                               _s32(e.arg(0)), _s32(e.arg(1)), _s32(e.arg(2)), _s32(e.arg(3))))
            return 3

        def on_spawn1(e):
            self.trace.append(("spawn1", _u32(reg(e, UC_X86_REG_EAX)), _s32(e.arg(0))))
            return 4

        m.hook(READY, on_ready, 0)
        m.hook(STEP, on_step, 0)
        m.hook(FRAME_GET, on_frame, 1)
        m.hook(MEMSET, on_memset, 0)
        m.hook(GET_Y, make_get("get_y", "get_y"), 1)
        m.hook(GET_X, make_get("get_x", "get_x"), 1)
        m.hook(SPAWN, on_spawn, 0)
        m.hook(SET_D28, on_set_d28, 2)
        m.hook(ROOM, on_room, 1)
        m.hook(FIND, on_find, 3)
        m.hook(TARGET_Y, on_target_y, 1)
        m.hook(PATH_Y, make_path("path_y", False), 1)
        m.hook(PATH_X, make_path("path_x", True), 1)
        m.hook(SPAWN4, on_spawn4, 4)
        m.hook(SPAWN1, on_spawn1, 1)

    def build(self, cfg):
        m = self.machine
        unit = m.alloc(0x40)
        path = m.alloc(0x20)
        upath = m.alloc(0x20)
        self.ptr = dict(unit=unit, path=path, upath=upath, ready=m.alloc(0x10),
                        spawned=m.alloc(0x10), roomed=m.alloc(0x10), target=m.alloc(0x40))
        state = _u64(cfg["state"])
        m.w32(unit, _u32(cfg["kind"]))
        m.w32(unit + 0x0C, _u32(cfg["field_c"]))
        m.w32(unit + 0x20, state & M32)
        m.w32(unit + 0x24, (state >> 32) & M32)
        m.w32(unit + 0x2C, path if cfg["has_path"] else 0)
        m.w32(path + 0x0C, _u32(cfg["path_x_field"]))
        m.w32(path + 0x10, _u32(cfg["path_y_field"]))
        target = self.ptr["target"]
        m.w32(target, _u32(cfg["unit_kind"]))
        m.w32(target + 0x2C, upath if cfg["unit_has_path"] else 0)
        m.w32(upath + 0x0C, _u32(cfg["unit_path_x_field"]))
        m.w32(upath + 0x10, _u32(cfg["unit_path_y_field"]))
        self.ready = self.ptr["ready"] if cfg["ready_ok"] else 0
        self.frame = cfg["frame"]
        self.get_x = cfg["get_x"]
        self.get_y = cfg["get_y"]
        self.path_x = cfg["path_x_value"]
        self.path_y = cfg["path_y_value"]
        self.unit_path_x = cfg["unit_path_x_value"]
        self.unit_path_y = cfg["unit_path_y_value"]
        self.spawn_result = self.ptr["spawned"] if cfg["spawn_ok"] else 0
        self.target_y = 1 if cfg["target_y"] else 0
        self.roomed = self.ptr["roomed"]
        self.find_result = target if cfg["find_ok"] else 0
        self.step_answer = cfg["step_answer"]

    def state(self):
        unit = self.ptr["unit"]
        return _u64(self.machine.r32(unit + 0x20) | (self.machine.r32(unit + 0x24) << 32))

    def run(self, cfg, claim=None):
        self.build(cfg)
        self.trace.clear()
        got = _u32(self.machine.call(FUNC, ecx=self.ptr["unit"], limit=LIMIT))
        want_trace, want_state, want_ret = expected(cfg, self.ptr, claim)
        if list(self.trace) != list(want_trace):
            raise CaseFailure(f"trace\n  got  {list(self.trace)}\n  want {list(want_trace)}")
        if self.state() != want_state:
            raise CaseFailure(f"seed 0x{self.state():016x} want 0x{want_state:016x}")
        if got != _u32(want_ret):
            raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


CLAIMS = ("ready_gate_ignored", "early_step_dropped", "period_row_ge", "period_row_last",
          "period_flag_forced", "remainder_gate_ignored", "lcg_hi_dropped",
          "lcg_halves_swapped", "seed_span_32", "seed_bias_dropped", "seed_desc_id",
          "seed_desc_kind", "seed_owner_dropped", "seed_d28_negative", "seed_getter_order",
          "frame_d28_flip", "frame_d28_le", "effect_window_shift", "effect_id_shift",
          "effect_increments_dropped", "effect_xy_swapped", "effect_getter_swap",
          "effect_direct_ignored", "effect_null_path_called", "tail_gate_ignored",
          "tail_find_flag", "tail_find_class", "tail_span_40", "tail_bias_dropped",
          "tail_offset_dropped", "tail_offsets_swapped", "tail_null_called",
          "tail_unit_direct_ignored", "tail_unit_null_path", "memset_size_short")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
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

    rig = Rig(emu.Emu(str(exe)))
    rig.install()
    cases = fixed_cases() + [random_case(random.Random(args.seed + i))
                             for i in range(max(args.count - len(fixed_cases()), 0))]

    for number, cfg in enumerate(cases):
        try:
            rig.run(cfg)
        except (CaseFailure, RuntimeError) as err:
            raise SystemExit(f"case {number} FUN_{FUNC:08x} frame={cfg['frame']} "
                             f"kind={cfg['kind']} ready_ok={cfg['ready_ok']}: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} missile_period_spawn")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, cfg in enumerate(cases):
                try:
                    rig.run(cfg, claim=claim)
                except (CaseFailure, RuntimeError):
                    caught = (number, cfg)
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            number, cfg = caught
            print(f"caught FUN_{FUNC:08x}.{claim} at case {number} (frame={cfg['frame']})")
        print("mutants ok")


if __name__ == "__main__":
    main()