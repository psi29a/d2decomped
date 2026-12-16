# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041b280 (sfile_open_wave_stream) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sfile_open_wave_stream.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041b280

FUN_0041b280 (`0x41b280..0x41b641`, 962 bytes, seven stack dwords at
[EBP+8]..[EBP+0x20], `ret 0x1c`) opens a WAVE file as a Storm audio stream:

1. A zero size gives error 0x57, and a null Storm API table (`DAT_00778f20`)
   gives 0x85100071, both before the section is entered.
2. Under the section (`DAT_00779068`) the handle is stored back through the
   handle-slot helper `FUN_00415950` (stock code, answer 1), a stream already
   open on the handle is closed (`FUN_0041a990`), and the flag gate runs:
   `(DAT_00779058 | flags) & 1`, or `+0x110 == -1` with a member at `+0x114`.
   The gate failing gives 0x8510006f. The default buffer size
   (`DAT_007790a0`) falls back to 0x4000, `DAT_00779038` takes it, a null
   `DAT_00779050` is filled by SMemAlloc (`FUN_00413020`, line 0xc5d), and the
   member's own `+0x110` is raised from 0 or 1 to 2.
3. The size is rounded up to a multiple of `DAT_00779038` and lifted to at
   least twice it. The file is rewound, its first 12 bytes are read, and they
   must read "RIFF" at +0 and "WAVE" at +8.
4. The chunk finder `FUN_0041b210` (stock code) walks the chunks: it reads
   eight bytes, keeps the chunk whose fourcc is in EBX, writes the chunk size
   at [EDI] and the position after the header at [EDI+4], and answers 1. The
   "fmt " chunk's size must be above 0xf, then 16 bytes are read at it, a
   third seek lands on "data", and that chunk's size and position fill the
   record.
5. `param_4 % data chunk size` is the skip. A null seventh argument builds a
   0x14-byte request (0x14, 0x80 or 0xa0 with flag 0x20, 0x40 when flag 0x40,
   the size, 0, the format block) and runs the API's slot +0xc with it
   (`ret 0x10`); a null answer leaves the call at 0.
6. The two limits go through the object's slots +0x3c and +0x40 when they are
   neither 0 nor 0x7fffffff. Under the section again `FUN_00419700` builds the
   `.?AUAUDIOSTREAM@@` record from the list at `0x708384`, sixteen fields are
   written into it, slot +0x34 runs, `+0x134` becomes 1, `+0x144` grows by
   one, the section is left, `FUN_0041a880` kicks the worker and
   `SetEvent(DAT_00779054)` wakes it. 1 comes back.

Each failure of step 3 and 4 reports 0xd through `FUN_0041c340`.

## The oracle

The file is a byte image the read and seek hooks walk, so the chunk finder
runs as stock code and its reads and seeks are logged. Fixed cases cover a
plain open with a callback object, a null seventh argument whose request the
API turns into one, the same request leaving it null, a zero size, a null API
table, a closed gate, a stream already open, a bad RIFF tag, a short image,
an fmt chunk at the floor, a member whose state is raised, and a null buffer
needing SMemAlloc. Random cases vary the size, the flags, the chunk sizes,
the image and the globals. The expectations are computed from the inputs and
the image before the call; the return value, the hook log, the record's
fields, the handle and the globals are compared afterwards.

`--mutation-check` bends one expectation per defect: `zero_size_code_bent`,
`api_guard_dropped`, `gate_skipped`, `buffer_default_dropped`,
`rounding_skipped`, `min_size_dropped`, `riff_check_dropped`,
`record_n_avg_wrong`, `record_size_wrong`, `data_position_wrong`,
`bits_flag_inverted`, `modulo_dropped`, `seek_method_bent`,
`request_word_bent`, `cb_size_set`, `stream_flag_missing`,
`count_not_raised`, `worker_kick_missing`, `set_event_missing`,
`callback_stop_missing`, `limit_gate_bent`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41B280
SEEK = 0x4165A0             # SFileSetFilePointer(handle, offset, high, method)
READ = 0x41AAD0             # SFileReadFileEx2(handle, buffer, count, ...)
READ5 = 0x41B050            # stock: ret 0x14, forwards five arguments to READ
FIND_CHUNK = 0x41B210       # stock: the chunk walker, fourcc in EBX, out in EDI
CLOSE_STREAM = 0x41A990
MEM_ALLOC = 0x413020
MEM_FILL = 0x41D300         # memset(destination, count)
STREAM_NEW = 0x419700       # the .?AUAUDIOSTREAM@@ record constructor
WORKER_KICK = 0x41A880
ERROR_REPORT = 0x41C340     # the last-error reporter (ret 4)

