# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00408900 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python error_class_report.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00408900

`FUN_00408900` is the report body of Src/ErrorManager.cpp (297 bytes,
0x408900..0x408a30). It takes four words and reads the words behind them as
the arguments of the format:

    00408903  MOV EAX,0x2008
    00408908  CALL 0x006831b0            ; __alloca_probe: two 0x1000 buffers
    00408918  MOV EBX,[EBP + 0x8]        ; the error class
    00408920  MOV EDI,[EBP + 0xc]        ; the file
    0040892d  MOV ESI,[EBP + 0x10]       ; the line
    0040892a  MOV EAX,[EBP + 0x14]       ; the format

1. A class of 0xa takes the file from `0x6cd068` (`".\\Src\\ErrorManager.cpp"`).
2. `error_reentry_log` (0x4088c0, `ret 4`) runs with the file, the line and the
   format word; an answer that is not 0 leaves at the epilogue.
3. `DAT_0074f0c8`, the flag `FUN_00407ff0` returns, is set to 1, and a null
   format word becomes `0x6ccbd4` (`"<no reason given>"`).
4. `FUN_00410740` logs `0x6cc837` (`""`) under the format `0x6ffc58` (`"%s"`)
   with the text `0x6cd278` (`"---finished error callback---\n"`), then
   `log_shutdown` (0x40f960) runs.
5. The classes 2, 5 and 6 keep that flag up; the others clear it at 0x408a0e.
6. `FUN_004013a0` (`IsDebuggerPresent() == 1`, win32.tsv) skips the report.
7. The reason format fills the buffer at `[EBP-0x1004]`; `FUN_00408000` returns
   a tail of the file; `"[%s] (%s) failed at %s(%i)"` (0x6cd25c) fills the
   buffer at `[EBP-0x2004]` from the class name the table at `0x706654` gives,
   the reason, that tail and the line; `FUN_00408660` (the Storm error function
   `SErrSetBlizzardErrorFunction` installs, `ret 0x10`) takes both buffers.
8. The epilogue is the `__security_check_cookie` pair.

## The oracle

The run is game.exe's own code with the six calls it makes hooked: the reentry
log, the log record, the log shutdown, the debugger check, the variadic
formatter 0x413a40 and the Storm error function. The stack probe 0x6831b0 and
`FUN_00408000` run for real, so the path tail comes from game.exe's own strlen
and its own `DAT_0074f0d4`. The formatter is hooked because the CRT vsnprintf
behind 0x413a00 is slow and out of scope here; the model renders the same
conversions (`%s`, `%i`, `%%`) into the buffer the hook writes, so the box text
shows the class name the table gave, the reason and the file tail.

A case sets the class, a file string, a line, a format and its arguments, the
answer of the reentry log, the debugger answer, the crash flag to start with
and the path tail `FUN_00408000` keeps. The frame is predictable: `call` sets
ESP for the return address and the words, and `PUSH EBP` / `MOV EBP,ESP` fixes
EBP, so the model knows both buffer addresses and the cookie the epilogue
rebuilds. The observables are the hook events (each with the crash flag as the
body left it), the two whole 0x1000 buffers, the flag after the call, the tail
global and the cookie word. `--mutation-check` plants one defect at a time in
the model.

`d2d` has no counterpart: its fatal reports go to Sentry.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x408900
NAME = "error_class_report"

CRASH_FLAG = 0x74F0C8           # DAT_0074f0c8, what FUN_00407ff0 returns
TAIL_STRIP = 0x74F0D4           # DAT_0074f0d4, the path length FUN_00408000 drops
COOKIE_SEED = 0x749DE0          # DAT_00749de0, the __security_check_cookie seed
REENTRY = 0x4088C0              # error_reentry_log (ECX file, EDX line, the format), ret 4
LOG_RECORD = 0x410740           # (class word, format word, text), three stack words
LOG_SHUTDOWN = 0x40F960         # thunk to FUN_0040f8a0
IS_DEBUGGER = 0x4013A0          # IsDebuggerPresent() == 1
FORMAT = 0x413A40               # the variadic formatter (buffer, size, format, ...)
PATH_TAIL = 0x408000            # FUN_00408000: runs for real
STORM_ERROR = 0x408660          # the Storm error function, ret 0x10
COOKIE_CHECK = 0x681A48         # __security_check_cookie: its word in ECX

