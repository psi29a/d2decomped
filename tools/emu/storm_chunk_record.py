# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004121D0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python storm_chunk_record.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004121d0

`FUN_004121D0` (`0x4121d0..0x412234`, 42 instructions) takes the SMemAlloc
handle in EAX and three stack arguments — the chunk pointer `P` (`[EBP+8]`),
`arg2` (`[EBP+0xc]`) and `n` (`[EBP+0x10]`) — and `ret 0xc`.  It calls three
helpers, so all three are hooked and answer fresh random values per case:

    EBX = EAX (the handle)
    CALL FUN_004119B0 with ECX = n, EDX = &[EBP-0x14], ESI = &[EBP-0x10] and
      the stack pair &[EBP-0xc], &[EBP-0x8] (RET 8): the helper stores two flag
      dwords through EDX/ESI and the aligned size and the pad through the two
      stack pointers (the real helper computes them from n and the debug-memory
      globals; the hook answers them instead)
    flag = (byte [P+3] & 0xfe) | (1 if the dword at [EBP-0x10] is nonzero),
      stored at [EBP-1] (MOV AL,[ESI+3] / AND AL,0xfe / CMP [EBP-0x10],0 /
      SETNZ DL / OR AL,DL)
    CALL FUN_00411C70 with ECX = P, EDX = (&[EBP-0xc] & 0xffffff00) | that bit
      (the SETNZ DL is the only write to EDX between the calls; the real helper
      overwrites EDX at entry), EBX = the handle, EDI = &[EBP-0xc] and the
      stack word &[EBP-0x8] (RET 4)
    CALL FUN_00411A50 with EAX = P, CL = the flag byte, EDX = the pad
      ([EBP-8]), ESI = the aligned size ([EBP-0xc]) and the stack word EBX
      (RET 4): the real helper writes the chunk header at P
    EAX = n - arg2; ADD [EBX+0x18],EAX
    POP EDI/ESI/EBX; MOV ESP,EBP; POP EBP; RET 0xc

EAX at the `ret` is `n - arg2` (the three hooked return values are read
nowhere), and `[handle+0x18]` gains `n - arg2` modulo 2^32.  The chunk buffer
and the rest of the handle keep their content: with the helpers hooked, no
write reaches P.

