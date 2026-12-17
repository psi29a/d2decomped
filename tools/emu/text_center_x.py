# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044d390 (text_center_x) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python text_center_x.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044d390

FUN_0044d390 answers the left x for centred text. ECX the text pointer, EDX the centre x, plain
RET. It zeroes its 0xc8-byte local buffer (50 STOSD), asks `FUN_00524a30` (text) for the value
the fill takes, calls `FUN_005267e0` (buffer, that value) and `FUN_00501820` (buffer) for a
width W, then returns centre minus W/2 with the sign added before the shift, so W/2 truncates
toward zero (net-join.md "The join dialog" table). Callers: FUN_0044d3e0 (0x44d475) and
FUN_0044e770 (0x44ebb2); XrefsTo 2026-12-17.

The three callees are hooked. The rig pre-fills the local buffer's stack range with junk dwords
before each call, so the zero fill is observable: the fill hook reads the buffer at entry (the
correct code shows zeros there) and writes a case pattern; the measure hook reads the same
buffer afterwards and must see the pattern. Observations are the returned EAX, the ordered hook
log (the width query's pointer, the fill's value and entry words, the fill pattern write, the
measure's words) and the kept registers EBX/ESI/EDI. Fixed cases cover an even width, zero,
the odd negatives -1 and -2 (where truncate and floor differ and the arithmetic shift matters),
width 1, a centre near the 32-bit wrap and a small odd pair; each planted defect diverges on at
least one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x44D390
WIDTH_Q = 0x524A30           # FUN_00524a30(text): the value the fill takes, bare RET
FILL = 0x5267E0              # FUN_005267e0(buffer, value), bare RET
MEASURE = 0x501820           # FUN_00501820(buffer): the width W, bare RET
BUF_LEN = 0xC8               # the local buffer, zeroed with 50 STOSD
LIMIT = 2000
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
JUNK = [0xBADF0000 + i for i in range(BUF_LEN // 4)]


class CaseFailure(Exception):
    pass


def base_sp():
    return emu.STACK + emu.STACK_SIZE - 0x1000


class Rig:
    """Runs one scripted case against the three hooked callees."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.spec = None
        machine.hook(WIDTH_Q, self.on_width, 0)
        machine.hook(FILL, self.on_fill, 0)
        machine.hook(MEASURE, self.on_measure, 0)

    def words_at(self, addr):
        return [self.machine.r32(addr + 4 * i) for i in range(BUF_LEN // 4)]

    def on_width(self, e):
        self.log.append(("width_q", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return self.spec["value"] & 0xFFFFFFFF

    def on_fill(self, e):
        addr = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        self.log.append(("fill", e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF, self.words_at(addr)))
        self.machine.mu.mem_write(addr, self.pattern())
        return 0

    def on_measure(self, e):
        addr = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        self.log.append(("measure", self.words_at(addr)))
        return self.spec["w"] & 0xFFFFFFFF

    def pattern(self):
        value = self.spec["value"] & 0xFF
        return bytes(((value * 7 + i * 13) & 0xFF) for i in range(BUF_LEN))


def build(machine, spec):
    """Script one case: junk over the buffer's stack range, a text string, the case values."""
    for i, junk in enumerate(JUNK):
        machine.w32(base_sp() - 8 - BUF_LEN + 4 * i, junk)
    text = machine.put(b"a centred line of text")
    return {"text": text, "center": spec["center"] & 0xFFFFFFFF,
            "w": spec["w"] & 0xFFFFFFFF, "value": spec["value"] & 0xFFFFFFFF}


def predict(case, mutation):
    """What a model of this function produces for one case; `mutation` bends the logic and must
    diverge on some fixed case. Returns (eax, log)."""
    w = case["w"]
    signed = w - 0x1_0000_0000 if w & 0x8000_0000 else w
    pattern_bytes = bytes(((case["value"] * 7 + i * 13) & 0xFF) for i in range(BUF_LEN))
    pattern = [int.from_bytes(pattern_bytes[4 * i:4 * i + 4], "little") for i in range(BUF_LEN // 4)]
    fill_words = [0] * (BUF_LEN // 4)
    if mutation == "no_zero_fill":
        fill_words = JUNK
    elif mutation == "zero_fill_short":
        fill_words = [0] * (BUF_LEN // 4 - 1) + [JUNK[-1]]
    measure_words = pattern
    if mutation == "measure_sees_zeros":
        measure_words = [0] * (BUF_LEN // 4)
    width_arg = case["text"]
    fill_value = case["value"]
    if mutation == "width_arg_is_center":
        width_arg = case["center"]
    if mutation == "fill_edx_not_width":
        fill_value = case["center"]
    log = [("width_q", width_arg), ("fill", fill_value, fill_words), ("measure", measure_words)]
    # Python's >> on negatives is the arithmetic shift the code runs (SAR).
    adj = signed + (1 if signed < 0 else 0)
    if mutation == "floor_instead_of_trunc":
        half = signed // 2
    elif mutation == "logical_shift":
        half = (adj & 0xFFFFFFFF) >> 1
    else:
        half = adj >> 1
    if mutation == "no_half_shift":
        eax = (case["center"] - adj) & 0xFFFFFFFF
    elif mutation == "add_instead_of_sub":
        eax = (case["center"] + half) & 0xFFFFFFFF
    elif mutation == "off_by_one":
        eax = (case["center"] - half - 1) & 0xFFFFFFFF
    else:
        eax = (case["center"] - half) & 0xFFFFFFFF
    return (eax, log)


def check(rig, case, mutation=None):
    want = predict(case, mutation)
    machine = rig.machine
    rig.log = []
    rig.spec = case
    eax = machine.call(ADDR, ecx=case["text"], edx=case["center"], limit=LIMIT,
                       regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    got = (eax & 0xFFFFFFFF, rig.log)
    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")
    base = base_sp()
    if machine.mu.reg_read(UC_X86_REG_ESP) != base:
        diffs.append(f"stack pointer after return: got {machine.mu.reg_read(UC_X86_REG_ESP):#010x}, want {base:#010x}")
    if got[0] != want[0]:
        diffs.append(f"eax: got {got[0]:#010x}, model says {want[0]:#010x}")
    if got[1] != want[1]:
        diffs.append(f"log: got {got[1]}, model says {want[1]}")
    for register, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP)):
        after = machine.mu.reg_read(register) & 0xFFFFFFFF
        if after != keep:
            diffs.append(f"register {register:#x}: got {after:#010x}, expected {keep:#010x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: even width, zero, the odd negatives, width 1, a centre near the wrap and a
# small odd pair.
FIXED_CASES = [
    {"center": 0x2000, "w": 0x1234, "value": 0x55},
    {"center": 0x400, "w": 0, "value": 0x00},
    {"center": 0, "w": 0xFFFFFFFF, "value": 0x11},
    {"center": 0x800, "w": 0xFFFFFFFE, "value": 0x22},
    {"center": 0x1234, "w": 1, "value": 0x33},
    {"center": 0xFFFF8000, "w": 0xFFFFFFFF, "value": 0x44},
    {"center": 7, "w": 13, "value": 0x55},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("no_zero_fill", "the buffer is left with the junk the rig pre-wrote instead of being zeroed"),
    ("zero_fill_short", "the zero fill misses the buffer's last dword"),
    ("width_arg_is_center", "the width query gets the centre x instead of the text pointer"),
    ("fill_edx_not_width", "the fill gets the centre x instead of the width query's answer"),
    ("measure_sees_zeros", "the measure reads a buffer the fill did not write"),
    ("floor_instead_of_trunc", "W/2 floors instead of truncating toward zero"),
    ("logical_shift", "the halving shifts logically instead of arithmetically"),
    ("add_instead_of_sub", "the half width is added to the centre instead of subtracted"),
    ("off_by_one", "the answer is one pixel left of the correct one"),
    ("no_half_shift", "the whole width is subtracted instead of half of it"),
]


def random_case(rng):
    return {"center": rng.choice((0, 7, rng.randrange(0, 0x1_0000_0000))),
            "w": rng.choice((0, 1, -1, -2, rng.randrange(-0x4000, 0x4000), rng.randrange(0, 0x1_0000_0000))),
            "value": rng.randrange(0, 0x100)}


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
        cases.append(random_case(rng))

    rig = Rig(machine)
    for case_index, spec in enumerate(cases):
        case = build(machine, spec)
        try:
            check(rig, case)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            case = build(machine, spec)
            try:
                check(rig, case, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()