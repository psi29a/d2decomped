# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x50d6a0 Glide floor-tile upload of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python glide_floor_tile.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0050d6a0

`FUN_0050d6a0` (1141 bytes, 0x50d6a0..0x50db15) uploads one floor or roof
tile into the Glide vertex buffer. thiscall: ECX the driver, EDX a 6x6
grid of 12-byte points (four colour index bytes, then x and y as int32,
432 bytes); seven stack words at [EBP+8]..[EBP+0x20]; RET 0x1c. The flow:

- `CALL 0x50fad0` (the bind, ECX the driver): a 0 answer returns at once
  with EAX 0.
- The states: `CALL 0x5094b0` with ECX 1 (combine); the fifth stack word's
  low byte — 0xff takes `CALL 0x509500` with ECX 1 (blend), otherwise ECX
  4 and then `grConstantColorValue` of that byte through `[0x87efa0]`;
  then `CALL 0x5095d0` with ECX 2 when the seventh word is nonzero, else
  1 (filter).
- `[[0x7c9148]+8]` nonzero takes the corner path: the grid points 0, 5,
  35 and 30 go into the buffer at the slots of those points — for point
  j the colour at 0x880680 + 0x1c*j, x at 0x880678 + 0x1c*j, y at
  0x88067c + 0x1c*j — each colour 0xff000000 | T[b0*256+b1] << 16 |
  T[b0*256+b2] << 8 | T[b0*256+b3] with T the byte table at `[0x880b5c]`,
  x and y converted to float with FILD/FSTP; then one
  `grDrawVertexArray(5, 4, 0x72f670)` through `[0x87eb18]`.
- Otherwise the 36 points go in, four passes of nine (the pass counter
  written over the fifth stack word slot), the same slots — the ninth
  vertex of a pass defers its x and y to the loop tail — and then five
  `grDrawVertexArray(4, 0xc, 0x880a68 + 0x30*k)` for k 0..4.
- The return is the last `grDrawVertexArray` answer, 0 on the early exit.

Callers: no call site. XrefsTo (2026-12-12) shows one data reference, the
vtable word at 0x72f1f4: slot +0x7c of the Glide driver vtable at
0x72f178 (video-drivers.md).

Provenance: disassembled 2026-12-12 with Ghidra headless (`Disasm
0x50d6a0 0x50db15`, `XrefsTo 0x50d6a0`). The slices:

    0050d6a0  PUSH EBP
    0050d6a1  MOV EBP,ESP
    0050d6a3  PUSH ESI
    0050d6a4  MOV ESI,EDX
    0050d6a6  CALL 0x0050fad0
    0050d6ab  TEST EAX,EAX
    0050d6ad  JZ 0x0050db10
    ...
    0050d6b4  MOV ECX,0x1
    0050d6b9  CALL 0x005094b0
    0050d6be  MOV BL,byte ptr [EBP + 0x18]
    0050d6c1  CMP BL,0xff
    0050d6c4  JNZ 0x0050d6d2
    0050d6c6  MOV ECX,0x1
    0050d6cb  CALL 0x00509500
    ...
    0050d6d2  MOV ECX,0x4
    0050d6d7  CALL 0x00509500
    0050d6dc  MOVZX EAX,BL
    0050d6df  PUSH EAX
    0050d6e0  CALL dword ptr [0x0087efa0]
    ...
    0050d6e6  CMP dword ptr [EBP + 0x20],0x0
    0050d6ea  MOV ECX,0x2
    0050d6ef  JNZ 0x0050d6f6
    0050d6f1  MOV ECX,0x1
    0050d6f6  CALL 0x005095d0
    0050d6fb  MOV ECX,dword ptr [0x007c9148]
    0050d701  CMP dword ptr [ECX + 0x8],0x0
    0050d705  PUSH EDI
    0050d706  JZ 0x0050d86f
    0050d70c  MOVZX EAX,byte ptr [ESI]            (corner path, point 0)
    ...
    0050d742  MOV dword ptr [0x00880680],EDX
    0050d748  PUSH 0x72f670
    0050d750  PUSH 0x4
    0050d752  PUSH 0x5
    0050d754  FSTP float ptr [0x00880678]
    ...
    0050d862  CALL dword ptr [0x0087eb18]
    0050d86c  RET 0x1c
    0050d86f  MOV EDX,dword ptr [0x00880b5c]      (36-point path)
    0050d875  MOV ECX,0x88067c
    0050d87a  LEA EAX,[ESI + 0x2]
    0050d87d  MOV dword ptr [EBP + 0x18],0x4
    ...
    0050d8b4  MOV dword ptr [ECX + 0x4],EDI
    0050d8b7  FILD dword ptr [EAX + 0x2]
    0050d8ba  FSTP float ptr [ECX + -0x4]
    ...
    0050dace  MOV dword ptr [ECX + 0xe4],EDI
    0050dad4  ADD EAX,0x6c
    0050dad7  FILD dword ptr [EAX + -0xa]
    0050dada  ADD ECX,0xfc
    0050dae0  SUB dword ptr [EBP + 0x18],0x1
    0050dae4  FSTP float ptr [ECX + -0x20]
    0050dae7  FILD dword ptr [EAX + -0x6]
    0050daea  FSTP float ptr [ECX + -0x1c]
    0050daed  JNZ 0x0050d884
    0050daf3  MOV ESI,0x880a68
    0050daf8  PUSH ESI
    0050daf9  PUSH 0xc
    0050dafb  PUSH 0x4
    0050dafd  CALL dword ptr [0x0087eb18]
    0050db03  ADD ESI,0x30
    0050db06  CMP ESI,0x880b58
    0050db0c  JL 0x0050daf8
    0050db12  RET 0x1c

