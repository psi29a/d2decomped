# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6b9170 Smack floor tile vertex upload of game.exe 1.14d, with the
state helpers it runs and the colour table filler, against a model
transcribed from their disassembly.

Run: cd tools/emu && .venv/bin/python smack_floor_tile.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006b9170

`FUN_006b9170` (1349 bytes, 0x6b9170..0x6b96b5) is the Smack driver's floor
tile vertex upload, vtable slot `+0x7c`. ECX carries the driver, EDX the
36 x 12-byte point grid, seven stack words s1..s7 follow (ret 0x1c); the
incoming low byte of s5 is the alpha and the lock call replaces that slot
with the locked-buffer pointer. The flow:

- `FUN_006bb870` (bind) with ECX the driver; a 0 answer returns at once
  with eax 0 and nothing else runs.
- `FUN_006b1ea0`(1), `FUN_006b1f40`(1 with alpha 0xff else 4) and
  `FUN_006b2030`(2 with s7 nonzero else 1): each keeps a cache global
  (0x970e54, 0x970e58, 0x970e5c) and skips its device sequence on a cache
  hit. They run for real against a fake device vtable whose slots +0x58,
  +0x8c and +0xa0 are hooked sinks.
- The path selector reads [[0x7c9148]+8]; the lock, unlock and draw target
  is the object at [0x971734]. The lock is the owner vtable slot +0xc with
  (owner, 0x21, the s5 slot, 0); a failure runs `FUN_006b20e0` with the
  message 0x6fc330 and the code, and the function answers the error's
  return.
- With [0x7c9148]+8 clear: the 36 points go in four passes of nine, each
  12 input bytes (row, three channels, two int32) becoming a 0x20 output
  vertex (two floats, the colour at +0x10); then the unlock (slot +0x10)
  and the device's `+0x8c(dev, 5, buffer, 0x9716b0, 0x41, 0x1c)`.
- With [0x7c9148]+8 set: the four corners 0, 5, 30, 35 only, then the
  unlock and `+0x8c(dev, 6, buffer, 0x74c3d0, 4, 0x1c)`. An unlock failure
  runs `FUN_006b20e0` with the message 0x6fc310.
- The colour of a point: row b0, columns b1..b3 of the 256x256 table at
  0x971740 (filled by `FUN_006b96c0`, row a column b = a * b // 255, which
  the rig runs for real once), combined as
  alpha << 24 | T[b0][b1] << 16 | T[b0][b2] << 8 | T[b0][b3].

Provenance: disassembled 2026-12-12 with Ghidra headless (`Disasm 0x6b9170
0x6b96b5`, `Disasm 0x6b1ea0 0x6b1f40`, `Disasm 0x6b1f40 0x6b2030`,
`Disasm 0x6b2030 0x6b20e0`, `Disasm 0x6b96c0 0x6b9710`); the bind and the
error logger are hooked, their bodies outside the oracle. The slices:

    006b9170  PUSH EBP
    006b9171  MOV EBP,ESP
    006b9173  PUSH ESI
    006b9174  MOV ESI,EDX
    006b9176  CALL 0x006bb870
    006b917b  TEST EAX,EAX
    006b917d  JZ 0x006b96b0
    006b9184  MOV ECX,0x1
    006b9189  CALL 0x006b1ea0
    006b918e  MOV BL,byte ptr [EBP + 0x18]
    006b9191  CMP BL,0xff
    006b9194  MOV ECX,0x1
    006b9199  JZ 0x006b91a0
    006b919b  MOV ECX,0x4
    006b91a0  CALL 0x006b1f40
    006b91a5  CMP dword ptr [EBP + 0x20],0x0
    006b91a9  MOV ECX,0x2
    006b91ae  JNZ 0x006b91b5
    006b91b0  MOV ECX,0x1
    006b91b5  CALL 0x006b2030
    006b91ba  MOV EAX,[0x007c9148]
    006b91bf  CMP dword ptr [EAX + 0x8],0x0
    006b91c3  MOV EAX,[0x00971734]
    006b91c8  MOV ECX,dword ptr [EAX]
    006b91ca  PUSH EDI
    006b91cb  PUSH 0x0
    006b91cd  LEA EDX,[EBP + 0x18]
    006b91d0  PUSH EDX
    006b91d1  PUSH 0x21
    006b91d3  PUSH EAX
    006b91d4  MOV EAX,dword ptr [ECX + 0xc]
    006b91d7  JZ 0x006b9376
    006b91dd  CALL EAX
    006b91df  TEST EAX,EAX
    006b91e1  JNZ 0x006b937c
    006b91e7  MOVZX EAX,byte ptr [ESI]
    ...
    006b93a0  MOVZX EDX,byte ptr [EAX + -0x2]
    006b93a4  MOVZX ESI,byte ptr [EAX + -0x1]
    006b93a8  MOVZX EDI,byte ptr [EAX]
    006b93ab  SHL EDX,0x8
    006b93ae  ADD EDX,0x971740
    ...
    006b965a  ADD dword ptr [EBP + 0x18],0x20
    006b965e  SUB dword ptr [EBP + 0x20],0x1
    006b9662  JNZ 0x006b93a0
    006b968c  MOV EDX,dword ptr [0x00971734]
    006b9692  PUSH 0x1c
    006b9694  PUSH 0x41
    006b9696  PUSH 0x9716b0
    006b969b  PUSH EDX
    006b969c  PUSH 0x5
    006b969e  MOV EAX,[0x00970e78]
    006b96a5  PUSH EAX
    006b96a6  MOV EAX,dword ptr [ECX + 0x8c]
    006b96ac  CALL EAX
    006b96ae  POP EDI
    006b96af  POP EBX
    006b96b0  POP ESI
    006b96b1  POP EBP
    006b96b2  RET 0x1c

