# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004380b0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python char_select_days_ahead.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004380b0

`FUN_004380b0` gives the whole days between its one `EAX` argument and the
current time (`0x4380b0..0x4380e1`, 49 bytes, a plain `RET` over a frame torn
down with `MOV ESP,EBP`):

    PUSH EBP ; MOV EBP,ESP
    PUSH ECX ; PUSH ESI ; MOV ESI,EAX      ; the argument in ESI, ECX kept
    LEA EAX,[EBP - 0x4] ; PUSH EAX         ; the address of the ECX slot
    CALL 0x006850e6                        ; the time call: stack word, RET
    ADD ESP,0x4                            ; the caller cleans that word
    CMP ESI,EAX ; JA past                  ; unsigned
      XOR EAX,EAX ; POP ESI ; MOV ESP,EBP ; POP EBP ; RET
    past: SUB ESI,EAX ; MOV EAX,0xc22e4507 ; MUL ESI
          MOV EAX,EDX ; SHR EAX,0x10 ; POP ESI ; MOV ESP,EBP ; POP EBP ; RET

`0x6850e6` has no names.tsv row, so the doc row cites it by address; it is the
`_time32` the other oracles hook (`bnsend.py` calls it `TIME`). It reads its
pointer from the stack and pops nothing, answers in `EAX` and stores that
answer through the pointer when the pointer is not 0. Here the pointer is the
slot `PUSH ECX` used, so that slot ends the case holding the answer and not
the incoming `ECX`, which the function otherwise leaves alone.

With the argument above the answer the result is bits 48..63 of the 64-bit
product `0xc22e4507 * (argument - answer)`, that is `EDX` of `MUL` after its
`SHR 0x10`; with the argument at or below the answer the result is 0.
XrefsTo: 1 caller, `FUN_00438560` at 0x438a06 (2026-12-05), which passes the
dword at `+0x348` of its record and compares the result with 0x3c and 2.