IAT_ENTER = 0x6CC218
IAT_LEAVE = 0x6CC214
IAT_SET_EVENT = 0x6CC130

G_API = 0x778F20
G_BUFFER_SIZE = 0x779038
G_DEFAULT_SIZE = 0x7790A0
G_BUFFER = 0x779050
G_EVENT = 0x779054
G_EXTRA = 0x779058
STREAM_LIST = 0x708384
BUFFER_FILE = 0x6CF084      # ".\SOURCE\SFILE.CPP"
BUFFER_LINE = 0xC5D
DEFAULT_SIZE = 0x4000
HANDLE_SIZE = 0x150
STREAM_SIZE = 0x50
CALL_LIMIT = 20000
LIMIT_NONE = 0x7FFFFFFF
# the record offsets the call writes
STREAM_FIELDS = (0x08, 0x10, 0x14, 0x18, 0x20, 0x24, 0x28, 0x2C, 0x30,
                 0x34, 0x38, 0x3C, 0x40, 0x44, 0x48, 0x4C)


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def build_image(cfg):
    """The bytes the read hook walks: a RIFF/WAVE header, then the chunks."""
    body = struct.pack("<HHIIHH", cfg["format_tag"], cfg["channels"], cfg["rate"],
                       cfg["n_avg"], cfg["align"], cfg["bits"])
    image = bytearray(b"RIFF" + struct.pack("<I", 0x1000) + b"WAVE")
    if cfg["riff_bad"] == 1:
        image[0:4] = b"XXXX"
    elif cfg["riff_bad"] == 2:
        image[8:12] = b"XXXX"
    if cfg["chunks"]:
        image += b"fmt " + struct.pack("<I", cfg["fmt_size"]) + body
        image += bytes(max(0, cfg["fmt_size"] - len(body)))
        if cfg["data_chunk"]:
            image += b"data" + struct.pack("<I", cfg["data_size"]) + bytes(cfg["data_size"])
    if cfg.get("short_image"):
        return bytes(image[:11])
    tail = cfg["trunc"]
    return bytes(image[:-tail] if tail else image)