"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP)

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B9170
END = 0x6B96B5
NAME = "smack_floor_tile"
BIND = 0x6BB870
ERR = 0x6B20E0
FILLER = 0x6B96C0
G_OWNER = 0x971734
G_PATH = 0x7C9148
G_DEV = 0x970E78
CACHE_A = 0x970E54
CACHE_B = 0x970E58
CACHE_C = 0x970E5C
ERR_LOCK = 0x6FC330
ERR_UNLOCK = 0x6FC310
GRID_SIZE = 0x1B0
OUT_SIZE = 0x4A0
CALL_LIMIT = 2_000_000

# the locked buffer carries this pattern before the run; a vertex write that
# misses its slot or an unwritten stride byte shows up as a raw sentinel byte
SENTINEL = bytes(((i * 131 + 7) & 0xFF) for i in range(OUT_SIZE))

STOCK = bytes.fromhex(
"558bec568bf2e8f526000085c00f842d05000053b901000000e8128dffff8a5d"
    "1880fbffb9010000007405b904000000e89b8dffff837d2000b9020000007505"
    "b901000000e8768effffa148917c0083780800a1341797008b08576a008d5518"
    "526a21508b410c0f8499010000ffd085c00f85950100000fb6060fb656010fb6"
    "7e02c1e00805401797000fb614020fb63c070fb6cbc1e1080bd1c1e2080bd70f"
    "b67e030fb60407c1e2080bd08b45188950108b5518db4604d91a8b4518db4608"
    "d958040fb6463c0fb6563d0fb67e3ec1e00805401797000fb614020fb63c070b"
    "d1c1e2080bd70fb67e3f0fb60407c1e2080bd08b45188990b00000008b5518db"
    "4640d99aa00000008b4518db4644d998a40000000fb686a40100000fb696a501"
    "00000fb6bea6010000c1e00805401797000fb614020fb63c070bd1c1e2080bd7"
    "0fb6bea70100000fb60407c1e2080bd08b45188990700400008b5518db86a801"
    "0000d99a600400008b4518db86ac010000d998640400000fb686680100000fb6"
    "9669010000c1e00805401797000fb614020bd10fb68e6a0100000fb60c01c1e2"
    "080bd10fb68e6b0100000fb60401c1e2088b4d180bd08991d0030000db866c01"
    "00008b5518d99ac00300008b4518db8670010000d998c4030000a1341797008b"
    "088b511050ffd285c00f851a0300008b15341797006a1c6a0468d0c37400526a"
    "06e928030000ffd085c074138bd0b930c36f00e8588dffff5f5b5e5dc21c000f"
    "b6cbc1e1088d4602c7452004000000900fb650fe0fb670ff0fb638c1e20881c2"
    "401797000fb63c170fb634160bf1c1e6080bf70fb678010fb61417c1e6080bf2"
    "8b55188972108b5518db4002d91a8b5518db4006d95a048b75180fb6500a0fb6"
    "780b0fb6580cc1e20881c24017970083c6208975180fb63c170fb61c130bf9c1"
    "e7080bfb0fb6580d0fb61413c1e7080bfa897e108b5518db400ed91a8b5518db"
    "4012d95a040fb650168b75180fb678170fb65818c1e20881c24017970083c620"
    "8975180fb63c170fb61c130bf9c1e7080bfb0fb658190fb61413c1e7080bfa89"
    "7e108b5518db401ad91a8b5518db401ed95a040fb650228b75180fb678230fb6"
    "5824c1e20883c62081c2401797008975180fb63c170bf9c1e7080fb61c130bfb"
    "0fb658250fb61413c1e7080bfa897e108b5518db4026d91a8b5518db402ad95a"
    "048b75180fb6502e0fb6782f0fb65830c1e20881c24017970083c6208975180f"
    "b63c170fb61c130bf9c1e7080bfb0fb658310fb61413c1e7080bfa897e108b55"
    "18db4032d91a8b5518db4036d95a040fb6503a8b75180fb6783b0fb6583cc1e2"
    "0881c24017970083c6208975180fb63c170fb61c130bf9c1e7080bfb0fb6583d"
    "0fb61413c1e7080bfa897e108b5518db403ed91a8b5518db4042d95a040fb650"
    "468b75180fb678470fb65848c1e20881c24017970083c6208975180fb63c170f"
    "b61c130bf9c1e7080bfb0fb658490fb61413c1e7080bfa897e108b5518db404a"
    "d91a8b5518db404e83c06cd95a040fb650e68b75180fb678e70fb658e8c1e208"
    "81c24017970083c6208975180fb63c170fb61c130bf9c1e7080bfb0fb658e90f"
    "b61413c1e7080bfa897e108b5518db40ead91a8b5518db40eed95a040fb650f2"
    "8b75180fb678f30fb658f4c1e20881c24017970083c6208975180fb63c170fb6"
    "1c130bf9c1e7080bfb0fb658f50fb61413c1e7080bfa897e108b5518db40f6d9"
    "1a8b5518db40fad95a0483451820836d20010f8538fdffffa1341797008b088b"
    "511050ffd285c074138bd0b910c36f00e85b8affff5f5b5e5dc21c008b153417"
    "97006a1c6a4168b0169700526a05a1780e97008b08508b818c000000ffd05f5b"
    "5e5dc21c00"
)
assert len(STOCK) == END - FUNC


