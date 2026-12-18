# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0067fc20 of game.exe 1.14d, the river-level bridge helper, against a
model written from its disassembly.

Run: cd tools/emu && .venv/bin/python outdoor_river_bridge.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0067fc20

`FUN_0067fc20` (`0x67fc20..0x67fc45`, 37 bytes, DRLG/OutJung.cpp,
`Disasm 0x67fc20 0x67fc45`, 2026-12-16):

    0067fc20  PUSH EBP
    0067fc21  MOV EBP,ESP
    0067fc23  MOV EAX,dword ptr [EBP + 0x8]  ; &out2, the stack arg
    0067fc26  PUSH EBX
    0067fc27  PUSH EAX                       ; callee stack arg 2
    0067fc28  PUSH EDX                       ; callee stack arg 1 (EDX = &out1)
    0067fc29  MOV EDX,dword ptr [ECX + 0x14] ; the sub-record
    0067fc2c  MOV EAX,dword ptr [EDX + 0x5c] ; v
    0067fc2f  CDQ                            ; EDX = the sign of v (clobbers EDX)
    0067fc30  SUB EAX,EDX                    ; v - sign(v)
    0067fc32  MOV EBX,EAX
    0067fc34  SAR EBX,0x1
    0067fc36  SUB EBX,0x1                    ; (v - sign(v)) / 2 - 1
    0067fc39  MOV EAX,ECX                    ; the level record
    0067fc3b  CALL 0x0067fb90                ; outdoor_bridge_cell, ret 8
    0067fc40  POP EBX
    0067fc41  POP EBP
    0067fc42  RET 0x4

So `outdoor_river_bridge` (names.tsv): thiscall with ECX = the outdoor level
record, EDX = &out1 and one stack dword &out2. It reads v = [[ECX+0x14]+0x5c],
forms EBX = (v - sign(v)) / 2 - 1 in 32 bits (the CDQ turns an odd negative v
into an even one before the arithmetic shift), then calls outdoor_bridge_cell
(FUN_0067fb90, frontier-ring.md) with EAX = the record, EBX = that value, EDX
= the sign mask left by the CDQ and the two out pointers on the stack. It
returns whatever the callee left in EAX and writes nothing itself; the caller
reads the two out pointers. `XrefsTo 0x67fc20` (2026-12-16) lists one caller,
FUN_00681000 at 0x681026 — the hub of drlg.md (OutJung.cpp), which seeds both
outs with -1, passes their addresses here for river levels (flag 0x10) and,
when out1 != -1, turns the two outs into the D record's x and y.

The rig hooks FUN_0067fb90 with a scripted responder (nstack 2): it logs the
incoming registers and stack pointer, writes the case's found result into the
two out pointers (EBX and the index, or -1 and -1) and returns the scripted
answer. The record, sub-record and out regions carry pattern decoys, with a
decoy dword at subrec+0x58 beside v at +0x5c, and a case compares the
returned EAX, the one hook-entry log line and the four memory images against
the model. The fixed cases put v = -3 (odd negative, the CDQ adjustment),
v = 4 (not found), v = -1 (the EBX wrap) and v = 0x7FFFFFFF in; each mutant
is caught there. `--mutation-check` plants defects in the model: dropping the
CDQ adjustment, dropping the final -1, a shift the wrong way, reading the
decoy slot, expecting EAX 0 at the hook, swapping the two out-pointer writes,
dropping the echoed answer, or ignoring the found flag.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x67FC20
CALLEE = 0x67FB90                  # outdoor_bridge_cell, hooked with a scripted responder
REC_SIZE, SUBREC_SIZE, OUT_SIZE = 0x60, 0x60, 8
SUBREC_OFF = 0x14                  # rec -> sub-record
V_OFF, DECOY_OFF = 0x5C, 0x58      # sub-record: v, and a decoy dword beside it
MASK32 = 0xFFFFFFFF
DECOY_XOR = 0x01000000             # flips bit 24: the decoy gives a different EBX in each case
NAME = "outdoor_river_bridge"

MUTATIONS = ("cdq_skipped",        # the model drops the sign adjustment before the shift
             "minus_one_skipped",  # the model drops the final -1
             "shift_wrong_way",    # the model shifts left instead of right
             "v_slot_wrong",       # the model reads the decoy at subrec+0x58
             "eax_not_level",      # the model expects EAX 0 at the hook
             "out_swapped",        # the model swaps the two out-pointer writes
             "answer_not_echoed",  # the model expects EAX 0 instead of the answer
             "found_flag_ignored") # the model expects the found-style writes whatever the flag


def pattern(size, seed):
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def fixed_cases():
    return [
        {"v": 0xFFFFFFFD, "found": True, "index": 5, "answer": 0x2A, "tag": 3},
        {"v": 4, "found": False, "index": 7, "answer": 0x77, "tag": 5},
        {"v": 0xFFFFFFFF, "found": True, "index": 0x10, "answer": 0x1234, "tag": 7},
        {"v": 0x7FFFFFFF, "found": True, "index": 3, "answer": 0x99, "tag": 11},
    ]


EDGE_V = (0, 1, 2, 3, 0x7FFFFFFF, 0x80000000, 0x80000001, 0xFFFFFFFD, 0xFFFFFFFF)


def random_case(rng):
    v = rng.choice(EDGE_V) if rng.random() < 0.5 else rng.randrange(1 << 32)
    return {"v": v, "found": rng.random() < 0.5, "index": rng.randrange(1 << 32),
            "answer": rng.randrange(1, 1 << 32), "tag": rng.randrange(1 << 20)}


