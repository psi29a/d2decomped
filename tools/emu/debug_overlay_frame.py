# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00477980 on game.exe 1.14d, against a model written from its disassembly.

    cd tools/emu
    .venv/bin/python debug_overlay_frame.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00477980

The frames-per-second and debug overlay (debug-overlay-frame.md). It takes no
argument and no register; the frame loop calls it once per frame and it does two
things: keep a one-second window over the frame count, and draw the debug text
while the overlay is on.

```text
00477980  PUSH EBP
00477981  MOV EBP,ESP
00477983  SUB ESP,0x40
00477986  CALL dword ptr [0x006cc260]    ; GetTickCount -> EAX
0047798c  MOV EDX,dword ptr [0x007bb3a4] ; the overlay switch
00477992  MOV ECX,EAX
00477994  SUB ECX,dword ptr [0x007bb394] ; ms since the window started
0047799a  TEST EDX,EDX
0047799c  JZ 0x004779b6
0047799e  CMP dword ptr [0x007bb3a0],0x0 ; the window is closed
004779a5  JNZ 0x004779b6
004779a7  MOV [0x007bb3a0],EAX           ; open it at this tick
004779ac  MOV dword ptr [0x007bb39c],0x0 ; and drop the skip count
004779b6  CMP ECX,0x3e8
004779bc  JA 0x004779ce                  ; a second has run
004779be  ADD dword ptr [0x007bb398],0x1 ; frames in this window
004779c5  ADD dword ptr [0x007bb39c],0x1
004779cc  JMP 0x004779e7
004779ce  MOV [0x007bb394],EAX           ; a new window starts here
004779d3  MOV EAX,[0x007bb398]
004779d8  MOV [0x007bb390],EAX           ; published frames-per-second
004779dd  MOV dword ptr [0x007bb398],0x0
004779e7  TEST EDX,EDX
004779e9  JNZ 0x004779f5
004779eb  MOV dword ptr [0x007bb3a0],EDX ; the switch is off: close the window
004779f1  MOV ESP,EBP
004779f3  POP EBP
004779f4  RET
```