"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x50D6A0
END = 0x50DB15
NAME = "glide_floor_tile"
CALL_LIMIT = 200_000
M32 = 0xFFFFFFFF

BIND = 0x50FAD0          # the tile bind, ECX the driver, a 0 answer ends it
COMBINE = 0x5094B0       # the tex-combine state, ECX 1
BLEND = 0x509500         # the blend state, ECX 1 or 4
FILTER = 0x5095D0        # the filter state, ECX 1 or 2
G_PATHOBJ = 0x7C9148     # the start record pointer, its +8 the corner flag
G_TABLE = 0x880B5C       # the colour table pointer
G_DRAW = 0x87EB18        # grDrawVertexArray
G_COLOUR = 0x87EFA0      # grConstantColorValue

WIN_BASE = 0x880678      # the vertex buffer window the function writes
WIN_LEN = 0x3E8          # up to 0x880a60, past the last slot write
SLOT_X = 0x880678        # point j: x at +0x1c*j, y at +4, colour at +8
SLOT_STRIDE = 0x1C
FAN_PTR = 0x72F670       # the corner fan's vertex array
STRIP_BASE = 0x880A68    # the first strip of the 36-point path
STRIP_STEP = 0x30
STRIP_END = 0x880B58     # the strip loop bound (exclusive)

WIN_SENT = bytes(((i * 131 + 7) & 0xFF) for i in range(WIN_LEN))
TABLE = bytes(((i * 0x1F + (i >> 8) + 0x37) & 0xFF) for i in range(0x10000))

