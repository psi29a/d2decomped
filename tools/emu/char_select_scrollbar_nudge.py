# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00439e60 of game.exe 1.14d, the char-select scrollbar nudge, against a
model written from its disassembly.

Run: cd tools/emu && .venv/bin/python char_select_scrollbar_nudge.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00439e60

`FUN_00439e60` (`0x439e60..0x439e82`, 34 bytes, Src/CharSel.cpp,
`Disasm 0x439e60 0x439e82`, 2026-12-16):

    00439e60  PUSH EBP
    00439e61  MOV EBP,ESP
    00439e63  MOV ECX,dword ptr [0x00779c84] ; the scrollbar widget
    00439e69  CALL 0x004fc620                ; scrollbar_pos: returns the widget position
    00439e6e  ADD EAX,dword ptr [EBP + 0x8]  ; + the one stack argument n (32-bit wrap)
    00439e71  MOV ECX,dword ptr [0x00779c84] ; the widget again
    00439e77  MOV EDX,EAX
    00439e79  CALL 0x004fc660                ; scrollbar_set_pos: sets it
    00439e7e  POP EBP
    00439e7f  RET 0x4

The widget global `DAT_00779c84` holds the char-select scrollbar record
(char-select.md, record `0xa7`). `FUN_004fc620` (names: scrollbar_pos,
via `[widget+0x90]` then `FUN_00507fa0`) and `FUN_004fc660` (scrollbar_set_pos,
via `[widget+0x90]` then `FUN_00507f60`, which clamps to the range) are both
58 bytes with a null/type check then the tail jump; this function returns
whatever the setter leaves in `EAX`. `XrefsTo 0x439e60` (2026-12-16) lists
three calls, in `FUN_00439e90` (the LoD char-select keys): 0x439f20 and
0x439f44 with `PUSH 0x1` (0x439f19, 0x439f3d) and 0x439fa0 with `PUSH -0x1`
(0x439f99), each after the new scroll offset went into `DAT_00779dc8`. So
`FUN_00439e60(n)` is the wheel / key nudge entry: `pos += n`, then set.

The rig hooks both accessors with scripted replies (the pos getter answers a
per-case value, the setter answers a per-case value that must come back in
`EAX`), records ECX, EDX and ESP at each hook entry, seeds the widget global's
neighborhood (0x28 bytes at `0x779c70`, `DAT_00779c84` at +0x14) with decoy
dwords and compares the call log, `EAX`, the final ESP/EIP and the memory
image against the model. The fixed cases put a nonzero entry ECX, a wrapping
nudge (0xFFFFFFF0 + 0x20), an exact-zero case and a 0x80000000 + 0x80000000
wrap in the first and third, and each mutant is caught there. `--mutation-check`
plants defects in the model: dropping the ADD, letting it overflow past 32
bits, reading the wrong stack slot, skipping either accessor, passing the
entry ECX instead of the widget global, losing the setter's answer in `EAX`,
or zeroing the widget global after the call.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC, GET, SET = 0x439E60, 0x4FC620, 0x4FC660
REGION_BASE, REGION_SIZE = 0x779C70, 0x28
WIDGET = 0x779C84
NAME = "char_select_scrollbar_nudge"

MUTATIONS = ("pos_add_skipped",         # the model forgets the ADD
             "pos_add_no_wrap",         # the model adds past 32 bits
             "arg_slot_high",           # the model reads the wrong stack slot
             "getter_not_called",       # the model expects no pos read
             "setter_not_called",       # the model expects no pos write
             "ecx_from_entry",          # the model expects the entry ECX at the hooks
             "answer_not_echoed",       # the model expects 0 in EAX
             "widget_global_zeroed")    # the model expects the widget global cleared


def pattern(size, seed):
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def fixed_cases():
    return [
        {"entry_ecx": 0x11223344, "widget": 0x70AC60, "pos": 0xFFFFFFF0, "n": 0x20,
         "answer": 0x9ABCDEF0, "seed_tag": 3},
        {"entry_ecx": 0, "widget": 0x70AC60, "pos": 0, "n": 0,
         "answer": 0, "seed_tag": 0},
        {"entry_ecx": 0x7A0620, "widget": 0x2000A70, "pos": 0x80000000, "n": 0x80000000,
         "answer": 0x1234, "seed_tag": 11},
    ]


