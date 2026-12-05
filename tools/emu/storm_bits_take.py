# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041e9e0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python storm_bits_take.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041e9e0

`FUN_0041e9e0` is a leaf on Storm's bit-reader record (`source-bits.md`:
`+0` the next 16-bit word, `+4` the bits held, `+8` their count):

    PUSH EBP; MOV EBP,ESP; PUSH ESI; MOV EDX,ECX; MOV ECX,[EDX+0x8]
    PUSH EDI; MOV EDI,[EBP+0x8]; CMP ECX,EDI; JA skip
    MOV EAX,[EDX]; MOVZX ESI,word ptr [EAX]; SHL ESI,CL; ADD ECX,0x10
    MOV [EDX+0x8],ECX; OR [EDX+0x4],ESI; ADD EAX,0x2; MOV [EDX],EAX
    skip: MOV ESI,[EDX+0x4]; MOV EAX,ESI; AND EAX,[EBP+0xc]; MOV ECX,EDI
    SHR ESI,CL; SUB [EDX+0x8],EDI; POP EDI; MOV [EDX+0x4],ESI
    POP ESI; POP EBP; RET 0x8

`ECX` is the record, the two stack words are n (bits) and mask, and the only
test is `CMP [EDX+0x8], EDI` / `JA`: one 16-bit word goes in above the held
bits, shifted by the count (mod 32), when the count is at most n.  The function
then hands back `held AND mask` — taken before the shift — stores `held >> n`
and `count - n`, and leaves EAX as its own scratch.

Every case runs game.exe's own code; the function calls nothing, so nothing is
hooked.  The observables are the returned EAX, EIP at the return sentinel, the
ESP the frame and the `RET 0x8` leave behind, the three record dwords, the nine
dwords around the record, the data buffer, the two caller words and the words
above the frame, plus EBX/ESI/EDI after the restores.  The fixed cases walk the
small domain of count against n (both sides of the `JA`, and the equality the
`JA` drops through) before the random ones.  `--mutation-check` plants one
defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41E9E0
M32 = 0xFFFFFFFF
SPAN = 64
DATA = bytes((i * 13 + 7) & 0xFF for i in range(SPAN))
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
# emu.call pushes RET_MAGIC plus the two stack words, so it enters at SP_INIT-12.
ENTRY_ESP = SP_INIT - 12
FRAME_EBP = ENTRY_ESP - 4                         # after PUSH EBP; MOV EBP,ESP
SLOT_N, SLOT_MASK = FRAME_EBP + 8, FRAME_EBP + 0xC
ESP_AFTER_RET = ENTRY_ESP + 4 + 8                 # POP EBP then RET 0x8
REC_SPAN = 48                                     # the record sits 0x10 into it
SENTINEL = 0x5A5A5A5A