DEFAULT_FILE = 0x6CD068         # ".\Src\ErrorManager.cpp"
NO_REASON = 0x6CCBD4            # "<no reason given>"
BOX_FORMAT = 0x6CD25C           # "[%s] (%s) failed at %s(%i)"
CALLBACK_CLASS = 0x6CC837       # the empty string
CALLBACK_FORMAT = 0x6FFC58      # "%s"
CALLBACK_TEXT = 0x6CD278        # "---finished error callback---\n"
CLASS_TABLE = 0x706654          # the error class names
DEFAULT_CLASS = 0xA             # the class that takes the file from DEFAULT_FILE

BUF_REASON = -0x1004            # the reason buffer, from the frame pointer
BUF_BOX = -0x2004
BUF_SIZE = 0x1000
KEEP_CODES = (2, 5, 6)          # the classes that leave the crash flag up
STACK_FILL = 0xA5
STACK_WINDOW = 0x4000
LIMIT = 0x8000
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def _cstr(machine, ptr, limit=LIMIT):
    """A NUL-terminated string, read a chunk at a time: a buffer near the top of
    a region would fault on a read that runs past its end."""
    if ptr == 0:
        return b""
    out = bytearray()
    while len(out) < limit:
        chunk = bytes(machine.read(ptr + len(out), min(64, limit - len(out))))
        stop = chunk.find(b"\0")
        if stop >= 0:
            return bytes(out + chunk[:stop])
        out += chunk
    return bytes(out)


def _put(machine, data):
    """A NUL-terminated copy of data in the heap."""
    ptr = _u32(machine.alloc(len(data) + 8))
    machine.mu.mem_write(ptr, bytes(data) + b"\0")
    return ptr


def _frame(nargs):
    """The EBP the body runs on: call() lays the return address and the words."""
    return _u32(emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (6 + nargs))


def _conversions(fmt):
    """The conversion characters of a format, in order."""
    out, at = [], 0
    while at < len(fmt):
        if fmt[at:at + 1] != b"%":
            at += 1
            continue
        if fmt[at + 1:at + 2] == b"%":
            at += 2
            continue
        out.append(fmt[at + 1:at + 2])
        at += 2
    return out


def _cformat(machine, fmt, args):
    """The conversions the cases use: %s a string pointer, %i a signed word."""
    out, index, at = [], 0, 0
    while at < len(fmt):
        char = fmt[at:at + 1]
        if char != b"%":
            out.append(char)
            at += 1
            continue
        conv = fmt[at + 1:at + 2]
        if conv == b"%":
            out.append(b"%")
            at += 2
            continue
        value = args[index]
        index += 1
        out.append(value if isinstance(value, bytes) else
                   _cstr(machine, value) if conv == b"s" else str(_s32(value)).encode())
        at += 2
    return b"".join(out)


def _written(text, size=BUF_SIZE):
    """The bytes a formatter leaves in a buffer of size for a text."""
    take = text[:max(0, size - 1)]
    return take + b"\0" + bytes([STACK_FILL]) * max(0, size - len(take) - 1)


def _untouched(saved=False):
    """A buffer no formatter ran on. The reason buffer ends at [EBP-8], where
    __alloca_probe saved ECX, so its last word holds that save."""
    return bytes([STACK_FILL]) * (BUF_SIZE - 4 if saved else BUF_SIZE) \
        + (b"\0" * 4 if saved else b"")


