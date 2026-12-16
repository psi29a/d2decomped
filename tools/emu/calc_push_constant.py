# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006c19c0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python calc_push_constant.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c19c0

`FUN_006c19c0` (0x6c19c0..0x6c1a4e, 143 bytes, `RET 0x4`, one stack word), the
Skills.txt calc compiler's push-constant emitter (`calc_push_constant`), the
VM ops 7 / 8 / 9 of skills.md ("push a 1 / 2 / 4-byte constant"):

    PUSH EBP ; MOV EBP,ESP ; MOV EAX,[EBP+0x8]   ; EAX = the stack word (cursor)
    PUSH EBX ; LEA EBX,[EDX+0x80] ; CMP EBX,0xff ; JA big
    small: MOV EBX,EAX ; SUB EBX,ECX ; CMP EBX,ESI ; JL write7
           MOV byte ptr [ECX],0 ; XOR EAX,EAX ; POP EBX ; POP EBP ; RET 4
    write7: MOV byte ptr [EAX],0x7 ; ADD EAX,1 ; MOV byte ptr [EAX],DL
            ADD EAX,1 ; ADD dword ptr [EDI+0x144],1 ; POP EBX ; POP EBP ; RET 4
    big: LEA EBX,[EDX+0x8000] ; CMP EBX,0xffff ; MOV EBX,EAX ; JA dword
    word: SUB EBX,ECX ; ADD EBX,3 ; CMP EBX,ESI ; JGE fail8
          MOV byte ptr [EAX],0x8 ; ADD EAX,1 ; MOV word ptr [EAX],DX
          ADD EAX,2 ; ADD dword ptr [EDI+0x144],1 ; POP EBX ; POP EBP ; RET 4
          JGE fail8 -> [ECX]=0, EAX=0, RET 4
    dword: SUB EBX,ECX ; ADD EBX,5 ; CMP EBX,ESI ; JGE fail9
           MOV byte ptr [EAX],0x9 ; ADD EAX,1 ; MOV dword ptr [EAX],EDX
           ADD EAX,4 ; ADD dword ptr [EDI+0x144],1 ; POP EBX ; POP EBP ; RET 4

So EDX is the 32-bit constant, ECX the buffer base, ESI the room limit, EDI a
context whose dword at +0x144 counts the emitted constants, and the stack word
is the write cursor. The magnitude of EDX picks the form, the LEA additions
wrapping mod 2^32: EDX+0x80 <= 0xff gives op 7 with one byte, else EDX+0x8000
<= 0xffff gives op 8 with the low word, else op 9 with the whole dword. The
room check is signed: the small form passes when cursor-base < ESI (it adds
nothing), the word and dword forms when cursor-base+3 and cursor-base+5 are
below ESI. A pass stores the tag and the payload at the cursor, bumps
[EDI+0x144] and returns the cursor past the bytes (2, 3 or 5). A fail stores a
zero byte at ECX and returns 0. EBX is saved; ECX, EDX, ESI and EDI come back
untouched as registers. XrefsTo 0x6c19c0 on 2026-12-16 lists two calls, both
in the compiler FUN_006c1ae0 (0x6c1c8b and 0x6c1ec7); skills.md routes the
call-site ternary token and the operand/constant emit through it.

The function calls nothing, so no hook is needed: the case lays ECX and the
cursor in one zero-filled-then-sentinel buffer, EDI in a context buffer with
+0x144 primed, then calls and reads back EAX, the cursor window, the ECX byte,
the counter and the preserved registers. `--mutation-check` plants one defect
at a time in the model.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x6C19C0
MASK = 0xFFFFFFFF
CALL_LIMIT = 20_000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
SENTINEL = 0xCC
WINDOW = 5
COUNTER_OFF = 0x144


def s32(value):
    """A 32-bit register value read as a signed integer (the CMP is signed)."""
    value &= MASK
    return value - 0x100000000 if value >= 0x80000000 else value


def model(cursor, edx, delta, esi, counter0, mutation=None):
    """What the disassembly says the case answers, with one defect planted.
    delta is cursor - ECX; the NUL counter lives at EDI+0x144."""
    edx &= MASK
    # the magnitude class; the LEA additions wrap mod 2^32
    small_hi = 0x100 if mutation == "class_small_wide" else 0xFF
    mid_hi = 0x10000 if mutation == "class_mid_wide" else 0xFFFF
    if ((edx + 0x80) & MASK) <= small_hi:
        tag, extra, width = 0x7, 0, 1
    elif ((edx + 0x8000) & MASK) <= mid_hi:
        tag, extra, width = 0x8, 3, 2
    else:
        tag, extra, width = 0x9, 5, 4
    if mutation == "extra_small_two":
        extra = 2 if width == 1 else extra
    # the room check is signed; the small form adds nothing to delta
    need = s32((delta + extra) & MASK)
    room = s32(esi & MASK)
    if mutation == "capacity_le":
        fits = need <= room
    elif mutation == "capacity_unsigned":
        fits = ((delta + extra) & MASK) < (esi & MASK)
    else:
        fits = need < room
    if fits:
        payload = [(edx >> (8 * i)) & 0xFF for i in range(width)]
        window = bytes([tag] + payload + [SENTINEL] * (WINDOW - 1 - width))
        eax = (cursor + 1 + width) & MASK
        counter = (counter0 + 1) & MASK
        ecx_byte = SENTINEL
    else:
        window = bytes([SENTINEL] * WINDOW)
        eax = 1 if mutation == "fail_eax_one" else 0
        counter = (counter0 + 1) & MASK if mutation == "counter_on_fail" \
            else counter0
        ecx_byte = SENTINEL if mutation == "fail_no_zero" else 0
    if mutation == "counter_not_inc" and fits:
        counter = counter0
    if mutation == "eax_off" and fits:
        eax = (eax + 1) & MASK
    return {"eax": eax, "counter": counter, "window": window,
            "ecx_byte": ecx_byte}


