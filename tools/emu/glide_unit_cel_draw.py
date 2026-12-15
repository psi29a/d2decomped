# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x50acc0 glide unit cel draw of game.exe 1.14d against a
model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python glide_unit_cel_draw.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0050acc0

`FUN_0050acc0` (1027 bytes, 0x50acc0..0x50b0c3) draws one unit's cel.
The cel load `FUN_0050a260` fills the record and answers 0 when the cel
is missing, and the function then answers 0 at once. `FUN_0050a2d0`
(hooked) fills the s / t spans and the aspect index. The four corners
come from the projection `FUN_0050dd60` (real) on the offsets picked by
`FUN_0050dd30` (real): without perspective the record's `+0x04` / `+0x08`
words give the width and depth offsets, with it the `+0x14` / `+0x18`
words. X0 = x + (q4 << 12) + (p0c << 11), Z0 = arg1 + (q4 << 12) -
(p0c << 11), the corners (X0 - d, Z0 - d), (X0, Z0), (X0 + w, Z0 - w)
and (X0 + w - d, Z0 - d - w), w = word << 11 and d = word << 12.

The fourth stack argument picks the quarter-width shift: 1 subtracts q,
2 adds it, any other value leaves the corners; q is (W + 3) >> 2 for a
negative width W and W >> 2 otherwise, as a float32.

A corner draws when 0 <= x < f32(W) and 0 <= y < f32(bound), with
bound = DAT_007c913c - 0x2f; the window is half-open because Unicorn's
FCOMPP sets C3 on equal operands. The quad draws when a corner passes.