The observables of a case are the ordered events of the three hooks (with the
registers and stack words each call receives), the four frame locals the first
helper's hook wrote through its pointers, the flag byte at [EBP-1], the chunk
buffer, the handle buffer (its +0x18 slot excepted), the block above the three
arguments, the returned EAX, the junk values EBX/ESI/EDI leave with, the ESP
after `ret 0xc` and EIP == emu.RET_MAGIC.  `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught.

XrefsTo: 1 caller, FUN_00412F30 (2026-12-04).  `d2d` has no counterpart of
this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4121D0
CALL_SIZE = 0x4119B0           # RET 8 at 0x411a12: two stack words
CALL_APPEND = 0x411C70         # RET 4 at 0x411cbc: one stack word
CALL_HEADER = 0x411A50         # RET 4 at 0x411a76: one stack word
CALL_LIMIT = 100000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ARG_WORDS = 3                                  # RET 0xc at 0x412234
ENTRY_ESP = SP_TOP - 4 * (1 + ARG_WORDS)        # ESP at the first instruction
EBP = ENTRY_ESP - 4                            # after PUSH EBP
L1 = EBP - 0x14                               # the first helper's flag dword 1
L2 = EBP - 0x10                               # its flag dword 2 (the SETNZ bit)
ALIGNED = EBP - 0xC                           # its aligned size
PAD = EBP - 0x8                               # its pad
FLAG = EBP - 1                                # the flag byte the caller builds
ABOVE = ENTRY_ESP + 4 * (ARG_WORDS + 1)        # the caller's frame, above the arguments
BUF_SIZE = 64
ABOVE_BYTES = b"\x3B" * 32
JUNK = {"ebx": 0x88888888, "esi": 0x99999999, "edi": 0xAAAAAAAA}
LOCAL_SENTINEL = 0xC0DE0000
ANSWER_KEYS = ("l1", "l2", "aligned", "pad", "r1", "r2", "r3")


def pattern(fill):
    """A buffer the model and the run both start from."""
    return bytes(((i * 7 + fill * 3 + 5) & 0xFF) for i in range(BUF_SIZE))


def with_byte3(fill, p3):
    out = bytearray(pattern(fill))
    out[3] = p3
    return bytes(out)


class Rig:
    """One emulator with the three helpers hooked; each case re-rolls the
    values those hooks answer with.  The chunk and the handle are allocated
    once, so every case starts from the same addresses."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        machine = self.machine
        machine.hook(CALL_SIZE, self.size_call, 2)
        machine.hook(CALL_APPEND, self.append_call, 1)
        machine.hook(CALL_HEADER, self.header_call, 1)
        self.chunk = machine.alloc(BUF_SIZE)
        self.handle = machine.alloc(BUF_SIZE)

    def size_call(self, machine):
        mu = machine.mu
        self.events.append(("size",
                            mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                            mu.reg_read(UC_X86_REG_ESI),
                            machine.arg(0), machine.arg(1)))
        machine.w32(machine.arg(1), self.answers["pad"])
        machine.w32(machine.arg(0), self.answers["aligned"])
        machine.w32(mu.reg_read(UC_X86_REG_EDX), self.answers["l1"])
        machine.w32(mu.reg_read(UC_X86_REG_ESI), self.answers["l2"])
        return self.answers["r1"]

    def append_call(self, machine):
        mu = machine.mu
        self.events.append(("append",
                            mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                            mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_EDI),
                            machine.arg(0)))
        return self.answers["r3"]

    def header_call(self, machine):
        mu = machine.mu
        self.events.append(("header",
                            mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_ECX),
                            mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_ESI),
                            machine.arg(0)))
        return self.answers["r2"]

    def run(self, case):
        """Call FUN_004121D0(handle, P, arg2, n); return what it did."""
        p_fill, p3, init18, arg2, n, answers = case
        machine = self.machine
        self.events = []
        self.answers = answers
        machine.mu.mem_write(self.handle, pattern(p_fill))
        machine.w32(self.handle + 0x18, init18 & 0xFFFFFFFF)
        machine.mu.mem_write(self.chunk, with_byte3(p_fill, p3))
        machine.mu.mem_write(ABOVE, ABOVE_BYTES)
        for addr in (L1, L2, ALIGNED, PAD):
            machine.w32(addr, LOCAL_SENTINEL)
        machine.call(FUNC, self.chunk, arg2 & 0xFFFFFFFF, n & 0xFFFFFFFF,
                     regs={"eax": self.handle, "ebx": JUNK["ebx"],
                           "esi": JUNK["esi"], "edi": JUNK["edi"]},
                     limit=CALL_LIMIT)
        return {
            "events": tuple(self.events),
            "locals": (machine.r32(L1), machine.r32(L2),
                       machine.r32(ALIGNED), machine.r32(PAD)),
            "flag": machine.mu.mem_read(FLAG, 1)[0],
            "chunk": bytes(machine.read(self.chunk, BUF_SIZE)),
            "handle": bytes(machine.read(self.handle, BUF_SIZE)),
            "above": bytes(machine.read(ABOVE, 32)) == ABOVE_BYTES,
            "slots": (machine.r32(ENTRY_ESP + 4), machine.r32(ENTRY_ESP + 8),
                      machine.r32(ENTRY_ESP + 12)),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """(fill of P, byte [P+3], initial [handle+0x18], arg2, n, answers).  Both
    sides of the `CMP [EBP-0x10],0` / SETNZ (l2 zero and non-zero, including
    the even non-zero l2 that an `& 1` would call zero), both parities of the
    byte [P+3] against the `AND AL,0xfe`, and the wraps of `n - arg2`."""
    def ans(l1=0x11111111, l2=0, aligned=0x22222222, pad=0x33333333,
            r1=0x44444444, r3=0x55555555, r2=0x66666666):
        return {"l1": l1, "l2": l2, "aligned": aligned, "pad": pad,
                "r1": r1, "r2": r2, "r3": r3}

    return [
        (0x11, 0x00, 0x00000000, 0x00000000, 0x00000000, ans()),        # no bits, delta 0
        (0x11, 0x00, 0x00000000, 0x00000000, 0x00000000, ans(l2=1)),     # the SETNZ bit on
        (0x11, 0x01, 0x00000000, 0x00000000, 0x00000000, ans()),         # odd byte, bit clear
        (0x11, 0x01, 0x00000000, 0x00000000, 0x00000000, ans(l2=2)),     # even non-zero l2
        (0x11, 0xFF, 0xFFFFFFFF, 0x00000001, 0x00000000, ans(l2=0xFFFFFFFF)),
        (0x11, 0xFE, 0x12345678, 0xFFFFFFFF, 0x00000001, ans(l2=1)),     # n - arg2 wraps to 2
        (0x11, 0x03, 0x80000000, 0x00000000, 0x7FFFFFFF, ans(l2=0)),
        (0x11, 0x00, 0x00000000, 0x80000000, 0x7FFFFFFF, ans(l2=1)),
        (0x11, 0x02, 0xFFFFFFFF, 0x7FFFFFFF, 0x80000000, ans(l2=0)),
        (0x11, 0x04, 0x55555555, 0x12345678, 0x12345678, ans(l2=3)),     # delta 0 again
    ]


def random_case(rng):
    p3 = rng.choice([rng.getrandbits(8), rng.randrange(0, 8), 0x00, 0xFF])
    n = rng.choice([rng.getrandbits(32), rng.randint(0, 0x10000),
                    rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF])])
    arg2 = rng.choice([rng.getrandbits(32), n,
                       rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF])])
    answers = {key: rng.getrandbits(32) for key in ANSWER_KEYS}
    answers["l2"] = rng.choice([0, 1, 2, 0xFFFFFFFF, answers["l2"]])
    return (rng.getrandbits(8), p3, rng.getrandbits(32), arg2 & 0xFFFFFFFF,
            n & 0xFFFFFFFF, answers)


def model(case, chunk, handle, mutation=None):
    """What FUN_004121D0 should do, from its disassembly.  The expectation is
    built from the inputs and the answers the hooks were told to give, never
    from the hook log."""
    p_fill, p3, init18, arg2, n, answers = case
    l1, l2 = answers["l1"], answers["l2"]
    aligned, pad = answers["aligned"], answers["pad"]
    r2 = answers["r2"]
    chunk_buf = bytearray(with_byte3(p_fill, p3))
    handle_buf = bytearray(pattern(p_fill))
    handle_buf[0x18:0x1C] = struct.pack("<I", init18 & 0xFFFFFFFF)
    bit = 1 if l2 != 0 else 0
    if mutation == "flag_bit_from_l1":
        bit = 1 if l1 != 0 else 0                  # bug: the other flag dword
    elif mutation == "flag_bit_from_l2_low":
        bit = l2 & 1                               # bug: the low bit, not non-zero
    flag = (p3 & 0xFE) | bit
    if mutation == "flag_mask_ff":
        flag = p3 | bit                            # bug: no AND 0xfe
    elif mutation == "flag_or_dropped":
        flag = p3 & 0xFE                           # bug: the SETNZ bit lost
    size_ptrs = (L1, L2)
    size_ecx = n & 0xFFFFFFFF
    if mutation == "size_ecx_is_arg2":
        size_ecx = arg2 & 0xFFFFFFFF               # bug: the second argument
    elif mutation == "size_ptrs_swapped":
        size_ptrs = (L2, L1)
    elif mutation == "size_arg1_is_always_pad":
        size_ptrs = (PAD, ALIGNED)
    size_event = ("size", size_ecx, size_ptrs[0], size_ptrs[1], ALIGNED, PAD)
    edx_append = (ALIGNED & 0xFFFFFF00) | bit
    if mutation == "append_edx_low_dropped":
        edx_append = ALIGNED & 0xFFFFFF00          # bug: the SETNZ DL lost
    elif mutation == "append_edx_full":
        edx_append = ALIGNED                       # bug: SETNZ DL never ran
    elif mutation == "append_edx_is_l2":
        edx_append = l2                            # bug: the wrong register
    edi_append = EDI_VALUE
    if mutation == "append_edi_is_pad":
        edi_append = PAD                           # bug: the wrong LEA
    append_event = ("append", chunk, edx_append, handle, edi_append, PAD)
    # MOV CL,[EBP-1] writes only the low byte: ECX keeps the chunk pointer's
    # high bits from the FUN_00411C70 call.
    header_ecx = (chunk & 0xFFFFFF00) | flag
    header_event = ("header", chunk, header_ecx, pad, aligned, handle)
    if mutation == "header_pad_from_l2":
        header_event = ("header", chunk, header_ecx, l2, aligned, handle)
    elif mutation == "header_aligned_from_l1":
        header_event = ("header", chunk, header_ecx, pad, l1, handle)
    elif mutation == "header_flag_is_p3":
        header_event = ("header", chunk, (chunk & 0xFFFFFF00) | p3, pad, aligned, handle)
    elif mutation == "header_arg0_is_chunk":
        header_event = ("header", chunk, flag, pad, aligned, chunk)
    delta = (n - arg2) & 0xFFFFFFFF
    if mutation == "delta_swapped":
        delta = (arg2 - n) & 0xFFFFFFFF            # bug: the operands exchanged
    elif mutation == "delta_is_n":
        delta = n & 0xFFFFFFFF                     # bug: arg2 dropped
    elif mutation == "delta_is_arg2":
        delta = arg2 & 0xFFFFFFFF                  # bug: n dropped
    elif mutation == "delta_dropped":
        delta = 0                                  # bug: the ADD never runs
    at = 0x14 if mutation == "delta_wrong_offset" else 0x18
    old = struct.unpack("<I", bytes(handle_buf[at:at + 4]))[0]
    handle_buf[at:at + 4] = struct.pack("<I", (old + delta) & 0xFFFFFFFF)
    if mutation == "chunk_written":
        chunk_buf[3] &= 0xEF                       # bug: claims the FUN_00411C20 wipe
    elif mutation == "handle_neighbour_written":
        handle_buf[0x14] = 0xDE                   # bug: claims a stray write
    locals_out = (answers["l1"], answers["l2"], aligned, pad)
    if mutation == "size_ptrs_swapped":
        locals_out = (answers["l2"], answers["l1"], aligned, pad)
    returned = delta
    if mutation == "return_zero":
        returned = 0                               # bug: no value
    elif mutation == "return_callee2":
        returned = r2                              # bug: the hook's EAX used
    elif mutation == "return_arg2":
        returned = arg2 & 0xFFFFFFFF               # bug: the last register kept
    esp = ENTRY_ESP + 4 + 4 * ARG_WORDS
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP                            # bug: no pops, no RET 0xc
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4                        # bug: a plain RET
    slots = (chunk, arg2 & 0xFFFFFFFF, n & 0xFFFFFFFF)
    if mutation == "arg_slot_written":
        slots = (chunk, 0, n & 0xFFFFFFFF)         # bug: claims a slot changed
    return {
        "events": (size_event, append_event, header_event),
        "locals": locals_out,
        "flag": flag,
        "chunk": bytes(chunk_buf),
        "handle": bytes(handle_buf),
        "above": mutation != "caller_frame_written",
        "slots": slots,
        "returned": returned,
        "ebx": JUNK["ebx"],
        "esi": aligned if mutation == "esi_scratched" else JUNK["esi"],
        "edi": JUNK["edi"],
        "esp": esp,
    }


EDI_VALUE = EBP - 0xC          # what EDI holds at the FUN_00411C70 call


MUTATIONS = (
    "flag_bit_from_l1", "flag_bit_from_l2_low", "flag_mask_ff", "flag_or_dropped",
    "size_ecx_is_arg2", "size_ptrs_swapped", "size_arg1_is_always_pad",
    "append_edx_low_dropped", "append_edx_full", "append_edx_is_l2",
    "append_edi_is_pad", "header_pad_from_l2", "header_aligned_from_l1",
    "header_flag_is_p3", "header_arg0_is_chunk", "delta_swapped", "delta_is_n",
    "delta_is_arg2", "delta_dropped", "delta_wrong_offset", "chunk_written",
    "handle_neighbour_written", "return_zero", "return_callee2", "return_arg2",
    "arg_slot_written", "caller_frame_written", "esi_scratched",
    "frame_not_popped", "ret_no_cleanup",
)

KEYS = ("events", "locals", "flag", "chunk", "handle", "above", "slots",
        "returned", "ebx", "esi", "edi", "esp")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.chunk, rig.handle, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (storm_chunk_record)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()