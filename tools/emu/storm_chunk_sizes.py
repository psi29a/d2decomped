# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00412B10 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python storm_chunk_sizes.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00412b10

`FUN_00412B10` (`0x412b10..0x412b9c`, 55 instructions) checks a chunk against
the block it expects and then asks `FUN_00411B90` for its sizes.  Three stack
arguments — `block` (`[EBP+8]`), `arg2` (`[EBP+0xc]`, read nowhere) and the
chunk `P` (`[EBP+0x10]`) — and `ret 0xc`.  It calls four helpers, so all four
are hooked and answer fresh random values per case:

    CMP [0x7788d0],0; JNZ main        the one-time-init flag is already set
    CALL FUN_00411CD0                  (RET: the init hook sets the flag when it
                                       answers "ok"; the real init reads the two
                                       registry names and sets it to 1)
    CMP [0x7788d0],0; JNZ main; still 0:
      PUSH -1; PUSH 0x6cedac; MOV ESI,0x8510007d; CALL FUN_004117A0 (RET 8:
      the error report; the hook records ESI and the two stack words)
      OR EAX,0xffffffff                EAX = -1
    main: EBX = P; ECX = 0; EDX = 1; EDI = 0
      CALL FUN_00411910                (the live check, EAX = P; RET: the hook
                                       answers a pre-chosen value, 0 means dead)
      TEST EAX,EAX; JZ fail
      TEST byte [P-5],8; LEA EAX,[P-8]; JZ +
        MOV EAX,[P-0xc]                bit 3 of [P-5]: the header base is that
      MOVZX ECX,word [EAX+4]; SHL ECX,0x10; MOV EDX,[ECX+4]
      CMP EDX,[EBP+8]; JZ sizes        the handle's block must be `block`
    fail: OR EAX,0xffffffff            EAX = -1
    sizes: ECX = &[EBP+8]; ESI = &[EBP+0x10]; EDX = P
      CALL FUN_00411B90                (RET: the hook writes a random dword
                                       through ECX and one through ESI and
                                       answers a return the caller ignores)
      EAX = [EBP+0x10]                 the dword the hook stored through ESI
    RET 0xc

So the return is -1 on the three fail paths (init failed, dead chunk, wrong
block) and otherwise the dword `FUN_00411B90` stored through `&[EBP+0x10]`;
the `&[EBP+8]` slot is overwritten with the other dword it stores, and `[EBP+0xc]`
keeps `arg2`.  `DAT_007788d0` keeps its value unless the init ran, then holds
the init's answer.