class Rig:
    """One emulator for many runs; the hooks record what the body asks for."""

    def __init__(self, machine):
        self.machine = machine
        self.cfg = None
        self.trace = []

    def install(self):
        m = self.machine
        rig = self

        def flag(e):
            return m.r32(CRASH_FLAG)

        def reentry(e):
            rig.trace.append(("reentry", _u32(m.mu.reg_read(UC_X86_REG_ECX)),
                              _u32(m.mu.reg_read(UC_X86_REG_EDX)), _u32(e.arg(0)), flag(e)))
            return rig.cfg["reentry"]

        def record(e):
            rig.trace.append(("log_record", _u32(e.arg(0)), _u32(e.arg(1)),
                              _u32(e.arg(2)), flag(e)))
            return 0

        def shutdown(e):
            rig.trace.append(("log_shutdown", flag(e)))
            return 0

        def debugger(e):
            rig.trace.append(("debugger", bool(rig.cfg["debugger"]), flag(e)))
            return 1 if rig.cfg["debugger"] else 0

        def form(e):
            buf, size, fmt = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
            if fmt == BOX_FORMAT:
                args = [_u32(e.arg(index)) for index in range(3, 7)]
            else:
                words = _u32(e.arg(3))
                args = [m.r32(words + 4 * index) for index in range(len(rig.cfg["args"]))]
            text = _cformat(m, _cstr(m, fmt), args)
            rig.trace.append(("format", _s32(_u32(buf - _u32(m.mu.reg_read(UC_X86_REG_EBP)))),
                              size, fmt, _written(text, size), flag(e)))
            m.mu.mem_write(buf, _written(text, size))
            return len(text)

        def storm(e):
            rig.trace.append(("storm", _u32(m.mu.reg_read(UC_X86_REG_ECX)),
                              _u32(m.mu.reg_read(UC_X86_REG_EDX)), _u32(e.arg(0)),
                              _u32(e.arg(1)), _u32(e.arg(2)), _u32(e.arg(3)), flag(e)))
            return 0

        def cookie(e):
            # the epilogue rebuilds the prologue's word, so this is the seed global
            rig.trace.append(("cookie", _u32(m.mu.reg_read(UC_X86_REG_ECX))))
            return 0

        m.hook(REENTRY, reentry, 1)
        m.hook(LOG_RECORD, record, 0)
        m.hook(LOG_SHUTDOWN, shutdown, 0)
        m.hook(IS_DEBUGGER, debugger, 0)
        m.hook(FORMAT, form, 0)
        m.hook(STORM_ERROR, storm, 4)
        m.hook(COOKIE_CHECK, cookie, 0)

    def run(self, cfg):
        m = self.machine
        self.cfg = cfg
        m.mu.mem_write(emu.STACK + emu.STACK_SIZE - STACK_WINDOW,
                       bytes([STACK_FILL]) * STACK_WINDOW)
        m.w32(CRASH_FLAG, cfg["crash"])
        m.w32(TAIL_STRIP, cfg["strip"])
        del self.trace[:]
        m.call(FUNC, cfg["code"], cfg["file"], cfg["line"], cfg["fmt"],
               *cfg["args"], limit=CALL_LIMIT)
        return list(self.trace)


def self_check(machine):
    """The path tail rule the model uses, against FUN_00408000 itself."""
    path = machine.put(b"C:\\Fog\\Src\\ErrorManager.cpp")
    for strip in (0, 1, 5, 0xE):
        machine.w32(TAIL_STRIP, strip)
        got = machine.call(PATH_TAIL, ecx=path, limit=CALL_LIMIT)
        if got != _u32(path + strip):
            raise SystemExit(f"the tail model is wrong for strip {strip}")
    machine.w32(TAIL_STRIP, 0)