def _f32(value):
    # FILD int32 then FSTP float: the double is exact, the pack rounds to
    # float32 with round-to-nearest-even, as SoftFloat does
    return struct.pack("<f", float(value))


def _table(a, b, mutation):
    # FUN_006b96c0 fills row a column b with a * b // 255
    if mutation == "table_round_shift":
        return (a * b + 128) >> 8
    return (a * b) // 255


def _colour(grid, base, alpha, mutation):
    b0, b1, b2, b3 = grid[base], grid[base + 1], grid[base + 2], grid[base + 3]
    if mutation == "colour_channel_swap":
        hi, mid = _table(b0, b2, mutation), _table(b0, b1, mutation)
    else:
        hi, mid = _table(b0, b1, mutation), _table(b0, b2, mutation)
    colour = _table(b0, b3, mutation) | mid << 8 | hi << 16
    if mutation != "alpha_missing":
        colour |= alpha << 24
    return colour


def _vertex(out, off, grid, base, alpha, mutation):
    x = struct.unpack("<i", grid[base + 4:base + 8])[0]
    y = struct.unpack("<i", grid[base + 8:base + 12])[0]
    if mutation == "float_order_swap":
        x, y = y, x
    out[off:off + 4] = _f32(x)
    out[off + 4:off + 8] = _f32(y)
    out[off + 0x10:off + 0x14] = struct.pack(
        "<I", _colour(grid, base, alpha, mutation))