def model(cfg, ctx, claim=None):
    """What stock code leaves behind, with `claim` bent into a defect."""
    out = {"eax": 0, "errors": [], "locks": [], "closes": [], "allocs": [], "fills": 0,
           "reads": [], "seeks": [], "dispatch": None, "callbacks": [], "kicks": 0,
           "events": [], "trace": [], "streams": [], "stream": None, "buffer_size": 0,
           "default": _u32(cfg["default_buf"]), "buffer": _u32(cfg["buf"]),
           "open": _u32(cfg["open_stream"]), "count": _u32(cfg["open_count"]),
           "sub": _u32(cfg["sub_state"])}
    image = build_image(cfg)
    pos = [0]

    def read(count):
        out["reads"].append(count)
        chunk = image[pos[0]:pos[0] + count]
        if len(chunk) < count:
            return None
        pos[0] += count
        return chunk

    def seek(offset, method):
        if claim == "seek_method_bent":
            method = 0 if method == 1 else method
        out["seeks"].append((offset, method))
        base = 0 if method == 0 else (pos[0] if method == 1 else len(image))
        target = base + offset
        if target < 0 or target > len(image):
            return -1
        pos[0] = target
        return target

    def find(tag):
        for _ in range(256):
            head = read(8)
            if head is None:
                return None
            size = struct.unpack("<I", head[4:8])[0]
            if head[:4] == tag:
                at = seek(0, 1)
                return None if at == -1 else (size, at)
            if seek(size, 1) == -1:
                return None

    def fail():
        out["errors"].append(0xD)
        return out

    size = _u32(cfg["size"])
    if size == 0:
        out["errors"].append(0x57 if claim != "zero_size_code_bent" else 0x58)
        return out
    if not cfg["api"]:
        out["errors"].append(0x85100071 if claim != "api_guard_dropped" else 0)
        return out
    out["locks"] = ["in"]
    if cfg["open_stream"]:
        out["closes"].append(ctx["handle"])
    gate = bool((_u32(cfg["extra"]) | _u32(cfg["flags"])) & 1) or \
        (_u32(cfg["handle_state"]) == 0xFFFFFFFF and cfg["sub"])
    if claim == "gate_skipped":
        gate = True
    if not gate:
        out["errors"].append(0x8510006F)
        out["locks"].append("out")
        return out

    default = _u32(cfg["default_buf"]) or DEFAULT_SIZE
    out["default"] = default if claim != "buffer_default_dropped" else 0
    buffer_size = default
    out["buffer_size"] = buffer_size
    if not cfg["buf"]:
        out["allocs"].append((default, BUFFER_FILE, BUFFER_LINE, 0))
        out["buffer"] = ctx["alloc_block"]
    if cfg["sub"] and cfg["sub_state"] in (0, 1):
        out["sub"] = 2
    out["locks"].append("out")

    if claim != "rounding_skipped":
        rest = (buffer_size - 1) & size       # LEA eax,[ecx-1]; and eax,ebx
        if rest:
            size = size + (buffer_size - rest)
    if size < 2 * buffer_size and claim != "min_size_dropped":
        size = 2 * buffer_size

    seek(0, 0)
    head = read(12)
    if head is None or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        if claim == "riff_check_dropped":
            out["eax"] = 1
            return out
        return fail()

    fmt = find(b"fmt ")
    if fmt is None or fmt[0] <= 0xF:
        return fail()
    body = read(16)
    if body is None:
        return fail()
    if seek(_u32(cfg["fmt_size"] - 0x10), 1) == -1:
        return fail()
    data = find(b"data")
    if data is None:
        return fail()
    data_size, data_pos = data

    want = _u32(cfg["chunk_want"])
    skip = 0 if (want == 0 or claim == "modulo_dropped") else want % data_size
    fields = struct.unpack("<HHIIHH", body)
    made = ctx["made"]
    if not cfg["callback"]:
        word = 0xA0 if _u32(cfg["flags"]) & 0x20 else 0x80
        if claim == "request_word_bent":
            word = 0x80
        if _u32(cfg["flags"]) & 0x40:
            word |= 0x40
        out["fills"] = 1
        out["dispatch"] = (word, size, fields, 1 if claim == "cb_size_set" else 0)
        if not made:
            return out
    callback = made if not cfg["callback"] else ctx["callback"]
    out["streams"].append((STREAM_LIST, 2, 0, 0))

    def limits():
        for slot, key in ((0x3C, "limit_a"), (0x40, "limit_b")):
            value = _u32(cfg[key])
            if value not in (0, LIMIT_NONE) or claim == "limit_gate_bent":
                out["callbacks"].append((slot, value))

    limits()
    out["locks"] += ["in", "out"]
    n_avg = cfg["align"] if claim == "record_n_avg_wrong" else cfg["n_avg"]
    out["stream"] = {
        0x08: ctx["handle"],
        0x10: _u32(n_avg),
        0x14: (_u32(cfg["flags"]) >> 0x12) & 1,
        0x18: 0,
        0x20: data_pos + 8 if claim == "data_position_wrong" else data_pos,
        0x24: data_size,
        0x28: skip, 0x2C: skip, 0x30: skip,
        0x34: _u32(cfg["limit_a"]), 0x38: _u32(cfg["limit_b"]),
        0x3C: callback,
        0x40: size - 8 if claim == "record_size_wrong" else size,
        0x44: 0 if cfg["callback"] else 1,
        0x48: 0x80 if cfg["bits"] == 8 else 0,     # SETNZ/SUB 1/AND 0x80: set for 8-bit
        0x4C: 1}
    if claim == "bits_flag_inverted":
        out["stream"][0x48] = 0 if cfg["bits"] == 8 else 0x80
    out["open"] = _u32(cfg["open_stream"]) if claim == "stream_flag_missing" else 1
    out["count"] = _u32(cfg["open_count"]) if claim == "count_not_raised" else \
        _u32(cfg["open_count"]) + 1
    if claim != "callback_stop_missing":
        out["callbacks"].append((0x34, 0))
    out["kicks"] = 0 if claim == "worker_kick_missing" else 1
    out["events"] = [] if claim == "set_event_missing" else [_u32(cfg["event"])]
    out["trace"] = []
    if claim != "worker_kick_missing":
        out["trace"].append(("kick",))
    if claim != "set_event_missing":
        out["trace"].append(("set_event", _u32(cfg["event"])))
    out["eax"] = 1
    return out