With the switch off the counter block still runs and the function returns with
EAX holding the tick. With it on the body draws ten lines through
`FUN_004f6890` (renderer_debug_text, video-drivers.md's `+0xc8` slot), each with
an x, a y, a format and the words the format converts:

```text
004779f5  CALL 0x0044daf0                ; DAT_007a04b0, net-join.md
004779fa  MOV ECX,dword ptr [0x007bb390] ; the frames-per-second just published
00477a00  PUSH EAX
00477a01  PUSH ECX
00477a02  PUSH 0x6d721c                  ; "%d FPS  %d Skip"
00477a07  PUSH 0x2
00477a09  PUSH 0xa
00477a0b  CALL 0x004f6890
```

The words go through `FUN_004f6890`'s `[EBP+0x14]`, the block the thunk hands to
the driver's own entry, so a line's converted words follow its format on the
stack. `GlobalMemoryStatus` fills a 0x20-byte block at `[EBP-0x40]` and the two
memory lines shift its dwords by 20 and add 1:

```text
00477a31  MOV dword ptr [EBP + -0x40],0x20
00477a38  CALL dword ptr [0x006cc1f4]    ; GlobalMemoryStatus(EDX = &[EBP-0x40])
00477a3e  MOV EAX,dword ptr [EBP + -0x38] ; dwTotalPhys
00477a43  SUB EAX,dword ptr [EBP + -0x34] ; less dwAvailPhys
00477a46  SHR ECX,0x14
00477a49  ADD ECX,0x1
00477a4c  PUSH ECX
00477a4d  SHR EAX,0x14
00477a50  ADD EAX,0x1
00477a53  PUSH EAX
00477a54  PUSH 0x6d7204                  ; "Phys:%d/%dm"
```

The video mode comes from `FUN_004f5140` (renderer_mode, video-drivers.md) and
picks one of seven words through the table at `0x477bbc`:

```text
00477a8c  CALL 0x004f5140
00477a91  ADD EAX,-0x1
00477a94  CMP EAX,0x6
00477a97  JA 0x00477ae5                  ; "Unknown" at 0x6cc780
00477a99  JMP dword ptr [EAX*0x4 + 0x477bbc]
```

The chosen word is `sprintf`'d into the 0x20-byte buffer at `[EBP-0x20]` and
drawn as `"Video: %s"`. The last five lines sit behind `DAT_007bb3ac`, the flag
`/fps` sets (chat-commands.md), and the sequence ends with the one-byte stub
`FUN_00481850` (debug-overlay-noop.md) and `FUN_00477760`.

## The oracle

Every callee is hooked, so the run records what the function asks for and the
model repeats it: the tick, the eleven value getters in the order the body calls
them, `GlobalMemoryStatus`, the ten debug-text lines with the words each format
converts, the `sprintf` of the mode word, the stub and the closing call. The
five counter globals come back as they were left. EAX is the frames the
rollover published, or the tick when the window stayed open, on the switch-off
path, and the last hook's answer once the body runs. EBX and EBP come back as
they went in and the ESP is the one a plain `RET` leaves.

The mode words hold no conversion spec, so the text `sprintf` renders is the
word itself; the model writes it into the buffer the same way the hook reads it
back through the `"Video: %s"` line.

Cases cover the window on both sides of 0x3e8 ms, the window opening and
closing, the switch off, the tail flag set, and the mode table's seven words
plus the two arms that fall through to "Unknown". `--mutation-check` plants one
defect at a time in the model, and `CLAIMS` lists them.

`d2d` keeps its own overlay (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x477980
NAME = "debug_overlay_frame"

TICK_IMPORT = 0x6CC260         # GetTickCount, the frame's clock
MEM_IMPORT = 0x6CC1F4          # GlobalMemoryStatus, the Phys/Page block

SKIP_GET = 0x44DAF0            # DAT_007a04b0, net-join.md
PING_GET = 0x44CE60            # DAT_007a04a4
MODE_GET = 0x4F5140            # DAT_007c8cb0, renderer_mode
TEXT = 0x4F6890                # renderer_debug_text, video-drivers.md +0xc8
SPRINTF = 0x6823FD             # the CRT's sprintf, plain RET
GFX_GET = 0x46F980             # DAT_007a8914
COF_USED_GET = 0x46F990        # DAT_007a8918
COF_TOTAL_GET = 0x46F9A0       # DAT_007a891c
ASYNC_GET = 0x40ABE0           # the stock body is XOR EAX,EAX; RET
SPRITE_USED_GET = 0x5FEE10     # DAT_0089db68
SPRITE_TOTAL_GET = 0x5FEE40    # DAT_0089db64
CEL_USED_GET = 0x5FEE60        # DAT_0088db28
CEL_TOTAL_GET = 0x5FEE70       # DAT_0088db24
NOOP = 0x481850                # debug_overlay_noop
TAIL = 0x477760

GETTERS = ((SKIP_GET, "skip"), (PING_GET, "ping"), (MODE_GET, "mode"),
           (GFX_GET, "gfx"), (COF_TOTAL_GET, "cof_total"), (COF_USED_GET, "cof_used"),
           (SPRITE_TOTAL_GET, "sprite_total"), (SPRITE_USED_GET, "sprite_used"),
           (ASYNC_GET, "async"), (CEL_TOTAL_GET, "cel_total"), (CEL_USED_GET, "cel_used"))

FPS_LAST = 0x7BB390            # the frames of the window that just closed
TICK_BASE = 0x7BB394           # the tick the window started at
FRAMES = 0x7BB398              # frames counted in the open window
SKIPS = 0x7BB39C               # frames counted since the overlay opened
OPENED = 0x7BB3A0              # the tick the overlay opened at, 0 while closed
ENABLED = 0x7BB3A4             # /framerate flips it (chat-commands.md)
TAIL_OFF = 0x7BB3AC            # /fps sets it: the memory lines stay off

WINDOW_MS = 0x3E8              # one second, unsigned
MEM_BLOCK = 0x20               # dwLength the caller presets, and the block's size
X_LEFT, X_RIGHT, X_VIDEO = 0xA, 0xA0, 0x1F4
Y_TOP = 0x2
Y_SECOND = 0x10
MEM_Y = (0x78, 0x84, 0x90, 0x9C, 0xA8)
CALL_LIMIT = 100_000
ESP_AFTER_RET = emu.STACK + emu.STACK_SIZE - 0x1000

F_FPS = "%d FPS  %d Skip"
F_PING = "Ping: %d"
F_PHYS = "Phys:%d/%dm"
F_PAGE = "Page:%d/%dm"
F_VIDEO = "Video: %s"
F_GFX = "GFX Memory->%i"
F_COF = "COF Memory->%i of %i"
F_SPRITE = "Sprite Cache Memory->%i of %i"
F_ASYNC = "Async Files->%i"
F_CEL = "CelData Cache Memory->%i of %i"
MODE_WORDS = ("Software", "Software", "DirectDraw", "Glide", "OpenGL", "Direct3D",
              "RAVE")
UNKNOWN = "Unknown"


def _u32(value):
    return value & 0xFFFFFFFF


def _reg(e, name):
    return _u32(e.mu.reg_read(UC_X86_REG_EDX if name == "EDX" else UC_X86_REG_ESP))


def _specs(fmt):
    """The conversion letters of a format string, in order."""
    out, i = [], 0
    while i < len(fmt):
        if fmt[i] == "%":
            j = i + 1
            while j < len(fmt) and fmt[j] in "0123456789.-+ #hlL":
                j += 1
            if j < len(fmt):
                out.append(fmt[j])
                i = j + 1
                continue
        i += 1
    return out


class CaseFailure(Exception):
    """One case that does not match the model."""


def build(seed, **overrides):
    """One case: the counters' starting values, the answers of the eleven getters
    and the seven dwords GlobalMemoryStatus writes."""
    rng = random.Random(seed)
    cfg = {"now": rng.getrandbits(32), "fps_last": rng.getrandbits(32),
           "tick_base": rng.getrandbits(32), "frames": rng.getrandbits(32),
           "skips": rng.getrandbits(32), "opened": rng.getrandbits(32),
           "enabled": rng.choice((0, 1, 0x80000000)),
           "tail_off": rng.choice((0, 0, 1, 0x40)),
           "skip": rng.getrandbits(32), "ping": rng.getrandbits(32),
           "mode": rng.choice(tuple(range(0, 10)) + (0, 8, 0x7FFFFFFF)),
           "mem": tuple(rng.getrandbits(32) for _ in range(7)),
           "gfx": rng.getrandbits(32), "cof_used": rng.getrandbits(32),
           "cof_total": rng.getrandbits(32), "sprite_used": rng.getrandbits(32),
           "sprite_total": rng.getrandbits(32), "cel_used": rng.getrandbits(32),
           "cel_total": rng.getrandbits(32), "async": rng.getrandbits(32)}
    cfg.update(overrides)
    return cfg


class Rig:
    """One emulator for many runs; the eleven getters, the two imports and the
    five closers are the oracle's, the counter block is game.exe's."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.cfg = None
        for addr, key in GETTERS:
            machine.hook(addr, self._getter(key), 0)
        machine.hook(TEXT, self.text, 0)
        machine.hook(SPRINTF, self.sprintf, 0)
        machine.hook(NOOP, self.noop, 0)
        machine.hook(TAIL, self.tail, 0)
        machine.slots[machine.r32(TICK_IMPORT)] = ("GetTickCount", self.tick)
        machine.slots[machine.r32(MEM_IMPORT)] = ("GlobalMemoryStatus", self.mem_status)

    def _getter(self, key):
        def hook(_e):
            self.events.append(("get", key))
            return self.cfg[key]
        return hook

    def tick(self, _e):
        self.events.append(("tick",))
        return self.cfg["now"], 0

    def mem_status(self, e):
        block = e.r32(e.mu.reg_read(UC_X86_REG_ESP) + 4)
        e.mu.mem_write(block, struct.pack("<8I", MEM_BLOCK, *self.cfg["mem"]))
        self.events.append(("mem",))
        return 0, 1

    def text(self, e):
        x, y, fmt = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
        line = e.cstr(fmt)
        words = [_u32(e.arg(3 + i)) for i in range(len(_specs(line)))]
        values = tuple(e.cstr(word) if spec == "s" else word
                       for spec, word in zip(_specs(line), words, strict=True))
        self.events.append(("text", x, y, line, values))
        return 0

    def sprintf(self, e):
        buffer, fmt = _u32(e.arg(0)), _u32(e.arg(1))
        word = e.cstr(fmt)
        e.mu.mem_write(buffer, word.encode("latin-1") + b"\0")
        self.events.append(("sprintf", word))
        return 0

    def noop(self, _e):
        """0x481850, debug_overlay_noop: the call is recorded, the answer is 0."""
        self.events.append(("noop",))
        return 0

    def tail(self, _e):
        """0x477760, the tail's closing call."""
        self.events.append(("tail",))
        return 0

    def prepare(self, cfg):
        self.cfg = cfg
        self.events = []
        m = self.machine
        for addr, key in ((FPS_LAST, "fps_last"), (TICK_BASE, "tick_base"),
                          (FRAMES, "frames"), (SKIPS, "skips"), (OPENED, "opened"),
                          (ENABLED, "enabled"), (TAIL_OFF, "tail_off")):
            m.w32(addr, _u32(cfg[key]))

    def snapshot(self):
        m = self.machine
        return {"events": list(self.events),
                "eax": _u32(m.mu.reg_read(UC_X86_REG_EAX)),
                "ebx": _u32(m.mu.reg_read(UC_X86_REG_EBX)),
                "ebp": _u32(m.mu.reg_read(UC_X86_REG_EBP)),
                "esp": _u32(m.mu.reg_read(UC_X86_REG_ESP)),
                "eip": _u32(m.mu.reg_read(UC_X86_REG_EIP)),
                "globals": tuple(_u32(m.r32(a)) for a in
                                 (FPS_LAST, TICK_BASE, FRAMES, SKIPS, OPENED))}

    def run(self, cfg):
        self.prepare(cfg)
        self.machine.call(FUNC, limit=CALL_LIMIT)
        return self.snapshot()


def _megabytes(total, avail):
    """A memory line's two words: the bytes in use and the bytes left, each
    shifted by 20 and raised by one."""
    return ((_u32(total - avail) >> 20) + 1) & 0xFFFFFFFF, ((total >> 20) + 1) & 0xFFFFFFFF


def mode_word(mode):
    """The word the table at 0x477bbc names for a driver mode: the mode minus
    one indexes seven words, anything else is "Unknown"."""
    index = _u32(mode - 1)
    return MODE_WORDS[index] if index <= 6 else UNKNOWN


GLOBAL_INDEX = {"fps_last": 0, "tick_base": 1, "frames": 2, "skips": 3, "opened": 4}


def model(cfg, claim=None):
    """What the function should do, from the disassembly and the case only."""
    def off(name):
        return claim == name

    now = _u32(cfg["now"])
    fps, base = _u32(cfg["fps_last"]), _u32(cfg["tick_base"])
    frames, skips, opened = _u32(cfg["frames"]), _u32(cfg["skips"]), _u32(cfg["opened"])
    enabled, tail_off = cfg["enabled"], _u32(cfg["tail_off"])
    events = [("tick",)]
    eax = now                       # the tick, until a rollover reloads EAX

    if enabled and (opened == 0 or off("open_guard_ignored")):
        if not off("opened_not_set"):
            opened = now
        if not off("open_skips_not_cleared"):
            skips = 0
    if _u32(now - base) > WINDOW_MS or off("window_threshold_off_by_one") and \
            _u32(now - base) == WINDOW_MS:
        if not off("tick_base_not_updated"):
            base = now
        if not off("fps_not_published"):
            fps = frames
        eax = frames                # 0x4779d3: MOV EAX,[0x7bb398]
        if off("frames_not_reset"):
            pass
        elif off("frames_reset_to_one"):
            frames = 1
        else:
            frames = 0
        if off("skips_reset_on_roll"):
            skips = 0
    else:
        if not off("frames_not_counted"):
            frames = _u32(frames + 1)
        if not off("skips_not_counted"):
            skips = _u32(skips + 1)

    if not enabled and not off("body_runs_when_disabled"):
        return {"events": events,
                "eax": 0 if off("eax_is_zero_when_disabled") else eax,
                "ebx": 0, "ebp": 0,
                "esp": ESP_AFTER_RET + (4 if off("esp_off_by_four") else 0),
                "eip": emu.RET_MAGIC,
                "globals": (fps, base, frames, skips,
                            opened if off("open_tick_not_cleared") else 0)}

    events.append(("get", "skip"))
    events.append(("text", X_LEFT, Y_TOP, F_FPS,
                   (_u32(fps + 1) if off("skip_word_off_by_one") else fps,
                    _u32(cfg["skip"]))))
    events.append(("get", "ping"))
    events.append(("text", X_LEFT if off("ping_x_wrong") else X_RIGHT, Y_TOP,
                   F_PING, (_u32(cfg["ping"]),)))
    if not off("mem_call_dropped"):
        events.append(("mem",))
    (_load, total_phys, avail_phys, total_page, avail_page, _virtual, _avail) = cfg["mem"]
    if off("phys_used_wrong"):
        used, total = _megabytes(avail_phys, avail_phys)
    elif off("phys_shift_wrong"):
        used = ((_u32(total_phys - avail_phys) >> 16) + 1) & 0xFFFFFFFF
        total = ((total_phys >> 16) + 1) & 0xFFFFFFFF
    else:
        used, total = _megabytes(total_phys, avail_phys)
    events.append(("text", X_LEFT, Y_SECOND, F_PHYS, (used, total)))
    used, total = _megabytes(total_page, avail_page)
    if off("page_order_swapped"):
        used, total = total, used
    events.append(("text", X_RIGHT, Y_SECOND, F_PAGE, (used, total)))

    events.append(("get", "mode"))
    word = mode_word(cfg["mode"])
    if off("mode_index_off_by_one"):
        word = MODE_WORDS[_u32(cfg["mode"]) % 7]
    elif off("mode_names_swapped"):
        word = {"DirectDraw": "Glide", "Glide": "DirectDraw"}.get(word, word)
    elif off("unknown_arm_wrong") and word == UNKNOWN:
        word = MODE_WORDS[0]
    if not off("sprintf_dropped"):
        events.append(("sprintf", word))
    events.append(("text", X_LEFT if off("video_x_wrong") else X_VIDEO, Y_TOP,
                   F_VIDEO, (word,)))

    gated = bool(tail_off)
    if off("tail_gate_inverted"):
        gated = not gated
    if gated and not off("tail_always_run"):
        out = {"events": events, "eax": 0, "ebx": 0, "ebp": 0,
               "esp": ESP_AFTER_RET + (4 if off("esp_off_by_four") else 0),
               "eip": emu.RET_MAGIC, "globals": (fps, base, frames, skips, opened)}
        return out

    if not off("gfx_line_dropped"):
        events.append(("get", "gfx"))
        events.append(("text", X_LEFT, MEM_Y[0], F_GFX, (_u32(cfg["gfx"]),)))
    for key in (("cof_used", "cof_total") if off("cof_order_swapped")
                else ("cof_total", "cof_used")):
        events.append(("get", key))
    events.append(("text", X_LEFT, MEM_Y[1], F_COF,
                   (0 if off("cof_used_wrong") else _u32(cfg["cof_used"]),
                    _u32(cfg["cof_total"]))))
    for key in (("sprite_used", "sprite_total") if off("sprite_order_swapped")
                else ("sprite_total", "sprite_used")):
        events.append(("get", key))
    events.append(("text", X_LEFT, MEM_Y[2], F_SPRITE,
                   (_u32(cfg["sprite_used"]), _u32(cfg["sprite_total"]))))
    if not off("async_line_dropped"):
        events.append(("get", "async"))
        events.append(("text", X_LEFT, MEM_Y[3], F_ASYNC,
                       (_u32(cfg["async"] + 1) if off("async_value_wrong")
                        else _u32(cfg["async"]),)))
    for key in (("cel_used", "cel_total") if off("cel_order_swapped")
                else ("cel_total", "cel_used")):
        events.append(("get", key))
    events.append(("text", X_LEFT, MEM_Y[4], F_CEL,
                   (_u32(cfg["cel_used"]), _u32(cfg["cel_total"]))))
    if not off("noop_dropped"):
        events.append(("noop",))
    if not off("tail_dropped"):
        events.append(("tail",))
    return {"events": events, "eax": 0, "ebx": 0, "ebp": 0,
            "esp": ESP_AFTER_RET + (4 if off("esp_off_by_four") else 0),
            "eip": emu.RET_MAGIC, "globals": (fps, base, frames, skips, opened)}


def verify(rig, cfg, machine, claim=None):
    """Run one case and compare the run with the model, field by field."""
    got = rig.run(cfg)
    want = model(cfg, claim)
    for key in ("events", "globals", "eax", "ebx", "ebp", "esp", "eip"):
        if got[key] != want[key]:
            raise CaseFailure(f"{_describe(key, got[key], want[key])}")
    if got["eip"] != emu.RET_MAGIC:
        raise CaseFailure(f"the run did not return: eip=0x{got['eip']:08x}")


def _describe(key, got, want):
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"events: count got={len(got)} want={len(want)}"
    if key == "globals":
        for name, i in GLOBAL_INDEX.items():
            if got[i] != want[i]:
                return f"globals {name}: got=0x{got[i]:08x} want=0x{want[i]:08x}"
    return f"{key}: got=0x{got:08x} want=0x{want:08x}" if isinstance(got, int) \
        else f"{key}: got={got!r} want={want!r}"


MEM = (50, 0x40000000, 0x00100000, 0x80000000, 0x00200000, 0x90000000, 0x00400000)
COLD = dict(now=0x1000, tick_base=0x1000, frames=0, skips=0, opened=0, mem=MEM)
RUNNING = dict(now=0x2000, tick_base=0x1000, frames=57, skips=9, opened=0x500, mem=MEM)
TAIL_ON = dict(now=0x200, tick_base=0x200, frames=0, skips=1, opened=0x100,
              enabled=1, tail_off=0, mem=MEM)

FIXED = (
    ("cold_open", dict(COLD, enabled=1, tail_off=0, mode=1)),
    ("window_rolls", dict(RUNNING, enabled=1, tail_off=0, mode=3)),
    ("window_exact", dict(now=0x13E8, tick_base=0x1000, frames=12, skips=3,
                          opened=0x900, enabled=1, tail_off=0, mode=4, mem=MEM)),
    ("window_under", dict(now=0x13E7, tick_base=0x1000, frames=12, skips=3,
                          opened=0x900, enabled=1, tail_off=0, mode=5, mem=MEM)),
    ("disabled_open", dict(RUNNING, enabled=0, tail_off=0, mode=6)),
    ("disabled_cold", dict(now=0x100, tick_base=0x100, frames=0, skips=0, opened=0,
                           enabled=0, tail_off=0, mode=7, mem=MEM)),
    ("reopen", dict(now=0x800, tick_base=0x800, frames=0, skips=99, opened=0,
                    enabled=1, tail_off=0, mode=2, mem=MEM)),
    ("tail_gated", dict(now=0x900, tick_base=0x900, frames=0, skips=2, opened=0x100,
                        enabled=1, tail_off=1, mode=1, mem=MEM)),
    ("tail_gated_cold", dict(COLD, enabled=1, tail_off=1, mode=6)),
    ("mode_one", dict(TAIL_ON, mode=1)),
    ("mode_two", dict(TAIL_ON, mode=2)),
    ("mode_three", dict(TAIL_ON, mode=3)),
    ("mode_four", dict(TAIL_ON, mode=4)),
    ("mode_five", dict(TAIL_ON, mode=5)),
    ("mode_six", dict(TAIL_ON, mode=6)),
    ("mode_seven", dict(TAIL_ON, mode=7)),
    ("mode_zero", dict(TAIL_ON, mode=0)),
    ("mode_nine", dict(TAIL_ON, mode=9)),
    ("wrap_base", dict(now=0x10, tick_base=0xFFFFF000, frames=5, skips=7, opened=0x20,
                       enabled=1, tail_off=0, mode=4, mem=MEM)),
    ("big_counters", dict(now=0x100, tick_base=0x100, frames=0xFFFFFFFF,
                          skips=0xFFFFFFFF, opened=1, enabled=1, tail_off=0,
                          mode=3, mem=MEM)),
)


CLAIMS = (
    "window_threshold_off_by_one", "tick_base_not_updated", "fps_not_published",
    "frames_not_reset", "frames_reset_to_one", "frames_not_counted",
    "skips_not_counted", "skips_reset_on_roll", "open_skips_not_cleared",
    "open_guard_ignored", "opened_not_set", "open_tick_not_cleared",
    "body_runs_when_disabled", "skip_word_off_by_one", "ping_x_wrong",
    "mem_call_dropped", "phys_used_wrong", "phys_shift_wrong",
    "page_order_swapped", "mode_index_off_by_one", "mode_names_swapped",
    "unknown_arm_wrong", "sprintf_dropped", "video_x_wrong", "tail_gate_inverted",
    "tail_always_run", "gfx_line_dropped", "cof_order_swapped", "cof_used_wrong",
    "sprite_order_swapped", "cel_order_swapped", "async_line_dropped",
    "async_value_wrong", "noop_dropped", "tail_dropped", "esp_off_by_four",
    "eax_is_zero_when_disabled",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for name, overrides in FIXED:
        cfg = build(args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()