def random_case(rng):
    return {"entry_ecx": rng.randrange(1 << 32), "widget": rng.randrange(1 << 32),
            "pos": rng.randrange(1 << 32), "n": rng.randrange(1 << 32),
            "answer": rng.randrange(1 << 32), "seed_tag": rng.randrange(1 << 20)}


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.pos = 0
        self.answer = 0
        self.machine.hook(GET, self.get_pos, 0)
        self.machine.hook(SET, self.set_pos, 0)

    def get_pos(self, machine):
        self.log.append(("get", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_ESP)))
        return self.pos

    def set_pos(self, machine):
        self.log.append(("set", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EDX),
                         machine.mu.reg_read(UC_X86_REG_ESP)))
        return self.answer

    def run_case(self, case):
        machine = self.machine
        seed = bytearray(pattern(REGION_SIZE, case["seed_tag"])
                         if case["seed_tag"] else bytes(REGION_SIZE))
        struct.pack_into("<I", seed, WIDGET - REGION_BASE, case["widget"])
        machine.mu.mem_write(REGION_BASE, bytes(seed))
        self.log = []
        self.pos = case["pos"]
        self.answer = case["answer"]
        machine.call(FUNC, case["n"], ecx=case["entry_ecx"], limit=1_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        if machine.mu.reg_read(UC_X86_REG_ESP) != base:
            raise SystemExit(f"FUN_{FUNC:08x} left the wrong ESP")
        image = {REGION_BASE: machine.read(REGION_BASE, REGION_SIZE)}
        return {"log": list(self.log),
                "eax": machine.mu.reg_read(UC_X86_REG_EAX),
                "image": image}


def expected(case, mutation, base):
    image = {REGION_BASE: bytearray(pattern(REGION_SIZE, case["seed_tag"])
                                    if case["seed_tag"] else bytes(REGION_SIZE))}
    struct.pack_into("<I", image[REGION_BASE], WIDGET - REGION_BASE, case["widget"])
    widget = case["entry_ecx"] if mutation == "ecx_from_entry" else case["widget"]
    if mutation == "pos_add_skipped":
        value = case["pos"]
    elif mutation == "pos_add_no_wrap":
        value = case["pos"] + case["n"]
    elif mutation == "arg_slot_high":
        value = (case["pos"] + emu.RET_MAGIC) & 0xFFFFFFFF
    else:
        value = (case["pos"] + case["n"]) & 0xFFFFFFFF
    if mutation == "getter_not_called":
        log = [("set", widget, value, base - 16)]
    elif mutation == "setter_not_called":
        log = [("get", widget, base - 16)]
    else:
        log = [("get", widget, base - 16), ("set", widget, value, base - 16)]
    if mutation == "answer_not_echoed":
        eax = 0
    elif mutation == "setter_not_called":
        eax = case["pos"]
    else:
        eax = case["answer"]
    if mutation == "widget_global_zeroed":
        off = WIDGET - REGION_BASE
        image[REGION_BASE][off:off + 4] = bytes(4)
    return {"log": log, "eax": eax, "image": image}


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and on the model; returns the first difference."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    cases = list(fixed) + [random_case(rng) for _ in range(max(0, count - len(fixed)))]
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    for number, case in enumerate(cases):
        got = rig.run_case(case)
        want = expected(case, mutation, base)
        if got["log"] != want["log"]:
            return (f"case {number} FUN_{FUNC:08x} entry_ecx={case['entry_ecx']:#x} "
                    f"n={case['n']:#x}: call log {got['log']} != expected {want['log']}")
        if got["eax"] != want["eax"]:
            return (f"case {number} FUN_{FUNC:08x}: EAX {got['eax']:#x} != "
                    f"expected {want['eax']:#x}")
        for addr in sorted(want["image"]):
            got_bytes, want_bytes = got["image"][addr], want["image"][addr]
            if got_bytes != want_bytes:
                at = next(i for i in range(len(want_bytes)) if got_bytes[i] != want_bytes[i])
                return (f"case {number} FUN_{FUNC:08x}: memory {addr + at:#x} got "
                        f"{got_bytes[at]:#x} != expected {want_bytes[at]:#x} (region {addr:#x})")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    fixed = len(fixed_cases())
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"mutant {mutation}: caught")
    print("mutation-check ok" if args.mutation_check else "done")


if __name__ == "__main__":
    main()