def build(machine, seed, **overrides):
    cfg = {"name": "case", "size": 0x1234, "flags": 1, "chunk_want": 0,
           "limit_a": 0, "limit_b": 0, "callback": False, "api": True, "extra": 0,
           "open_stream": 0, "open_count": 3, "handle_state": 2, "sub": True,
           "sub_state": 0, "default_buf": 0x8000, "buf": 0, "event": 0x1234,
           "riff_bad": 0, "chunks": True,
           "data_chunk": True, "fmt_size": 18, "trunc": 0, "null_after": False,
           "format_tag": 1,
           "channels": 2, "rate": 22050, "n_avg": 44100, "align": 4, "bits": 8,
           "data_size": 0x400}
    cfg.update(overrides)
    return cfg


class Rig:
    def __init__(self, machine):
        self.m = machine
        self.image = b""
        self.pos = 0
        self.log = {}
        self.made = 0                 # what the API dispatch hands back
        self.stream_block = 0
        self.alloc_block = 0
        self.clear()

    def clear(self):
        self.log = {"errors": [], "locks": [], "closes": [], "allocs": [], "fills": [],
                    "reads": [], "seeks": [], "dispatch": [], "callbacks": [],
                    "kicks": [], "events": [], "streams": [], "trace": []}

    def slot(self, name, handler):
        addr = emu.STUB + 16 * (len(self.m.slots) + 1)
        self.m.slots[addr] = (name, handler)
        return addr

    def install(self):
        m = self.m

        def error_report(e):
            self.log["errors"].append(_u32(e.arg(0)))
            return 0

        def close_stream(e):
            self.log["closes"].append(_u32(e.arg(0)))
            return 0

        def mem_alloc(e):
            self.log["allocs"].append(tuple(_u32(e.arg(i)) for i in range(4)))
            return self.alloc_block

        def mem_fill(e):
            self.log["fills"].append((_u32(e.arg(0)), _u32(e.arg(1))))
            m.mu.mem_write(_u32(e.arg(0)), bytes(_u32(e.arg(1))))
            return 0

        def seek(e):
            offset, method = _u32(e.arg(1)), _u32(e.arg(3))
            self.log["seeks"].append((_u32(e.arg(0)), offset, _u32(e.arg(2)), method))
            base = 0 if method == 0 else (self.pos if method == 1 else len(self.image))
            target = base + offset
            if target < 0 or target > len(self.image):
                return _u32(-1)
            self.pos = target
            return target

        def read(e):
            buf, count = _u32(e.arg(1)), _u32(e.arg(2))
            self.log["reads"].append((_u32(e.arg(0)), buf, count))
            chunk = self.image[self.pos:self.pos + count]
            if len(chunk) < count:
                return 0
            m.mu.mem_write(buf, chunk)
            self.pos += count
            return 1

        def stream_new(e):
            ecx = _u32(m.mu.reg_read(UC_X86_REG_ECX))
            self.log["streams"].append((ecx, _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return self.stream_block

        def worker_kick(e):
            self.log["kicks"].append(1)
            self.log["trace"].append(("kick",))
            return 0

        def dispatch(e):
            request = tuple(_u32(e.r32(_u32(e.arg(1)) + 4 * i)) for i in range(5))
            block = request[4]
            fields = struct.unpack("<HHIIHH", m.read(block, 16)) if block else ()
            cb_size = _u32(m.r32(block + 0x10)) if block else 0
            out = _u32(e.arg(2))
            self.log["dispatch"].append((request, fields, cb_size, out))
            m.w32(out, self.made)
            return (1, 4)

        def callback(slot):
            def call(e):
                self.log["callbacks"].append((slot, _u32(e.arg(0)), _u32(e.arg(1))))
                return (0, 1)
            return call

        m.hook(ERROR_REPORT, error_report, 1)
        m.hook(CLOSE_STREAM, close_stream, 1)
        m.hook(MEM_ALLOC, mem_alloc, 4)
        m.hook(MEM_FILL, mem_fill, 2)
        m.hook(STREAM_NEW, stream_new, 3)
        m.hook(WORKER_KICK, worker_kick, 0)
        m.hook(SEEK, seek, 4)
        m.hook(READ, read, 7)

        def locked(kind):
            def call(e):
                self.log["locks"].append(kind)
                return (0, 1)
            return call

        def set_event(e):
            self.log["events"].append(_u32(e.arg(0)))
            self.log["trace"].append(("set_event", _u32(e.arg(0))))
            return (0, 1)

        for iat, name, handler in ((IAT_ENTER, "EnterCriticalSection", locked("in")),
                                   (IAT_LEAVE, "LeaveCriticalSection", locked("out")),
                                   (IAT_SET_EVENT, "SetEvent", set_event)):
            m.slots[m.r32(iat)] = (name, handler)

        self.api = m.alloc(0x10)
        self.cb = m.alloc(0x10)
        self.handle = m.alloc(HANDLE_SIZE)
        self.sub = m.alloc(0x200)
        api_vt, cb_vt = m.alloc(0x40), m.alloc(0x48)
        m.w32(self.api, api_vt)
        m.w32(self.cb, cb_vt)
        m.w32(api_vt + 0xC, self.slot("dispatch", dispatch))
        for offset, name in ((0x34, "stop"), (0x3C, "limit_a"), (0x40, "limit_b")):
            m.w32(cb_vt + offset, self.slot(name, callback(offset)))


def setup(machine, rig, cfg):
    machine.w32(G_API, rig.api if cfg["api"] else 0)
    machine.w32(G_EXTRA, _u32(cfg["extra"]))
    machine.w32(G_DEFAULT_SIZE, _u32(cfg["default_buf"]))
    machine.w32(G_BUFFER, _u32(cfg["buf"]))
    machine.w32(G_EVENT, _u32(cfg["event"]))
    machine.w32(G_BUFFER_SIZE, 0)
    machine.mu.mem_write(rig.handle, bytes(HANDLE_SIZE))
    machine.w32(rig.handle + 0x110, _u32(cfg["handle_state"]))
    machine.w32(rig.handle + 0x114, rig.sub if cfg["sub"] else 0)
    machine.w32(rig.handle + 0x134, _u32(cfg["open_stream"]))
    machine.w32(rig.handle + 0x144, _u32(cfg["open_count"]))
    if cfg["sub"]:
        machine.w32(rig.sub + 0x110, _u32(cfg["sub_state"]))
    rig.stream_block = machine.alloc(STREAM_SIZE + 8)
    seed = (rig.stream_block >> 2) & 0x7FFFFFFF
    for i in range((STREAM_SIZE + 8) // 4):
        machine.w32(rig.stream_block + 4 * i, (seed + i * 0x9E3779B9) & 0xFFFFFFFE | 1)
    rig.alloc_block = machine.alloc(0x100)
    rig.image = build_image(cfg)
    rig.pos = 0
    rig.made = 0 if cfg["null_after"] else rig.cb
    rig.clear()
    return {"handle": rig.handle, "callback": rig.cb if cfg["callback"] else 0,
            "made": rig.made, "alloc_block": rig.alloc_block,
            "junk": [machine.r32(rig.stream_block + off) for off in range(STREAM_SIZE + 8)]}


def verify(machine, rig, cfg, claim=None):
    ctx = setup(machine, rig, cfg)
    want = model(cfg, ctx, claim=claim)
    rig.clear()
    eax = _u32(machine.call(FUNC, ctx["handle"], _u32(cfg["size"]), _u32(cfg["flags"]),
                            _u32(cfg["chunk_want"]), _u32(cfg["limit_a"]),
                            _u32(cfg["limit_b"]), ctx["callback"], limit=CALL_LIMIT))
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"target did not return: eip=0x{machine.mu.reg_read(UC_X86_REG_EIP):08x}")
    base_sp = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base_sp:
        raise CaseFailure(f"ret 0x1c stack: ESP=0x{machine.mu.reg_read(UC_X86_REG_ESP):08x}, want 0x{base_sp:08x}")

    def require(label, got, expected):
        if got != expected:
            raise CaseFailure(f"{label}: got {got!r} want {expected!r}")

    require("return value", eax, want["eax"])
    require("error codes", rig.log["errors"], want["errors"])
    require("section", rig.log["locks"], want["locks"])
    require("closes", rig.log["closes"], want["closes"])
    require("SMemAlloc", rig.log["allocs"], want["allocs"])
    require("fills", len(rig.log["fills"]), want["fills"])
    require("reads", [c for (_, _, c) in rig.log["reads"]], want["reads"])
    require("seeks", [(o, meth) for (_, o, _, meth) in rig.log["seeks"]], want["seeks"])
    require("stream records", rig.log["streams"], want["streams"])
    require("worker kicks", len(rig.log["kicks"]), want["kicks"])
    require("SetEvent", rig.log["events"], want["events"])
    require("worker trace", rig.log["trace"], want["trace"])
    require("buffer size global", machine.r32(G_BUFFER_SIZE), want["buffer_size"])
    require("default size global", machine.r32(G_DEFAULT_SIZE), want["default"])
    require("buffer global", machine.r32(G_BUFFER), want["buffer"])
    if cfg["sub"]:
        require("member +0x110", machine.r32(rig.sub + 0x110), want["sub"])
    require("handle +0x134", machine.r32(rig.handle + 0x134), want["open"])
    require("handle +0x144", machine.r32(rig.handle + 0x144), want["count"])

    if want["dispatch"] is None:
        require("API dispatch", rig.log["dispatch"], [])
    else:
        require("API dispatch count", len(rig.log["dispatch"]), 1)
        words, fields, cb_size, out = rig.log["dispatch"][0]
        word, size, want_fields, want_cb = want["dispatch"]
        require("request words", list(words[:4]), [0x14, word, size, 0])
        require("request block", words[4] != 0, True)
        require("format block", fields, want_fields)
        require("cb size", cb_size, want_cb)
        require("dispatch wrote the slot", machine.r32(out), ctx["made"])

    calls = [(slot, value) for (slot, _this, value) in rig.log["callbacks"]]
    require("callback calls", calls, want["callbacks"])
    for (_slot, this, _value) in rig.log["callbacks"]:
        require("callback object", this, ctx["callback"] or ctx["made"])

    if want["stream"] is None:
        for i, off in enumerate(range(STREAM_SIZE + 8)):
            require(f"record +{off:#x} untouched",
                    machine.r32(rig.stream_block + off), ctx["junk"][i])
    else:
        for off, value in sorted(want["stream"].items()):
            # +0x48 is a byte store, the three bytes above it keep their junk
            got = machine.r32(rig.stream_block + off)
            if off == 0x48:
                want_dword = (ctx["junk"][off] & 0xFFFFFF00) | (_u32(value) & 0xFF)
                require(f"record +{off:#x}", got, want_dword)
            else:
                require(f"record +{off:#x}", got, _u32(value))


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case {cfg['name']} failed: {err}") from None


FIXED = (
    ("plain", {}),
    ("with_callback", {"callback": True, "limit_a": 0x100, "limit_b": 0x200,
                       "chunk_want": 0x1234}),
    ("no_callback_made", {"flags": 0x21, "limit_a": 1}),
    ("no_callback_null", {"null_after": True}),
    ("zero_size", {"size": 0}),
    ("no_api", {"api": False}),
    ("gate_closed", {"flags": 0, "extra": 0, "handle_state": 2}),
    ("gate_by_member", {"flags": 0, "handle_state": 0xFFFFFFFF}),
    ("already_open", {"open_stream": 1, "open_count": 7}),
    ("bad_riff", {"riff_bad": 1}),
    ("bad_wave", {"riff_bad": 2}),
    ("short_image", {"short_image": True}),
    ("truncated_payload", {"trunc": 0x40}),
    ("no_chunks", {"chunks": False}),
    ("tiny_fmt", {"fmt_size": 8}),
    ("no_data_chunk", {"data_chunk": False}),
    ("member_state", {"sub_state": 1}),
    ("buffer_alloc", {"default_buf": 0, "buf": 0}),
    ("loop_flag", {"flags": (1 << 0x12) | 0x20 | 0x40 | 1, "callback": True,
                   "limit_b": LIMIT_NONE}),
    ("no_member", {"sub": False, "flags": 1}),
)


def random_cfg(machine, rng, name):
    """A case whose knobs are drawn at random."""
    cfg = build(machine, rng.randrange(1 << 30), name=name)
    cfg["size"] = rng.randrange(1, 0x40000)
    cfg["flags"] = rng.randrange(0xFFFF) | rng.choice((1, 0))
    cfg["chunk_want"] = rng.randrange(0x10000)
    cfg["limit_a"] = rng.choice((0, LIMIT_NONE, rng.randrange(1, 0x10000)))
    cfg["limit_b"] = rng.choice((0, LIMIT_NONE, rng.randrange(1, 0x10000)))
    cfg["callback"] = rng.randrange(2) == 0
    cfg["null_after"] = rng.randrange(4) == 0
    cfg["api"] = rng.randrange(20) != 0
    cfg["open_stream"] = rng.randrange(4) == 0
    cfg["open_count"] = rng.randrange(0x100)
    cfg["default_buf"] = rng.choice((0, 0x4000, 0x8000, 0x1000))
    cfg["buf"] = 0 if rng.randrange(2) else machine.alloc(0x100)
    cfg["handle_state"] = rng.choice((0, 1, 2, 0xFFFFFFFF))
    cfg["sub_state"] = rng.randrange(4)
    cfg["sub"] = rng.randrange(8) != 0
    cfg["extra"] = rng.randrange(4) == 0
    cfg["fmt_size"] = rng.choice((16, 18, 20, 0x24))
    cfg["bits"] = rng.choice((8, 16, 0))
    cfg["n_avg"] = rng.randrange(1, 0x10000)
    cfg["align"] = rng.randrange(1, 0x100)
    cfg["data_size"] = rng.randrange(1, 0x2000)
    cfg["trunc"] = rng.randrange(6) == 0
    cfg["data_chunk"] = rng.randrange(12) != 0
    cfg["chunks"] = rng.randrange(20) != 0
    cfg["riff_bad"] = rng.choice((0, 0, 0, 1, 2))
    return cfg


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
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
    rig.install()

    made = 0
    for name, over in FIXED:
        run_case(machine, rig, build(machine, 9_000_301 + made * 101, name=name, **over))
        made += 1

    rng = random.Random(args.seed)
    while made < args.count:
        run_case(machine, rig, random_cfg(machine, rng, f"random {made}"))
        made += 1
    print(f"ok: {made} cases for FUN_0041b280 sfile_open_wave_stream")

    if args.mutation_check:
        probes = random.Random(args.seed + 7777)
        claims = ("zero_size_code_bent", "api_guard_dropped", "gate_skipped",
                  "buffer_default_dropped", "rounding_skipped", "min_size_dropped",
                  "riff_check_dropped", "record_n_avg_wrong", "record_size_wrong",
                  "data_position_wrong", "bits_flag_inverted", "modulo_dropped",
                  "seek_method_bent", "request_word_bent", "cb_size_set",
                  "stream_flag_missing", "count_not_raised", "worker_kick_missing",
                  "set_event_missing", "callback_stop_missing", "limit_gate_bent")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:
                if probe < len(FIXED):
                    name, over = FIXED[probe]
                    cfg = build(machine, 9_000_301 + probe * 101, name=name, **over)
                else:
                    cfg = random_cfg(machine, probes, f"probe {probe}")
                    if probe % 3 == 0:
                        cfg["callback"] = False
                        cfg["flags"] |= 0x20
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0041b280.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()