def _helper_a(log, cache, mutation):
    # FUN_006b1ea0 with state 1 from this call site; a cache hit does nothing
    state = 2 if mutation == "helper_a_state_pick" else 1
    if cache == state:
        return cache
    if state == 1:
        log += [("dev", 0xA0, 0, 0, 1, 4), ("dev", 0xA0, 0, 0, 4, 4),
                ("dev", 0x58, 0, 0xF, 1)]
    else:
        log += [("dev", 0xA0, 0, 0, 1, 3), ("dev", 0xA0, 0, 0, 4, 3),
                ("dev", 0x58, 0, 0xF, 0)]
    return state


def _helper_b(log, cache, alpha, mutation):
    # FUN_006b1f40: state 1 with alpha 0xff else 4, on a cache miss
    if mutation == "helper_b_alpha_test":
        state = 4 if alpha == 0xFF else 1
    else:
        state = 1 if alpha == 0xFF else 4
    if cache == state:
        return cache
    if state == 1:
        log += [("dev", 0x58, 0, 0x1B, 0), ("dev", 0x58, 0, 0x13, 2),
                ("dev", 0x58, 0, 0x14, 1)]
    else:
        log += [("dev", 0x58, 0, 0x1B, 1), ("dev", 0x58, 0, 0x13, 5),
                ("dev", 0x58, 0, 0x14, 6)]
    return state


def _helper_c(log, cache, s7, mutation):
    # FUN_006b2030: state 2 with s7 nonzero else 1, on a cache miss
    if mutation == "helper_c_s7_test":
        state = 1 if s7 else 2
    else:
        state = 2 if s7 else 1
    if cache == state:
        return cache
    if state == 1:
        log += [("dev", 0xA0, 0, 0, 0x10, 1), ("dev", 0xA0, 0, 0, 0x11, 1)]
    else:
        log += [("dev", 0xA0, 0, 0, 0x10, 2), ("dev", 0xA0, 0, 0, 0x11, 2)]
    return state


def model(case, mutation=None):
    grid = case["grid"] + bytes(64)
    alpha = case["s5"] & 0xFF
    log = [("bind", 0)]
    if case["bind_ret"] == 0:
        eax = 1 if mutation == "bind_zero_eax" else 0
        return {"eax": eax, "log": log, "out": SENTINEL,
                "cache_a": case["cache_a"], "cache_b": case["cache_b"],
                "cache_c": case["cache_c"]}
    cache_a = _helper_a(log, case["cache_a"], mutation)
    cache_b = _helper_b(log, case["cache_b"], alpha, mutation)
    cache_c = _helper_c(log, case["cache_c"], case["s7"], mutation)
    if mutation == "cache_not_written":
        cache_a, cache_b, cache_c = (case["cache_a"], case["cache_b"],
                                     case["cache_c"])
    out = bytearray(SENTINEL)
    selector = case["selector"]
    if mutation == "path_selector_inverted":
        selector = 0 if selector else 1
    lock_arg = 0x20 if mutation == "lock_args_wrong" else 0x21
    log.append(("lock", 0, lock_arg, "s5", 0))
    if case["lock_ret"] != 0:
        msg = ERR_UNLOCK if mutation == "error_msgs_swapped" else ERR_LOCK
        log.append(("err", msg, case["lock_ret"]))
        return {"eax": case["err_ret"], "log": log, "out": bytes(out),
                "cache_a": cache_a, "cache_b": cache_b, "cache_c": cache_c}
    if selector != 0:
        corners = [(0, 0x00), (5, 0x3C), (30, 0x168), (35, 0x1A4)]
        if mutation == "corner_set_swapped":
            corners = [(0, 0x00), (5, 0x3C), (30, 0x1A4), (35, 0x168)]
        for vertex, base in corners:
            _vertex(out, vertex * 0x20, grid, base, alpha, mutation)
        log.append(("unlock", 0))
        if case["unlock_ret"] != 0:
            msg = ERR_LOCK if mutation == "error_msgs_swapped" else ERR_UNLOCK
            log.append(("err", msg, case["unlock_ret"]))
            eax = case["err_ret"]
        else:
            draw = ("draw", 0, 6, 0, 0x74C3D0, 4, 0x1C)
            if mutation == "draw_args_swapped":
                draw = ("draw", 0, 5, 0, 0x9716B0, 0x41, 0x1C)
            log.append(draw)
            eax = case["draw_ret"]
    else:
        passes = 3 if mutation == "pass_count_wrong" else 4
        in_stride = 0x10 if mutation == "loop_input_offset" else 0xC
        out_stride = 0x1C if mutation == "loop_stride_wrong" else 0x20
        for p in range(passes):
            for k in range(9):
                vertex = p * 9 + k
                base = p * 0x6C + k * in_stride
                _vertex(out, vertex * out_stride, grid, base, alpha, mutation)
        log.append(("unlock", 0))
        if case["unlock_ret"] != 0:
            msg = ERR_LOCK if mutation == "error_msgs_swapped" else ERR_UNLOCK
            log.append(("err", msg, case["unlock_ret"]))
            eax = case["err_ret"]
        else:
            draw = ("draw", 0, 5, 0, 0x9716B0, 0x41, 0x1C)
            if mutation == "draw_args_swapped":
                draw = ("draw", 0, 6, 0, 0x74C3D0, 4, 0x1C)
            log.append(draw)
            eax = case["draw_ret"]
    if mutation == "final_eax_zeroed":
        eax = 0
    return {"eax": eax, "log": log, "out": bytes(out),
            "cache_a": cache_a, "cache_b": cache_b, "cache_c": cache_c}