def build(machine, seed, **overrides):
    """A class, a file, a line, a format with its arguments and the two answers."""
    rng = random.Random(seed)
    alphabet = b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 _-.\\:"
    formats = (b"disk full", b"", b"reason %i", b"%s at %i", b"a%%b %s",
               b"q" * 0x40, b"long " * 0x600, b"%s%s%s%s %i %i")

    def text():
        return bytes(rng.choice(alphabet) for _ in range(rng.choice((0, 2, 6, 20))))

    cfg = dict(code=rng.choice((0, 1, 2, 3, 5, 6, 7, 9, DEFAULT_CLASS)),
               file=None, line=rng.choice((0, 1, 0x8DE, -1, 0x7FFFFFFF)),
               fmt=rng.choice(formats + (0,)),
               args=[], reentry=rng.choice((0, 0, 0, 1)),
               debugger=rng.choice((0, 0, 0, 1)),
               crash=rng.choice((0, 0, 1)), strip=rng.choice((0, 0, 0, 1, 5)))
    cfg.update(overrides)

    cfg["line"] = _u32(cfg["line"])
    fmt = cfg["fmt"]
    cfg["fmt"] = 0 if fmt == 0 else _put(machine, fmt)
    cfg["args"] = [_put(machine, text()) if conv == b"s"
                   else rng.choice((0, 1, -1, 7, 0x8DE, 0x7FFFFFFF))
                   for conv in _conversions(_cstr(machine, cfg["fmt"]))]

    file = cfg["file"]
    if file is None:
        cfg["file"] = 0 if cfg["code"] == DEFAULT_CLASS else _put(machine, text())
    elif file != 0:
        cfg["file"] = _put(machine, file)
    return cfg


def model(cfg, machine, claim=None):
    """The events the run should produce; a claim plants one wrong rule the real
    code has to break."""
    nargs = len(cfg["args"])
    ebp = _frame(nargs)
    reason_at, box_at = _u32(ebp + BUF_REASON), _u32(ebp + BUF_BOX)
    reason_idle, box_idle = _untouched(saved=True), _untouched()
    live = cfg["crash"] if claim == "crash_flag_not_set" else 1
    events = []

    file = cfg["file"] if claim == "default_file_dropped" else \
        (DEFAULT_FILE if cfg["code"] == DEFAULT_CLASS else cfg["file"])
    events.append(("reentry", file, cfg["line"], cfg["fmt"], cfg["crash"]))
    if cfg["reentry"] and claim != "reentry_ignored":
        return events + [("cookie", machine.r32(COOKIE_SEED))], \
            (reason_idle, box_idle), cfg["crash"]

    if claim != "log_record_dropped":
        events.append(("log_record", CALLBACK_CLASS, CALLBACK_FORMAT, CALLBACK_TEXT, live))
    if claim != "shutdown_dropped":
        events.append(("log_shutdown", live))

    keep = cfg["code"] in KEEP_CODES and claim != "keep_code_dropped"
    events.append(("debugger", bool(cfg["debugger"]), live))

    if cfg["debugger"] and claim != "debugger_ignored":
        reason, box = reason_idle, box_idle
    else:
        fmt = NO_REASON if cfg["fmt"] == 0 and claim != "no_reason_dropped" else cfg["fmt"]
        reason_text = _cformat(machine, _cstr(machine, fmt), cfg["args"])
        reason = _written(reason_text)
        events.append(("format", BUF_REASON, BUF_SIZE, fmt, reason, live))

        stored = reason_text[:BUF_SIZE - 1]
        strip = 0 if claim == "strip_dropped" else cfg["strip"]
        index = cfg["code"] + 1 if claim == "class_index_off" else cfg["code"]
        box_fmt = NO_REASON if claim == "box_format_wrong" else BOX_FORMAT
        line = 0 if claim == "line_slot_wrong" else cfg["line"]
        box_text = _cformat(machine, _cstr(machine, box_fmt),
                            [machine.r32(CLASS_TABLE + 4 * index), stored,
                             _cstr(machine, _u32(file + strip)), line])
        box = _written(box_text)
        events.append(("format", BUF_BOX, BUF_SIZE, box_fmt, box, live))

        if claim != "storm_dropped":
            events.append(("storm", box_at, reason_at, 0, 0, cfg["line"], 0, live))

    events.append(("cookie", 0 if claim == "cookie_wrong" else machine.r32(COOKIE_SEED)))
    return events, (reason, box), (1 if keep else 0)


