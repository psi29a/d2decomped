# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006b83a0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python tile_shadow_perspective_blit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 006b83a0

`FUN_006b83a0` (841 bytes, 0x6b83a0..0x6b86f0) walks a device tile list and, for
each tile that passes four corner gates, projects a Q16 walk into a vertex buffer
and submits one draw through the method table. lighting.md lists it beside
`FUN_004f6bb0`; its single caller is `FUN_006b86f0`.

Calling shape (`RET 0x10`, prologue saves EBX/ESI/EDI): EDX = base x of the view,
ECX = tile device struct ([+0x50] count, [+0x54] tile table), stack a1..a4 pushed
right to left: a1 = y_raw (shifted << 13 into world space by the callee's loop),
a2 = light row byte, a3 = alpha byte, a4 = view side. The return is 1 when at
least one tile was drawn, else 0.

Per outer iteration ([t-8] += 0x14):

- once before the loop FUN_006b7fd0 runs with ECX on a 16-byte frame rect and the
  perspective slot pushed as 1; for side in {1,2} it shrinks the rect right edge by
  q = (width + width%4) >> 2 and stores that q through the margin pointer at
  [t-0x18] — negated on side 1, positive on side 2 — while other sides leave the
  prologue's zero. The left field is copied to float form at [t-0x24] for gate A.
- four projections via FUN_006b9860 (tile x/y plus Q16 corner offsets derived from
  tile x + 0x60 and tile y, integer math wrapped mod 2^32), stored as float pairs
  at 0x971450/54 (A), 0x9715d0/d4 (B), 0x971610/14 (C) and 0x971490/94 (D). Each
  call's y input rides the frame dword that held the side input at entry; the
  projection overwrites it with out_y, which is then read back for the store.
- a gate maze on the x87 stack picks draw vs skip. The comparisons are not clean:
  FCOMP ST2 in block A compares against a slot reached through an unbalanced pop
  chain, and blocks B..D reuse whatever residue the earlier blocks left. The
  model therefore runs a literal x87 emulator with QEMU/unicorn 2.1.4 semantics —
  fcom_ccval relation flags (less->C0, equal->C3, unordered->C0|C2|C3), TOP riding
  in bits 11-13 of FNSTSW AX, pops without an underflow check, FCOMP ST(i) popping
  once and the dd D9 form discarding without popping — and carries that state from
  tile to tile within a run.
- a drawn tile takes the bounds fast path (FUN_006bba00 down to one indexed method
  call on the pool record) then projects fifteen vertices: the slot pointer runs
  from 0x971450 in 32-byte steps while EDI/EBX walk the world by +- 0x8000 per
  vertex, each group of three starting at the previous group start plus 0x8000.
  Each vertex stores its projected y first, then x = f32(out_x) + f32(q-or-0)
  copied into [t-0x28] before the walk, then a colour dword from FUN_006b9730:
  the alpha byte lands in bits 16-23 through a DH merge over two palette bytes
  indexed with row << 8 (the lookup taken at [0x97173A] is clobbered by that merge,
  so its selector never reaches the result).
- one final indexed draw call fires with the fixed stack signature
  (obj, 5, 0x1c4, 0x971450, 0xf, 0x74c0d0, 0x16, 0x1c) through [obj] -> meth+0x74.

The oracle controls its inputs instead of waiting for game state: the projection
table, palette, pool markers and the device/method chain are filled per case with
deterministic formulas shared by rig and model; each case runs on a fresh machine
so unread grid slots and frame locals read as zero, matching QEMU's post-finit
state. Observables are an ordered trace of the 4-byte stores inside [0x971450,
0x971850) (corner pairs, vertex x/y, colour dwords) plus the bounds and final stub
call records interleaved in execution order, with a dirty check on the read-only
globals and the tile table. Eight mutants (`gate_corner_swapped`, `dy_origin_x`,
`corner_offset_slip`, `vertex_walk_sign_flip`, `colour_alpha_position`,
`colour_selector_swap`, `rect_margin_sign_flip`, `count_off_by_one`) are planted in
the model only; the fixed cases cover gate fall-through, culled tiles, the side
margin path and an empty count.

Trace date: 2026-12-13.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import unicorn.x86_const
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE

import emu

UC_X86_REG_EIP = unicorn.x86_const.UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B83A0                # the blit itself; RET 0x10, EDX x base + ECX device
CALL_LIMIT = 2_000_000

WIDTH_G, HEIGHT_G = 0x7C9138, 0x7C913C   # view width / height globals (rig fills)
WIDTH, HEIGHT = 640, 480                 # the values written there; model reads them too
TAB = 0x981748                       # 0x2000 dwords of projected slopes
GRID = 0x971450                      # corner-pair grid A; vertex stores run past it
OBS_LO, OBS_HI = GRID, GRID + 0x400    # the store span the trace records (walk end)
CTAB = 0x971740                      # palette table; rig fills it with ctab_fill bytes
POOL_BASE_G = 0x96FC98               # bounds fast-path pool base pointer
POOL_GUARD_G = 0x96FC84              # 1 keeps FUN_006bacb0 off the deep path
OBJ_G = 0x970E78                     # object -> method table chain for indexed calls
MARKER_BASE = 0xD00D00               # pool markers written at base + w

M = 0xFFFFFFFF


def _s32(v):
    v &= M
    return v - 0x100000000 if v >= 0x80000000 else v


def _sar(v, n):
    """x86 SAR: arithmetic shift with the count masked to five bits."""
    return (_s32(v) >> (n & 31)) & M


def f32bits(value):
    """The float32 rounding of a Python value as stored in memory."""
    return struct.unpack("<I", struct.pack("<f", value))[0]


def tab_fill(index):
    """The dword the controlled projection table holds for an index."""
    return ((index * 1103515245 + 12345) >> 16) & 0x1FF


def ctab_fill(offset):
    """The byte the controlled palette holds at a byte offset."""
    return (offset * 7 + 13) & 0xFF


# ---- the x87 emulator ---------------------------------------------------------

# QEMU's fcom_ccval indexed by relation+1: less->C0, equal->C3, unordered->C0|C2|C3.
FCOM_FLAGS = (0x0100, 0x4000, 0x0000, 0x4500)


def _relation(a, b):
    """floatx80_compare's convention: -1 less, 0 equal, +1 greater, 2 unordered."""
    if a != a or b != b:
        return 2
    if a < b:
        return -1
    if a == b:
        return 0
    return 1


def _parity(byte):
    """The PF that TEST sets: even popcount (x86 parity, verified on this build)."""
    return bin(byte & 0xFF).count("1") % 2 == 0


class X87:
    """The instructions the gate maze executes, with QEMU's slot conventions.

    ST(i) is regs[(top + i) & 7]; pushes decrement top, pops increment it without
    an underflow check (the gates read slots reached through unbalanced pops).
    Registers start zeroed with top at 0, matching a fresh machine after finit.
    """

    def __init__(self, invert=False):
        self.regs = [0.0] * 8
        self.top = 0
        self.cflags = 0
        self.invert = invert          # mutation gate_corner_swapped

    # stack movement --------------------------------------------------------
    def push(self, v):
        self.top = (self.top - 1) & 7
        self.regs[self.top] = v

    def pop(self):
        v = self.regs[self.top]
        self.top = (self.top + 1) & 7
        return v

    # transfers ---------------------------------------------------------------
    def fld_bits(self, bits):
        """FLD of a stored float32: the bit pattern decodes exactly."""
        self.push(struct.unpack("<f", struct.pack("<I", bits & M))[0])

    def fild32(self, value):
        """FILD of an int32 dword: round to float32 like QEMU's helper does."""
        self.push(struct.unpack("<f", struct.pack("<i", _s32(value)))[0])

    # compare + status ----------------------------------------------------------
    def _setflags(self, a, b):
        rel = _relation(a, b)
        if self.invert:
            rel = -rel                       # mutation gate_corner_swapped
        self.cflags = (self.cflags & ~0x4500) | FCOM_FLAGS[rel + 1]

    def fcom_i(self, i):
        """FCOM ST(i): compare ST0 with ST(i); flags set, no pop."""
        self._setflags(self.regs[self.top], self.regs[(self.top + i) & 7])

    def fcomp1(self):
        """FCOMP: compare ST0 with ST(1), then pop exactly once (QEMU pops one)."""
        self.fcom_i(1)
        self.pop()

    def fcomp2(self):
        """FCOMP ST2: compare ST0 with ST(2), then pop exactly once."""
        self.fcom_i(2)
        self.pop()

    def fcompp(self):
        """FCOMPP: compare ST0 with ST(1), then pop twice."""
        self.fcom_i(1)
        self.pop()
        self.pop()

    def fnstsw_ah(self):
        """FNSTSW AX: flags minus the TOS field, with TOP in bits 11-13."""
        return (((self.cflags & ~0x3800) | ((self.top & 7) << 11)) >> 8) & 0xFF

    def fstp_st0(self):
        self.pop()

    def fstp_st1_discard(self):
        """FSTP ST(1) (dd D9): ST(1) takes ST0's value; the stack pointer stays."""
        self.regs[(self.top + 1) & 7] = self.regs[self.top]


# The gate's FILD operands are the view rect's own fields: [t-0x34] holds rect.right
# (the width), [t-0x38] holds rect.top (zero) and [t-0x30] holds rect.bottom. All
# four blocks compare against these three floats, so they travel with the gate calls.
CORNER_ADDRS = (GRID, GRID + 0x180, GRID + 0x1C0, GRID + 0x40)     # A, B, C, D stores
# corner offsets as (y-add, x-add) added to the two Q16 bases:
CORNER_OFFSETS = ((0, 0), (0x20000, 0x20000), (0x10000, 0x30000), (-0x10000, 0x10000))

# ---- the gate maze -----------------------------------------------------------

def _gate_bcd(fx, cs, gb, gc, gd):
    """Blocks B..D after a failed block A; True when bounds are reached."""
    # ---- B on corner B ----
    fx.fld_bits(gb[0])                     # FLD gx_b
    fx.fcom_i(1)                           # compare against the left copy at ST(1)
    if fx.fnstsw_ah() & 0x1:               # C0 -> 863f: FSTP st0, then C
        fx.fstp_st0()
        return _gate_c(fx, cs, gc, gd)
    fx.push(cs[0])                        # FILD c
    fx.fcompp()                            # compare against gx_b; pops twice
    if fx.fnstsw_ah() & 0x41:              # JNZ -> C directly (stack back at [L,L])
        return _gate_c(fx, cs, gc, gd)
    fx.fld_bits(gb[1])                     # FLD gy_b
    fx.push(cs[1])
    fx.fcomp1()                            # compare against gy_b
    if _parity(fx.fnstsw_ah() & 0x41):     # JP 863f -> FSTP st0, then C
        fx.fstp_st0()
        return _gate_c(fx, cs, gc, gd)
    fx.push(cs[2])
    fx.fcompp()                            # compare against gy_b again
    if not (fx.fnstsw_ah() & 0x41):        # JZ 8538: bounds (the pop lives at 8538)
        fx.fstp_st0()
        return True
    return _gate_c(fx, cs, gc, gd)             # JMP 8641


def _gate_c(fx, cs, gc, gd):
    fx.fld_bits(gc[0])                     # FLD gx_c
    fx.fcom_i(1)
    if fx.fnstsw_ah() & 0x1:               # JNZ 8680 -> FSTP st0 -> D
        fx.fstp_st0()
        return _gate_d(fx, cs, gd)
    fx.push(cs[0])                        # FILD c
    fx.fcompp()                            # compare against gx_c; pops twice
    if fx.fnstsw_ah() & 0x41:              # JNZ 8682 -> D (stack back at [L,L])
        return _gate_d(fx, cs, gd)
    fx.fld_bits(gc[1])                     # FLD gy_c
    fx.push(cs[1])
    fx.fcomp1()                            # compare against gy_c
    if _parity(fx.fnstsw_ah() & 0x41):     # JP 8680 -> FSTP st0 -> D
        fx.fstp_st0()
        return _gate_d(fx, cs, gd)
    fx.push(cs[2])
    fx.fcompp()                            # compare against gy_c again
    if not (fx.fnstsw_ah() & 0x41):        # JZ 8538: bounds
        fx.fstp_st0()
        return True
    return _gate_d(fx, cs, gd)                 # JMP 8682


def _gate_d(fx, cs, gd):
    fx.fld_bits(gd[0])                     # FLD gx_d (top walks to 5)
    fx.fcom_i(1)                           # compare against the left copy
    ah = fx.fnstsw_ah()                    # FNSTSW AX at 868a, before the discard
    fx.fstp_st1_discard()                  # FSTP ST(1): the copied slot takes gx_d
    if ah & 0x1:                           # JNZ 86c2 -> culled
        return False
    fx.push(cs[0])                        # FILD c; ST(1) now holds the copied gx_d
    fx.fcompp()                            # compare against gx_d; pops twice
    if fx.fnstsw_ah() & 0x41:              # JNZ 86c4 -> culled
        return False
    fx.fld_bits(gd[1])                     # FLD gy_d
    fx.push(cs[1])
    fx.fcomp1()                            # compare against gy_d
    if _parity(fx.fnstsw_ah() & 0x41):     # JP 86c2 -> culled
        return False
    fx.push(cs[2])
    fx.fcompp()                            # compare against gy_d again; pops twice
    if fx.fnstsw_ah() & 0x41:              # JNZ 86c4 -> culled
        return False
    return True                            # JMP 853a: bounds, no pop at 8538


def _run_gates(fx, corners, left_f, cs):
    """The full maze at 0x6b84ea; True when the tile falls through to bounds."""
    ga = corners[0]
    fx.fld_bits(ga[0])                     # FLD [971450]: gx sits under the next push
    fx.push(left_f)                        # FLD [t-0x24]: left becomes ST(0)
    fx.fcom_i(1)                           # compare left against gx
    ah = fx.fnstsw_ah()
    a_ok = not _parity(ah & 0x41)          # JP 85fa taken on an odd popcount of AH&0x41
    if a_ok:
        fx.push(cs[0])                    # FILD [t-0x34]
        fx.fcomp2()                        # FCOMP ST2: c against gx (top reached it via pops)
        ah = fx.fnstsw_ah()                # FNSTSW AX at 8505, before the discard
        fx.fstp_st1_discard()              # FSTP ST(1): unconditional at 8507
        a_ok = not (ah & 0x41)             # JNZ 8600 on C0 or C3
        if a_ok:
            fx.fld_bits(ga[1])             # FLD [971454]
            fx.push(cs[1])                # FILD [t-0x38]
            fx.fcomp1()                    # compare c against gy
            ah = fx.fnstsw_ah()
            if _parity(ah & 0x41):         # JP 85fe -> FSTP st0, then the B chain
                fx.fstp_st0()
                a_ok = False
            else:
                fx.push(cs[2])            # FILD [t-0x30]
                fx.fcompp()                # compare c against gy again
                ah = fx.fnstsw_ah()
                a_ok = not (ah & 0x41)     # JNZ 8600 on C0 or C3
    if a_ok:
        fx.fstp_st0()                      # FSTP st(0) at 8538 before bounds
        return True
    return _gate_bcd(fx, cs, corners[1], corners[2], corners[3])


# ---- the model ----------------------------------------------------------------

def project(x, y, mutation=None):
    """FUN_006b9860 with origins zero: the integer chain wrapped mod 2^32.

    Returns (out_x, out_y) as ints; the caller converts each through FILD/FSTP.
    """
    dx = _s32(y) if mutation == "dy_origin_x" else _s32(x)   # mutant swaps the axes
    dy = _s32(y)
    dxp = _sar(dx * 24, 16)
    dyp = _sar(dy * 24, 16)
    p = _s32(_s32((dxp + dyp) * 724))                 # IMUL EDI,EDI,0x2d4
    idxsum = _s32(p * 886)                            # the z*1228<<9 term is a pushed 0
    k = tab_fill((_sar(idxsum, 20) - 0x1000) & 0x1FFF)
    ax = _s32(_s32(_s32((dyp - dxp) * k) * 724))      # two IMUL stages, each wrapping
    out_x = _s32(_sar(ax, 20) + (WIDTH >> 1))     # the W>>1 constant; FILD reads it back as signed
    esi_y = _s32(-_s32((p << 9) & M))                 # the z term is zero minus p<<9
    b = _s32(_s32(_sar(esi_y, 10) * k))               # one IMUL after the >>10 shift
    out_y = _s32(_sar(b, 20) + (HEIGHT >> 1) - 0x20)  # SAR 0x14 then the constant base
    return out_x, out_y


def colour_dword(row_byte, alpha, mutation=None):
    """The dword FUN_006b9730 writes at [vertex+0x10] for the rig's selector bytes.

    The DH merge of the alpha byte runs before the two shifts, so it lands in the
    top byte; the three palette lookups (selectors 7, 5 and 6) fill the rest.
    """
    idx = row_byte * 0x100
    s1 = ctab_fill(idx + 7)                           # selector byte at [0x97173A]
    b2 = ctab_fill(idx + 5)                           # selector byte at [0x971738]
    b3 = ctab_fill(idx + 6)                           # selector byte at [0x971739]
    if mutation == "colour_selector_swap":
        b2, b3 = b3, b2
    value = (alpha << 24) | (s1 << 16) | (b2 << 8) | b3
    if mutation == "colour_alpha_position":
        value = ((value & 0x00FFFFFF) >> 8) | (alpha << 16)   # one byte slot lower
    return value


def model_case(case, mutation=None):
    """The ordered trace FUN_006b83a0 should produce on this case.

    Events are ('mem', addr, dword) for the recorded stores and ('bnd', marker) or
    ('final',) for the stub calls; the second return value is eax.
    """
    x_base, y_raw, row_byte, alpha, side, count, tiles = case
    if mutation == "count_off_by_one":
        count += 1                            # the model reads one record past the device count
        tiles = tiles + ((0x20, 0x10),)
    tr = []
    fx = X87(invert=(mutation == "gate_corner_swapped"))
    drawn_any = False

    def emit(addr, value):
        tr.append(("mem", addr, value & M))

    # ---- the view rect (FUN_006b7fd0 perspective branch, slot pushed as 1) ----
    q = (WIDTH + WIDTH % 4) >> 2
    # [t-0x18]: view_rect stores -q through the margin pointer on side 1, +q on
    # side 2; other sides leave the prologue's zero in place. The walk FADDs it
    # onto each vertex x, so a side-1 tile shifts left of where the model would
    # put it with an unsigned margin.
    margin = -q if side == 1 else (q if side == 2 else 0)
    stored_q = -margin if mutation == "rect_margin_sign_flip" and margin else margin
    # the rect view_rect fills: left at [t-0x3c] copied to float at [t-0x24]; the gate's
    # three FILD slots are the other fields of the same rect on the frame.
    left_i = q if side in (1, 2) else 0
    left_f = struct.unpack("<f", struct.pack("<I", f32bits(left_i)))[0]
    cs = tuple(struct.unpack("<f", struct.pack("<I", f32bits(v)))[0] for v in
               ((WIDTH - q if side in (1, 2) else WIDTH), 0, HEIGHT - 0x2F))
    qf = struct.unpack("<f", struct.pack("<I", f32bits(stored_q)))[0]
    y_shifted = _s32((y_raw << 13) & M)               # SHL [t+8],0xd
    x_shifted = _s32((x_base << 13) & M)              # SHL EBX,0xd at the prologue

    for index in range(count):
        tx, ty = tiles[index]
        a = _sar(_s32(ty + 0x60), 5)            # word at record+2 carries the +0x60 bias
        b = _sar(_s32(tx), 5)                   # word at record+0 is the raw one
        edi_base = _s32(_s32(((b + 2 * a) << 16)) - 0x38000)   # x-axis base (LEA EDI)
        esi_base = _s32(_s32((((2 * a - b) << 16)) + 0x18000))  # y-axis base (LEA ESI)

        # ---- the four corner projections, stores in program order ----
        offsets = CORNER_OFFSETS
        if mutation == "corner_offset_slip":
            offsets = (offsets[0], (0x20000, 0x30000), offsets[2], offsets[3])
        corners = []
        for cy_add, cx_add in offsets:
            ox_i, oy_i = project(_s32(x_shifted + edi_base + cx_add),
                                 _s32(y_shifted + esi_base + cy_add), mutation)
            corners.append((f32bits(ox_i), f32bits(oy_i)))
        for addr, (gx_bits, gy_bits) in zip(CORNER_ADDRS, corners, strict=True):
            emit(addr, gx_bits)                # FILD out_x; FSTP the grid slot...
            emit(addr + 4, gy_bits)            # ...and the frame dword it read back

        # ---- the gate maze; state carries from tile to tile ----
        if _run_gates(fx, corners, left_f, cs):
            tr.append(("bnd", MARKER_BASE + 1))    # one bounds call per drawn tile

            bx = _s32(x_shifted + edi_base)      # [t-0x10]/[t-0x14] copy corner A's inputs
            by = _s32(y_shifted + esi_base)
            slot = GRID                          # ESI resets to 0x971450 per drawn tile
            while True:                          # the walk stops once ESI reaches 0x971630
                for j in range(3):               # a group of three vertices shares its start
                    sign = -1 if mutation == "vertex_walk_sign_flip" else 1
                    ox_i, oy_i = project(bx + sign * j * 0x8000,
                                         by - sign * j * 0x8000, mutation)
                    x = struct.unpack("<f", struct.pack("<I", f32bits(ox_i)))[0] + qf
                    emit(slot + 4, f32bits(oy_i))     # FSTP [ESI+4] runs first
                    emit(slot, f32bits(x))            # FSTP [ESI] after the FADD
                    emit(slot + 0x10, colour_dword(row_byte, alpha, mutation))
                    slot += 0x20
                bx = _s32(bx + 0x8000)                # the group-end frame update
                by = _s32(by + 0x8000)
                if slot - GRID >= 15 * 0x20:          # CMP ESI,0x971630; JL while below
                    break
            tr.append(("final", "obj", 5, 0x1C4, 0x971450, 0xF, 0x74C0D0, 0x16, 0x1C))
            drawn_any = True

    return tr, (1 if drawn_any else 0)


# ---- the rig ------------------------------------------------------------------

class Rig:
    """One fresh emulator per case, with the controlled windows filled.

    A fresh machine keeps unread grid slots, frame locals and the x87 stack at
    zero, which is the state the model assumes; nothing persists between cases.
    """

    def __init__(self, exe):
        self.exe = str(exe)
        self.trace = []
        self.recording = False

    def _build(self):
        e = emu.Emu(self.exe)
        e.w32(0x981740, 0)                       # projection origin x (ORIGIN pair)
        e.w32(0x981744, 0)                       # projection origin y
        e.mu.mem_write(TAB, b"".join(struct.pack("<i", tab_fill(i)) for i in range(0x2000)))
        e.w32(WIDTH_G, WIDTH)
        e.w32(HEIGHT_G, HEIGHT)
        e.mu.mem_write(0x971738, bytes((5, 6, 7)))    # selector bytes for the three palette lookups (all three used)
        e.mu.mem_write(CTAB, bytes(ctab_fill(k) for k in range(0x10000)))

        obj = e.alloc(8)                         # object -> method table indirection
        meth = e.alloc(0x200)
        self.stub_final = e.alloc(8)             # the indexed final draw method (meth+0x74)
        self.stub_bounds = e.alloc(8)            # the bounds fast-path method  (meth+0x98)
        e.mu.mem_write(self.stub_final, b"\xc3")
        e.mu.mem_write(self.stub_bounds, b"\xc3")
        e.w32(meth + 0x74, self.stub_final)
        e.w32(meth + 0x98, self.stub_bounds)
        e.w32(obj, meth)
        e.w32(OBJ_G, obj)

        pool = e.alloc(0x40 * 0x18)              # bounds fast-path pool, records of 0x18
        for w in range(1, 0x40):
            e.mu.mem_write(pool + 24 * w - 0x18 + 0xC, struct.pack("<i", MARKER_BASE + w))
        e.w32(POOL_BASE_G, pool)
        e.w32(POOL_GUARD_G, 1)                   # keeps FUN_006bacb0 off the deep path

        tdev = e.alloc(0x100)                    # tile device: count at +0x50, table at +0x54
        return e, obj, tdev

    def _hook(self, e):
        def on_write(mu, access, addr, size, value, user):
            if self.recording and size == 4 and OBS_LO <= addr < OBS_HI:
                self.trace.append(("mem", addr, value & M))

        e.mu.hook_add(UC_HOOK_MEM_WRITE, on_write)
        stubs = {self.stub_bounds: "bnd", self.stub_final: "final"}

        def on_code(mu, addr, size, _):
            if addr in stubs:
                sp = mu.reg_read(unicorn.x86_const.UC_X86_REG_ESP)
                if stubs[addr] == "bnd":
                    words = struct.unpack("<4I", mu.mem_read(sp + 4, 16))
                    self.trace.append(("bnd", words[2] & M))
                else:
                    words = list(struct.unpack("<8I", mu.mem_read(sp + 4, 32)))
                    if words[0] == e.r32(OBJ_G):
                        words[0] = "obj"
                    self.trace.append(("final", *words))

        e.mu.hook_add(UC_HOOK_CODE, on_code)

    def run(self, case):
        x_base, y_raw, row_byte, alpha, side, count, tiles = case
        e, obj, tdev = self._build()
        self._hook(e)
        table = e.alloc(max(len(tiles), 1) * 20)
        for i, (tx, ty) in enumerate(tiles):
            e.mu.mem_write(table + 20 * i, struct.pack("<HHH", tx & 0xFFFF, ty & 0xFFFF, 1))
        e.w32(tdev + 0x50, count)
        e.w32(tdev + 0x54, table)

        regions = [("wh", WIDTH_G, 8), ("tab", TAB, 0x8000), ("guard", POOL_GUARD_G, 4),
                   ("objp", OBJ_G, 4), ("tdev", tdev, 0x100),
                   ("tiles", table, max(len(tiles), 1) * 20)]
        before = tuple((name, e.read(addr, size)) for name, addr, size in regions)

        self.recording = True
        self.trace = []
        try:
            eax = e.call(FUNC, y_raw, row_byte, alpha, side, ecx=tdev, edx=x_base,
                         limit=CALL_LIMIT)
        finally:
            self.recording = False

        after = tuple((name, e.read(addr, size)) for name, addr, size in regions)
        dirty = tuple(n1 for (n1, b1), (n2, a2) in zip(before, after, strict=True) if b1 != a2)
        got = {"trace": tuple(self.trace), "eip": eax_ret(e), "eax": eax, "dirty": dirty}
        return got


def eax_ret(e):
    return e.mu.reg_read(UC_X86_REG_EIP)


# ---- cases --------------------------------------------------------------------

TILES_A = ((8, -4), (0x100, 0x20), (-0x40, -0x60))


def fixed_cases():
    """Hand-built cases; between them they cover every gate exit and the empty run."""
    c0 = (0x50, 0x100, 0x22, 0xFF, 0, 3, TILES_A)          # view corner near the centre
    c1 = (-0x400, -0x200, 0x22, 0xFF, 0, 3, TILES_A)       # far low corner
    c2 = (0x900, 0x300, 0x10, 0x7F, 0, 3, ((0x20, 0x10), (-0x80, -0x30), (0x40, 0x50)))
    c3 = (0x10, -0x700, 0x99, 0x10, 0, 2, ((-0x10, -0x20), (0x60, 0x40)))
    c4 = (0x50, 0x100, 0x22, 0xFF, 1, 3, TILES_A)          # side margin path
    c5 = (0x70, 0x80, 0x40, 0x20, 2, 0, ())                # empty count: entry guard only
    return [c0, c1, c2, c3, c4, c5]


MUTATIONS = (
    "gate_corner_swapped", "dy_origin_x", "corner_offset_slip", "vertex_walk_sign_flip",
    "colour_alpha_position", "colour_selector_swap", "rect_margin_sign_flip",
    "count_off_by_one",
)


def random_case(rng):
    """One random case with small tile coordinates, so the walk stays finite."""
    x_base = rng.randrange(-0x2000, 0x2001)
    y_raw = rng.randrange(0x40, 0xF00)
    row_byte = rng.randrange(256)
    alpha = rng.randrange(256)
    side = rng.choice((0, 1, 2))
    count = rng.randrange(0, 4)
    tiles = tuple((rng.randrange(-0x60, 0x61), rng.randrange(-0x40, 0x41)) for _ in range(count))
    return (x_base, y_raw, row_byte, alpha, side, count, tiles)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want_trace, want_eax = model_case(case, mutation)
        want = {"trace": tuple(want_trace), "eip": emu.RET_MAGIC, "eax": want_eax, "dirty": ()}
        if got["trace"] != want["trace"]:
            first = next((k for k, (g, w) in enumerate(zip(got["trace"], want["trace"], strict=False))
                          if g != w), min(len(got["trace"]), len(want["trace"])))
            return (f"case {number} FUN_{FUNC:08x}: trace[{first}] got={got['trace'][first:first+1]} "
                    f"want={want['trace'][first:first+1]}")
        if got["eip"] != want["eip"]:
            return f"case {number} FUN_{FUNC:08x}: eip got={got['eip']:08x}"
        if got["eax"] != want["eax"]:
            return f"case {number} FUN_{FUNC:08x}: eax got={got['eax']:#x} want={want['eax']:#x}"
        if got["dirty"] != want["dirty"]:
            return f"case {number} FUN_{FUNC:08x}: dirty got={got['dirty']}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    data = exe.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