STOCK = bytes.fromhex(
    "558bec568bf2e82524000085c00f845d04000053b901000000e8f2bdffff8a5d"
    "1880fbff750cb901000000e830beffffeb14b904000000e824beffff0fb6c350"
    "ff15a0ef8700837d2000b9020000007505b901000000e8d5beffff8b0d48917c"
    "0083790800570f84630100000fb6060fb656010fb67e028b0d5c0b8800c1e008"
    "03c10fb614020fb63c0781ca00ffffffc1e2080bd70fb67e030fb60407c1e208"
    "0bd08915800688006870f67200db46046a046a05d91d78068800db4608d91d7c"
    "0688000fb6463c0fb6563d0fb67e3ec1e00803c10fb614020fb63c0781ca00ff"
    "ffffc1e2080bd70fb67e3f0fb60407c1e2080bd089150c078800db4640d91d04"
    "078800db4644d91d080788000fb686a40100000fb696a50100000fb6bea60100"
    "00c1e00803c10fb614020fb63c0781ca00ffffffc1e2080bd70fb6bea7010000"
    "0fb60407c1e2080bd08915540a8800db86a8010000d91d4c0a8800db86ac0100"
    "00d91d500a88000fb68668010000c1e00803c10fb68e690100000fb614010fb6"
    "8e6a0100000fb60c0181ca00ffffffc1e2080bd10fb68e6b0100000fb60401c1"
    "e2080bd08915c8098800db866c010000d91dc0098800db8670010000d91dc409"
    "8800ff1518eb87005f5b5e5dc21c008b155c0b8800b97c0688008d4602c74518"
    "040000000fb670fe0fb678ff0fb618c1e60803f20fb63c370fb61c3381cf00ff"
    "ffffc1e7080bfb0fb658010fb63433c1e7080bfe897904db4002d959fcdb4006"
    "d9190fb6700a0fb6780b0fb6580cc1e60803f20fb63c370fb61c3381cf00ffff"
    "ffc1e7080bfb0fb6580d0fb63433c1e7080bfe897920db400ed95918db4012d9"
    "591c0fb670160fb678170fb65818c1e60803f20fb63c370fb61c3381cf00ffff"
    "ffc1e7080bfb0fb658190fb63433c1e7080bfe89793cdb401ad95934db401ed9"
    "59380fb670220fb678230fb65824c1e60803f20fb63c370fb61c3381cf00ffff"
    "ffc1e7080bfb0fb658250fb63433c1e7080bfe897958db4026d95950db402ad9"
    "59540fb6702e0fb6782fc1e60803f20fb63c370fb658300fb61c3381cf00ffff"
    "ffc1e7080bfb0fb658310fb63433c1e7080bfe897974db4032d9596cdb4036d9"
    "59700fb6703a0fb6783b0fb6583cc1e60803f20fb63c370fb61c3381cf00ffff"
    "ffc1e7080bfb0fb6583d0fb63433c1e7080bfe89b990000000db403ed9998800"
    "0000db4042d9998c0000000fb670460fb678470fb65848c1e60803f20fb63c37"
    "0fb61c3381cf00ffffffc1e7080bfb0fb658490fb63433c1e7080bfe89b9ac00"
    "0000db404ad999a4000000db404ed999a80000000fb670520fb678530fb65854"
    "c1e60803f20fb63c370fb61c3381cf00ffffffc1e7080bfb0fb658550fb63433"
    "c1e7080bfe89b9c8000000db4056d999c0000000db405ad999c40000000fb670"
    "5e0fb6785f0fb65860c1e60803f20fb63c370fb61c3381cf00ffffffc1e7080b"
    "fb0fb658610fb63433c1e7080bfe89b9e400000083c06cdb40f681c1fc000000"
    "836d1801d959e0db40fad959e40f8591fdffffbe680a8800566a0c6a04ff1518"
    "eb870083c63081fe580b88007cea5f5b5e5dc21c00"
)
assert len(STOCK) == END - FUNC


def _point(grid, j):
    """Point j of the grid: the four colour index bytes, then x and y."""
    base = 12 * j
    x = int.from_bytes(grid[base + 4:base + 8], "little", signed=True)
    y = int.from_bytes(grid[base + 8:base + 12], "little", signed=True)
    return grid[base], grid[base + 1], grid[base + 2], grid[base + 3], x, y


def _colour(table, b0, b1, b2, b3, mutation):
    row = b0 << (7 if mutation == "colour_row_7" else 8)
    i1, i2, i3 = row + b1, row + b2, row + b3
    if mutation == "colour_channel_swap":
        i1, i2 = i2, i1
    if mutation == "colour_no_alpha":
        return table[i1] << 16 | table[i2] << 8 | table[i3]
    return 0xFF000000 | table[i1] << 16 | table[i2] << 8 | table[i3]