The draw asks the texture `FUN_0050a450(arg5, 0, 1)` (a 0 answer stops),
the blend `FUN_0050abf0`, the state helpers `FUN_005094b0`(1) and
`FUN_005095d0`(1), lights the vertex colour with the real `FUN_0050dc30`
(row the colour's low byte, three palette bytes, alpha 0xff), copies it
to the four 0x1c-byte vertices at 0x87eff8 and sends them out through
the pointer at 0x87eac4 (5, 4, 0x87eff8, 0x1c) and 0x87eab4 (2). The
answer is 1, except 0 when the cel load fails.

Callers: one reference. XrefsTo (2026-12-12):
`0072f1f8 -> 0050acc0 [DATA]`, the vtable slot +0x80
(video-drivers.md).

Provenance: disassembled 2026-12-12 with Ghidra headless (`Disasm
0x50acc0 0x50b0e0`, `XrefsTo 0x50acc0`). The slices:

    0050acd0  CALL 0x0050a260          ; the cel fills the record
    0050acd5  TEST EAX,EAX
    0050acd7  JNZ 0x0050ace2
    ...
    0050ad2f  CALL 0x0050dd30          ; the perspective test
    ...
    0050ad89  CALL 0x0050dd60          ; the four projections
    ...
    0050ae7e  SAR EAX,0x2              ; q = (W + 3) >> 2 or W >> 2
    ...
    0050af21  FLDZ                     ; the cull window, 0.0 persistent
    0050af32  FCOM
    ...
    0050afda  CALL dword ptr [0x0087eac4]  ; the vertex array out
    ...
    0050b0c0  RET 0x14
"""

import argparse
import array
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EIP,
                               UC_X86_REG_EDI, UC_X86_REG_ESI)

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x50ACC0
END = 0x50B0C3
NAME = "glide_unit_cel_draw"
CALL_LIMIT = 200_000
M32 = 0xFFFFFFFF

CEL_LOAD = 0x50A260      # the cel lookup: fills the record, 0 on failure
SIZE_FILL = 0x50A2D0     # the texture size and the s / t spans
TEX_BIND = 0x50A450      # the texture bind, three stack args
MODE_BLEND = 0x50ABF0    # the blend mode in ESI
STATE_94B0 = 0x5094B0    # the state helper, ECX 1
STATE_95D0 = 0x5095D0    # the state helper, ECX 1
PROJ = 0x50DD60          # the corner projection, runs real
TEST = 0x50DD30          # the perspective test, runs real
COLOUR = 0x50DC30        # the light colour, runs real

SCREEN_W = 0x7C9138      # the screen width the shift and the cull read
PANEL_RAW = 0x7C913C     # the panel bound, minus 0x2f at use
TEST_STRUCT = 0x7C9148   # the perspective struct pointer
LIGHT_ROW = 0x880B5C     # the colour table pointer
PROJ_G1 = 0x880B60       # the projection origin x
PROJ_G2 = 0x880B68       # the projection origin y
PROJ_TABLE_PTR = 0x880B6C  # the projection word table pointer
GLIDE1_PTR = 0x87EAC4    # the vertex array pointer (5, 4, buf, stride)
GLIDE2_PTR = 0x87EAB4    # the second glide pointer (2)
VBUF = 0x87EFF8          # the four vertices, stride 0x1c
VBUF_LEN = 0x70
CORNER_TABLE = 0x72F278  # the seven (tx, ty) pairs, index -3..3
PAL_TABLE = 0x971740     # the rig's colour table
PROJ_TABLE = 0x982000    # the rig's projection words
SENT = 0xCCCCCCCC        # the rig's vbuf fill

# The pattern the rig writes over the colour table; the model reads the
# same bytes. The row byte mixes in so a row change is observable.
PAL = bytes((((i * 131 + 7) ^ (i >> 8)) & 0xFF) for i in range(0x10000))

# The seven corner pairs the record's aspect index picks, index -3..3.
CORNERS = ((32, 256), (64, 256), (128, 256), (256, 256),
           (256, 128), (256, 64), (256, 32))

STOCK = bytes.fromhex(
    "558bec83ec545356578d7dac8bf18bda"
    "e88bf5ffff85c075095f5e5b8be55dc2"
    "14008d7dace8e6f5ffff8b45e08b0cc5"
    "90f272008b14c594f27200894de4db45"
    "e48955ecd95de4d945e4d9c0d84dccd9"
    "5df0d84dd0d95de8db45ecd95de4d945"
    "e4d9c0d84dd4d95de4d84dd8d95dece8"
    "fc2f000085c075118b75b08b55b4c1e6"
    "0bc1e20c8955f4eb118b75c08b45c4c1"
    "e60bc1e00c8945f48bd08b4db88b45bc"
    "c1e10bc1e00c8d3c082bc103df8b7d08"
    "8d4df85103f88d4dfc518bc72bc28bcb"
    "2bca6a008bd0894508e8d22f0000db45"
    "fc8d55f852d91df8ef87008d45fcdb45"
    "f8506a008bd7d91dfcef87008bcbd9e8"
    "d91d04f08700d945f0d91d08f08700d9"
    "45e4d91d0cf08700e8932f0000db45fc"
    "8d4df8518d55fcd91d14f0870052db45"
    "f88bd76a002bd6d91d18f087008d0c1e"
    "d9e8d91d20f08700d945f0d91d24f087"
    "00d945ecd91d28f08700e8512f0000db"
    "45fc8b55088d45f850d91d30f087008d"
    "4dfcdb45f8518bce2b4df4d91d34f087"
    "006a00d9e82bd6d91d3cf0870003cbd9"
    "45e8d91d40f08700d945ecd91d44f087"
    "00e80a2f0000db45fcd91d4cf087008b"
    "0d38917c00db45f88bc199d91d50f087"
    "0083e203d9e803c2d91d58f08700c1f8"
    "02d945e88945088b4514d91d5cf08700"
    "83f801d945e4d91d60f08700753fdb45"
    "08d95d08d905f8ef8700d94508d9c0de"
    "ead9c9d91df8ef8700d90514f08700d8"
    "e1d91d14f08700d90530f08700d8e1d9"
    "1d30f08700d82d4cf08700eb3e83f802"
    "753fdb4508d95d08d94508d9c0d805f8"
    "ef8700d91df8ef8700d9c0d80514f087"
    "00d91d14f08700d9c0d80530f08700d9"
    "1d30f08700d8054cf08700d91d4cf087"
    "00d9ee8b153c917c00d905f8ef870083"
    "c2d1d8d1894d08895514dfe0f6c4010f"
    "85b1000000db4508ded9dfe0f6c4410f"
    "85a3000000d905fcef8700d8d1dfe0f6"
    "c4010f858e000000db4514ded9dfe0f6"
    "c4410f8580000000ddd88b45186a016a"
    "00508d75ace8c6f4ffff85c00f842301"
    "00008b7510e856fcffffb901000000e8"
    "0ce5ffffb901000000e822e6ffff8b55"
    "0cb9f8ef8700e8752c0000a100f08700"
    "6a1c68f8ef87006a046a05a31cf08700"
    "a338f08700a354f08700ff15c4ea8700"
    "6a02ff15b4ea87005f5eb8010000005b"
    "8be55dc21400ddd8d90514f08700d8d1"
    "dfe0f6c401752ddb4508ded9dfe0f6c4"
    "417523d90518f08700d8d1dfe0f6c401"
    "7512db4514ded9dfe0f6c4410f8446ff"
    "ffffeb02ddd8d90530f08700d8d1dfe0"
    "f6c401752ddb4508ded9dfe0f6c44175"
    "23d90534f08700d8d1dfe0f6c4017512"
    "db4514ded9dfe0f6c4410f8408ffffff"
    "eb02ddd8d9054cf08700d8d1dfe0f6c4"
    "01752edb4508ded9dfe0f6c4417524d9"
    "0550f08700d8d1dfe0ddd9f6c4017513"
    "db4514ded9dfe0f6c4417509e9c9feff"
    "ffddd9ddd85f5eb8010000005b8be55d"
    "c21400"
)
assert len(STOCK) == END - FUNC


def f32(v):
    """The value rounded to float32, the way FILD and FSTP round."""
    return array.array("f", [v])[0]


def f32bits(v):
    return int.from_bytes(struct.pack("<f", v), "little")


def f32frombits(bits):
    return struct.unpack("<f", struct.pack("<I", bits & M32))[0]


def wrap(v):
    return v & M32


def s32(v):
    """The signed reading of a 32-bit word, the way FILD loads it."""
    v = wrap(v)
    return v - (1 << 32) if v >= (1 << 31) else v


def proj_word(h):
    """The rig's projection word table: one chaotic dword per hash."""
    return wrap((h * 0x9E3779B1) ^ ((h + 1) << 7))


def model(case, mutation=None):
    """The answer, the call log and the vertex buffer bytes."""
    log = [("cel", wrap(case["this"]))]
    vbuf = bytearray(struct.pack("<7I", *([SENT] * 7)) * 4)
    if not case["cel_ok"]:
        eax = 1 if mutation == "cel_fail_returns_1" else 0
        return {"eax": eax, "log": tuple(log), "vbuf": bytes(vbuf)}
    log.append(("size", case["idx"]))
    tx, ty = CORNERS[case["idx"] + 3]
    xf = f32(tx)
    yf = f32(ty)
    ua = f32(xf * f32frombits(case["a"]))
    ub = f32(xf * f32frombits(case["b"]))
    vc = f32(yf * f32frombits(case["c"]))
    vd = f32(yf * f32frombits(case["d"]))
    persp = case["test_flag"] != 0 and case["test_value"] != 0
    if mutation == "persp_fields_swapped":
        persp = not persp
    if persp:
        cw, cd = case["c14"], case["c18"]
    else:
        cw, cd = case["c04"], case["c08"]
    w11 = wrap(cw << 11)
    dep = wrap(cd << 12)
    p = wrap(case["c0c"] << 11)
    q = wrap(case["c10"] << 12)
    x0 = wrap(case["x_base"] + wrap(q + p))
    z0 = wrap(case["s1"] + wrap(q - p))
    corners = ((wrap(x0 - dep), wrap(z0 - dep)),
               (x0, z0),
               (wrap(x0 + w11), wrap(z0 - w11)),
               (wrap(x0 + w11 - dep), wrap(z0 - dep - w11)))
    wu = case["w_screen"]
    bu = case["bound_raw"]
    term_x = s32(wrap(wu + (1 if s32(wu) < 0 else 0))) >> 1
    term_y = s32(wrap(bu + (1 if s32(bu) < 0 else 0))) >> 1
    if mutation == "proj_term_x_no_sign":
        term_x = s32(wu) >> 1
    xs = []
    ys = []
    for cx, cy in corners:
        x = wrap(cx - case["g1"])
        y = wrap(cy - case["g2"])
        sx = s32(wrap(24 * x)) >> 16
        sy = s32(wrap(24 * y)) >> 16
        p2 = wrap(wrap(sx + sy) * 724)
        pv = wrap(p2 * 886)
        hsh = ((s32(pv) >> 20) - 0x1000) & 0x1FFF
        t = s32(proj_word(hsh))
        m = wrap(s32(wrap(sy - sx)) * t)
        x_add = s32(wrap(m * 724)) >> 20
        xs.append(wrap(x_add + term_x))
        e = wrap(0 - wrap(p2 << 9))
        e1 = s32(e) >> 10
        e2 = wrap(s32(e1) * t)
        y_add = s32(e2) >> 20
        ys.append(wrap(y_add + term_y - 0x20))
    shift = case["s4"]
    if mutation == "shift_sign_swapped" and shift in (1, 2):
        shift = 3 - shift
    q_shift = 0
    if shift in (1, 2):
        addend = 3 if s32(wu) < 0 else 0
        if mutation == "shift_ceil_for_positive":
            addend = 3
        q_shift = s32(wrap(wu + addend)) >> 2
    xv = [f32(s32(v)) for v in xs]
    yv = [f32(s32(v)) for v in ys]
    if shift == 2:
        xv = [f32(v + f32(q_shift)) for v in xv]
        if mutation == "shift_y_too":
            yv = [f32(v + f32(q_shift)) for v in yv]
    elif shift == 1:
        xv = [f32(v - f32(q_shift)) for v in xv]
        if mutation == "shift_y_too":
            yv = [f32(v - f32(q_shift)) for v in yv]
    wf = f32(s32(wu))
    bf = f32(s32(wrap(bu - 0x2F)))
    drawn = False
    for i in range(4):
        x = xv[i]
        y = yv[i]
        if mutation == "cull_x_low":
            low_x = x > 0
        else:
            low_x = x >= 0
        if mutation == "cull_right_inclusive":
            high_x = x <= wf
        else:
            high_x = x < wf
        if mutation == "cull_y_low":
            low_y = y > 0
        else:
            low_y = y >= 0
        if mutation == "cull_bound_inclusive":
            high_y = y <= bf
        else:
            high_y = y < bf
        if low_x and high_x and low_y and high_y:
            drawn = True
            break
    for i in range(4):
        off = i * 0x1C
        struct.pack_into("<I", vbuf, off + 0x00, f32bits(xv[i]))
        struct.pack_into("<I", vbuf, off + 0x04, f32bits(yv[i]))
        struct.pack_into("<I", vbuf, off + 0x0C, 0x3F800000)
        struct.pack_into("<I", vbuf, off + 0x10, f32bits(
            (ua, ua, ub, ub)[i]))
        struct.pack_into("<I", vbuf, off + 0x14, f32bits(
            (vc, vd, vd, vc)[i]))
        if mutation == "pad_written":
            struct.pack_into("<I", vbuf, off + 0x18, 0)
    if not drawn:
        return {"eax": 1, "log": tuple(log), "vbuf": bytes(vbuf)}
    log += [("tex", wrap(case["s5"]), 0, 1)]
    if case["tex_ok"] == 0 and mutation != "tex_zero_draws":
        return {"eax": 1, "log": tuple(log), "vbuf": bytes(vbuf)}
    log += [("mode", wrap(case["s3"])), ("dev1", 1), ("dev2", 1)]
    colour_word = case["s2"]
    alpha = 0x00 if mutation == "colour_alpha_zero" else 0xFF
    if mutation == "colour_row_zero":
        base = wrap(PAL_TABLE)
    else:
        base = wrap(((colour_word & 0xFF) << 8) + PAL_TABLE)
    pa = PAL[(wrap(base + ((colour_word >> 8) & 0xFF)) - PAL_TABLE) & 0xFFFF]
    pb = PAL[(wrap(base + ((colour_word >> 16) & 0xFF)) - PAL_TABLE) & 0xFFFF]
    pc = PAL[(wrap(base + ((colour_word >> 24) & 0xFF)) - PAL_TABLE) & 0xFFFF]
    if mutation == "colour_slot_swap":
        pa, pb = pb, pa
    colour = (alpha << 24) | (pa << 16) | (pb << 8) | pc
    for i in range(4):
        struct.pack_into("<I", vbuf, i * 0x1C + 0x08, colour)
    log += [("glide1", 5, 4, VBUF, 0x1C), ("glide2", 2)]
    return {"eax": 1, "log": tuple(log), "vbuf": bytes(vbuf)}


MUTATIONS = (
    "cull_right_inclusive",
    "cull_x_low",
    "cull_y_low",
    "cull_bound_inclusive",
    "shift_sign_swapped",
    "shift_ceil_for_positive",
    "shift_y_too",
    "colour_alpha_zero",
    "colour_row_zero",
    "colour_slot_swap",
    "pad_written",
    "tex_zero_draws",
    "cel_fail_returns_1",
    "persp_fields_swapped",
    "proj_term_x_no_sign",
)


class Rig:
    """One emulator for many runs: the hooks and the fake glide pointers
    are set once; the globals, the vertex bytes and the call log are
    reset per run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        if bytes(m.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"body bytes the oracle rebuilds")
        self.log = []
        self.case = None
        m.mu.mem_write(PAL_TABLE, PAL)
        m.w32(LIGHT_ROW, PAL_TABLE)
        words = bytearray()
        for h in range(0x2000):
            words += struct.pack("<I", proj_word(h))
        m.mu.mem_write(PROJ_TABLE, bytes(words))
        m.w32(PROJ_TABLE_PTR, PROJ_TABLE)
        table = bytearray()
        for tx, ty in CORNERS:
            table += struct.pack("<ii", tx, ty)
        m.mu.mem_write(CORNER_TABLE, bytes(table))
        self.test_struct = m.alloc(16)
        m.w32(TEST_STRUCT, self.test_struct)
        g1 = self._slot(self._glide1, 4)
        g2 = self._slot(self._glide2, 1)
        m.w32(GLIDE1_PTR, g1)
        m.w32(GLIDE2_PTR, g2)
        m.hook(CEL_LOAD, self._cel, 0)
        m.hook(SIZE_FILL, self._size, 0)
        m.hook(TEX_BIND, self._tex, 3)
        m.hook(MODE_BLEND, self._mode, 0)
        m.hook(STATE_94B0, self._dev1, 0)
        m.hook(STATE_95D0, self._dev2, 0)

    def _slot(self, handler, nstack):
        """A callable code address inside the stub area, for the fake
        glide pointers."""
        machine = self.machine
        address = emu.STUB + 16 * (len(machine.slots) + 1)
        if address >= emu.RET_MAGIC:
            raise SystemExit("no stub slot left for the fake glide pointer")
        machine.slots[address] = (f"fake_{address:x}",
                                  lambda e: (handler(e), nstack))
        return address

    def _cel(self, e):
        case = self.case
        rec = e.mu.reg_read(UC_X86_REG_EDI)
        e.w32(rec + 0x00, case["this"])
        e.w32(rec + 0x04, case["c04"])
        e.w32(rec + 0x08, case["c08"])
        e.w32(rec + 0x0C, case["c0c"])
        e.w32(rec + 0x10, case["c10"])
        self.log.append(("cel", e.mu.reg_read(UC_X86_REG_ESI)))
        return case["cel_ok"]

    def _size(self, e):
        case = self.case
        rec = e.mu.reg_read(UC_X86_REG_EDI)
        e.w32(rec + 0x14, case["c14"])
        e.w32(rec + 0x18, case["c18"])
        e.w32(rec + 0x1C, 0)
        e.w32(rec + 0x20, case["a"])
        e.w32(rec + 0x24, case["b"])
        e.w32(rec + 0x28, case["c"])
        e.w32(rec + 0x2C, case["d"])
        e.w32(rec + 0x30, 0)
        e.w32(rec + 0x34, case["idx"])
        self.log.append(("size", case["idx"]))
        return 0

    def _tex(self, e):
        self.log.append(("tex", e.arg(0), e.arg(1), e.arg(2)))
        return self.case["tex_ok"]

    def _mode(self, e):
        self.log.append(("mode", e.mu.reg_read(UC_X86_REG_ESI)))
        return 0

    def _dev1(self, e):
        self.log.append(("dev1", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def _dev2(self, e):
        self.log.append(("dev2", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def _glide1(self, e):
        self.log.append(("glide1", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def _glide2(self, e):
        self.log.append(("glide2", e.arg(0)))
        return 0

    def run(self, case):
        m = self.machine
        self.case = case
        self.log = []
        m.w32(SCREEN_W, case["w_screen"])
        m.w32(PANEL_RAW, case["bound_raw"])
        m.w32(PROJ_G1, case["g1"])
        m.w32(PROJ_G2, case["g2"])
        m.w32(self.test_struct + 0x00, case["test_value"])
        m.w32(self.test_struct + 0x04, case["test_flag"])
        m.mu.mem_write(VBUF, bytes([0xCC]) * VBUF_LEN)
        eax = m.call(FUNC, case["s1"], case["s2"], case["s3"], case["s4"],
                     case["s5"], ecx=case["this"], edx=case["x_base"],
                     limit=CALL_LIMIT)
        return {"eax": eax & M32, "log": tuple(self.log),
                "vbuf": bytes(m.read(VBUF, VBUF_LEN))}


def _differs(case, mutation):
    return model(case, None) != model(case, mutation)


def _bound_case():
    """A case where one corner's y lands on the bound: the real cull
    drops it (y < bound fails at equal), the inclusive mutation draws
    it. The search moves g2 in quarter-width steps so the projection's
    y offset sweeps its range; W = 0x1000 keeps x inside the window."""
    base = {"this": 0x12345678, "x_base": 0x1000, "s1": 0x2000,
            "s2": 0xAABBCCDD, "s3": 2, "s4": 0, "s5": 0x9000,
            "c04": 0, "c08": 0, "c0c": 0, "c10": 0, "c14": 0, "c18": 0,
            "a": 0x3F800000, "b": 0x3F000000, "c": 0x3F800000,
            "d": 0x3F800000, "idx": 0, "w_screen": 0x1000,
            "bound_raw": 400, "g1": 0x1000, "g2": 0x2000,
            "test_flag": 0, "test_value": 0, "tex_ok": 1, "cel_ok": True}
    for bound_raw in (400, 380, 500, 360, 600):
        for k in range(-6000, 6000):
            cand = dict(base, bound_raw=bound_raw,
                        g2=wrap(0x2000 - k * 2731))
            if _differs(cand, "cull_bound_inclusive"):
                return cand
    raise SystemExit("no bound-inclusive discriminating case found")


def fixed_cases():
    """The drawn quad, both shift directions, the culled quad, the cel
    failure, the tex stop, the perspective branch, the four window
    boundaries and the bound search."""
    def case(**over):
        base = {"this": 0x12345678, "x_base": 0x1000, "s1": 0x2000,
                "s2": 0xAABBCCDD, "s3": 2, "s4": 0, "s5": 0x9000,
                "c04": 0, "c08": 0, "c0c": 0, "c10": 0, "c14": 0,
                "c18": 0, "a": 0x3F800000, "b": 0x3F000000,
                "c": 0x3F800000, "d": 0x3F800000, "idx": 0,
                "w_screen": 400, "bound_raw": 394, "g1": 0x1000,
                "g2": 0x2000, "test_flag": 0, "test_value": 0,
                "tex_ok": 1, "cel_ok": True}
        base.update(over)
        return base

    return [
        case(),
        case(s4=2, w_screen=401),
        case(s4=1, w_screen=400),
        case(w_screen=0),
        case(cel_ok=False),
        case(tex_ok=0),
        case(test_flag=1, test_value=0x55, c14=1, c18=2),
        case(w_screen=1),
        case(w_screen=0x1000, bound_raw=94),
        case(w_screen=-5),
        case(bound_raw=64),
        case(c04=2, c08=1),
        case(s4=3),
        _bound_case(),
    ]


def random_case(rng):
    """Random cases: wide int32 fields, corners near and far from the
    window, both shift directions, the perspective branch and the stop
    paths."""
    def wide():
        return rng.randint(-(1 << 31), (1 << 31) - 1)

    def f32field():
        return (rng.randint(0x40, 0xA0) << 23) | rng.randrange(1 << 23)

    x_base = wide()
    s1 = wide()
    c0c = wide()
    c10 = wide()
    p = wrap(c0c << 11)
    q = wrap(c10 << 12)
    x0 = wrap(x_base + wrap(q + p))
    z0 = wrap(s1 + wrap(q - p))

    def near(base):
        return wrap(base + rng.randint(-0x400, 0x400))

    return {
        "this": rng.randrange(1, 1 << 32),
        "x_base": x_base,
        "s1": s1,
        "s2": wide(),
        "s3": rng.randint(0, 5),
        "s4": rng.choice([0, 1, 2, 2, 1, 0, 3, wide()]),
        "s5": wide(),
        "c04": wide(),
        "c08": wide(),
        "c0c": c0c,
        "c10": c10,
        "c14": wide(),
        "c18": wide(),
        "a": f32field(),
        "b": f32field(),
        "c": f32field(),
        "d": f32field(),
        "idx": rng.choice(range(-3, 4)),
        "w_screen": rng.choice([wide(), rng.randint(-0x200, 0x200)]),
        "bound_raw": rng.choice([wide(), rng.randint(0, 0x180)]),
        "g1": rng.choice([wide(), wide(), near(x0)]),
        "g2": rng.choice([wide(), wide(), near(z0)]),
        "test_flag": rng.choice([0, 1, 1, 1]),
        "test_value": rng.choice([wide(), 0]),
        "tex_ok": rng.choice([1, 1, 1, 0]),
        "cel_ok": rng.random() < 0.9,
    }


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "log":
        for index in range(max(len(got), len(want))):
            g = got[index] if index < len(got) else None
            w = want[index] if index < len(want) else None
            if g != w:
                return f"entry {index}: got={g} want={w}"
        return f"length got={len(got)} want={len(want)}"
    if key == "vbuf":
        for index in range(len(want)):
            if got[index] != want[index]:
                return (f"offset {index} (0x{index:08x}): "
                        f"got=0x{got[index]:02x} want=0x{want[index]:02x}")
        return f"length got={len(got)} want={len(want)}"
    return f"got=0x{got:x} want=0x{want:x}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; compare the run against the
    model key by key. Return a message on the first difference, else
    None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()