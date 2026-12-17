# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006b5c80 (d3d_sprite_cel_load) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python d3d_sprite_cel_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b5c80

FUN_006b5c80 loads one sprite cel into an output record. ESI the cel, EDI
the record, plain RET with no stack argument of its own (video-drivers.md
calls it FUN_0050a260's twin). The body calls the cel read FUN_006001f0
with (cel, 0, 1); a 0 answer returns 0 at once. A cel whose header word
[ESI+0x3c] is 0 logs "error loading sprite unit:%d  class:%d  mode:%d  %s"
through log_printf (0x410610) with [ESI+8], [ESI+0xc], [ESI+0x10] and
[ESI+0x2c] — the caller pops those five words — and returns 0.

With a header the body stores the cel at [EDI] and fills the record from
the four header getters of [ESI+0x3c], in call order: FUN_006018c0 width
into +4, FUN_00601920 offset_x into +0xc, FUN_006018f0 height into +8,
FUN_00601950 offset_y into +0x10, each a stdcall-style one-word call. It
then answers 1.

XrefsTo measured seven call sites (2026-12-17; the queue line counts the
one carried caller), the sprite quads of FUN_006b6730, FUN_006b6b40,
FUN_006b6bf0, FUN_006b6c90, FUN_006b6ee0, FUN_006b7000 and FUN_006b7090,
each passing a stack slot as EDI and the cel in ESI.

The oracle hooks the cel read, the four getters and log_printf, planting a
cel with its header, descriptor words and string pointer, and a pre-filled
output record with a guard tail.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B5C80
CEL_READ = 0x6001F0                  # FUN_006001f0: the cel's data, 0 when it fails
GET_WIDTH = 0x6018C0                 # the header's +0x04
GET_HEIGHT = 0x6018F0                # the header's +0x08
GET_OFFSET_X = 0x601920              # the header's +0x0c
GET_OFFSET_Y = 0x601950              # the header's +0x10
LOG_PRINTF = 0x410610                # the logger; the caller pops its five words
LOG_FMT = 0x6FC238                   # "error loading sprite unit:%d ..."
CEL_SIZE = 0x40
OUT_SIZE = 0x18
GUARD_SIZE = 4
GUARD_FILL = 0xC7
LIMIT = 400
EBX_KEEP = 0xEB3EB3EB
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000   # entry ESP sits 4 below; bare RET


class Rig:
    """Hooks the cel read, the four getters and the logger."""

    def __init__(self, machine):
        self.machine = machine
        self.load_ret = 0
        self.width = 0
        self.height = 0
        self.off_x = 0
        self.off_y = 0
        self.loads = []
        self.logs = []
        self.getters = []
        machine.hook(CEL_READ, self.on_load, 3)
        machine.hook(GET_WIDTH, self.getter("width"), 1)
        machine.hook(GET_HEIGHT, self.getter("height"), 1)
        machine.hook(GET_OFFSET_X, self.getter("offset_x"), 1)
        machine.hook(GET_OFFSET_Y, self.getter("offset_y"), 1)
        machine.hook(LOG_PRINTF, self.on_log, 0)

    def on_load(self, machine):
        """The cel read: record its three words; the callee pops them."""
        self.loads.append(tuple(machine.arg(i) for i in range(3)))
        return self.load_ret

    def getter(self, name):
        def handler(machine):
            self.getters.append((name, machine.arg(0)))
            return getattr(self, {"width": "width", "height": "height",
                                  "offset_x": "off_x", "offset_y": "off_y"}[name])
        return handler

    def on_log(self, machine):
        """log_printf: record the format and the four words; the caller pops."""
        self.logs.append(tuple(machine.arg(i) for i in range(5)))
        return 0


def scenario(machine, case, rig):
    rig.load_ret = case["load_ret"]
    rig.width = case["width"]
    rig.height = case["height"]
    rig.off_x = case["off_x"]
    rig.off_y = case["off_y"]
    rig.loads = []
    rig.logs = []
    rig.getters = []
    cel = machine.alloc(CEL_SIZE)
    machine.w32(cel + 0x08, case["unit"])
    machine.w32(cel + 0x0c, case["klass"])
    machine.w32(cel + 0x10, case["mode"])
    machine.w32(cel + 0x2c, case["text"])
    machine.w32(cel + 0x3c, case["header"])
    case["cel"] = cel
    case["cel_before"] = machine.read(cel, CEL_SIZE)
    out = machine.alloc(OUT_SIZE + GUARD_SIZE)
    machine.mu.mem_write(out, bytes([GUARD_FILL]) * (OUT_SIZE + GUARD_SIZE))
    case["out"] = out
    case["guard"] = bytes([GUARD_FILL]) * GUARD_SIZE


def predict(case):
    """What must happen, from inputs only."""
    loads = [(case["cel"], 0, 1)]
    if case["load_ret"] == 0:
        return ("done", 0, loads, [], [], None)
    if case["header"] == 0:
        log = [(LOG_FMT, case["unit"], case["klass"], case["mode"], case["text"])]
        return ("done", 0, loads, log, [], None)
    header = case["header"]
    getters = [("width", header), ("offset_x", header),
               ("height", header), ("offset_y", header)]
    out = (case["cel"], case["width"], case["height"], case["off_x"], case["off_y"])
    return ("done", 1, loads, [], getters, out)


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    want = predict(case)
    if name == "load_fail_continues":                # a 0 cel read still reads the header
        if case["load_ret"] == 0:
            return ("done", 0, want[2], [], [], None) if case["header"] else \
                   ("done", 0, want[2], [(LOG_FMT, case["unit"], case["klass"],
                                          case["mode"], case["text"])], [], None)
        return want
    if name == "header_check_inverted":              # the success path needs a 0 header
        if case["load_ret"] != 0 and case["header"] != 0:
            return ("done", 0, want[2], [(LOG_FMT, case["unit"], case["klass"],
                                          case["mode"], case["text"])], [], None)
        return want
    if name == "header_zero_no_log":                 # a 0 header returns 0 without the log
        if case["load_ret"] != 0 and case["header"] == 0:
            return ("done", 0, want[2], [], [], None)
        return want
    if name == "logs_on_load_fail":                  # the cel-read failure logs too
        if case["load_ret"] == 0:
            return ("done", 0, want[2], [(LOG_FMT, case["unit"], case["klass"],
                                          case["mode"], case["text"])], [], None)
        return want
    if name == "log_args_swapped":                   # the class and mode words trade
        if want[3]:
            fmt, unit, klass, mode, text = want[3][0]
            return ("done", want[1], want[2], [(fmt, unit, mode, klass, text)], want[4], want[5])
        return want
    if name == "log_text_drops":                     # the string word reads 0
        if want[3]:
            fmt, unit, klass, mode, _ = want[3][0]
            return ("done", want[1], want[2], [(fmt, unit, klass, mode, 0)], want[4], want[5])
        return want
    if name == "getter_order_swapped":               # height runs before offset_x
        if want[5] is not None:
            getters = [want[4][0], want[4][2], want[4][1], want[4][3]]
            return ("done", want[1], want[2], want[3], getters, want[5])
        return want
    if name == "out_fields_swapped":                 # offset_x and height trade record slots
        if want[5] is not None:
            cel, width, height, off_x, off_y = want[5]
            return ("done", want[1], want[2], want[3], want[4], (cel, width, off_x, height, off_y))
        return want
    if name == "out_width_slot_wrong":               # the width lands at +8
        if want[5] is not None:
            cel, width, height, off_x, off_y = want[5]
            return ("done", want[1], want[2], want[3], want[4], (cel, height, width, off_x, off_y))
        return want
    if name == "cel_not_stored":                     # the record's first word keeps its guard
        if want[5] is not None:
            _, width, height, off_x, off_y = want[5]
            return ("done", want[1], want[2], want[3], want[4], (0, width, height, off_x, off_y))
        return want
    if name == "answer_inverted":                    # the answers flip
        return ("done", 1 - want[1], want[2], want[3], want[4], want[5])
    if name == "getter_arg_zero":                    # the getters run with a 0 argument
        if want[5] is not None:
            getters = [(name, 0) for name, _ in want[4]]
            return ("done", want[1], want[2], want[3], getters, want[5])
        return want
    if name == "loader_args_wrong":                  # the cel read runs with (cel, 0, 0)
        if want[2]:
            return ("done", want[1], [(want[2][0][0], 0, 0)], want[3], want[4], want[5])
        return want


MUTATIONS = {
    "load_fail_continues": "a 0 cel read still reads the header",
    "header_check_inverted": "the success path needs a 0 header",
    "header_zero_no_log": "a 0 header returns 0 without the log",
    "logs_on_load_fail": "the cel-read failure logs too",
    "log_args_swapped": "the class and mode words trade places in the log",
    "log_text_drops": "the log's string word reads 0",
    "getter_order_swapped": "the height getter runs before offset_x",
    "out_fields_swapped": "offset_x and height trade record slots",
    "out_width_slot_wrong": "the width lands in the height's slot",
    "cel_not_stored": "the record's first word keeps its incoming bytes",
    "answer_inverted": "the answers flip",
    "getter_arg_zero": "the getters run with a 0 argument",
    "loader_args_wrong": "the cel read's third word reads 0 instead of 1",
}


def make_case(rng):
    return {"load_ret": rng.choice((0, 1, 2, rng.randrange(1, 0x100000000))),
            "header": rng.choice((0, rng.randrange(1, 0x100000000))),
            "unit": rng.randrange(0, 0x10000),
            "klass": rng.randrange(0, 0x100),
            "mode": rng.randrange(0, 0x100),
            "text": rng.randrange(0, 0x100000000),
            "width": rng.randrange(0, 0x1000),
            "height": rng.randrange(0, 0x1000),
            "off_x": rng.randrange(0, 0x100000000),
            "off_y": rng.randrange(0, 0x100000000)}


FIXED_CASES = [
    {"load_ret": 1, "header": 0x555, "unit": 3, "klass": 4, "mode": 5, "text": 0x12345678,
     "width": 32, "height": 64, "off_x": 0xFFFFFFF8, "off_y": 16},   # the fill path
    {"load_ret": 0, "header": 0x555, "unit": 3, "klass": 4, "mode": 5, "text": 0x12345678,
     "width": 32, "height": 64, "off_x": 0, "off_y": 0},             # the cel read fails
    {"load_ret": 1, "header": 0, "unit": 11, "klass": 12, "mode": 13, "text": 0x9ABCDEF0,
     "width": 0, "height": 0, "off_x": 0, "off_y": 0},               # no header: the log
    {"load_ret": 1, "header": 0, "unit": 1, "klass": 2, "mode": 3, "text": 4,
     "width": 0, "height": 0, "off_x": 0, "off_y": 0},               # the log word order
    {"load_ret": 1, "header": 0x999, "unit": 0, "klass": 0, "mode": 0, "text": 0,
     "width": 0x11111111, "height": 0x22222222, "off_x": 0x33333333, "off_y": 0x44444444},
    {"load_ret": 7, "header": 0x99, "unit": 0, "klass": 0, "mode": 0, "text": 0,
     "width": 8, "height": 8, "off_x": 0, "off_y": 0},               # a nonzero read answer
    {"load_ret": 0, "header": 0, "unit": 6, "klass": 7, "mode": 8, "text": 9,
     "width": 0, "height": 0, "off_x": 0, "off_y": 0},               # both failures: no log
]


def describe(outcome):
    kind, eax, loads, logs, getters, out = outcome
    parts = [f"EAX {eax:#010x}", f"{len(loads)} read", f"{len(logs)} log",
             f"{len(getters)} getter(s)"]
    for name, arg in getters:
        parts.append(f"{name}({arg:#x})")
    if out is not None:
        parts.append("record " + " ".join(f"{v:#010x}" for v in out))
    for log in logs:
        parts.append("log " + " ".join(f"{v:#x}" for v in log))
    return ", ".join(parts)


def run(machine, case):
    """One call. Returns the left-behind registers."""
    mu = machine.mu
    machine.call(FUNC, limit=LIMIT,
                 regs={"ebx": EBX_KEEP, "esi": case["cel"], "edi": case["out"]})
    return {"eax": mu.reg_read(UC_X86_REG_EAX), "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI), "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP), "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP)}


def check_case(machine, case, rig):
    scenario(machine, case, rig)
    want = predict(case)
    got = run(machine, case)
    diffs = []
    outcome = ("done", got["eax"], rig.loads, rig.logs, rig.getters, None)
    want_core = (want[1], want[2], want[3], want[4])
    got_core = (outcome[1], outcome[2], outcome[3], outcome[4])
    if want_core != got_core:
        diffs.append(f"the run gave {describe(outcome)}, the model says {describe(want)}")
    if want[5] is None:
        after = machine.read(case["out"], OUT_SIZE)
        if after != bytes([GUARD_FILL]) * OUT_SIZE:
            spot = next(i for i, (a, b) in enumerate(zip(after, bytes([GUARD_FILL]) * OUT_SIZE, strict=True)) if a != b)
            diffs.append(f"the record changed at +{spot:#x} on a failure path")
    else:
        for slot, value in zip((0, 4, 8, 0xC, 0x10), want[5], strict=True):
            landed = machine.r32(case["out"] + slot)
            if landed != value:
                diffs.append(f"the record slot +{slot:#x} is {landed:#010x}, want {value:#010x}")
        guard = machine.read(case["out"] + OUT_SIZE, GUARD_SIZE)
        if guard != case["guard"]:
            diffs.append(f"the guard past the record is {guard.hex()}, want {case['guard'].hex()}")
    after_cel = machine.read(case["cel"], CEL_SIZE)
    if after_cel != case["cel_before"]:
        spot = next(i for i, (a, b) in enumerate(zip(after_cel, case["cel_before"], strict=True)) if a != b)
        diffs.append(f"the cel changed at +{spot:#x}")
    if got["ebx"] != EBX_KEEP:
        diffs.append(f"EBX came back {got['ebx']:#010x}, want {EBX_KEEP:#010x}")
    if got["esi"] != case["cel"]:
        diffs.append(f"ESI came back {got['esi']:#010x}, want the cel {case['cel']:#010x}")
    if got["edi"] != case["out"]:
        diffs.append(f"EDI came back {got['edi']:#010x}, want the record {case['out']:#010x}")
    if got["ebp"] != 0:
        diffs.append(f"EBP came back {got['ebp']:#010x}, want 0")
    if got["esp"] != FINAL_ESP:
        diffs.append(f"ESP came back {got['esp']:#010x}, want {FINAL_ESP:#010x}")
    if got["eip"] != emu.RET_MAGIC:
        diffs.append(f"EIP came back {got['eip']:#010x}, want {emu.RET_MAGIC:#010x}")
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def mutated_check(machine, name, case, rig):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case, rig)
    bent = mutated_predict(name, case)
    got = run(machine, case)
    outcome = ("done", got["eax"], rig.loads, rig.logs, rig.getters, None)
    want_core = (bent[1], bent[2], bent[3], bent[4])
    got_core = (outcome[1], outcome[2], outcome[3], outcome[4])
    if want_core == got_core and bent[5] is None:
        return None
    if want_core == got_core and bent[5] is not None:
        # the bent model agrees on the calls; check its record too
        slots_ok = True
        for slot, value in zip((0, 4, 8, 0xC, 0x10), bent[5], strict=True):
            if machine.r32(case["out"] + slot) != value:
                slots_ok = False
        if slots_ok:
            return None
    return f"the real run gave {describe(outcome)}, the bent model says {describe(bent)}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case, Rig(machine))
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} d3d_sprite_cel_load")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            rig = Rig(machine)
            problem = mutated_check(machine, name, case, rig)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()