The one callee is hooked (`machine.hook`, 0 stack words: the frame cleans its
word). Its hook answers a fresh per-case value, stores it through the pointer
it is handed and the model propagates both. The observables of a case are the
call with the registers and the stack word it is entered with plus the return
address of its call site, `EAX`, `EBX`, `ESI`, `EBP`, `ESP`, a watched heap
block with a guard on each side (the function stores nothing outside the
frame), the 0x40-byte stack region (0x30 bytes below the incoming `ESP`, so
0x10 bytes above it are a guard) and `EIP == emu.RET_MAGIC`. The fixed cases
put the argument at the answer and on either side of it, at 0, 1, 0x7fffffff,
0x80000000 and 0xffffffff against answers 0, 1, 0x7fffffff, 0x80000000 and
0xffffffff, with the incoming `ECX`, `ESI`, `EDX` and `EBP` at 0 and at values
unlike any result; `--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4380B0
TIME = 0x6850E6               # the time call: one stack word, RET, pops 0
MAGIC = 0xC22E4507            # MOV EAX,0xc22e4507 before the MUL
SHIFT = 48                    # EDX of the product, then SHR 0x10
RET_AFTER_TIME = 0x10         # the CALL at 0x4380bb returns to FUNC + 0x10
M32 = 0xFFFFFFFF
SLOTS = 8                              # dwords of watched block
BLOCK = 4 * SLOTS
GUARD = 0x40                           # bytes on each side that nothing may touch
BELOW = 0x30                           # bytes of stack region watched under ESP
FRAME = 0x40                           # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4                # emu.call pushes RET_MAGIC and no argument
ESP_AFTER_RET = SP_INIT                # the RET over the frame leaves
TIME_PTR = SP_INIT - 12                # EBP - 4, the slot the callee is handed
OFF_RET, OFF_EBP = 0x2C, 0x28          # RET_MAGIC, PUSH EBP
OFF_ECX_SAVE, OFF_ESI_SAVE = 0x24, 0x20       # PUSH ECX (the callee's slot), PUSH ESI
OFF_TIME_PTR, OFF_TIME_RET = 0x1C, 0x18       # the pushed pointer, the CALL's word
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the watched block and the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK + 2 * GUARD)
        self.machine.hook(TIME, self.on_time, 0)
        self.calls = None
        self.answer = None

    def site(self, e):
        """The return address the call site pushed: the hook runs on the stub."""
        mu = self.machine.mu
        return self.machine.r32(mu.reg_read(UC_X86_REG_ESP))

    def on_time(self, e):
        """game.exe's 0x6850e6: answer in EAX, and the answer through the
        pointer when that pointer is not 0."""
        mu = self.machine.mu
        pointer = e.arg(0)
        self.calls.append(("time", pointer, mu.reg_read(UC_X86_REG_ECX),
                           mu.reg_read(UC_X86_REG_EDX), self.site(e)))
        if pointer:
            self.machine.w32(pointer, self.answer)
        return self.answer

    def run(self, case):
        """(argument, answer, ecx, esi, edx, ebp, seed): call FUN_004380b0 and
        return what it did and left behind."""
        (argument, answer, ecx_in, esi_in, edx_in, ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.calls = answer, []
        machine.mu.mem_write(self.block, pattern(BLOCK + 2 * GUARD, seed & 0x7F))
        machine.mu.mem_write(SP_INIT - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"eax": argument, "esi": esi_in, "ebp": ebp_in},
                     limit=CALL_LIMIT)
        return {
            "calls": list(self.calls),
            "image": bytes(machine.read(self.block, BLOCK + 2 * GUARD)),
            "frame": bytes(machine.read(SP_INIT - BELOW, FRAME)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def frame_image(writes, seed):
    """The stack region as the case should leave it: the pre-call pattern with
    the return address emu.call put there, then each write."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    for offset in sorted(writes):
        data[offset:offset + 4] = struct.pack('<I', writes[offset] & MASK)
    return bytes(data)


def block_image(seed):
    """The watched block with its guards, as the call should leave it."""
    return pattern(BLOCK + 2 * GUARD, seed & 0x7F)


def days_of(argument, answer):
    """Bits 48..63 of the product, or 0 when the argument is not above it."""
    if argument <= answer:
        return 0
    return ((argument - answer) * MAGIC >> SHIFT) & MASK


def poke(image, offset):
    """The image with one zero byte written where the mutant claims a write."""
    data = bytearray(image)
    data[offset] = 0
    return bytes(data)


ANSWERS = (0, 1, 0x7FFFFFFF, 0x80000000, M32)


def fixed_cases():
    """(argument, answer, ecx, esi, edx, ebp, seed): the argument at the answer
    and one either side of it, plus 0, 1 and the two signed extremes against
    each answer, with the incoming ECX, ESI, EDX and EBP unlike any result."""
    cases = []
    for index, answer in enumerate(ANSWERS):
        arguments = [(answer - 1) & MASK, answer, (answer + 1) & MASK,
                     0, 1, 0x7FFFFFFF, 0x80000000, M32]
        for step, argument in enumerate(arguments):
            cases.append((argument, answer, 0x10000000 + index * 8 + step,
                          0x20000000 + index * 8 + step,
                          0x30000000 + index * 8 + step, 0x7FFE0000 + step,
                          index * 8 + step))
    cases += [
        (0, 0, 0, 0, 0, 0, 100),                       # equal, nothing in
        (M32, 0, 0, M32, M32, 0, 101),                 # the largest difference
        (1, 1, M32, 0, 0, M32, 102),                   # equal, registers full
        (0x80000000, 0x7FFFFFFF, M32, M32, M32, M32, 103),   # above unsigned
        (0x7FFFFFFF, 0x80000000, 0, 0, 0, 0, 104),     # below unsigned, above signed
        (1, 0, 0x7FFE0000, 0x7FFE0000, 0x7FFE0000, 0x7FFE0000, 105),
    ]
    # 86400 is one day: the product crosses 2**48 there, so a difference of one
    # second in the delta and a magic one off both show at these boundaries.
    cases += [
        (86399, 0, 0x11, 0x22, 0x33, 0x44, 110),
        (86400, 0, 0x11, 0x22, 0x33, 0x44, 111),
        (86401, 0, 0x11, 0x22, 0x33, 0x44, 112),
        (0x80000000 + 86400, 0x80000000, 0x55, 0x66, 0x77, 0x88, 113),
        (172799, 0, 0x11, 0x22, 0x33, 0x44, 114),
        (172800, 0, 0x11, 0x22, 0x33, 0x44, 115),
        (172801, 0, 0x11, 0x22, 0x33, 0x44, 116),
    ]
    return cases


def random_case(rng):
    """An argument above the answer four times out of five, so the product arm
    is the common path, with the answer itself, a value near it and plain
    random values now and then."""
    answer = rng.choice(ANSWERS if rng.randrange(4) == 0 else [rng.getrandbits(32)])
    argument = rng.choice([(answer + rng.randint(1, 0x30000)) & MASK,
                           (answer - rng.randint(1, 0x30000)) & MASK,
                           answer, rng.getrandbits(32)])
    return (argument, answer, rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice([0, M32, 0x7FFE1234, rng.getrandbits(32)]),
            rng.getrandbits(8))


def signed(value):
    """The dword read as a signed number, for the signed-comparison decoy."""
    return value - 0x100000000 if value >= 0x80000000 else value


def model(case, mutation=None):
    """What FUN_004380b0 should do, from the disassembly and the case only."""
    (argument, answer, ecx_in, esi_in, edx_in, ebp_in, seed) = case
    ahead = argument > answer
    if mutation == "test_inverted":
        ahead = argument < answer
    elif mutation == "test_not_equal":
        ahead = argument != answer
    elif mutation == "test_signed":
        ahead = signed(argument) > signed(answer)
    delta = (argument - answer) & MASK
    if mutation == "delta_plus_one":
        delta = (delta + 1) & MASK
    elif mutation == "delta_minus_one":
        delta = (delta - 1) & MASK
    elif mutation == "delta_swapped":
        delta = (answer - argument) & MASK
    elif mutation == "delta_is_argument":
        delta = argument
    difference = delta if ahead else 0
    magic = MAGIC
    if mutation == "magic_off_by_one":
        magic = (MAGIC - 1) & MASK
    elif mutation == "magic_sibling":
        magic = 0x2AC18000              # the constant the time call adds
    product = difference * magic
    eax = (product >> SHIFT) & MASK
    if mutation == "shift_missing":
        eax = (product >> 32) & MASK
    elif mutation == "shift_one_less":
        eax = (product >> (SHIFT - 1)) & MASK
    elif mutation == "shift_one_more":
        eax = (product >> (SHIFT + 1)) & MASK
    elif mutation == "low_word_returned":
        eax = product & MASK
    elif mutation == "return_zero":
        eax = 0
    elif mutation == "return_one_when_behind":
        eax = 1 if not ahead else eax
    elif mutation == "return_argument":
        eax = argument
    calls = [("time", TIME_PTR, ecx_in, edx_in, FUNC + RET_AFTER_TIME)]
    if mutation == "time_not_called":
        calls = []
    elif mutation == "time_ecx_set":
        calls = [("time", TIME_PTR, argument, edx_in, FUNC + RET_AFTER_TIME)]
    elif mutation == "time_ptr_is_esi_slot":
        calls = [("time", TIME_PTR - 4, ecx_in, edx_in, FUNC + RET_AFTER_TIME)]
    # the frame the call leaves: the pattern with the words its pushes and its
    # calls left in the slots they used, and the callee's store in the ECX slot
    writes = {OFF_RET: emu.RET_MAGIC, OFF_EBP: ebp_in,
              OFF_ECX_SAVE: answer, OFF_ESI_SAVE: esi_in,
              OFF_TIME_PTR: TIME_PTR, OFF_TIME_RET: FUNC + RET_AFTER_TIME}
    if mutation == "time_store_missing":
        del writes[OFF_ECX_SAVE]
    elif mutation == "time_store_is_zero":
        writes[OFF_ECX_SAVE] = 0
    elif mutation == "time_store_is_ecx":
        writes[OFF_ECX_SAVE] = ecx_in
    elif mutation == "time_store_offset":
        writes[OFF_ECX_SAVE + 4] = answer
        del writes[OFF_ECX_SAVE]
    elif mutation == "ecx_save_dropped":
        writes[OFF_ECX_SAVE] = ecx_in
    elif mutation == "esi_save_dropped":
        del writes[OFF_ESI_SAVE]
    elif mutation == "ebp_save_dropped":
        del writes[OFF_EBP]
    elif mutation == "time_ptr_word_dropped":
        writes[OFF_TIME_PTR] = 0
    elif mutation == "time_ret_dropped":
        del writes[OFF_TIME_RET]
    image = block_image(seed)
    if mutation == "heap_guard_written":
        image = poke(image, GUARD // 2)
    elif mutation == "heap_block_written":
        image = poke(image, GUARD + 4)
    esi = difference if mutation == "esi_not_restored" else esi_in
    ebp = 0 if mutation == "ebp_not_restored" else ebp_in
    ebx = argument if mutation == "ebx_set_to_argument" else 0
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET + 4
    return {"calls": calls, "image": image, "frame": frame_image(writes, seed),
            "eax": eax, "ebx": ebx, "esi": esi, "ebp": ebp, "esp": esp,
            "eip": emu.RET_MAGIC}


MUTATIONS = ("test_inverted", "test_not_equal", "test_signed", "delta_plus_one",
             "delta_minus_one", "delta_swapped", "delta_is_argument",
             "magic_off_by_one", "magic_sibling", "shift_missing",
             "shift_one_less", "shift_one_more", "low_word_returned",
             "return_zero", "return_one_when_behind", "return_argument",
             "time_not_called", "time_ecx_set", "time_ptr_is_esi_slot",
             "time_store_missing", "time_store_is_zero", "time_store_is_ecx",
             "time_store_offset", "ecx_save_dropped", "esi_save_dropped",
             "ebp_save_dropped", "time_ptr_word_dropped", "time_ret_dropped",
             "esi_not_restored", "ebp_not_restored", "esp_off_by_four",
             "ebx_set_to_argument", "heap_guard_written", "heap_block_written")

OBSERVABLES = ("calls", "eax", "ebx", "esi", "ebp", "esp", "image", "frame")


def describe(key, got, want):
    if key in ("image", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"call[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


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
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} char_select_days_ahead")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
