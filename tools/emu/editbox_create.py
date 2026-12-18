# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's kind-1 edit-box control constructor (Src/D2WinEditBox.cpp,
FUN_005001d0).

Run: cd tools/emu && .venv/bin/python editbox_create.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005001d0

FUN_005001d0 (RET 0x24, 298 bytes 0x5001d0..0x5002f7): ECX = X (the record's
+4), EDX = Y (the record's +8); then nine stack words.  The single caller
FUN_004f93c0 (the record processor, char-create-table.md) pushes, from the
0x30-byte kind-1 record: s9 = record+0xc (W), s8 = record+0x10 (H),
s7 = record+0x24, s6 = record+0x18, s5 = the record+0x1c cell's first dword
(0 when record+0x1c is 0), s4 = record+0x24, s3 = record+0x20 (callback),
s2 = record+0x2c, s1 = record+0x28 (a font pair pointer or 0).  It
debug-allocates 0x284 bytes (D2WinEditBox.cpp line 0x39) through the debug
allocator (FUN_0040b380, stack: line then a zero), memsets them (cdecl, the
ADD ESP at 0x50023e pops) and fills: +0 type 1, +4 the parent word, +8 the
two state masks ORed (0x6ce268 | 0x6ce270), +0xc X, +0x10 Y, +0x14 W, +0x18
H, +0x1c/+0x24 the mouse and click handlers selected by bit 3 of s2 (0x4ff620
/ 0x4fe710 with the bit, 0x4ffe50 / 0x4ffbf0 without), +0x28
0x4fe350 (editbox_test_and_clear_280), +0x34 the callback, +0x40 s7, +0x44
s6, +0x48 0x100, +0x54 -1, +0x5c a zero word, +0x25c 0 (caret), +0x260 s2,
+0x264 s4, +0x270/+0x274 the font pair's two dwords or {1, 0} when the
pointer is 0, +0x278/+0x27c 0 (the pair links); then adds the control to the
list (FUN_004f9210, one stack word).  Each case builds its own record; the
allocator, the CRT memset and the list add are hooked; no MPQs are read.

    00500204  MOV dword ptr [ESI],0x1          ; type 1
    0050020f  OR  dword ptr [ESI+0x8],EAX      ; +8 |= g1, then |= g2
    00500233  MOV [ESI+0xc],EDX                ; +0xc = X (entry ECX)
    0050024e  MOV [ESI+0x10],EBX               ; +0x10 = Y (entry EDX)
    00500263  JNZ / 00500274 JNZ               ; bit 3 of s2 picks both handlers
    0050028f  MOV dword ptr [ESI+0x28],0x4fe350 ; the test-and-clear handler
    005002cd  (null path) +0x270=1, +0x274=0
    005002ea  CALL FUN_004f9210                ; add to the control list
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

FUNC = 0x5001D0
NAME = "editbox_create"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ALLOC = 0x40B380
MEMSET = 0x681EF0
ADD_CONTROL = 0x4F9210
FILE_NAME = 0x6DC888
MASK_ONE = 0x6CE268
MASK_TWO = 0x6CE270
MOUSE_SET = 0x4FF620
MOUSE_CLEAR = 0x4FFE50
CLICK_SET = 0x4FE710
CLICK_CLEAR = 0x4FFBF0
TEST_HANDLER = 0x4FE350
CALL_LIMIT = 100_000
POISON = 0xAB

# The control's dwords, laid out from +0x00 to +0x280 (0x284 bytes).
FIELDS = 0x284 // 4


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def fixed_cases():
    """Hand-picked records: distinct words so a swap shows; bit 3 of record+0x2c
    set and clear; a null and a present font pair; a null cell and a cell whose
    dword is 0; the signed extremes; record+0x24 zero."""
    return [
        {"x": 10, "y": 20, "w": 30, "h": 40, "r18": 0x111, "parent": 0x222,
         "cb": 0x333, "r24": 0x444, "font": (0x55, 0x66), "r2c": 0x00},
        {"x": 1, "y": 2, "w": 3, "h": 4, "r18": 5, "parent": 6, "cb": 7,
         "r24": 8, "font": (9, 10), "r2c": 0x2C},
        {"x": 0x70, "y": 0x80, "w": 0x90, "h": 0xA0, "r18": 0xB0,
         "parent": 0xC0, "cb": 0xD0, "r24": 0xE0, "font": None, "r2c": 0x08},
        {"x": 0, "y": 0, "w": 0, "h": 0, "r18": 0, "parent": None, "cb": 0,
         "r24": 0, "font": None, "r2c": 0},
        {"x": 0x12345678, "y": 0x9ABCDEF0, "w": 0x7F, "h": 0x80,
         "r18": 0x80000000, "parent": 0, "cb": 0xFFFFFFFF, "r24": 0x80000001,
         "font": (0, 0x80000000), "r2c": 0x0F},
        {"x": 9, "y": 8, "w": 7, "h": 6, "r18": 0x99, "parent": 0x99,
         "cb": 0x12, "r24": 0, "font": (0x13, 0x14), "r2c": 0x1C},
    ]


def random_case(rng):
    """A random record; the font pair and the cell are present most of the
    time, bit 3 of record+0x2c half the time."""
    case = {"x": rng.getrandbits(32), "y": rng.getrandbits(32),
            "w": rng.getrandbits(32), "h": rng.getrandbits(32),
            "r18": rng.getrandbits(32), "cb": rng.getrandbits(32),
            "r24": rng.getrandbits(32), "r2c": rng.getrandbits(32)}
    case["parent"] = (rng.getrandbits(32) if rng.random() < 0.7 else None)
    if rng.random() < 0.7:
        case["font"] = (rng.getrandbits(32), rng.getrandbits(32))
    else:
        case["font"] = None
    if rng.random() < 0.5:
        case["r2c"] |= 8
    return case


def model(case, g1, g2, mutation=None):
    """What the control should hold, from the disassembly and the case inputs
    only.  `g1`/`g2` are the two state masks read from the image at run time;
    the control's +8 is their OR."""
    font = case["font"]
    parent = case["parent"] if case["parent"] is not None else 0
    flagged = (case["r2c"] & 8) != 0
    words = [0] * FIELDS
    words[0] = 1
    words[1] = parent
    words[2] = g1 | g2
    words[3] = case["x"]
    words[4] = case["y"]
    words[5] = case["w"]
    words[6] = case["h"]
    words[7] = MOUSE_SET if flagged else MOUSE_CLEAR
    words[9] = CLICK_SET if flagged else CLICK_CLEAR
    words[10] = TEST_HANDLER
    words[13] = case["cb"]
    words[16] = case["r24"]
    words[17] = case["r18"]
    words[18] = 0x100
    words[21] = 0xFFFFFFFF
    words[152] = case["r2c"]
    words[153] = case["r24"]
    words[156] = font[0] if font else 1
    words[157] = font[1] if font else 0

    if mutation == "kind_wrong":
        words[0] = 2
    elif mutation == "parent_ignored":
        words[1] = 0
    elif mutation == "state_or_dropped":
        words[2] = 0
    elif mutation == "state_g1_only":
        words[2] = g1
    elif mutation == "xy_swapped":
        words[3], words[4] = case["y"], case["x"]
    elif mutation == "wh_swapped":
        words[5], words[6] = case["h"], case["w"]
    elif mutation == "flag8_ignored":
        words[7], words[9] = MOUSE_CLEAR, CLICK_CLEAR
    elif mutation == "click_pair_swapped":
        words[7], words[9] = words[9], words[7]
    elif mutation == "test_handler_wrong":
        words[10] = 0
    elif mutation == "callback_from_r24":
        words[13] = case["r24"]
    elif mutation == "w44_from_r24":
        words[17] = case["r24"]
    elif mutation == "size_word_zero":
        words[18] = 0
    elif mutation == "sentinel_54_zero":
        words[21] = 0
    elif mutation == "font_default_missing" and not font:
        words[156], words[157] = 0, 0
    elif mutation == "font_fields_swapped" and font:
        words[156], words[157] = font[1], font[0]
    elif mutation == "r2c_not_stored":
        words[152] = 0
    elif mutation == "memset_size_short":
        # a fill stopping at 0x280 would leave the poison in the last dword.
        words[160] = (POISON * 0x01010101) & 0xFFFFFFFF

    return words


def describe(key, got, want):
    """A short line naming the first difference."""
    if isinstance(got, list) and isinstance(want, list):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at dword {index} (+{4 * index:#x}): "
                        f"got=0x{got[index]:08x} want=0x{want[index]:08x}")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


MUTATIONS = ("kind_wrong", "parent_ignored", "state_or_dropped", "state_g1_only",
             "xy_swapped", "wh_swapped", "flag8_ignored", "click_pair_swapped",
             "test_handler_wrong", "callback_from_r24", "w44_from_r24",
             "size_word_zero", "sentinel_54_zero", "font_default_missing",
             "font_fields_swapped", "r2c_not_stored", "memset_size_short")

OBSERVABLES = ("fields", "added", "alloc", "zeroed")


class Rig:
    """One emulator; each case builds its own record, cell and font blocks,
    calls the constructor and reads back the control it built."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        require(machine.cstr(FILE_NAME).lower().endswith("d2wineditbox.cpp"),
                f"0x{FILE_NAME:x} is not D2WinEditBox.cpp")
        self.g1 = machine.r32(MASK_ONE)
        self.g2 = machine.r32(MASK_TWO)
        require(self.g1 | self.g2, "the state masks at 0x6ce268/0x6ce270 are both zero")
        require(self.g1 != self.g2, "the two state masks are equal")
        calls = {"alloc": [], "added": [], "zeroed": []}

        def alloc(current):
            """Game alloc (ECX size, EDX file, stack: line then a zero)."""
            size = current.mu.reg_read(UC_X86_REG_ECX)
            calls["alloc"].append((size, current.mu.reg_read(UC_X86_REG_EDX),
                                   current.arg(0), current.arg(1)))
            block = current.alloc(size)
            current.mu.mem_write(block, bytes([POISON]) * size)
            return block

        def memset(current):
            """cdecl memset(dest, value, size); the game pops at 0x50023e."""
            dest, value, size = current.arg(0), current.arg(1), current.arg(2)
            current.mu.mem_write(dest, bytes([value & 0xFF]) * size)
            calls["zeroed"].append((dest, value, size))
            return dest

        machine.hook(ALLOC, alloc, 2)
        machine.hook(MEMSET, memset, 0)
        machine.hook(ADD_CONTROL, lambda current: calls["added"].append(current.arg(0)), 1)
        self.calls = calls

    def run(self, case):
        """Call FUN_005001d0 with X,Y in ECX/EDX and the nine record words on
        the stack; return the control's 161 dwords and what it recorded."""
        machine = self.machine
        for key in self.calls:
            self.calls[key].clear()
        record = machine.alloc(0x30)
        machine.mu.mem_write(record, bytes(0x30))
        machine.w32(record + 0x00, 1)                 # the kind, as the pool holds it
        machine.w32(record + 0x04, case["x"])
        machine.w32(record + 0x08, case["y"])
        machine.w32(record + 0x0C, case["w"])
        machine.w32(record + 0x10, case["h"])
        machine.w32(record + 0x14, 0xDEADBEEF)        # not read on this path
        machine.w32(record + 0x18, case["r18"])
        machine.w32(record + 0x20, case["cb"])
        machine.w32(record + 0x24, case["r24"])
        machine.w32(record + 0x2C, case["r2c"])
        cell_ptr = 0
        parent = 0
        if case["parent"] is not None:
            cell_ptr = machine.alloc(4)
            machine.w32(cell_ptr, case["parent"])
            parent = case["parent"]
        machine.w32(record + 0x1C, cell_ptr)
        font_ptr = 0
        if case["font"]:
            font_ptr = machine.alloc(8)
            machine.w32(font_ptr, case["font"][0])
            machine.w32(font_ptr + 4, case["font"][1])
        built = machine.call(FUNC, case["w"], case["h"], case["r24"],
                             case["r18"], parent, case["r24"], case["cb"],
                             case["r2c"], font_ptr,
                             ecx=case["x"], edx=case["y"], limit=CALL_LIMIT)
        got = {"fields": [machine.r32(built + 4 * index) for index in range(FIELDS)],
               "added": list(self.calls["added"]),
               "alloc": list(self.calls["alloc"]),
               "zeroed": list(self.calls["zeroed"]),
               "eip": machine.mu.reg_read(UC_X86_REG_EIP),
               "built": built}
        return got


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = {"fields": model(case, rig.g1, rig.g2, mutation),
                "added": [got["built"]],
                "alloc": [(0x284, FILE_NAME, 0x39, 0)],
                "zeroed": [(got["built"], 0, 0x284)]}
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()