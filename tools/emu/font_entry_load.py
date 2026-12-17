# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00501580 (font_entry_load) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python font_entry_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00501580

FUN_00501580 takes EAX a font id (0..13) and loads that font's file into the
font table at 0x841da8 (0x14 bytes an entry). It builds the font path with
FUN_00501490 (EBX the id, EDI a 0x50-byte frame buffer, stack capacity 0x4f,
a stdcall with RET 4), then, when the entry's +4 field holds a block,
debug-frees it with FUN_0040b3c0 (.\\Src\\D2WinFont.cpp, line 0xb3). It opens
the file with FUN_004fac80, a stubbed opener whose three bytes are
XOR EAX,EAX / RET: the handle is always 0, the opener runs for real, and the
three stack dwords it leaves (0xb5, the file name, 0) feed the reader.
FUN_00517079 reads the file (ECX the handle, EDX the path, stack size*, file,
line 0xb5; a stdcall with RET 0xc). The block P the reader answers is stored
at the entry's +4 and +8, P + 0xc at the entry's +0xc, and P + 0xc is the
return value.

The oracle writes the entry's +4 field (0 or an old block) and sentinels at
+8 and +0xc, hooks the path builder (which writes a font<id> marker into the
buffer), the debug free and the file reader to log their arguments, calls the
function and compares the free log, the path builder's id, buffer and
capacity, the reader's handle, size pointer, file, line and path string, the
buffer tie between builder and reader, the three entry fields and the return
value.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x501580               # font_entry_load itself
PATH_BUILD = 0x501490         # the font path builder, a stdcall with RET 4
DEBUG_FREE = 0x40b3c0         # the Fog debug free, RET 8
FILE_READ = 0x517079          # the file reader, a stdcall with RET 0xc
FONT_TABLE = 0x841da8         # the font table, 0x14 bytes an entry
ENTRY_STRIDE = 0x14
SOURCE_FILE = 0x6dc9fc        # ".\Src\D2WinFont.cpp"
FREE_LINE = 0xb3              # the debug free's line
READ_LINE = 0xb5              # the reader's line
CAPACITY = 0x4f               # the path buffer capacity the builder gets
SLOT8_SEED = 0x11111111       # a sentinel at the entry's +8
SLOTC_SEED = 0x22222222       # a sentinel at the entry's +0xc
DATA_BLOCK = 0x20             # the fake block the reader answers with
LIMIT = 2000


class Rig:
    """One case: the path builder, debug free and reader hooks and their logs."""

    def __init__(self, machine, data):
        self.path_log = []
        self.free_log = []
        self.read_log = []
        self.data = data
        machine.hook(PATH_BUILD, self.on_path, 1)
        machine.hook(DEBUG_FREE, self.on_free, 2)
        machine.hook(FILE_READ, self.on_read, 3)

    def reset(self, data):
        self.path_log = []
        self.free_log = []
        self.read_log = []
        self.data = data

    def on_path(self, e):
        ebx = e.mu.reg_read(UC_X86_REG_EBX)
        edi = e.mu.reg_read(UC_X86_REG_EDI)
        self.path_log.append([ebx, edi, e.arg(0)])
        e.mu.mem_write(edi, f"font{ebx}".encode() + b"\0")
        return 0

    def on_free(self, e):
        self.free_log.append([
            e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1),
        ])
        return 1

    def on_read(self, e):
        path = e.mu.reg_read(UC_X86_REG_EDX)
        self.read_log.append([
            e.mu.reg_read(UC_X86_REG_ECX), path, e.arg(0), e.arg(1), e.arg(2), e.cstr(path),
        ])
        return self.data


def build_case(machine, case):
    """Write the entry's old block and the two sentinels, and the fake data block."""
    entry = FONT_TABLE + case["font_id"] * ENTRY_STRIDE
    machine.w32(entry + 4, case["pre"])
    machine.w32(entry + 8, SLOT8_SEED)
    machine.w32(entry + 0xC, SLOTC_SEED)
    case["data"] = machine.alloc(DATA_BLOCK)


def predict(case):
    """The expected (logs, fields, return), from the inputs only."""
    data = case["data"]
    return {
        "free": [[case["pre"], SOURCE_FILE, FREE_LINE, 0]] if case["pre"] else [],
        "font_id": case["font_id"],
        "capacity": CAPACITY,
        "handle": 0,
        "size_ptr": 0,
        "file": SOURCE_FILE,
        "line": READ_LINE,
        "contents": f"font{case['font_id']}",
        "same_buffer": True,
        "slot4": data,
        "slot8": data,
        "slotc": data + 0xC,
        "ret": data + 0xC,
    }