def verify(rig, cfg, machine, claim=None):
    want, buffers, flag = model(cfg, machine, claim)
    got = rig.run(cfg)
    if got != want:
        raise CaseFailure(f"events {got!r} want {want!r}")
    reason, box = buffers
    ebp = _frame(len(cfg["args"]))
    for offset, want_bytes in ((BUF_REASON, reason), (BUF_BOX, box)):
        at = _u32(ebp + offset)
        left = bytes(machine.read(at, BUF_SIZE))
        if left != want_bytes:
            step = next(i for i in range(BUF_SIZE) if left[i] != want_bytes[i])
            raise CaseFailure(f"the buffer at {offset:#x} differs at byte {step:#x}")
    slot = _u32(ebp - 4)
    if machine.r32(slot) != _u32(machine.r32(COOKIE_SEED) ^ ebp):
        raise CaseFailure("the reason buffer ran into the cookie slot")
    if machine.r32(CRASH_FLAG) != flag:
        raise CaseFailure(f"crash flag {machine.r32(CRASH_FLAG)} want {flag}")
    if machine.r32(TAIL_STRIP) != cfg["strip"]:
        raise CaseFailure(f"tail strip {machine.r32(TAIL_STRIP)} want {cfg['strip']}")


FIXED = (
    ("plain", dict(code=5, file=b".\\Src\\ErrorManager.cpp", line=0x8DE,
                   fmt=b"disk full", reentry=0, debugger=0, crash=0, strip=0)),
    ("default_file_class", dict(code=DEFAULT_CLASS, file=None, line=1, fmt=b"",
                                reentry=0, debugger=0, crash=0, strip=0)),
    ("no_reason", dict(code=2, file=b"Fog\\Src\\ErrorManager.cpp", line=7, fmt=0,
                       reentry=0, debugger=0, crash=1, strip=0)),
    ("reentry_stops", dict(code=5, file=b"a.cpp", line=3, fmt=b"boom", reentry=1,
                           debugger=0, crash=1, strip=0)),
    ("debugger_present", dict(code=6, file=b"a.cpp", line=3, fmt=b"boom", reentry=0,
                              debugger=1, crash=0, strip=0)),
    ("keep_class_two", dict(code=2, file=b"a.cpp", line=3, fmt=b"boom", reentry=0,
                            debugger=0, crash=0, strip=0)),
    ("keep_class_six", dict(code=6, file=b"a.cpp", line=3, fmt=b"boom", reentry=0,
                            debugger=0, crash=1, strip=0)),
    ("clear_class", dict(code=0, file=b"a.cpp", line=3, fmt=b"boom", reentry=0,
                         debugger=0, crash=1, strip=0)),
    ("tail_strip", dict(code=3, file=b".\\Src\\ErrorManager.cpp", line=0x8DE,
                        fmt=b"disk full", reentry=0, debugger=0, crash=0, strip=5)),
    ("long_reason", dict(code=7, file=b"a.cpp", line=9, fmt=b"long " * 0x300,
                         reentry=0, debugger=0, crash=0, strip=0)),
    ("percent", dict(code=9, file=b"a.cpp", line=9, fmt=b"a%%b %s", reentry=0,
                     debugger=0, crash=0, strip=0)),
    ("empty_reason", dict(code=1, file=b"a.cpp", line=9, fmt=b"", reentry=0,
                          debugger=0, crash=0, strip=0)),
    ("class_zero", dict(code=0, file=b"a.cpp", line=9, fmt=b"%s%s%s%s %i %i",
                        reentry=0, debugger=0, crash=0, strip=0)),
    ("string_args", dict(code=8, file=b"a.cpp", line=1, fmt=b"%s at %i", reentry=0,
                         debugger=0, crash=0, strip=0)),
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
    self_check(machine)
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("default_file_dropped", "no_reason_dropped", "reentry_ignored",
                  "crash_flag_not_set", "keep_code_dropped", "debugger_ignored",
                  "class_index_off", "box_format_wrong", "line_slot_wrong",
                  "storm_dropped", "log_record_dropped", "shutdown_dropped",
                  "strip_dropped", "cookie_wrong")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()