The observables of a case are the ordered events of the four hooks (with the
registers and stack words each call receives), `DAT_007788d0`, the two buffers
around the chunk and the alternate header (they keep their content: with the
helpers hooked nothing writes a header), the two handle-table dwords at
`(idx << 16) + 4` and `+ 8` (sentinels), the block above the three arguments,
the three argument slots, the returned EAX, the junk values EBX/ESI/EDI leave
with, the ESP after `ret 0xc` and EIP == emu.RET_MAGIC.  `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught.

XrefsTo: 0 callers (2026-12-04).  `d2d` has no counterpart of this function.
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
FUNC = 0x412B10
CALL_INIT = 0x411CD0           # RET at 0x411d30: no stack words
CALL_REPORT = 0x4117A0         # RET 8 at 0x4117c7: two stack words
CALL_LIVE = 0x411910           # RET at 0x411993: no stack words
CALL_SIZES = 0x411B90          # RET at 0x411ba4/0x411bc0: no stack words
CALL_LIMIT = 100000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ARG_WORDS = 3                                  # RET 0xc at 0x412b41/0x412b9c
ENTRY_ESP = SP_TOP - 4 * (1 + ARG_WORDS)        # ESP at the first instruction
SLOT1 = ENTRY_ESP + 4                          # [EBP+0x8]: block
SLOT2 = ENTRY_ESP + 8                          # [EBP+0xc]: arg2, read nowhere
SLOT3 = ENTRY_ESP + 12                         # [EBP+0x10]: the chunk
ABOVE = ENTRY_ESP + 4 * (ARG_WORDS + 1)        # the caller's frame, above the arguments
INIT_FLAG = 0x7788D0                           # DAT_007788d0, the init switch
ERROR_STRING = 0x6CEDAC                        # PUSH 0x6cedac before the report
ERROR_CODE = 0xFFFFFFFF                        # PUSH -1 before the report
ERROR_ESI = 0x8510007D                         # MOV ESI before the report
BLOCK_VAL = 0x42424242                         # the block the table slot holds
OTHER_VAL = 0x43434343                         # the block of the IDX2 word
DECOY8 = 0x44444444                            # the dword at (idx << 16) + 8
DECOY3 = 0x45454545                            # the block of the IDX3 word
IDX0 = 0x3000                                  # the header word of [P-4]
IDX2 = IDX0 + 100                              # the header word of the hval header
IDX3 = IDX0 + 200                              # the decoy word at [P]
CHUNK_OFF = 0x20                               # where the chunk sits in its buffer
PAD_SIZE, HDR_SIZE = 0x80, 0x40
ABOVE_BYTES = b"\x3B" * 32
JUNK = {"ebx": 0x88888888, "esi": 0x99999999, "edi": 0xAAAAAAAA}


def pattern(fill, size):
    """A buffer the model and the run both start from."""
    return bytes(((i * 7 + fill * 3 + 5) & 0xFF) for i in range(size))


def pad_bytes(fill, b5, idx, hval):
    """The chunk buffer's content: the pattern with the bit-3 byte, the two
    header words and the bit-3 header dword placed."""
    pad = bytearray(pattern(fill, PAD_SIZE))
    struct.pack_into("<I", pad, CHUNK_OFF - 0xC, hval)
    pad[CHUNK_OFF - 5] = b5
    struct.pack_into("<H", pad, CHUNK_OFF - 4, idx)
    struct.pack_into("<H", pad, CHUNK_OFF + 0, IDX3)
    return bytes(pad)


def hdr_bytes(fill, idx):
    hdr = bytearray(pattern(fill + 1, HDR_SIZE))
    struct.pack_into("<H", hdr, 0x10 + 4, idx)
    return bytes(hdr)


class Rig:
    """One emulator with the four helpers hooked; each case re-rolls the
    values those hooks answer with.  The buffers are allocated once."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        machine = self.machine
        machine.hook(CALL_INIT, self.init_call, 0)
        machine.hook(CALL_REPORT, self.report_call, 2)
        machine.hook(CALL_LIVE, self.live_call, 0)
        machine.hook(CALL_SIZES, self.sizes_call, 0)
        self.pad = machine.alloc(PAD_SIZE)
        self.hdr = machine.alloc(HDR_SIZE)
        self.chunk = self.pad + CHUNK_OFF
        self.hval = self.hdr + 0x10            # the header base when bit 3 is set

    def init_call(self, machine):
        self.events.append(("init",))
        if self.answers["init_ok"]:
            machine.w32(INIT_FLAG, 1)
        return self.answers["r_init"]

    def report_call(self, machine):
        self.events.append(("report", machine.mu.reg_read(UC_X86_REG_ESI),
                            machine.arg(0), machine.arg(1)))
        return self.answers["r_report"]

    def live_call(self, machine):
        self.events.append(("live", machine.mu.reg_read(UC_X86_REG_EAX),
                            machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        if machine.mu.reg_read(UC_X86_REG_EAX) == 0:
            return 0                           # the real check refuses a null pointer
        return self.answers["live"]

    def sizes_call(self, machine):
        mu = machine.mu
        ecx = mu.reg_read(UC_X86_REG_ECX)
        esi = mu.reg_read(UC_X86_REG_ESI)
        self.events.append(("sizes", ecx, mu.reg_read(UC_X86_REG_EDX), esi))
        machine.w32(ecx, self.answers["w_ecx"])
        machine.w32(esi, self.answers["w_esi"])
        return self.answers["r_free"]

    def run(self, case):
        """Call FUN_00412B10(block, arg2, chunk); return what it did."""
        (fill, b5, init0, init_ok, live_ans, match, idx,
         arg2, w_ecx, w_esi, r_init, r_report, r_free) = case
        machine = self.machine
        self.events = []
        self.answers = {"init_ok": init_ok, "live": live_ans,
                        "r_init": r_init, "r_report": r_report, "r_free": r_free,
                        "w_ecx": w_ecx, "w_esi": w_esi}
        machine.mu.mem_write(self.pad, pad_bytes(fill, b5, idx, self.hval))
        machine.mu.mem_write(self.hdr, hdr_bytes(fill, IDX2))
        machine.w32((idx << 16) + 4, BLOCK_VAL)                     # the handle's block
        machine.w32((idx << 16) + 8, DECOY8)
        machine.w32((IDX2 << 16) + 4, OTHER_VAL)
        machine.w32((IDX3 << 16) + 4, DECOY3)
        machine.w32(INIT_FLAG, init0)
        machine.mu.mem_write(ABOVE, ABOVE_BYTES)
        machine.call(FUNC, BLOCK_VAL if match else OTHER_VAL, arg2 & 0xFFFFFFFF,
                     self.chunk, regs=dict(JUNK), limit=CALL_LIMIT)
        return {
            "events": tuple(self.events),
            "flag": machine.r32(INIT_FLAG),
            "pad": bytes(machine.read(self.pad, PAD_SIZE)),
            "hdr": bytes(machine.read(self.hdr, HDR_SIZE)),
            "table": (machine.r32((idx << 16) + 4), machine.r32((idx << 16) + 8)),
            "above": bytes(machine.read(ABOVE, 32)) == ABOVE_BYTES,
            "slots": (machine.r32(SLOT1), machine.r32(SLOT2), machine.r32(SLOT3)),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """(fill, byte [P-5], init flag, init answer, live answer, match, handle
    word, arg2, w_ecx, w_esi, r_init, r_report, r_free).  Both sides of the
    init `JNZ` pair (flag set / init that succeeds / init that fails), of the
    live `JZ`, of the bit-3 header test (clear, set, and the 0x10 decoy bit),
    of the block `CMP`, and with arg2 equal to the block."""
    return [
        (0x11, 0x00, 1, 0, 1, True, IDX0, 0x99999999, 0x13579BDF, 0x2468ACE0,
         0x77777777, 0x66666666, 0x55555555),   # flag set, live, match: sizes
        (0x11, 0x00, 1, 0, 1, False, IDX0, 0x99999999, 0x13579BDF, 0x2468ACE0,
         0x77777777, 0x66666666, 0x55555555),   # wrong block: -1
        (0x11, 0x00, 1, 0, 0, True, IDX0, 0x99999999, 0x13579BDF, 0x2468ACE0,
         0x77777777, 0x66666666, 0x55555555),   # dead chunk: -1
        (0x11, 0x00, 0, 0, 1, True, IDX0, 0x99999999, 0x13579BDF, 0x2468ACE0,
         0x77777777, 0x66666666, 0x55555555),   # the init fails: the report
        (0x11, 0x00, 0, 1, 1, True, IDX0, 0x99999999, 0x13579BDF, 0x2468ACE0,
         0x77777777, 0x66666666, 0x55555555),   # the init succeeds: sizes
        (0x11, 0x08, 1, 0, 1, False, IDX0, 0x99999999, 0x13579BDF, 0x2468ACE0,
         0x77777777, 0x66666666, 0x55555555),   # bit-3 header (hval, IDX2): match
        (0x11, 0x08, 1, 0, 1, True, IDX0, 0x99999999, 0x13579BDF, 0x2468ACE0,
         0x77777777, 0x66666666, 0x55555555),   # bit-3 header: IDX2 != block: -1
        (0x11, 0x10, 1, 0, 1, True, IDX0, 0x99999999, 0x13579BDF, 0x2468ACE0,
         0x77777777, 0x66666666, 0x55555555),   # the decoy bit 0x10: bit 3 clear
        (0x11, 0x07, 1, 0, 1, True, IDX0, 0x99999999, 0x13579BDF, 0x2468ACE0,
         0x77777777, 0x66666666, 0x55555555),   # the low bits, bit 3 clear
        (0x11, 0xFF, 0, 1, 1, False, IDX0 + 15, 0x99999999, 0x13579BDF,
         0x2468ACE0, 0x77777777, 0x66666666, 0x55555555),   # bit 3 with the rest
        (0x11, 0x00, 1, 0, 1, False, IDX0, BLOCK_VAL, 0x13579BDF, 0x2468ACE0,
         0x77777777, 0x66666666, 0x55555555),   # arg2 equals the block: still compared
        (0xFF, 0x00, 1, 0, 0x7FFFFFFF, True, IDX0, 0x99999999, 0x13579BDF,
         0x2468ACE0, 0x77777777, 0x66666666, 0x55555555),   # any non-zero live answer
    ]


def random_case(rng):
    idx = rng.randrange(IDX0, IDX0 + 16)
    live = rng.choice([0, 1, rng.getrandbits(31) + 1])
    return (rng.getrandbits(8), rng.getrandbits(8),
            rng.choice([0, 1]), rng.choice([0, 1]), live,
            rng.choice([True, False]), idx,
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32))


def model(case, rig, mutation=None):
    """What FUN_00412B10 should do, from its disassembly.  The expectation is
    built from the inputs and the answers the hooks were told to give, never
    from the hook log."""
    (fill, b5, init0, init_ok, live_ans, match, idx,
     arg2, w_ecx, w_esi, r_init, r_report, r_free) = case
    chunk, hval = rig.chunk, rig.hval
    arg1 = BLOCK_VAL if match else OTHER_VAL
    events = []
    flag = init0
    sizes_ran = False
    if init0 == 0 and mutation != "init_not_called":
        events.append(("init",))
        flag = init_ok
    init_failed = init0 == 0 and (init_ok == 0 or mutation == "init_not_called")
    returned = 0xFFFFFFFF
    if init_failed:
        report = ("report", ERROR_ESI, ERROR_STRING, ERROR_CODE)
        if mutation == "report_esi_wrong":
            report = ("report", ERROR_ESI ^ 1, ERROR_STRING, ERROR_CODE)
        elif mutation == "report_args_swapped":
            report = ("report", ERROR_ESI, ERROR_CODE, ERROR_STRING)
        events.append(report)
        if mutation == "error_ret_zero":
            returned = 0                            # bug: the OR -1 lost
    else:
        live_ecx, live_edx = 0, 1
        if mutation == "live_ecx_is_chunk":
            live_ecx = chunk                        # bug: the wrong register
        elif mutation == "live_edx_zero":
            live_edx = 0                            # bug: no "report" flag
        events.append(("live", chunk, live_ecx, live_edx))
        live_ok = live_ans != 0
        if mutation == "live_test_inverted":
            live_ok = not live_ok                   # bug: the JZ arm swapped
        if live_ok:
            bit3 = b5 & 8
            if mutation == "header_bit_0x10":
                bit3 = b5 & 0x10                    # bug: the sibling's test bit
            base = hval if bit3 else chunk - 8
            word = IDX2 if bit3 else idx          # the hval header carries IDX2
            if mutation == "header_chunk_minus_4":
                base, word = chunk - 4, IDX3       # bug: the base one dword up
            elif mutation == "header_word_off_8":
                word = IDX3                         # bug: the word at base + 8
            blocks = {idx: BLOCK_VAL, IDX2: OTHER_VAL, IDX3: DECOY3}
            table = DECOY8 if mutation == "table_offset_8" else blocks[word]
            compare = arg2 if mutation == "cmp_uses_arg2" else arg1
            sizes_ran = table == compare
            if sizes_ran:
                sizes_ecx, sizes_esi = SLOT1, SLOT3
                if mutation == "sizes_ptrs_swapped":
                    sizes_ecx, sizes_esi = SLOT3, SLOT1
                sizes_edx = base if mutation == "sizes_edx_is_header" else chunk
                events.append(("sizes", sizes_ecx, sizes_edx, sizes_esi))
                returned = w_esi
                if mutation == "return_r_free":
                    returned = r_free               # bug: the callee's EAX used
                elif mutation == "return_is_arg3":
                    returned = chunk                # bug: the stored dword lost
            elif mutation == "error_ret_zero":
                returned = 0                        # bug: the OR -1 lost
    slots = (arg1, arg2 & 0xFFFFFFFF, chunk)
    if sizes_ran:
        slots = (w_ecx, arg2 & 0xFFFFFFFF, w_esi)
        if mutation == "slot1_not_written":
            slots = (arg1, arg2 & 0xFFFFFFFF, w_esi)     # bug: the first store lost
        elif mutation == "slot3_not_written":
            slots = (w_ecx, arg2 & 0xFFFFFFFF, chunk)     # bug: the second store lost
    pad = bytearray(pad_bytes(fill, b5, idx, hval))
    if mutation == "chunkpad_written":
        pad[CHUNK_OFF - 5] &= 0xF7                  # bug: claims the flag byte wiped
    hdr = bytearray(hdr_bytes(fill, IDX2))
    if mutation == "hdr_written":
        hdr[0x14] = 0xEE                            # bug: claims a header written
    table_out = (BLOCK_VAL, DECOY8)
    if mutation == "table_written":
        table_out = (0, DECOY8)                     # bug: claims the slot cleared
    if mutation == "flag_zero_after_init":
        flag = 0                                    # bug: the init flag left
    esp = ENTRY_ESP + 4 + 4 * ARG_WORDS
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP                             # bug: no pops, no RET 0xc
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4                         # bug: a plain RET
    return {
        "events": tuple(events),
        "flag": flag,
        "pad": bytes(pad),
        "hdr": bytes(hdr),
        "table": table_out,
        "above": mutation != "caller_frame_written",
        "slots": slots,
        "returned": returned,
        "ebx": JUNK["ebx"],
        "esi": w_esi if mutation == "esi_scratched" else JUNK["esi"],
        "edi": JUNK["edi"],
        "esp": esp,
    }


MUTATIONS = (
    "init_not_called", "report_esi_wrong", "report_args_swapped", "error_ret_zero",
    "live_ecx_is_chunk", "live_edx_zero", "live_test_inverted",
    "header_bit_0x10", "header_chunk_minus_4", "header_word_off_8", "table_offset_8",
    "cmp_uses_arg2", "sizes_ptrs_swapped", "sizes_edx_is_header",
    "return_r_free", "return_is_arg3", "slot1_not_written", "slot3_not_written",
    "flag_zero_after_init", "chunkpad_written", "hdr_written", "table_written",
    "caller_frame_written", "esi_scratched", "frame_not_popped", "ret_no_cleanup",
)

KEYS = ("events", "flag", "pad", "hdr", "table", "above", "slots", "returned",
        "ebx", "esi", "edi", "esp")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig, mutation)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (storm_chunk_sizes)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()