def mutated_predict(name, case):
    """What a bent model would produce; each bend must diverge somewhere."""
    want = predict(case)
    if name == "free_skipped":
        want["free"] = []
    elif name == "free_wrong_line":
        if want["free"]:
            want["free"] = [[case["pre"], SOURCE_FILE, READ_LINE, 0]]
    elif name == "capacity_arg_wrong":
        want["capacity"] = 0x50
    elif name == "font_id_dropped":
        want["font_id"] = 0
    elif name == "read_line_wrong":
        want["line"] = FREE_LINE
    elif name == "handle_not_zero":
        want["handle"] = case["pre"]
    elif name == "third_field_not_offset":
        want["slotc"] = case["data"]
    elif name == "second_field_kept":
        want["slot8"] = SLOT8_SEED
    return want


MUTATIONS = {
    "free_skipped": "the old block at +4 is not debug-freed",
    "free_wrong_line": "the debug free uses the reader's line 0xb5 instead of 0xb3",
    "capacity_arg_wrong": "the path builder gets capacity 0x50 instead of 0x4f",
    "font_id_dropped": "the path builder receives id 0 for any font id",
    "read_line_wrong": "the reader uses the free's line 0xb3 instead of 0xb5",
    "handle_not_zero": "the reader receives the old block instead of the opener's 0 handle",
    "third_field_not_offset": "the +0xc field stores P instead of P + 0xc",
    "second_field_kept": "the +8 field keeps its old value instead of P",
}


def make_case(rng):
    return {
        "font_id": rng.randrange(0, 14),
        "pre": rng.choice([0, 0, rng.randrange(0x30000000, 0x31000000)]),
    }


FIXED_CASES = [
    # the first entry, no old block to free
    {"font_id": 0, "pre": 0},
    # an old block at +4 goes through the debug free
    {"font_id": 1, "pre": 0x30000001},
    # the last entry id, no old block
    {"font_id": 13, "pre": 0},
    # a middle id with an old block
    {"font_id": 5, "pre": 0x30000002},
    # the second entry, no old block
    {"font_id": 2, "pre": 0},
]


def observe(machine, case, rig, got_ret):
    """What the run left: the logs, the three entry fields and the return value."""
    entry = FONT_TABLE + case["font_id"] * ENTRY_STRIDE
    return {
        "free": list(rig.free_log),
        "font_id": rig.path_log[0][0],
        "capacity": rig.path_log[0][2],
        "handle": rig.read_log[0][0],
        "size_ptr": rig.read_log[0][2],
        "file": rig.read_log[0][3],
        "line": rig.read_log[0][4],
        "contents": rig.read_log[0][5],
        "same_buffer": rig.path_log[0][1] == rig.read_log[0][1],
        "slot4": machine.r32(entry + 4),
        "slot8": machine.r32(entry + 8),
        "slotc": machine.r32(entry + 0xC),
        "ret": got_ret,
    }


def first_diff(want, got):
    for key in want:
        if want[key] != got[key]:
            return f"{key}: the model says {want[key]!r}, the function gives {got[key]!r}"
    return None


def rig_for(machine, case):
    """One Rig per emulator: its three hooks are installed once."""
    rig = getattr(machine, "_font_entry_load_rig", None)
    if rig is None:
        rig = machine._font_entry_load_rig = Rig(machine, case["data"])
    rig.reset(case["data"])
    return rig


def check_case(machine, case):
    build_case(machine, case)
    rig = rig_for(machine, case)
    got_ret = machine.call(FUNC, regs={"eax": case["font_id"]}, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    got = observe(machine, case, rig, got_ret)
    diff = first_diff(predict(case), got)
    if diff is not None:
        raise SystemExit(f"case {case}: {diff}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    build_case(machine, case)
    bent = mutated_predict(name, case)
    rig = rig_for(machine, case)
    got_ret = machine.call(FUNC, regs={"eax": case["font_id"]}, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    got = observe(machine, case, rig, got_ret)
    diff = first_diff(bent, got)
    if diff is not None:
        return diff
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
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
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} font_entry_load")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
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