class Rig:
    """One emulator: the bind and the error logger hooked, the owner, the
    path selector object, the device and its three vtable slots, the three
    cache globals and the colour table (filled once by FUN_006b96c0) set per
    run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"body bytes the oracle rebuilds")
        machine.hook(BIND, self._bind, 0)
        machine.hook(ERR, self._err, 0)
        self.vt_owner = machine.alloc(0x14)
        self.vt_dev = machine.alloc(0xA4)
        self.lock_sink = machine.alloc(0x10)
        self.unlock_sink = machine.alloc(0x10)
        self.sink_58 = machine.alloc(0x10)
        self.sink_a0 = machine.alloc(0x10)
        self.sink_8c = machine.alloc(0x10)
        machine.hook(self.lock_sink, self._lock, 4)
        machine.hook(self.unlock_sink, self._unlock, 1)
        machine.hook(self.sink_58, self._dev_58, 3)
        machine.hook(self.sink_a0, self._dev_a0, 4)
        machine.hook(self.sink_8c, self._dev_8c, 6)
        machine.w32(self.vt_owner + 0xC, self.lock_sink)
        machine.w32(self.vt_owner + 0x10, self.unlock_sink)
        machine.w32(self.vt_dev + 0x58, self.sink_58)
        machine.w32(self.vt_dev + 0x8C, self.sink_8c)
        machine.w32(self.vt_dev + 0xA0, self.sink_a0)
        self.live = None
        machine.call(FILLER, limit=CALL_LIMIT)

    def _bind(self, e):
        state = self.live
        state["log"].append(("bind",
                             e.mu.reg_read(UC_X86_REG_ECX) - state["this"]))
        return state["bind_ret"]

    def _err(self, e):
        state = self.live
        state["log"].append(("err", e.mu.reg_read(UC_X86_REG_ECX),
                             e.mu.reg_read(UC_X86_REG_EDX)))
        return state["err_ret"]

    def _lock(self, e):
        state = self.live
        state["log"].append(("lock", e.arg(0) - state["owner"], e.arg(1),
                             "s5", e.arg(3)))
        e.w32(e.arg(2), state["buf"])
        return state["lock_ret"]

    def _unlock(self, e):
        state = self.live
        state["log"].append(("unlock", e.arg(0) - state["owner"]))
        return state["unlock_ret"]

    def _dev_58(self, e):
        state = self.live
        state["log"].append(("dev", 0x58, e.arg(0) - state["dev"],
                             e.arg(1), e.arg(2)))
        return 0

    def _dev_a0(self, e):
        state = self.live
        state["log"].append(("dev", 0xA0, e.arg(0) - state["dev"],
                             e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def _dev_8c(self, e):
        state = self.live
        state["log"].append(("draw", e.arg(0) - state["dev"], e.arg(1),
                             e.arg(2) - state["owner"], e.arg(3), e.arg(4),
                             e.arg(5)))
        return state["draw_ret"]

    def run(self, case):
        m = self.machine
        this = m.alloc(0x40)
        owner = m.alloc(0x20)
        pathobj = m.alloc(0x20)
        dev = m.alloc(0x20)
        m.w32(owner, self.vt_owner)
        m.w32(dev, self.vt_dev)
        m.w32(pathobj + 8, case["selector"])
        m.w32(G_OWNER, owner)
        m.w32(G_PATH, pathobj)
        m.w32(G_DEV, dev)
        m.w32(CACHE_A, case["cache_a"])
        m.w32(CACHE_B, case["cache_b"])
        m.w32(CACHE_C, case["cache_c"])
        buf = m.alloc(OUT_SIZE + 16)
        m.mu.mem_write(buf, SENTINEL)
        grid = m.put(case["grid"])
        pad = m.alloc(0x40)
        # the upper bits of s5 stay a writable address: were the lock's
        # write into the slot missed, the vertices would land there
        s5 = (pad & ~0xFF) | (case["s5"] & 0xFF)
        self.live = {
            "this": this, "owner": owner, "dev": dev, "buf": buf,
            "bind_ret": case["bind_ret"], "lock_ret": case["lock_ret"],
            "unlock_ret": case["unlock_ret"], "err_ret": case["err_ret"],
            "draw_ret": case["draw_ret"], "log": [],
        }
        eax = m.call(FUNC, case["s1"], case["s2"], case["s3"], case["s4"],
                     s5, case["s6"], case["s7"], ecx=this, edx=grid,
                     limit=CALL_LIMIT)
        return {
            "eax": eax,
            "log": self.live["log"],
            "out": bytes(m.read(buf, OUT_SIZE)),
            "cache_a": m.r32(CACHE_A),
            "cache_b": m.r32(CACHE_B),
            "cache_c": m.r32(CACHE_C),
        }


MUTATIONS = ("float_order_swap",
             "colour_channel_swap", "alpha_missing", "table_round_shift",
             "corner_set_swapped", "loop_stride_wrong", "loop_input_offset",
             "pass_count_wrong", "helper_a_state_pick", "helper_b_alpha_test",
             "helper_c_s7_test", "cache_not_written", "draw_args_swapped",
             "error_msgs_swapped", "path_selector_inverted",
             "bind_zero_eax", "final_eax_zeroed", "lock_args_wrong")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "out":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"offset {index}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x}")
        return f"got={len(got)} want={len(want)}"
    if key == "log":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"entry {index}: got={got[index]!r} "
                        f"want={want[index]!r}")
        return f"got={len(got)} entries want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def _grid(seed):
    return bytes(((seed * 37 + 13 * i + 11) & 0xFF) for i in range(GRID_SIZE))


def _grid_ff():
    grid = bytearray(_grid(5))
    for vertex in range(36):
        grid[vertex * 12:vertex * 12 + 4] = b"\xff\xff\xff\xff"
    return bytes(grid)


def _grid_extreme():
    grid = bytearray(_grid(9))
    values = (0x7FFFFFFF, -0x80000000, 1, -3, 0, 0x00400000)
    for index, value in enumerate(values):
        struct.pack_into("<i", grid, 4 + 12 * (5 * index), value)
    return bytes(grid)


def _case(selector, alpha, s7, grid, bind_ret=1, lock_ret=0, unlock_ret=0,
          err_ret=0x1111, draw_ret=0, caches=(0, 0, 0)):
    return {
        "s1": 0x11111111, "s2": 0x22222222, "s3": 0x33333333,
        "s4": 0x44444444, "s5": alpha, "s6": 0x66666666, "s7": s7,
        "grid": grid,
        "bind_ret": bind_ret, "lock_ret": lock_ret, "unlock_ret": unlock_ret,
        "err_ret": err_ret, "draw_ret": draw_ret,
        "selector": selector,
        "cache_a": caches[0], "cache_b": caches[1], "cache_c": caches[2],
    }


def fixed_cases():
    """Shapes covering the two paths, the bind, lock and unlock failures,
    the alpha and s7 helper picks and the cache hit and miss of each
    helper."""
    cases = []
    # 0: path B, the three helpers miss, alpha mid, s7 zero
    cases.append(_case(0, 0x80, 0, _grid(1), draw_ret=7))
    # 1: path A, the three helpers hit, alpha 0xff, s7 nonzero
    cases.append(_case(1, 0xFF, 5, _grid(2), caches=(1, 1, 1), draw_ret=9))
    # 2: path B, helper A misses, B hits (state 4), C misses (state 1 vs 2)
    cases.append(_case(0, 0x80, 0, _grid_ff(), caches=(0, 4, 2), draw_ret=3))
    # 3: path A, alpha zero picks helper B state 4; all three miss
    cases.append(_case(1, 0x00, 0, _grid(3), caches=(3, 2, 3)))
    # 4: the bind answers 0: nothing else runs, eax 0
    cases.append(_case(0, 0x80, 0, _grid(4), bind_ret=0))
    # 5: the lock fails: the error message 0x6fc330, the error's answer
    cases.append(_case(0, 0x80, 0, _grid(5), lock_ret=0x80004005,
                       err_ret=0x80004005))
    # 6: path A, the unlock fails: the error message 0x6fc310
    cases.append(_case(1, 0xFF, 3, _grid(6), unlock_ret=0x88760104,
                       err_ret=0x88760104, caches=(1, 1, 2)))
    # 7: path B, s7 nonzero, helper C misses (state 2 vs cache 1)
    cases.append(_case(0, 0x12, 0x12345678, _grid(7), caches=(1, 1, 1),
                       draw_ret=11))
    # 8: path A, alpha 0xff over an ff-filled grid: the table rounding
    #    mutation shows here (255 vs 254 in the low channels)
    cases.append(_case(1, 0xFF, 0, _grid_ff(), caches=(1, 1, 1), draw_ret=5))
    # 9: path B, helpers A and B hit, C misses (state 2 vs cache 1)
    cases.append(_case(0, 0xFF, 0x77, _grid(9), caches=(1, 1, 1)))
    # 10: path A, helper B misses (alpha 0x7f picks state 4 vs cache 2)
    cases.append(_case(1, 0x7F, 0, _grid(10), caches=(1, 2, 1), draw_ret=13))
    # 11: path B with extreme int32 coordinates: the float rounding edge
    cases.append(_case(0, 0xA5, 0, _grid_extreme(), caches=(2, 2, 2)))
    # 12: path B, helper A misses from cache 2, alpha 0xfe
    cases.append(_case(0, 0xFE, 1, _grid(12), caches=(2, 2, 2), draw_ret=17))
    return cases


def random_case(rng):
    """A random driver answer, path selector, grid, helper caches and the
    s5/s7 words."""
    alpha = rng.choice((0x00, 0xFF, rng.randrange(256)))
    return {
        "s1": rng.randrange(1 << 32),
        "s2": rng.randrange(1 << 32),
        "s3": rng.randrange(1 << 32),
        "s4": rng.randrange(1 << 32),
        "s5": alpha,
        "s6": rng.randrange(1 << 32),
        "s7": rng.choice((0, rng.randrange(1, 1 << 32))),
        "grid": rng.randbytes(GRID_SIZE),
        "bind_ret": rng.choice((1, 1, 1, 0x1234, 0)),
        "selector": rng.randrange(2),
        "lock_ret": rng.choice((0, 0, 0, 0, 0x80004005, 0x88760104)),
        "unlock_ret": rng.choice((0, 0, 0, 0x88760104)),
        "err_ret": rng.randrange(1 << 32),
        "draw_ret": rng.randrange(1 << 32),
        "cache_a": rng.choice((0, 1, 2, 3)),
        "cache_b": rng.choice((0, 1, 2, 3, 4)),
        "cache_c": rng.choice((0, 1, 2)),
    }


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; compare the run against the model
    key by key. Return a message on the first difference, else None."""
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