def model(case, mutation=None):
    """The upload the disassembly spells out: the state log, the vertex
    buffer window and the two stack-observable answers."""
    grid = case["grid"]
    log = [("bind", 1 if mutation == "bind_log_state" else 0)]
    if case["bind_ret"] == 0 and mutation != "bind_ignored":
        return {"eax": 0, "log": tuple(log), "out": WIN_SENT,
                "s5_slot": case["s5"]}
    log.append(("combine", 2 if mutation == "combine_state_2" else 1))
    alpha = case["s5"] & 0xFF
    if mutation == "alpha_branch_flip":
        plain = alpha != 0xFF
    elif mutation == "alpha_full_word":
        plain = case["s5"] == 0xFF
    else:
        plain = alpha == 0xFF
    if plain:
        log.append(("blend", 1))
    else:
        log.append(("blend", 4))
        if mutation == "alpha_word":
            log.append(("color", case["s5"] & 0xFFFF))
        elif mutation == "alpha_value_off":
            log.append(("color", (alpha + 1) & 0xFF))
        else:
            log.append(("color", alpha))
    if mutation == "filter_zero":
        log.append(("filter", 1))
    elif mutation == "filter_flip":
        log.append(("filter", 1 if case["s7"] else 2))
    else:
        log.append(("filter", 2 if case["s7"] else 1))
    out = bytearray(WIN_SENT)

    def put(j, slot=None, stride=SLOT_STRIDE, swap_xy=False, raw_xy=False):
        b0, b1, b2, b3, x, y = _point(grid, j)
        colour = _colour(TABLE, b0, b1, b2, b3, mutation)
        if swap_xy:
            x, y = y, x
        if raw_xy:
            xb = (x & M32).to_bytes(4, "little")
            yb = (y & M32).to_bytes(4, "little")
        else:
            xb = struct.pack("<f", x)
            yb = struct.pack("<f", y)
        off = stride * (j if slot is None else slot)
        out[off:off + 4] = xb
        out[off + 4:off + 8] = yb
        out[off + 8:off + 12] = colour.to_bytes(4, "little")

    if case["selector"]:
        for j in (0, 5, 35, 30):
            if mutation == "corner_missing_30" and j == 30:
                continue
            slot = {5: 35, 35: 5}.get(j, j) if mutation == "corner_slot_swap" else None
            put(j, slot=slot)
        count = 4 if mutation == "corner_fan_count" else 5
        ptr = FAN_PTR + 4 if mutation == "corner_ptr_off" else FAN_PTR
        log.append(("draw", count, 4, ptr))
        s5_slot = case["s5"]
    else:
        count = 27 if mutation == "pass_count_3" else 36
        stride = 0x18 if mutation == "vertex_stride" else SLOT_STRIDE
        for j in range(count):
            put(j, stride=stride, swap_xy=(mutation == "x_y_swap"),
                raw_xy=(mutation == "int_to_int"))
        base = SLOT_X if mutation == "strip_start" else STRIP_BASE
        step = 0x2C if mutation == "strip_stride" else STRIP_STEP
        strips = 4 if mutation == "strip_count_4" else 6 if mutation == "strip_count_6" else 5
        for k in range(strips):
            log.append(("draw", 4, 0xC, base + step * k))
        if mutation == "s5_no_overwrite":
            s5_slot = case["s5"]
        elif mutation == "s5_overwrite_5":
            s5_slot = 5
        else:
            s5_slot = 0
    return {"eax": case["draw_ret"], "log": tuple(log), "out": bytes(out),
            "s5_slot": s5_slot}


MUTATIONS = (
    "bind_ignored",
    "bind_log_state",
    "combine_state_2",
    "alpha_branch_flip",
    "alpha_full_word",
    "alpha_value_off",
    "alpha_word",
    "filter_flip",
    "filter_zero",
    "corner_slot_swap",
    "corner_missing_30",
    "corner_fan_count",
    "corner_ptr_off",
    "colour_channel_swap",
    "colour_no_alpha",
    "colour_row_7",
    "pass_count_3",
    "vertex_stride",
    "x_y_swap",
    "int_to_int",
    "strip_start",
    "strip_stride",
    "strip_count_4",
    "strip_count_6",
    "s5_no_overwrite",
    "s5_overwrite_5",
)