class Rig:
    """One emulator; each case lays the buffers, primes the counter and calls
    FUN_006c19c0 with the registers and the stack cursor the case asks for."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, case):
        """(edx, delta, esi, counter0, ebx_in): call and return EAX, the
        cursor window, the ECX byte, the counter and the preserved registers."""
        edx, delta, esi, counter0, ebx_in = case
        machine = self.machine
        region = machine.alloc(0x200)
        machine.mu.mem_write(region, bytes([SENTINEL]) * 0x200)
        ctx = machine.alloc(0x150)
        machine.w32(ctx + COUNTER_OFF, counter0)
        ecx = region
        cursor = region + delta
        answer = machine.call(FUNC, cursor, ecx=ecx, edx=edx, limit=CALL_LIMIT,
                              regs={"ebx": ebx_in, "esi": esi, "edi": ctx})
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        answer &= MASK
        return {"eax": answer,
                "window": bytes(machine.read(cursor, WINDOW)),
                "ecx_byte": machine.read(ecx, 1)[0],
                "counter": machine.r32(ctx + COUNTER_OFF),
                "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
                "esi": machine.mu.reg_read(UC_X86_REG_ESI),
                "edi": machine.mu.reg_read(UC_X86_REG_EDI),
                "edx": machine.mu.reg_read(UC_X86_REG_EDX),
                "cursor": cursor, "ecx": ecx, "ctx": ctx}


def describe(key, got, want):
    return f"got={got!r} want={want!r}"


MUTATIONS = (
    "class_small_wide",
    "class_mid_wide",
    "extra_small_two",
    "capacity_le",
    "capacity_unsigned",
    "counter_not_inc",
    "counter_on_fail",
    "fail_no_zero",
    "fail_eax_one",
    "eax_off",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "window_corrupt",
)


def fixed_cases():
    """The twelve hand-picked cases: the three forms with a pass and a fail,
    the magnitude boundaries, the signed-room edge and the small-form room
    edge that the binary's missing +2 makes diverge."""
    return [
        (0x40, 0x40, 0x100, 0, 0x11111111),        # small pass
        (0x40, 0x40, 0x40, 5, 0x22222222),         # small fail (need == ESI)
        (0x100, 0x40, 0x100, 0, 0x33333333),       # word pass
        (0x100, 0x40, 0x10, 0, 0x44444444),        # word fail
        (0x8000, 0x40, 0x100, 0, 0x55555555),      # dword pass
        (0x8000, 0x40, 0x45, 0, 0x12121212),       # dword fail (need == ESI)
        (0x7F, 0x40, 0x100, 0, 0x23232323),        # largest small constant
        (0x80, 0x40, 0x100, 0, 0x34343434),        # smallest word constant
        (0x7FFF, 0x40, 0x100, 0, 0x45454545),      # largest word constant
        (0x40, 0x40, 0x80000000, 0, 0x56565656),   # signed room: ESI negative
        (0x40, 0x40, 0x41, 0, 0x67676767),         # small room edge (+0 vs +2)
        (0xFFFFFFFF, 0x40, 0x100, 9, 0x78787878),  # EDX+0x80 wraps to small
    ]


def random_case(rng):
    edx = rng.choice([rng.randrange(0, 0x100), rng.randrange(0, 0x10000),
                      rng.randrange(0, 0x100000000),
                      rng.randrange(0xFFFFFFF0, 0x100000000)])
    delta = rng.randrange(8, 0x100)
    esi = rng.choice([rng.randrange(0, 0x200), rng.randrange(0x40, 0x1000),
                      rng.randrange(0x80000000, 0x100000000)])
    counter0 = rng.randrange(0, 0x10000)
    ebx_in = rng.choice([0x11111111, 0x22222222, 0x33333333, 0x44444444])
    return (edx, delta, esi, counter0, ebx_in)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        edx, delta, esi, counter0, ebx_in = case
        want = model(got["cursor"], edx, delta, esi, counter0, mutation)
        want["ebx"] = 0 if mutation == "ebx_clobbered" else ebx_in
        want["esi"] = 0 if mutation == "esi_clobbered" else esi
        want["edi"] = 0 if mutation == "edi_clobbered" else got["ctx"]
        want["edx"] = edx
        if mutation == "window_corrupt":
            want["window"] = bytes([(want["window"][0] + 1) & 0xFF]) + \
                want["window"][1:]
        for key in ("eax", "window", "ecx_byte", "counter",
                    "ebx", "esi", "edi", "edx"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} calc_push_constant")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()