def seed_rec(case, subrec):
    data = bytearray(pattern(REC_SIZE, case["tag"]))
    struct.pack_into("<I", data, SUBREC_OFF, subrec & MASK32)
    return bytes(data)


def seed_subrec(case):
    data = bytearray(pattern(SUBREC_SIZE, case["tag"] + 0x55))
    struct.pack_into("<I", data, DECOY_OFF, (case["v"] ^ DECOY_XOR) & MASK32)
    struct.pack_into("<I", data, V_OFF, case["v"] & MASK32)
    return bytes(data)


def seed_out(case, which):
    return pattern(OUT_SIZE, case["tag"] + which * 0x37)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.rec = self.machine.alloc(REC_SIZE)
        self.subrec = self.machine.alloc(SUBREC_SIZE)
        self.out1 = self.machine.alloc(OUT_SIZE)
        self.out2 = self.machine.alloc(OUT_SIZE)
        self.log = []
        self.script = None
        self.machine.hook(CALLEE, self.callee, 2)

    def callee(self, e):
        """The scripted outdoor_bridge_cell: log the entry, write the case's result, answer."""
        esp = e.mu.reg_read(UC_X86_REG_ESP)
        entry = (e.mu.reg_read(UC_X86_REG_EAX), e.mu.reg_read(UC_X86_REG_EBX),
                 e.mu.reg_read(UC_X86_REG_EDX), esp, e.r32(esp + 4), e.r32(esp + 8))
        self.log.append(entry)
        case = self.script
        if case["found"]:
            e.w32(entry[4], entry[1])
            e.w32(entry[5], case["index"])
        else:
            e.w32(entry[4], MASK32)
            e.w32(entry[5], MASK32)
        return case["answer"]

    def run_case(self, case):
        machine = self.machine
        machine.mu.mem_write(self.rec, seed_rec(case, self.subrec))
        machine.mu.mem_write(self.subrec, seed_subrec(case))
        machine.mu.mem_write(self.out1, seed_out(case, 1))
        machine.mu.mem_write(self.out2, seed_out(case, 2))
        self.log = []
        self.script = case
        eax = machine.call(FUNC, self.out2, ecx=self.rec, edx=self.out1, limit=1_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        if machine.mu.reg_read(UC_X86_REG_ESP) != base:
            raise SystemExit(f"FUN_{FUNC:08x} left the wrong ESP")
        if len(self.log) != 1:
            raise SystemExit(f"FUN_{FUNC:08x} reached FUN_{CALLEE:08x} {len(self.log)} times")
        image = {region: machine.read(region, size)
                 for region, size in ((self.rec, REC_SIZE), (self.subrec, SUBREC_SIZE),
                                      (self.out1, OUT_SIZE), (self.out2, OUT_SIZE))}
        return {"eax": eax, "log": list(self.log), "image": image}


def signed32(v):
    return v - (1 << 32) if v >= (1 << 31) else v


def model_ebx(case, mutation):
    v = case["v"] & MASK32
    if mutation == "v_slot_wrong":
        v ^= DECOY_XOR
    sv = signed32(v)
    sign = -1 if sv < 0 else 0
    if mutation == "cdq_skipped":
        return ((sv >> 1) - 1) & MASK32
    if mutation == "minus_one_skipped":
        return ((sv - sign) >> 1) & MASK32
    if mutation == "shift_wrong_way":
        return (((sv - sign) << 1) - 1) & MASK32
    return (((sv - sign) >> 1) - 1) & MASK32


def written(case, mutation, ebx):
    """The two dwords the hook writes into out1 and out2."""
    found = case["found"]
    if mutation == "found_flag_ignored":
        found = True
    if found:
        first, second = ebx, case["index"]
    else:
        first = second = MASK32
    if mutation == "out_swapped":
        first, second = second, first
    return first, second


def expected(case, mutation, rig):
    ebx = model_ebx(case, mutation)
    first, second = written(case, mutation, ebx)
    edx = 0 if signed32(case["v"] & MASK32) >= 0 else MASK32   # the CDQ sign mask
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    log = [(0 if mutation == "eax_not_level" else rig.rec, ebx, edx,
            base - 28, rig.out1, rig.out2)]
    out1_image = bytearray(seed_out(case, 1))
    out2_image = bytearray(seed_out(case, 2))
    out1_image[0:4] = struct.pack("<I", first & MASK32)
    out2_image[0:4] = struct.pack("<I", second & MASK32)
    return {"eax": 0 if mutation == "answer_not_echoed" else case["answer"],
            "log": log,
            "image": {rig.rec: seed_rec(case, rig.subrec), rig.subrec: seed_subrec(case),
                      rig.out1: bytes(out1_image), rig.out2: bytes(out2_image)}}


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and on the model; returns the first difference."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    cases = list(fixed) + [random_case(rng) for _ in range(max(0, count - len(fixed)))]
    for number, case in enumerate(cases):
        got = rig.run_case(case)
        want = expected(case, mutation, rig)
        if got["eax"] != want["eax"]:
            return (f"case {number} FUN_{FUNC:08x} v={case['v']:#x}: "
                    f"EAX {got['eax']:#x} != expected {want['eax']:#x}")
        if got["log"] != want["log"]:
            return (f"case {number} FUN_{FUNC:08x} v={case['v']:#x}: hook entry "
                    f"{tuple(f'{x:#x}' for x in got['log'][0])} != "
                    f"expected {tuple(f'{x:#x}' for x in want['log'][0])}")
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