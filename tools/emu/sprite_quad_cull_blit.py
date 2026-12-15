# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6b6730 sprite quad cull-and-blit of game.exe 1.14d against a
model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python sprite_quad_cull_blit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006b6730

`FUN_006b6730` (1040 bytes, 0x6b6730..0x6b6b40) draws one sprite quad.
The cel load `FUN_006b5c80` fills a stack record with the cel handle,
its width and height, the two projection offsets and answers 0 when the
cel is missing, and the function then answers 0 at once. `FUN_006b5cf0`
(real) picks the square size 32, 128 or 256 from the width and the
height and writes the 0..1 s and t spans. The four corners come from
the projection `FUN_006b9860` on (X0 - s12, Z0), (X0, Y0),
(X0 + s11, Y0 - s11) and (X0 + s11 - s12, Z0 - s11), with
X0 = arg1 + (q4 << 12) + (p0c << 11), Y0 = arg1 + (q4 << 12) -
(p0c << 11), Z0 = Y0 - (size << 12), s11 = size << 11 and s12 =
size << 12. The fourth argument picks the quarter-width shift: 2 adds
q, 1 subtracts it, any other value leaves the corners; q is
(W + 3) >> 2 for a negative width W and W >> 2 otherwise, as a float32.

A corner draws when 0 <= x < f32(W) and 0 <= y < f32(bound), with
bound = DAT_007c913c - 0x2f; the window is half-open because Unicorn's
FCOMPP sets C3 on equal operands. The quad draws when a corner passes.

