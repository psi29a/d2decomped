# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00508120 (scrollbar_mouse) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python scrollbar_mouse.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00508120

`FUN_00508120` (`0x508120..0x508301`, 481 bytes) is the mouse-press handler of
the kind-5 scrollbar control (src-frontier.md "scrollbar_mouse"; callers
`FUN_00508370` tail-calls it and `FUN_005084f0` holds its address as data). One
stack dword (ret 4): a header - the first word is the control, the second is
the message word (the cell pattern the widget family passes; `FUN_00508370`
builds one on its stack: the control at [EBP-0x24], 0x201 at [EBP-0x20]).

The control's first word must be 5 or the assert trio fires with id 0x12f:
`FUN_00408090` records the pushed id, `FUN_00408a60` prints the string at
DAT_0x6cc837 and `FUN_00681e09` exits with -1. The header's second word must be
0x201 (the left press) or the entry answers 1; the flags word at +8 is ANDed against DAT_006ce270 then
DAT_006ce268 (the same masks the widget family tests) and either zero result
answers 1; a zero range at +0x48 answers 1 before any division. The mouse x
(DAT_007d55a4) less the left edge (+0xc) must land in 0..width (+0x14), signed,
or the entry answers 0; the offset down the bar is
y = ([+0x18] - [+0x10]) + mouse y (DAT_007d55a8), and the two derived words are
lo = [+0x18] - 0xa and travel = [+0x18] - 0x1e.

The thumb sits at spot = pos(+0x4c) * travel / range + 10 (signed division,
truncating); a y inside spot..spot+0xa sets +0x58. Then, in order: a y below
11 with +0x44 and +0x58 clear sets +0x40 and steps pos down 1; else a y above
lo with +0x40 and +0x58 clear sets +0x44 and steps pos up 1; else a latched
+0x40/+0x44 keeps the position; else a set +0x58 drags, pos = (y - 0xb) *
range / travel; else the press pages toward the mouse: the step is +0x50, or
when that word is zero range / (travel / 10) through the 0x66666667
multiply-and-shift pair (the divisor floored at 1, the quotient floored at 1),
and pos moves by the step when y sits outside the base..base+0xa band around
the thumb spot, where base = pos * travel / range + 10. The computed step stays
in a stack local; +0x50 keeps its input value. pos is then clamped to 0..range
(signed). When +0x54 holds a control the kind-4 sync `FUN_004fba30`
runs with it and the clamped pos (that function asserts the kind-4 marker,
clamps the value to the linked control's +0x54, walks its +0x48 chain to the
index and calls `FUN_00507f60`, scrollbar_set_pos, with the +0x90 control);
the callback at +0x5c then runs with the header and its answer is dropped, and
the callback at +0x34 runs with the header and its dword is the entry's answer
or 0 with that slot empty.

## The oracle