class Rig:
    """One emulator; each case lays out the record, its neighbours and the data."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.data = self.machine.alloc(SPAN)
        block = self.machine.alloc(REC_SPAN)
        self.rec = block + 16

    def run(self, case):
        """Call FUN_0041e9e0; return what it did and left behind."""
        offset, held, count, n, mask, (eax0, ebx0, esi0, edi0) = case
        machine = self.machine
        machine.mu.mem_write(self.data, DATA)
        machine.w32(self.rec, self.data + offset)
        machine.w32(self.rec + 4, held)
        machine.w32(self.rec + 8, count)
        for slot in range(-16, 0, 4):             # the dwords around the record
            machine.w32(self.rec + slot, SENTINEL)
        for slot in range(12, REC_SPAN - 16, 4):
            machine.w32(self.rec + slot, SENTINEL)
        for slot in range(0, 0x40, 4):            # the caller's words above the frame
            machine.w32(SP_INIT + slot, SENTINEL)
        machine.call(FUNC, n, mask, ecx=self.rec, limit=CALL_LIMIT,
                     regs={"eax": eax0, "ebx": ebx0, "esi": esi0, "edi": edi0})
        return {
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "regs": tuple(machine.mu.reg_read(reg) for reg in
                          (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI)),
            "rec": tuple(machine.r32(self.rec + off) for off in (0, 4, 8)),
            "around": tuple(machine.r32(self.rec + off)
                            for off in list(range(-16, 0, 4)) + list(range(12, REC_SPAN - 16, 4))),
            "data": bytes(machine.read(self.data, SPAN)) == DATA,
            "slots": (machine.r32(SLOT_N), machine.r32(SLOT_MASK)),
            "above": tuple(machine.r32(SP_INIT + off) for off in range(0, 0x40, 4)),
        }


def fixed_cases():
    """(offset in the data, held, count, n, mask, (EAX, EBX, ESI, EDI) entry).
    The count/n grid walks the `CMP` / `JA` from both sides, equality included;
    the extremes then move one word at a time to the 32-bit ends."""
    cases = []
    saved = (0x11111111, 0x22222222, 0x33333333, 0x44444444)
    small = (0, 1, 15, 16, 17, 31, 32, 33)
    for count in small:                           # the small domain first
        for n in small:
            cases.append((0, 0x12345678, count, n, 0xFFFF, saved))
    extremes = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    for position in range(1, 5):                  # one extreme word at a time (the offset stays in the buffer)
        for value in extremes:
            case = [2, 0x80000001, 3, 4, 0xFFFF, saved]
            case[position] = value
            cases.append(tuple(case))
    for held in extremes:                         # the held bits
        cases.append((2, held, 3, 4, 0xFFFF, saved))
    for mask in extremes:                         # the mask
        cases.append((2, 0x80000001, 3, 4, mask, saved))
    for offset in (0, 1, 2, 30, 62):              # where the next word sits
        cases.append((offset, 0x80000001, 3, 4, 0xFFFF, saved))
    cases.append((0, 0, 0, 0, 0, (0, 0, 0, 0)))   # nothing held, nothing asked
    cases.append((2, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, saved))
    return cases


def random_case(rng):
    words = [0, 1, 15, 16, 31, 32, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]
    def pick():
        return rng.choice(words + [rng.getrandbits(32)])
    return (rng.randrange(0, SPAN - 1), pick(), pick(), pick(), pick(),
            (rng.getrandbits(32),) * 4)


def model(case, data_base, mutation=None):
    """What FUN_0041e9e0 should do, from the disassembly only."""
    offset, held, count, n, mask, (eax0, ebx0, esi0, edi0) = case
    pointer = data_base + offset
    refills = count <= n
    if mutation == "refill_inverted":
        refills = count > n                       # bug: the JA condition inverted
    elif mutation == "refill_strict":
        refills = count < n                     # bug: the equality arm dropped
    new_held, new_count, new_pointer = held, count, pointer
    if refills:
        shift = count & 31
        if mutation == "refill_shift_n":
            shift = n & 31                       # bug: shifted by the request
        elif mutation == "refill_shift_16":
            shift = 16                           # bug: a fixed shift
        word = int.from_bytes(DATA[offset:offset + 2], "little")
        if mutation == "refill_byte":
            word = DATA[offset]                  # bug: one byte, not a word
        placed = (word << shift) & M32
        new_held = (held if mutation != "refill_or_dropped" else 0) | placed
        step = 16
        if mutation == "refill_add_8":
            step = 8                             # bug: the count grows by 8
        elif mutation == "refill_add_none":
            step = 0                             # bug: the count does not grow
        new_count = (count + step) & M32
        new_pointer = pointer + 2
        if mutation == "refill_pointer_one":
            new_pointer = pointer + 1            # bug: one byte, not a word
        elif mutation == "refill_pointer_stays":
            new_pointer = pointer                # bug: the pointer not advanced
    returned = new_held & mask
    if mutation == "result_unmasked":
        returned = new_held                      # bug: the mask dropped
    elif mutation == "result_after_shift":
        returned = (new_held >> (n & 31)) & M32  # bug: the shifted bits
    elif mutation == "result_mask_is_n":
        returned = new_held & n                  # bug: the wrong word for the mask
    stored = new_held >> (n & 31)
    if mutation == "held_shift_by_count":
        stored = new_held >> (count & 31)        # bug: shifted by the count
    elif mutation == "held_not_stored":
        stored = new_held                        # bug: the accumulator left alone
    left = (new_count - n) & M32
    if mutation == "count_sub_mask":
        left = (new_count - mask) & M32          # bug: the mask subtracted
    elif mutation == "count_sub_dropped":
        left = new_count                         # bug: the count not reduced
    rec = (new_pointer, stored, left)
    if mutation == "record_fields_swapped":
        rec = (new_pointer, left, stored)        # bug: the two fields exchanged
    returned_value = returned
    if mutation == "returned_zero":
        returned_value = 0                       # bug: EAX cleared
    elif mutation == "returned_count":
        returned_value = left                    # bug: the remaining count
    esp = ESP_AFTER_RET
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP                          # bug: the POP EBP dropped
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4                      # bug: the RET 0x8 ignored
    elif mutation == "ret_extra_cleanup":
        esp = ESP_AFTER_RET + 4                  # bug: one word too many popped
    around = (SENTINEL,) * 9
    if mutation == "neighbour_written":
        around = (SENTINEL,) * 8 + (left,)       # bug: a dword past the record
    data = True
    if mutation == "data_written":
        data = False                             # bug: the source buffer changed
    slots = (n, mask)
    if mutation == "slot_n_cleared":
        slots = (0, mask)                        # bug: the caller's word written
    above = (SENTINEL,) * 16
    if mutation == "above_frame_written":
        above = (SENTINEL,) * 15 + (stored,)     # bug: a word above the frame
    regs = (ebx0, esi0, edi0)
    if mutation == "saved_esi_not_restored":
        regs = (ebx0, stored, edi0)              # bug: the PUSH ESI / POP ESI pair
    return {
        "returned": returned_value,
        "esp": esp,
        "regs": regs,
        "rec": rec,
        "around": around,
        "data": data,
        "slots": slots,
        "above": above,
    }


MUTATIONS = (
    "refill_inverted", "refill_strict", "refill_shift_n", "refill_shift_16",
    "refill_byte", "refill_or_dropped", "refill_add_8", "refill_add_none",
    "refill_pointer_one", "refill_pointer_stays", "result_unmasked",
    "result_after_shift", "result_mask_is_n", "held_shift_by_count",
    "held_not_stored", "count_sub_mask", "count_sub_dropped", "record_fields_swapped",
    "returned_zero", "returned_count", "frame_not_popped", "ret_no_cleanup",
    "ret_extra_cleanup", "neighbour_written", "data_written", "slot_n_cleared",
    "above_frame_written", "saved_esi_not_restored",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.data, mutation)
        for key in ("returned", "esp", "regs", "rec", "around", "data", "slots", "above"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()