class Rig:
    """One emulator for many runs: the driver, the start record, the table
    and the sink addresses are set once; the log, the selector, the bind
    answer and the window are reset per run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        if bytes(self.machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"body bytes the oracle rebuilds")
        m = self.machine
        self.driver = m.alloc(0x20)
        self.pathobj = m.alloc(0x20)
        m.w32(G_PATHOBJ, self.pathobj)
        self.table = m.alloc(len(TABLE))
        m.mu.mem_write(self.table, TABLE)
        m.w32(G_TABLE, self.table)
        self.log = []
        self.bind_ret = 0
        self.draw_ret = 0
        m.hook(BIND, self._bind, 0)
        m.hook(COMBINE, self._combine, 0)
        m.hook(BLEND, self._blend, 0)
        m.hook(FILTER, self._filter, 0)
        draw_sink = m.alloc(16)
        colour_sink = m.alloc(16)
        m.w32(G_DRAW, draw_sink)
        m.w32(G_COLOUR, colour_sink)
        m.hook(draw_sink, self._draw, 3)
        m.hook(colour_sink, self._colour, 1)
        m.mu.mem_write(WIN_BASE, WIN_SENT)

    def _bind(self, e):
        self.log.append(("bind", e.mu.reg_read(UC_X86_REG_ECX) - self.driver))
        return self.bind_ret

    def _combine(self, e):
        self.log.append(("combine", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def _blend(self, e):
        self.log.append(("blend", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def _filter(self, e):
        self.log.append(("filter", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def _draw(self, e):
        self.log.append(("draw", e.arg(0), e.arg(1), e.arg(2)))
        return self.draw_ret

    def _colour(self, e):
        self.log.append(("color", e.arg(0)))
        return 0

    def run(self, case):
        m = self.machine
        self.log = []
        self.bind_ret = case["bind_ret"]
        self.draw_ret = case["draw_ret"]
        m.w32(self.pathobj + 8, case["selector"])
        m.mu.mem_write(WIN_BASE, WIN_SENT)
        grid = m.put(case["grid"])
        eax = m.call(FUNC, 0, 0, 0, 0, case["s5"], 0, case["s7"],
                     ecx=self.driver, edx=grid, limit=CALL_LIMIT)
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        return {"eax": eax & M32, "log": tuple(self.log),
                "out": bytes(m.read(WIN_BASE, WIN_LEN)),
                "s5_slot": m.r32(esp - 0xC)}


def _ramp_grid():
    """36 points with distinct index bytes and small signed coordinates."""
    grid = bytearray()
    for j in range(36):
        grid += bytes(((j * 3 + 1) & 0xFF, (j * 5 + 2) & 0xFF,
                       (j * 7 + 3) & 0xFF, (j * 11 + 4) & 0xFF))
        grid += ((j * 0x400 - 0x3000) & M32).to_bytes(4, "little")
        grid += ((-0x800 - j * 0x900) & M32).to_bytes(4, "little")
    return bytes(grid)


_EDGE = (0x7FFFFFFF, -0x80000000, 16777216, 16777217, 16777219,
         -16777217, 8388609, 1, -1, 0, 12345678, -12345678)


def _edge_grid():
    """36 points whose coordinates cross the float32 rounding range."""
    grid = bytearray()
    for j in range(36):
        grid += bytes(((j * 17 + 5) & 0xFF, (j * 19 + 7) & 0xFF,
                       (j * 23 + 9) & 0xFF, (j * 29 + 11) & 0xFF))
        grid += (_EDGE[j % 12] & M32).to_bytes(4, "little")
        grid += (_EDGE[(j * 5 + 3) % 12] & M32).to_bytes(4, "little")
    return bytes(grid)


def fixed_cases():
    """The two draw shapes, the blend and filter branches, the early
    exit, the low-byte blend test inside a larger word, edge coordinates
    and high bits in the fifth word."""
    ramp = _ramp_grid()
    edge = _edge_grid()
    return [
        {"bind_ret": 1, "selector": 0, "s5": 0x44, "s7": 1,
         "grid": ramp, "draw_ret": 0x77},
        {"bind_ret": 1, "selector": 1, "s5": 0x33, "s7": 0,
         "grid": ramp, "draw_ret": 0x55},
        {"bind_ret": 1, "selector": 0, "s5": 0x000000FF, "s7": 1,
         "grid": ramp, "draw_ret": 0x66},
        {"bind_ret": 1, "selector": 0, "s5": 0x9C, "s7": 0,
         "grid": ramp, "draw_ret": 0x66},
        {"bind_ret": 0, "selector": 1, "s5": 0x21, "s7": 1,
         "grid": ramp, "draw_ret": 0x77},
        {"bind_ret": 1, "selector": 1, "s5": 0x112233FF, "s7": 0,
         "grid": ramp, "draw_ret": 0x55},
        {"bind_ret": 1, "selector": 0, "s5": 0x0F, "s7": 0,
         "grid": edge, "draw_ret": 0x11},
        {"bind_ret": 1, "selector": 0, "s5": 0x11223344, "s7": 1,
         "grid": ramp, "draw_ret": 0x2A},
    ]


def random_case(rng):
    """A random grid, state words, selector and answers."""
    grid = bytearray()
    for _ in range(36):
        grid += rng.randbytes(4)
        grid += rng.getrandbits(32).to_bytes(4, "little")
        grid += rng.getrandbits(32).to_bytes(4, "little")
    bind_ret = 0 if rng.randrange(8) == 0 else rng.randrange(1, 1 << 32)
    return {
        "bind_ret": bind_ret,
        "selector": rng.randrange(2),
        "s5": rng.randrange(1 << 32),
        "s7": rng.randrange(1 << 32),
        "grid": bytes(grid),
        "draw_ret": rng.randrange(1 << 32),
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
    if key == "out":
        for index in range(len(want)):
            if got[index] != want[index]:
                return (f"offset {index} (0x{WIN_BASE + index:08x}): "
                        f"got=0x{got[index]:02x} want=0x{want[index]:02x}")
        return f"length got={len(got)} want={len(want)}"
    return f"got=0x{got:x} want=0x{want:x}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; compare the run against the
    model key by key. Return a message on the first difference, else None."""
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