The assert trio and the kind-4 sync are hooked and logged (their bodies are not
claimed); the two callbacks live in reused stub slots that record the pushed
header pointer and answer a per-case sentinel. Each case lays out a guarded
control block filled with a non-zero pattern and an 8-byte header, seeds the
four globals and the control words, then calls the entry; the observables are
the call log, the returned EAX, the header and the whole block image, so a
stray write shows. The fixtures
keep the products inside 32 bits, so the IDIV edges (a 0x80000000 dividend
over a -1 divisor) stay out of the cases, and the travel is kept off zero
because the drag divides by it - the real code faults on that input too.
`--mutation-check` plants one defect at a time in the model: the gates
(`abort_returns_zero`, `msg_gate_returns_zero`, `gate_mask_a_ignored`,
`range_gate_returns_zero`), the column (`dx_bounds_off_by_one`), the geometry
(`y_drops_hbase`), the thumb (`thumb_offset_dropped`, `thumb_band_half_open`,
`thumb_band_upper_20`, `f58_not_written`), the arrows (`arrow_flag_guard_swapped`,
`arrow_step_dropped`), the drag (`drag_off_by_ten`, `drag_divisor_swapped`), the
page step (`step_zero_not_raised`, `step_direction_flipped`, `step_store_back`,
`page_band_upper_20`), the clamp (`clamp_low_dropped`, `clamp_high_dropped`) and the tail
(`link_args_unclamped`, `cb1_result_dropped`, `cb2_result_used`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

FUNC = 0x508120
NAME = "scrollbar_mouse"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CALL_LIMIT = 20000

MASK_A = 0x6CE270                  # the first mask global the flags word meets
MASK_B = 0x6CE268                  # the second one
MOUSE_X = 0x7D55A4                 # DAT_007d55a4, the mouse x
MOUSE_Y = 0x7D55A8                 # DAT_007d55a8, the mouse y
NOTED_AT = 0x408090                # receives the pushed assert id on the abort path
PRINT_FATAL = 0x408A60             # inert printer on the same path
EXIT_HERE = 0x681E09               # the -1 exit; the hook raises instead of leaving
LINKED = 0x4FBA30                  # the kind-4 sync, fastcall, a plain RET
ASSERT_ID = 0x12F                  # the pushed line number on the abort path
ASSERT_STRING = 0x6CC837           # the assert file string on that path
KIND = 5                           # the control marker
KIND4 = 4                          # the linked control's marker
MSG_LEFT = 0x201                   # the left-press message word
CTL_SIZE = 0x60                    # the control: fields up to +0x5c
GUARD = 16                         # watched padding around the control block
BLOCK_SIZE = GUARD + CTL_SIZE + GUARD
MASK = 0xFFFFFFFF


def _u32(v):
    return v & MASK


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def sdiv(a, b):
    """IDIV: the quotient truncates toward zero."""
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


def mul32(a, b):
    """IMUL's low word, read back signed."""
    return _s32(_u32(a * b))


class Fatal(Exception):
    """The real code reached the assert path instead of returning."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Rig:
    """One emulator; each case lays out its own control block, seeds the
    globals and refills the log, so nothing carries over."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.calls = []
        self.ids = []
        self.cb_slots = []
        self.cb_used = 0
        machine.hook(NOTED_AT, self.on_noted, 0)
        machine.hook(PRINT_FATAL, self.on_print, 0)
        machine.hook(EXIT_HERE, self.on_die, 1)
        machine.hook(LINKED, self.on_link, 0)

    def on_noted(self, machine):
        self.ids.append(_u32(machine.arg(0)))
        self.calls.append(("assert", _u32(machine.arg(0))))
        return 0

    def on_print(self, machine):
        self.calls.append(("print", _u32(machine.arg(0))))
        return 0

    def on_die(self, machine):
        self.calls.append(("fatal",))
        raise Fatal(self.ids[-1] if self.ids else -1)

    def on_link(self, machine):
        self.calls.append(("link", _u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                           _u32(machine.mu.reg_read(UC_X86_REG_EDX))))
        return 1

    def new_cb(self, answer, tag):
        """A callable stub slot: records its one pushed argument, then answers.

        Slots are reused across cases: the stub map has 4,096 addresses and a
        long run would otherwise register more callbacks than that."""
        m = self.machine
        if self.cb_used < len(self.cb_slots):
            a = self.cb_slots[self.cb_used]
        else:
            a = emu.STUB + 16 * (len(m.slots) + 1)
            self.cb_slots.append(a)
        self.cb_used += 1
        m.slots[a] = (f"cb_{a:x}",
                      lambda e: ((self.calls.append((tag, _u32(e.arg(0)))), answer)[1], 1))
        return a

    def run(self, case):
        machine = self.machine
        desc = case["desc"]
        self.calls = []
        self.ids = []
        self.cb_used = 0
        block = machine.alloc(BLOCK_SIZE)
        ctl = _u32(block + GUARD)
        machine.mu.mem_write(block, pattern(BLOCK_SIZE, case["seed"]))
        cell = machine.alloc(8)                 # the header: [cell] the control, [cell+4] the message
        machine.w32(cell, ctl)
        machine.w32(cell + 4, _u32(desc["msg"]))
        cb1 = self.new_cb(desc["cb1"], "cb1") if desc["cb1"] is not None else 0
        cb2 = self.new_cb(desc["cb2"], "cb2") if desc["cb2"] is not None else 0
        linked = machine.alloc(8) if desc["linked"] else 0
        if linked:
            machine.w32(linked, KIND4)          # the kind-4 marker; the sync is hooked
        case["addr"] = {"block": _u32(block), "ctl": ctl, "cell": _u32(cell),
                        "linked": _u32(linked), "cb1": _u32(cb1), "cb2": _u32(cb2)}
        machine.w32(MASK_A, _u32(desc["mask_a"]))
        machine.w32(MASK_B, _u32(desc["mask_b"]))
        machine.w32(MOUSE_X, _u32(desc["mouse_x"]))
        machine.w32(MOUSE_Y, _u32(desc["mouse_y"]))
        for off, value in ((0x00, desc["kind"]),
                           (0x08, desc["flags"]), (0x0c, desc["left"]),
                           (0x10, desc["ybase"]), (0x14, desc["width"]),
                           (0x18, desc["hbase"]), (0x34, cb1),
                           (0x40, desc["flag40"]), (0x44, desc["flag44"]),
                           (0x48, desc["range"]), (0x4c, desc["pos"]),
                           (0x50, desc["step"]), (0x54, linked),
                           (0x58, desc["flag58"]), (0x5c, cb2)):
            machine.w32(ctl + off, _u32(value))
        try:
            retval = machine.call(FUNC, cell, limit=CALL_LIMIT)
        except Fatal:
            retval = None
        return {"log": tuple(self.calls), "retval": retval, "cell": machine.read(cell, 8),
                "ctl": machine.read(block, BLOCK_SIZE)}


def finish(desc, case, log, retval, f40, f44, pos, f58, step_field=None):
    """The expected observables: the call log, the answer, the block image."""
    image = bytearray(pattern(BLOCK_SIZE, case["seed"]))
    addr = case["addr"]
    if step_field is None:
        step_field = desc["step"]
    fields = {0x00: desc["kind"], 0x08: desc["flags"],
              0x0c: desc["left"], 0x10: desc["ybase"], 0x14: desc["width"],
              0x18: desc["hbase"], 0x34: addr["cb1"], 0x40: f40, 0x44: f44,
              0x48: desc["range"], 0x4c: pos, 0x50: step_field,
              0x54: addr["linked"], 0x58: f58, 0x5c: addr["cb2"]}
    for off, value in fields.items():
        struct.pack_into("<I", image, GUARD + off, _u32(value))
    cell = struct.pack("<II", addr["ctl"], _u32(desc["msg"]))
    return {"log": tuple(log), "retval": retval, "cell": cell, "ctl": bytes(image)}


def model(case, mutation=None):
    """What the function should do, from the case description and the laid-out
    addresses; the log, the answer and the control image are computed here,
    independent of the run."""
    desc = case["desc"]
    log = []
    step_field = desc["step"]
    f40 = _s32(desc["flag40"])
    f44 = _s32(desc["flag44"])
    f58 = _s32(desc["flag58"])
    pos = _s32(desc["pos"])
    rng = _s32(desc["range"])

    # the kind word: anything but 5 runs the assert trio and the exit
    if desc["kind"] != KIND:
        if mutation == "abort_returns_zero":
            return finish(desc, case, [], 0, f40, f44, pos, f58)
        return finish(desc, case,
                      [("assert", ASSERT_ID), ("print", ASSERT_STRING), ("fatal",)],
                      None, f40, f44, pos, f58)

    # the message word: anything but the left press answers 1
    if desc["msg"] != MSG_LEFT:
        if mutation == "msg_gate_returns_zero":
            return finish(desc, case, [], 0, f40, f44, pos, f58)
        return finish(desc, case, [], 1, f40, f44, pos, f58)

    # the flags word against the two mask globals, 0x6ce270 first
    if (_u32(desc["mask_a"]) & _u32(desc["flags"])) == 0:
        if mutation == "gate_mask_a_ignored":
            pass
        else:
            return finish(desc, case, [], 1, f40, f44, pos, f58)
    if (_u32(desc["mask_b"]) & _u32(desc["flags"])) == 0:
        return finish(desc, case, [], 1, f40, f44, pos, f58)

    # a zero range answers 1 before any division
    if rng == 0:
        if mutation == "range_gate_returns_zero":
            return finish(desc, case, [], 0, f40, f44, pos, f58)
        return finish(desc, case, [], 1, f40, f44, pos, f58)

    # the column gate on the mouse x
    dx = _s32(_u32(_u32(desc["mouse_x"]) - _u32(desc["left"])))
    width = _s32(desc["width"])
    past = dx >= width if mutation == "dx_bounds_off_by_one" else dx > width
    if dx < 0 or past:
        return finish(desc, case, [], 0, f40, f44, pos, f58)

    # the offset down the bar, and the two derived words
    y = _s32(_u32(_u32(_u32(desc["hbase"]) - _u32(desc["ybase"])) + _u32(desc["mouse_y"])))
    if mutation == "y_drops_hbase":
        y = _s32(_u32(_u32(desc["mouse_y"]) - _u32(desc["ybase"])))
    lo = _s32(_u32(_u32(desc["hbase"]) - 10))
    span = _s32(_u32(_u32(desc["hbase"]) - 30))

    # the thumb spot: pos * travel / range + 10
    spot = sdiv(mul32(pos, span), rng)
    if mutation == "thumb_offset_dropped":
        pass                                    # the plant forgets the + 10
    else:
        spot += 10
    band_hi = spot + (20 if mutation == "thumb_band_upper_20" else 10)
    hit = (spot < y < band_hi) if mutation == "thumb_band_half_open" \
        else (spot <= y <= band_hi)
    if hit and mutation != "f58_not_written":
        f58 = 1

    stored = False
    if y < 11:
        guard = f40 if mutation == "arrow_flag_guard_swapped" else f44
        if guard != 0 or f58 != 0:
            pass                                # the up region falls through to the down check
        else:
            f40 = 1
            if mutation != "arrow_step_dropped":
                pos -= 1
            stored = True
    if not stored and y > lo:
        if f40 == 0 and f58 == 0:
            f44 = 1
            if mutation != "arrow_step_dropped":
                pos += 1
            stored = True
    if not stored:
        if f44 != 0 or f40 != 0:
            pass                                # a latched arrow keeps the position
        elif f58 != 0:
            num = _s32(_u32((y - (10 if mutation == "drag_off_by_ten" else 11))
                            * _u32(desc["range"])))
            if mutation == "drag_divisor_swapped":
                pos = sdiv(mul32(y - 11, span), rng)
            else:
                pos = sdiv(num, span)
        else:
            step = _s32(desc["step"])
            if step == 0:
                hi_u = _u32((0x66666667 * span) >> 32)
                e = _s32(hi_u) >> 2
                ebx = e + (1 if e < 0 else 0)
                if ebx == 0:
                    ebx = 1
                step = sdiv(rng, ebx)
                if step == 0 and mutation != "step_zero_not_raised":
                    step = 1
            base2 = sdiv(mul32(pos, span), rng) + 10
            page_hi = base2 + (20 if mutation == "page_band_upper_20" else 10)
            if y < base2:
                pos += step if mutation == "step_direction_flipped" else -step
                stored = True
            elif y > page_hi:
                pos -= step if mutation == "step_direction_flipped" else -step
                stored = True
            if mutation == "step_store_back":
                step_field = step              # the plant stores the step into +0x50
                # (the real code keeps it in the stack local at [EBP-0x4])

    # the clamp: the stored dword is read back signed
    raw = pos
    pos = _s32(_u32(pos))
    if pos < 0:
        if mutation != "clamp_low_dropped":
            pos = 0
    elif pos > rng:
        if mutation != "clamp_high_dropped":
            pos = rng

    # the tail: the kind-4 sync, then the two callbacks
    if desc["linked"]:
        link_pos = raw if mutation == "link_args_unclamped" else pos
        log.append(("link", case["addr"]["linked"], _u32(link_pos)))
    if desc["cb2"] is not None:
        log.append(("cb2", case["addr"]["cell"]))
    if desc["cb1"] is not None:
        log.append(("cb1", case["addr"]["cell"]))
        retval = _u32(desc["cb1"])
    else:
        retval = 0
    if mutation == "cb1_result_dropped" and desc["cb1"] is not None:
        retval = 0                            # the plant drops the cb1 answer
    if mutation == "cb2_result_used" and desc["cb2"] is not None:
        retval = _u32(desc["cb2"])
    return finish(desc, case, log, retval, f40, f44, pos, f58, step_field=step_field)


def fixed_cases():
    """The fixtures. Defaults: a 100-unit bar, 200 units tall starting at 0,
    the thumb at pos 50 (spot 95, band 95..105), the press at (10, y 100),
    both mask globals passing, both callbacks set and a linked control."""

    def base(**over):
        desc = {"kind": KIND, "msg": MSG_LEFT, "flags": 0xFFFFFFFF,
                "mask_a": 0xF0F0F0F0, "mask_b": 0x0F0F0F0F,
                "left": 0, "ybase": 0, "width": 64, "hbase": 200,
                "mouse_x": 10, "mouse_y": -100,
                "cb1": 0x1111, "flag40": 0, "flag44": 0,
                "range": 100, "pos": 50, "step": 0, "linked": True,
                "flag58": 0, "cb2": 0x2222}
        desc.update(over)
        return {"desc": desc, "seed": 0}

    cases = [
        base(),                                              # 1 drag through the band, with the tail
        base(msg=0x200),                                     # 2 the message gate answers 1
        base(kind=4),                                        # 3 the kind gate runs the assert trio
        base(flags=0x0F0F0F0F),                              # 4 mask a misses
        base(mask_b=0xF0F0F0F0, mask_a=0x0F0F0F0F,
             flags=0x0F0F0F0F),                              # 5 mask b misses
        base(range=0),                                       # 6 a zero range answers 1
        base(mouse_x=-5),                                    # 7 the press left of the bar answers 0
        base(width=10),                                      # 8 dx on the right edge still passes
        base(width=10, mouse_x=11),                          # 9 dx past the right edge answers 0
        base(mouse_y=-195),                                  # 10 the up arrow steps pos down 1
        base(mouse_y=-195, flag44=1),                        # 11 a latched down flag keeps the pos
        base(mouse_y=-5),                                    # 12 the down arrow steps pos up 1
        base(mouse_y=-5, flag58=1),                          # 13 the drag clamps at the far end
        base(mouse_y=-105),                                  # 14 y on the lower band edge hits
        base(mouse_y=-85),                                   # 15 past the band: a page by the computed step
        base(mouse_y=-95),                                   # 16 y on the upper band edge hits
        base(mouse_y=-90, step=7),                           # 17 a page by the stored step
        base(pos=10, step=8),                                # 18 a page down by the stored step
        base(pos=90, step=8),                                # 19 a page up by the stored step
        base(range=5, pos=3),                                # 20 the computed step floors at 1
        base(pos=0, mouse_y=-195),                           # 21 the clamp holds the pos at 0
        base(flag58=1, cb1=None, cb2=None, linked=False),    # 22 a bare drag, answer 0
        base(cb1=None, cb2=0x7777),                          # 23 only cb2 runs, answer 0
        base(hbase=-100, ybase=50, pos=5, flag58=1,          # 24 a flipped bar, drag near 0
             mouse_y=160, cb1=0x9999),
        base(range=17, flag58=1, mouse_y=-180),              # 25 a drag that truncates to 0
    ]
    for i, case in enumerate(cases):
        case["seed"] = 100 + i
    return cases


def random_case(rng):
    """A random press on a random bar. The geometry stays small so the products
    stay inside 32 bits, the travel stays off zero (the drag divides by it) and
    no IDIV meets the 0x80000000-over--1 edge."""
    kind = 5 if rng.randrange(10) else rng.choice([0, 1, 4, 6, 8])
    msg = MSG_LEFT if rng.randrange(8) else rng.randrange(1, 0x400)
    mask_a = rng.randrange(1 << 32)
    mask_b = rng.randrange(1 << 32)
    flags = rng.randrange(1 << 32)
    if rng.randrange(10) < 7:
        flags |= mask_a | mask_b          # most cases pass both mask gates
    left = rng.randrange(-256, 257)
    width = rng.randrange(-8, 257)
    mouse_x = left + rng.choice([-4, -1, 0, 0, 1, 8, 16, width])
    hbase = rng.randrange(-256, 257)
    while hbase == 30:
        hbase = rng.randrange(-256, 257)  # the travel must not be zero
    ybase = rng.randrange(-256, 257)
    span = hbase - 30
    lo = hbase - 10
    bar_range = rng.randrange(2, 513) * rng.choice([1, -1])
    pos = rng.randrange(-2048, 2049)
    step = rng.choice([0, 0, rng.randrange(1, 65), -rng.randrange(1, 65)])
    spot = sdiv(mul32(pos, span), bar_range) + 10
    y_target = rng.choice([rng.randrange(-4, 14),             # the up arrow region
                           lo + rng.randrange(-2, 4),         # the down arrow region
                           spot + rng.randrange(-2, 23),      # the thumb / page band
                           rng.randrange(lo - 40, hbase + 40)])
    mouse_y = y_target - (hbase - ybase)

    def latch():
        return rng.choice([0, 0, 1, 1, 2, rng.randrange(1 << 32)])

    return {"desc": {"kind": kind, "msg": msg, "flags": flags,
                     "mask_a": mask_a, "mask_b": mask_b,
                     "left": left, "ybase": ybase, "width": width,
                     "hbase": hbase, "mouse_x": mouse_x, "mouse_y": mouse_y,
                     "cb1": rng.randrange(1, 1 << 20) if rng.randrange(2) else None,
                     "flag40": latch(), "flag44": latch(),
                     "range": bar_range, "pos": pos, "step": step,
                     "linked": rng.randrange(2) == 0,
                     "flag58": latch(),
                     "cb2": rng.randrange(1, 1 << 20) if rng.randrange(2) else None},
            "seed": rng.randrange(1 << 20)}


OBSERVABLES = ("log", "retval", "cell", "ctl")

MUTATIONS = ("abort_returns_zero", "msg_gate_returns_zero",
             "gate_mask_a_ignored", "range_gate_returns_zero",
             "dx_bounds_off_by_one", "y_drops_hbase", "thumb_offset_dropped",
             "thumb_band_half_open", "thumb_band_upper_20", "f58_not_written",
             "arrow_flag_guard_swapped", "arrow_step_dropped",
             "drag_off_by_ten", "drag_divisor_swapped", "step_zero_not_raised",
             "step_direction_flipped", "step_store_back", "page_band_upper_20",
             "clamp_low_dropped",
             "clamp_high_dropped", "link_args_unclamped", "cb1_result_dropped",
             "cb2_result_used")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (bytes, tuple)) and isinstance(want, (bytes, tuple)):
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                if isinstance(left, (bytes, bytearray)) or isinstance(right, (bytes, bytearray)):
                    for j in range(min(len(left or b""), len(right or b""))):
                        if left[j] != right[j]:
                            return (f"first difference at +0x{j:x}: got=0x{left[j]:02x} "
                                    f"want=0x{right[j]:02x}")
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(exe)
    rng = random.Random(seed)
    fixed = fixed_cases()
    cases = list(fixed)
    cases.extend(random_case(rng) for _ in range(max(0, count - len(fixed))))
    return check_cases(rig, cases, mutation)


def check_cases(rig, cases, mutation):
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} desc={summarize(case['desc'])} "
                        f"{key}: {describe(key, got[key], want[key])}")
    return None


def summarize(desc):
    return (f"kind={desc['kind']} msg={desc['msg']:#x} range={desc['range']} "
            f"pos={desc['pos']} step={desc['step']} hbase={desc['hbase']} "
            f"ybase={desc['ybase']} width={desc['width']} left={desc['left']} "
            f"mouse=({desc['mouse_x']},{desc['mouse_y']}) "
            f"latch={desc['flag40']}/{desc['flag44']}/{desc['flag58']} "
            f"cb1={desc['cb1'] is not None} cb2={desc['cb2'] is not None} "
            f"linked={int(desc['linked'])}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"mutant {mutation}: caught")
    print("mutation-check ok" if args.mutation_check else "done")


if __name__ == "__main__":
    main()