The draw asks `FUN_006b6680` for the blend mode and the alpha byte,
binds the texture `FUN_006b5d40(arg5, 0)` (a 0 answer stops), runs the
state helpers `FUN_006b1ea0`(1) and `FUN_006b2030`(1), builds the
vertex colour with the real `FUN_006b9780` from the colour argument and
the bound with its low byte replaced by the alpha, reading the table at
0x971740 (row = the colour's low byte), copies the four 32-byte
vertices into the ring buffer object at [0x970f3c] locked with
(obj, 0x21, &slot, 0), blits with the device vtable +0x88
(dev, 6, ringobj, offset, 4, 0x1c) and advances the offset at
[0x970f40] by 4, wrapping to 0 past 0x2b. A tex, lock or cull stop
leaves the ring untouched; the answer is 1, except 0 when the cel load
fails.

Callers: one reference. XrefsTo (2026-12-12):
`0074bfa8 -> 006b6730 [DATA]`, the vtable slot +0x80
(video-drivers.md).

Provenance: disassembled 2026-12-12 with Ghidra headless (`Disasm
0x6b6730 0x6b6b40`, `XrefsTo 0x6b6730`). The slices:

    006b6746  CALL 0x006b5c80          ; the cel fills the record
    006b674b  TEST EAX,EAX
    006b674d  JNZ 0x006b6758
    ...
    006b679d  MOV ECX,EBX
    006b679f  PUSH 0x0
    006b67a1  SUB ECX,EDI
    006b67a9  CALL 0x006b9860          ; the four projections
    ...
    006b6883  MOV EAX,dword ptr [EBP + 0x14]
    006b6886  SUB EAX,0x1              ; the arg4 shift dispatch
    006b68bf  MOV EAX,ECX              ; the add path, q = (W + 3) >> 2
    ...
    006b6938  FLDZ                     ; the cull window, 0.0 persistent
    006b6949  FCOM
    ...
    006b69ff  CALL EDX                 ; the ring lock (obj, 0x21, &slot, 0)
    ...
    006b6a55  CALL EAX                 ; the device blit
    ...
    006b6a5f  CMP EAX,0x2b             ; the offset wraps past 0x2b
"""

import argparse
import array
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_EDI,
                               UC_X86_REG_ESI)

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B6730
END = 0x6B6B40
NAME = "sprite_quad_cull_blit"
CALL_LIMIT = 200_000
M32 = 0xFFFFFFFF

CEL_LOAD = 0x6B5C80      # the cel lookup: fills the record, 0 on failure
PROJ = 0x6B9860          # the projection, ECX x and EDX y in, two out ptrs
MODE_ALPHA = 0x6B6680    # the blend mode in ESI, the alpha byte in AL
TEX_BIND = 0x6B5D40      # the texture bind, two stack args
STATE_1EA0 = 0x6B1EA0    # the device state caches, ECX the state word
STATE_2030 = 0x6B2030

SCREEN_W = 0x7C9138      # the screen width the shift and the cull read
PANEL_RAW = 0x7C913C     # the panel bound, minus 0x2f at use
RING_OBJ = 0x970F3C      # the ring buffer object pointer
RING_OFF = 0x970F40      # the ring slot offset, 0..0x28 step 4
DEVICE = 0x970E78        # the draw device pointer
PALETTE = 0x971740       # the 256 x 256 colour table
PAL_LEN = 0x10000
RING_LEN = 0x600         # 12 slots of 128 bytes

# The pattern the rig writes over the table; the model reads the same
# bytes. The row byte mixes in so a row change is observable.
PAL = bytes((((i * 131 + 7) ^ (i >> 8)) & 0xFF) for i in range(PAL_LEN))

STOCK = bytes.fromhex(
    "558bec81ecbc0000005356578dbd44ff"
    "ffff8bf18bdae835f5ffff85c075095f"
    "5e5b8be55dc214008d8544ffffffe88d"
    "f5ffff8b8d50ffffff8b8554ffffff8b"
    "bd5cffffff8bb558ffffffc1e10bc1e0"
    "0c8d140803da8b55082bc103d08d45f8"
    "508d4dfc51c1e70c8955082bd78bcb6a"
    "002bcfc1e60b8955f4e8b2300000db45"
    "fc8d55f8528b5508d99d74ffffffdb45"
    "f88d45fc506a00d99d78ffffff8bcbd9"
    "0590a66d00d99d7cffffffd9e8d95d80"
    "d98564ffffffd95d8cd9856cffffffd9"
    "5d90e869300000db45fc8d4df8518d55"
    "fcd95d9452db45f88b55086a002bd6d9"
    "5d988d0c1ed90590a66d00d95d9cd9e8"
    "d95da0d98564ffffffd95dacd98570ff"
    "ffffd95db0e826300000db45fc8d45f8"
    "50d95db4db45f8d95db8d90590a66d00"
    "d95dbcd9e8d95dc0d98568ffffffd95d"
    "ccd98570ffffffd95dd08b55f48d4dfc"
    "518bce2bcf6a002bd603cbe8e02f0000"
    "db45fc8b451483e8018b0d38917c00d9"
    "5dd4db45f8d95dd8d90590a66d00d95d"
    "dcd9e8d95de0d98568ffffffd95decd9"
    "856cffffffd95df0743f83e80175798b"
    "c19983e20303c2c1f802894508db4508"
    "d95d08d94508d9c0d88574ffffffd99d"
    "74ffffffd9c0d84594d95d94d9c0d845"
    "b4d95db4d845d4eb3c8bc19983e20303"
    "c2c1f802894508db4508d95d08d98574"
    "ffffffd94508d9c0deead9c9d99d74ff"
    "ffffd94594d8e1d95d94d945b4d8e1d9"
    "5db4d86dd4d95dd4d9ee8b153c917c00"
    "d98574ffffff83c2d1d8d1894d088955"
    "14dfe0f6c4010f8529010000db4508de"
    "d9dfe0f6c4410f851b010000d98578ff"
    "ffffd8d1dfe0f6c4010f8506010000db"
    "4514ded9dfe0f6c4410f85f8000000dd"
    "d88b7510e8e7fcffff8845148b45186a"
    "0050b8010000008d8d44ffffffe88ef3"
    "ffff85c00f8478010000b901000000e8"
    "dcb4ffffb901000000e862b6ffff8b4d"
    "148b550c518d8d74ffffffe8a02d0000"
    "8b45846a008945a48945c48945e4a13c"
    "0f97008b108b520c8d4d08516a2150ff"
    "d285c00f8529010000a1400f97008b7d"
    "08c1e00503f8897d08b9200000008db5"
    "74fffffff3a5a13c0f97008b088b5110"
    "50ffd28b15400f9700a1780e97008b08"
    "6a1c6a04528b153c0f9700526a06508b"
    "8188000000ffd0a1400f970083c00483"
    "f82ba3400f97000f8ec50000005f5ec7"
    "05400f970000000000b8010000005b8b"
    "e55dc21400ddd8d94594d8d1dfe0f6c4"
    "01752adb4508ded9dfe0f6c4417520d9"
    "4598d8d1dfe0f6c4017512db4514ded9"
    "dfe0f6c4410f84d4feffffeb02ddd8d9"
    "45b4d8d1dfe0f6c401752adb4508ded9"
    "dfe0f6c4417520d945b8d8d1dfe0f6c4"
    "017512db4514ded9dfe0f6c4410f849c"
    "feffffeb02ddd8d945d4d8d1dfe0f6c4"
    "01752bdb4508ded9dfe0f6c4417521d9"
    "45d8d8d1dfe0ddd9f6c4017513db4514"
    "ded9dfe0f6c4417509e963feffffddd9"
    "ddd85f5eb8010000005b8be55dc21400"
)
assert len(STOCK) == END - FUNC

# The vertex s and t pairs the record's 0..1 spans give, in vertex order.
ST = ((0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0))


def f32(v):
    """The value rounded to float32, the way FILD and FSTP round."""
    return array.array("f", [v])[0]


def f32bits(v):
    return int.from_bytes(struct.pack("<f", v), "little")


def wrap(v):
    return v & M32


def s32(v):
    """The signed reading of a 32-bit word, the way FILD loads it."""
    v = wrap(v)
    return v - (1 << 32) if v >= (1 << 31) else v


def pick_size(w, h):
    """FUN_006b5cf0's square buckets: signed compares on both sides."""
    if w <= 0x20 and h <= 0x20:
        return 0x20
    if w <= 0x80 and h <= 0x80:
        return 0x80
    return 0x100


def model(case, mutation=None):
    """The answer, the call log, the ring bytes and the new offset."""
    zeros = bytes(RING_LEN)
    log = [("cel", case["this"])]
    off0 = case["off0"]
    if not case["cel_ok"]:
        eax = 1 if mutation == "cel_fail_returns_1" else 0
        return {"eax": eax, "log": tuple(log), "ring": zeros, "off": off0}
    size = 0x100 if mutation == "size_always_0x100" else \
        pick_size(case["w"], case["h"])
    t1 = wrap(case["q4"] << 12)
    t2 = wrap(case["p0c"] << 11)
    x0 = wrap(case["a1"] + t1 + t2)
    y0 = wrap(case["a1"] + t1 - t2)
    z0 = wrap(y0 - wrap(size << 12))
    s11 = wrap(size << 11)
    s12 = wrap(size << 12)
    log += [("proj", wrap(x0 - s12), z0), ("proj", x0, y0),
            ("proj", wrap(x0 + s11), wrap(y0 - s11)),
            ("proj", wrap(x0 + s11 - s12), wrap(z0 - s11))]
    xs = [f32(px) for px, _ in case["proj"]]
    ys = [f32(py) for _, py in case["proj"]]
    width = s32(case["w_screen"])
    bound = s32(case["bound_raw"] - 0x2F)
    shift = case["a4"]
    if mutation == "shift_sign_swapped" and shift in (1, 2):
        shift = 3 - shift
    q = 0
    if shift in (1, 2):
        if mutation == "shift_ceil_for_positive":
            q = (width + 3) >> 2
        else:
            q = (width + (3 if width < 0 else 0)) >> 2
    if shift == 2:
        xs = [f32(x + f32(q)) for x in xs]
        if mutation == "y_shifted":
            ys = [f32(y + f32(q)) for y in ys]
    elif shift == 1:
        xs = [f32(x - f32(q)) for x in xs]
        if mutation == "y_shifted":
            ys = [f32(y - f32(q)) for y in ys]
    wf = f32(width)
    bf = f32(bound)
    drawn = False
    for i in range(4):
        x = xs[i]
        y = ys[i]
        if mutation == "cull_bottom_inclusive":
            low_x = x > 0
        else:
            low_x = x >= 0
        if mutation == "cull_right_inclusive":
            high_x = x <= wf
        else:
            high_x = x < wf
        if mutation == "cull_y_low_inclusive":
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
    if not drawn:
        return {"eax": 1, "log": tuple(log), "ring": zeros, "off": off0}
    log += [("mode", case["a3"]), ("tex", wrap(case["a5"]), 0)]
    if case["tex"] == 0 and mutation != "tex_zero_draws":
        return {"eax": 1, "log": tuple(log), "ring": zeros, "off": off0}
    log += [("dev1", 1), ("dev2", 1)]
    colour = case["a2"]
    alpha = 0 if mutation == "colour_alpha_zero" else case["alpha"]
    row = 0 if mutation == "colour_row_from_zero" else colour & 0xFF
    pal1 = PAL[row * 0x100 + ((colour >> 8) & 0xFF)]
    pal2 = PAL[row * 0x100 + ((colour >> 16) & 0xFF)]
    pal3 = PAL[row * 0x100 + ((colour >> 24) & 0xFF)]
    dword = ((alpha & 0xFF) << 24) | (pal1 << 16) | (pal2 << 8) | pal3
    pad = 0xFFFFFFFF if mutation == "pad_nonzero" else 0
    quad = bytearray()
    for i in range(4):
        quad += struct.pack("<8I", f32bits(xs[i]), f32bits(ys[i]),
                            0x3F000000, 0x3F800000, dword, pad,
                            f32bits(ST[i][0]), f32bits(ST[i][1]))
    ring = bytearray(zeros)
    ring[off0 * 0x20:off0 * 0x20 + 0x80] = quad
    log += [("lock", True, 0x21, 0)]
    if case["lock_fail"]:
        if mutation == "lock_fail_draws":
            log += [("unlock", True), ("blit", True, True, 6, off0, 4, 0x1C)]
            return {"eax": 1, "log": tuple(log), "ring": bytes(ring),
                    "off": wrap(off0 + 4)}
        return {"eax": 1, "log": tuple(log), "ring": zeros, "off": off0}
    log += [("unlock", True), ("blit", True, True, 6, off0, 4, 0x1C)]
    new_off = off0 + 4
    if mutation == "offset_no_wrap":
        return {"eax": 1, "log": tuple(log), "ring": bytes(ring),
                "off": new_off}
    if new_off > 0x2B:
        new_off = 0
    return {"eax": 1, "log": tuple(log), "ring": bytes(ring), "off": new_off}


MUTATIONS = (
    "cull_right_inclusive",
    "cull_bottom_inclusive",
    "cull_y_low_inclusive",
    "cull_bound_inclusive",
    "shift_sign_swapped",
    "shift_ceil_for_positive",
    "y_shifted",
    "colour_alpha_zero",
    "colour_row_from_zero",
    "pad_nonzero",
    "tex_zero_draws",
    "lock_fail_draws",
    "offset_no_wrap",
    "cel_fail_returns_1",
    "size_always_0x100",
)


class Rig:
    """One emulator for many runs: the hooks and the fake ring and device
    are set once; the globals, the ring bytes and the call log are reset
    per run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        if bytes(m.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"body bytes the oracle rebuilds")
        self.log = []
        self.case = None
        self.proj_index = 0
        self.ring_obj = m.alloc(16)
        self.ring_vt = m.alloc(0x18)      # slots at +0xC (lock) and +0x10 (unlock)
        self.ring_buf = m.alloc(RING_LEN)
        self.dev_obj = m.alloc(16)
        self.dev_vt = m.alloc(0x90)       # slot at +0x88 (blit)
        lock = self._slot(self._lock, 4)
        unlock = self._slot(self._unlock, 1)
        blit = self._slot(self._blit, 6)
        m.w32(self.ring_obj, self.ring_vt)
        m.w32(self.ring_vt + 0xC, lock)
        m.w32(self.ring_vt + 0x10, unlock)
        m.w32(self.dev_obj, self.dev_vt)
        m.w32(self.dev_vt + 0x88, blit)
        m.w32(RING_OBJ, self.ring_obj)
        m.w32(DEVICE, self.dev_obj)
        m.mu.mem_write(PALETTE, PAL)
        m.hook(CEL_LOAD, self._cel, 0)
        m.hook(PROJ, self._proj, 3)
        m.hook(MODE_ALPHA, self._mode, 0)
        m.hook(TEX_BIND, self._tex, 2)
        m.hook(STATE_1EA0, self._dev1, 0)
        m.hook(STATE_2030, self._dev2, 0)

    def _slot(self, handler, nstack):
        """A callable code address inside the stub area, for the fake
        vtables."""
        machine = self.machine
        address = emu.STUB + 16 * (len(machine.slots) + 1)
        if address >= emu.RET_MAGIC:
            raise SystemExit("no stub slot left for the fake vtable")
        machine.slots[address] = (f"fake_{address:x}",
                                  lambda e: (handler(e), nstack))
        return address

    def _cel(self, e):
        case = self.case
        rec = e.mu.reg_read(UC_X86_REG_EDI)
        e.w32(rec + 0x00, case["this"])
        e.w32(rec + 0x04, case["w"])
        e.w32(rec + 0x08, case["h"])
        e.w32(rec + 0x0C, case["p0c"])
        e.w32(rec + 0x10, case["q4"])
        self.log.append(("cel", e.mu.reg_read(UC_X86_REG_ECX)))
        return case["cel_ok"]

    def _proj(self, e):
        px, py = self.case["proj"][self.proj_index]
        self.proj_index += 1
        self.log.append(("proj", e.mu.reg_read(UC_X86_REG_ECX),
                         e.mu.reg_read(UC_X86_REG_EDX)))
        e.w32(e.arg(1), px)
        e.w32(e.arg(2), py)
        return 0

    def _mode(self, e):
        self.log.append(("mode", e.mu.reg_read(UC_X86_REG_ESI)))
        return self.case["alpha"]

    def _tex(self, e):
        self.log.append(("tex", e.arg(0), e.arg(1)))
        return self.case["tex"]

    def _dev1(self, e):
        self.log.append(("dev1", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def _dev2(self, e):
        self.log.append(("dev2", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def _lock(self, e):
        self.log.append(("lock", e.arg(0) == self.ring_obj, e.arg(1), e.arg(3)))
        if self.case["lock_fail"]:
            return 1
        e.w32(e.arg(2), self.ring_buf)
        return 0

    def _unlock(self, e):
        self.log.append(("unlock", e.arg(0) == self.ring_obj))
        return 0

    def _blit(self, e):
        self.log.append(("blit", e.arg(0) == self.dev_obj,
                         e.arg(2) == self.ring_obj, e.arg(1), e.arg(3),
                         e.arg(4), e.arg(5)))
        return 0

    def run(self, case):
        m = self.machine
        self.case = case
        self.log = []
        self.proj_index = 0
        m.w32(SCREEN_W, case["w_screen"])
        m.w32(PANEL_RAW, case["bound_raw"])
        m.w32(RING_OFF, case["off0"])
        m.mu.mem_write(self.ring_buf, bytes(RING_LEN))
        eax = m.call(FUNC, case["a1"], case["a2"], case["a3"], case["a4"],
                     case["a5"], ecx=case["this"], edx=case["a1"],
                     limit=CALL_LIMIT)
        return {"eax": eax & M32, "log": tuple(self.log),
                "ring": bytes(m.read(self.ring_buf, RING_LEN)),
                "off": m.r32(RING_OFF)}


def fixed_cases():
    """The drawn quad with the add shift, the culled quad, the cel
    failure, both shift directions, the four window boundaries, the tex
    and the lock stops, the offset wrap and the three size buckets."""
    def case(**over):
        base = {"this": 0x12345678, "w": 0x30, "h": 0x30, "p0c": 0, "q4": 0,
                "a1": 0x1000, "a2": 0xAABBCCDD, "a3": 2, "a4": 0,
                "a5": 0x9000, "w_screen": 400, "bound_raw": 0x2F + 300,
                "off0": 4, "proj": ((10, 20), (30, 40), (50, 60), (70, 80)),
                "alpha": 0x80, "tex": 1, "lock_fail": False, "cel_ok": True}
        base.update(over)
        return base

    return [
        case(a4=2, w_screen=401),
        case(proj=((500, 20), (500, 40), (500, 60), (500, 80))),
        case(cel_ok=False),
        case(a4=1, proj=((150, 20), (170, 40), (190, 60), (210, 80))),
        case(a4=1, proj=((10, 20), (30, 40), (50, 60), (70, 80))),
        case(proj=((400, 20), (400, 40), (400, 60), (400, 80))),
        case(proj=((0, 20), (0, 40), (0, 60), (0, 80))),
        case(proj=((100, 300), (100, 300), (100, 300), (100, 300))),
        case(proj=((100, 0), (100, 0), (100, 0), (100, 0))),
        case(tex=0),
        case(lock_fail=True),
        case(off0=0x28),
        case(w=0x20, h=0x20, a4=2, w_screen=401),
        case(w=0x100, h=0x100),
    ]


def random_case(rng):
    """Random cases: wide int32 fields, corners near and far from the
    window, the three size buckets and the stop paths."""
    def wide():
        return rng.randint(-(1 << 31), (1 << 31) - 1)

    def corner():
        if rng.random() < 0.2:
            return (wide(), wide())
        return (rng.randint(-0x400, 0x400), rng.randint(-0x400, 0x400))

    return {
        "this": rng.randrange(1, 1 << 32),
        "w": rng.randint(-0x100, 0x100),
        "h": rng.randint(-0x100, 0x100),
        "p0c": wide(),
        "q4": wide(),
        "a1": wide(),
        "a2": wide(),
        "a3": rng.randint(0, 5),
        "a4": rng.choice([0, 1, 2, 2, 1, 0, 3, wide()]),
        "a5": wide(),
        "w_screen": rng.choice([wide(), rng.randint(-0x200, 0x200)]),
        "bound_raw": wide(),
        "off0": rng.randrange(0, 0x2C, 4),
        "proj": tuple(corner() for _ in range(4)),
        "alpha": rng.randrange(0, 256),
        "tex": rng.choice([1, 1, 1, 0]),
        "lock_fail": rng.random() < 0.15,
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
    if key == "ring":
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
