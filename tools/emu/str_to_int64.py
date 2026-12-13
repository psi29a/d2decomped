# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00414370 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python str_to_int64.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00414370

`FUN_00414370` (`0x414370..0x4144a0`) takes one stack argument — the string `S`
(`[EBP+8]`) — and `ret 0x4`.  A null `S` runs `PUSH 0x57` / `CALL FUN_0041c340` /
`XOR EAX,EAX` / `XOR EDX,EDX` and returns 0; otherwise the run of ASCII digits
after an optional `-` becomes a 64-bit value:

    [EBP+8] = (byte [S] == 0x2d)                  ; CMP byte ptr [EDI],0x2d / SETZ AL
    if the flag: EDI += 1                         ; the '-' is skipped
    ESI = MOVSX byte [EDI] - 0x30; unsigned >= 0xa -> the result is 0
    EDX = EDI                                     ; the start of the current run
    EAX = MOVSX byte [EDI+1] - 0x30; >= 0xa -> the result is ESI
    load 10.0, 1.0 and 0.5 into ST(0), ST(1), ST(2)
    loop:  ECX = ESI*5; ESI = ESI*10 + EAX; EDI += 1
           if ESI < 0x19999999: EAX is the next byte and the loop runs on
           count = EDI - EDX                      ; the digits inside the 32-bit ESI
           the register pair squares 1.0 up to 10^count, adds 0.5 and
           CALL 0x683006 truncates it into EDX:EAX
           CALL 0x684c60 multiplies [EBP-4]:EBX by that, ESI is added,
           [EBP-4] = EDX; EBX = EAX; ESI = 0; EDX = EDI
    exit:  if [EBP-4]:EBX is not 0:
               count = EDI - EDX and CALL 0x414260 raises the double 10.0 to
               it; CALL 0x683006 truncates the result + 0.5 and the same
               0x684c60 multiply and ESI add follow
           else: EDX:EAX = ESI
    if the flag: EDX:EAX = -(EDX:EAX)             ; NEG EAX / ADC EDX,0 / NEG EDX

`0x683006` truncates its ST(0) toward zero and leaves the register stack as it
found it less the argument; `0x684c60` multiplies two 64-bit words handed over
as two dwords each; `0x414260` is `int_pow_cdecl`
([int-pow-cdecl.md](int-pow-cdecl.md)).  The value is therefore the decimal run
read as an unsigned 64-bit word with its low 64 bits kept.  10^count stays exact
in the double while count is at most 22, and from count 19 up the truncation
overflows, so the multiplier becomes the integer indefinite 0x8000000000000000;
the `9` + 19 zeros + `1234567890` case below is past that point.  `FUN_0041c340`
(Storm's set-last-error, RET 0x4) is hooked, so its argument reaches no store and
its answer is dropped.

The entry writes `[EBP+8]` (the sign flag) and `[EBP-4]` (the accumulator high
dword) and puts EBX, ESI, EDI and EBP back; the string, a guard buffer, the
incoming stack word and the global `0x7790f4` keep their value.  The
observables of a case are the hook events (the code and the ESP the error callee
saw), the returned EDX:EAX, EIP, the ESP after the `ret`, the two stack words,
the frame window below the entry ESP, the four callee-saved registers and those
sentinels.  `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_EDI, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x414370
NAME = "str_to_int64"
SET_LAST_ERROR = 0x41C340      # RET 0x4; stores its argument at 0x7790f4
ERROR_CODE = 0x57              # PUSH 0x57 at 0x414387
ERROR_GLOBAL = 0x7790F4        # the dword FUN_0041c340 stores its argument in
ERROR_ESP = -28                # PUSH EBP, SUB 8, PUSH EBX/EDI and the 0x57 word
MINUS = 0x2D                   # CMP byte ptr [EDI],0x2d
DIGIT_BASE = 0x30              # SUB EAX,0x30
DIGIT_COUNT = 0xA              # CMP EAX,0xa / JAE
FLUSH_AT = 0x19999999          # CMP ESI,0x19999999 at 0x4143eb
POW_EXACT = 18                 # 10**count still fits a signed 64-bit word here
POW_ROUND = 22                 # 10**count is still exact as a double up to here
INDEFINITE = 0x8000000000000000   # the integer indefinite FISTP stores on overflow
MASK32 = 0xFFFFFFFF
MASK64 = (1 << 64) - 1
CALL_LIMIT = 400000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8        # one stack argument plus the return address
FRAME = 0x18                   # the window the entry writes below ENTRY_ESP
FRAME_ESI = 0x00               # [EBP-0x14]: PUSH ESI at 0x4143ac
FRAME_EDI = 0x04               # [EBP-0x10]: PUSH EDI at 0x414377
FRAME_EBX = 0x08               # [EBP-0x0c]: PUSH EBX at 0x414376
FRAME_HIGH = 0x10              # [EBP-0x04]: the accumulator high dword
FRAME_EBP = 0x14               # [EBP+0x00]: the saved EBP
STACK_SLOT = SP_INIT - 0x400   # a stack word the rig fills, away from the frame
TAIL = bytes((i * 7 + 3) & 0xFF for i in range(32))
SAVED = ("ebx", "esi", "edi", "ebp")
REGISTERS = {"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI,
             "edi": UC_X86_REG_EDI, "ebp": UC_X86_REG_EBP}
KEYS = ("events", "returned", "esp", "string", "tail", "slot",
        "error_global", "frame", "registers")


def dword(value):
    return struct.pack("<I", value & MASK32)


def pattern(size, seed):
    """A window with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 11 + seed) & 0x7F) | 0x80) for i in range(size))


def incoming_of(seed):
    """The callee-saved registers the entry sees."""
    low = seed & 0xFFFF
    return {"ebx": 0x2B000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def saved_of(seed):
    """(the four registers, the slots and the saved EBP as the frame holds them)."""
    incoming = incoming_of(seed)
    frame = bytearray(pattern(FRAME, seed))
    for offset, name in ((FRAME_ESI, "esi"), (FRAME_EDI, "edi"),
                         (FRAME_EBX, "ebx"), (FRAME_EBP, "ebp")):
        frame[offset:offset + 4] = dword(incoming[name])
    return tuple(incoming[name] for name in SAVED), bytes(frame)


def digit(byte, base=DIGIT_BASE, unsigned=True):
    """MOVSX of the byte, minus `base`, compared with 0xa unsigned: a digit is
    0x30..0x39.  Signed, a byte at or above 0x80 also passes."""
    value = (byte if byte < 0x80 else byte - 0x100) - base
    return value if (0 <= value < DIGIT_COUNT if unsigned else value < DIGIT_COUNT) else None


def power_of_ten(count, mutation=None):
    """The multiplier the two x87 blocks hand to 0x684c60: 10**count while the
    truncation of it + 0.5 stays inside a signed word, then the integer
    indefinite."""
    if mutation == "pow10_exact_to_22":
        return 10 ** count if count <= POW_ROUND else INDEFINITE
    if 0 <= count <= POW_EXACT:
        return 10 ** count
    if mutation == "pow10_overflow_zero":
        return 0
    if mutation == "pow10_overflow_max":
        return MASK64 >> 1
    return INDEFINITE


def char_at(chars, index):
    """The byte at `index`, or 0xa0 past the tail: neither a sign nor a digit
    under either comparison, so a run that walks off the end stops there."""
    return chars[index] if index < len(chars) else 0xA0


def parse(data, mutation=None):
    """(the sign flag, the returned EDX:EAX, the final [EBP-4]) of the digit run."""
    # the run walks on past the terminator when the digit test is the signed one,
    # so the bytes behind it are part of the model
    chars = list(bytes(data)) + [0] + list(TAIL)
    base = 0x2F if mutation == "digit_base_0x2f" else DIGIT_BASE
    unsigned = mutation != "digit_test_signed"
    flag = chars[0] == MINUS
    if mutation == "sign_never":
        flag = False                               # bug: the NEG is dropped
    elif mutation == "sign_inverted":
        flag = not flag                            # bug: the wrong flag tested
    elif mutation == "sign_from_second":
        flag = chars[1] == MINUS                   # bug: the wrong byte tested
    index = 0 if (mutation == "sign_not_skipped" or not flag) else 1
    first = digit(char_at(chars, index), base, unsigned)
    if first is None:
        return flag, 0, 0                          # ESI is zeroed at 0x414481
    esi = 0 if mutation == "first_digit_dropped" else first
    start = index                                 # EDX
    second = digit(char_at(chars, index + 1), base, unsigned)
    if second is None:
        value = 0 if mutation == "second_digit_dropped" else esi
        return flag, ((-value) & MASK64 if flag else value), 0
    position = index + 1                          # EDI, one past the digit in EAX
    accumulator = 0                               # [EBP-4]:EBX
    high = 0
    value = second
    while True:
        esi = (esi * 10 + value) & MASK32         # LEA ECX,[ESI+ESI*4] then LEA ESI,[EAX+ECX*2]
        position += 1
        threshold = {"flush_threshold_low": FLUSH_AT - 1,
                     "flush_threshold_high": FLUSH_AT + 1,
                     "flush_threshold_wrong": 0x10000000}.get(mutation, FLUSH_AT)
        if esi >= threshold and mutation != "no_mid_flush":
            count = position - start
            if mutation == "flush_count_off_by_one":
                count -= 1
            if mutation == "base_not_reset":
                start = index
            multiplier = power_of_ten(count, mutation)
            if mutation == "flush_drops_partial":
                accumulator = (accumulator * multiplier) & MASK64
            elif mutation == "flush_adds_first":
                accumulator = ((accumulator + esi) * multiplier) & MASK64
            else:
                accumulator = (accumulator * multiplier + esi) & MASK64
            high = accumulator >> 32
            if mutation != "partial_not_reset":
                esi = 0
            if mutation != "base_not_reset":
                start = position
        value = digit(char_at(chars, position), base, unsigned)
        if value is None:
            break
    taken = accumulator != 0
    if mutation == "acc_test_low_only":
        taken = (accumulator & MASK32) != 0        # bug: only the low dword
    elif mutation == "acc_test_high_only":
        taken = (accumulator >> 32) != 0           # bug: only the high dword
    elif mutation == "exit_flush_dropped":
        taken = False
    if taken:
        count = position - start
        if mutation == "exit_count_off_by_one":
            count += 1
        accumulator = (accumulator * power_of_ten(count, mutation) + esi) & MASK64
    else:
        accumulator = esi
    if mutation == "result_is_esi":
        accumulator = esi                          # bug: the exit block is skipped
    if flag:
        accumulator = (-accumulator) & MASK64
    return flag, accumulator, high


class Rig:
    """One emulator with FUN_0041c340 hooked; each case re-rolls the value that
    hook answers with and the value of the error global."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answer = 0
        self.error_global = 0
        self.entry_esp = ENTRY_ESP
        self.machine.hook(SET_LAST_ERROR, self.set_last_error, 1)

    def set_last_error(self, machine):
        self.events.append(("error", machine.arg(0),
                            machine.mu.reg_read(UC_X86_REG_ESP) - self.entry_esp))
        return self.answer

    def run(self, data, kind, seed):
        """Call FUN_00414370 on the string `data`; return what it did."""
        machine = self.machine
        self.events = []
        self.answer = self.rng.randrange(1, 1 << 32)
        self.error_global = self.rng.randrange(1, 1 << 32)
        machine.w32(ERROR_GLOBAL, self.error_global)
        body = bytes(data) + b"\0" + TAIL
        if kind == "stack":
            address = STACK_SLOT
        else:
            address = machine.alloc(len(body))
        machine.mu.mem_write(address, body)
        watched = machine.read(address, len(body))
        guard = machine.alloc(len(TAIL))
        machine.mu.mem_write(guard, TAIL)
        machine.mu.mem_write(ENTRY_ESP - FRAME, pattern(FRAME, seed))
        slot = 0 if kind == "null" else address
        machine.call(FUNC, slot, limit=CALL_LIMIT, regs=incoming_of(seed))
        mu = machine.mu
        return {
            "events": tuple(self.events),
            "returned": ((mu.reg_read(UC_X86_REG_EDX) << 32)
                         | mu.reg_read(UC_X86_REG_EAX)) & MASK64,
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "string": machine.read(address, len(body)) == watched,
            "tail": bytes(machine.read(guard, len(TAIL))) == TAIL,
            "slot": machine.r32(ENTRY_ESP + 4),
            "error_global": machine.r32(ERROR_GLOBAL),
            "frame": bytes(mu.mem_read(ENTRY_ESP - FRAME, FRAME)),
            "registers": tuple(mu.reg_read(REGISTERS[name]) for name in SAVED),
            }


def fixed_cases():
    """(data, kind, seed): both sides of the null test, of the '-' test, of the
    digit tests, of the 0x19999999 flush and of the overflow past 10**18."""
    return [
        (b"", "null", 1),                          # the null word: Storm's last error
        (b"5", "null", 2),
        (b"", "heap", 3),                          # the empty string: no character
        (b"-", "heap", 4),                         # the sign with nothing after it
        (b"0", "heap", 5),
        (b"9", "heap", 6),
        (b"5x", "heap", 7),                        # the second character is not one
        (b"-5x", "heap", 8),
        (b"/5", "heap", 9),                        # 0x2f: one below '0'
        (b"0/9", "heap", 10),                      # 0x2f between two digits
        (b"9:8", "heap", 11),                      # 0x3a: one above '9'
        (b"\x80", "heap", 12),                     # MOVSX makes the difference negative
        (b"12\x80", "heap", 13),
        (b"--5", "heap", 14),                      # the sign twice
        (b"12", "heap", 15),
        (b"429496728", "heap", 33),                # one below 0x19999999: no flush
        (b"429496729", "heap", 16),                # the threshold itself: a flush
        (b"4294967295", "heap", 17),               # the 32-bit partial at its top
        (b"429496730", "heap", 18),                # one past it: a flush, count 9
        (b"4294967300000000004294967285", "heap", 34),   # a flush one digit early
        (b"4294967290000000000429496729", "heap", 35),   # the count past 10**18
        (b"429496729600000000", "heap", 36),        # the accumulator at a multiple of 2**32
        (b"999999999x", "heap", 19),               # a flush, then the end at once
        (b"1234567890", "heap", 20),               # a flush with the exit at count 0
        (b"18446744073709551615", "heap", 21),     # 2^64 - 1
        (b"18446744073709551616", "heap", 22),     # 2^64: the word wraps to 0
        (b"9223372036854775807", "heap", 23),      # 2^63 - 1
        (b"9223372036854775808", "heap", 24),      # 2^63
        (b"99999999900000000000000000001234567890", "heap", 25),   # a count of 29
        (b"-99999999900000000000000000001234567890", "heap", 26),
        (b"0000000000000000000000000000001234567890", "heap", 27),  # 30 zeros, then ten
        (b"1000000000000000000000", "heap", 28),   # 1 with 21 zeros
        (b"-0", "heap", 29),
        (b"5", "stack", 30),                       # the same readings from a stack slot
        (b"999999999", "stack", 31),
        (b"", "stack", 32),
    ]


def random_case(rng):
    alphabet = b"0123456789-/:.+ \x00\x2f\x3a\x7f\x80\xff"
    data = bytes(rng.choice(alphabet) for _ in range(rng.randint(0, 12)))
    if rng.random() < 0.3:
        data = b"-" + data
    if rng.random() < 0.4:
        data += bytes(rng.choice(b"0123456789") for _ in range(rng.randint(1, 30)))
    if rng.random() < 0.2:
        data = b"0" * rng.randint(1, 24) + data
    return (data, rng.choice(["heap", "heap", "heap", "stack"]), rng.getrandbits(16))


def model(case, answer, mutation=None):
    """What FUN_00414370 should do, from the disassembly only."""
    data, kind, seed = case
    null = kind == "null"
    if mutation == "error_on_nonnull":
        null = not null                            # bug: the null test inverted
    saved, frame = saved_of(seed)
    want = {"events": (), "string": True, "tail": True, "error_global": None,
            "esp": ENTRY_ESP + 8, "registers": saved, "frame": bytearray(frame)}
    if null:
        code = 0x56 if mutation == "wrong_error_code" else ERROR_CODE
        want["events"] = () if mutation == "no_error_call" else (("error", code, ERROR_ESP),)
        want["returned"] = answer if mutation == "return_error_answer" else 0
        want["slot"] = 0                           # the null word, left alone
        # no PUSH ESI on this side, so the PUSH 0x57 of 0x414387 lands in that slot
        want["frame"][FRAME_ESI:FRAME_ESI + 4] = dword(ERROR_CODE)
        if mutation == "null_writes_high":
            want["frame"][FRAME_HIGH:FRAME_HIGH + 4] = dword(0)
    else:
        flag, value, high = parse(data, mutation)
        want["returned"] = value
        want["slot"] = flag                        # SETZ AL stored at [EBP+8]
        if mutation == "slot_is_the_first_byte":
            want["slot"] = bytes(data)[0] if data else 0
        if mutation != "high_slot_untouched":
            want["frame"][FRAME_HIGH:FRAME_HIGH + 4] = dword(high)
    if mutation == "error_esp_up4":
        want["events"] = (("error", ERROR_CODE, ERROR_ESP + 4),)
    if mutation == "writes_string":
        want["string"] = False                     # bug: claims the string changed
    elif mutation == "writes_tail":
        want["tail"] = False                       # bug: claims the guard changed
    elif mutation == "writes_error_global":
        want["error_global"] = ERROR_CODE          # bug: claims the store happened
    if mutation == "cleanup_0x0":
        want["esp"] = ENTRY_ESP + 4
    elif mutation == "cleanup_0x8":
        want["esp"] = ENTRY_ESP + 12
    if mutation == "ebx_clobbered":
        want["registers"] = (0,) + saved[1:]
    elif mutation == "esi_clobbered":
        want["registers"] = (saved[0], 0) + saved[2:]
    elif mutation == "edi_clobbered":
        want["registers"] = saved[:2] + (0,) + saved[3:]
    elif mutation == "ebp_clobbered":
        want["registers"] = saved[:3] + (0,)
    return want


MUTATIONS = (
    "error_on_nonnull", "no_error_call", "wrong_error_code", "return_error_answer",
    "error_esp_up4", "null_writes_high", "slot_is_the_first_byte",
    "cleanup_0x0", "cleanup_0x8",
    "sign_never", "sign_inverted", "sign_from_second", "sign_not_skipped",
    "first_digit_dropped", "second_digit_dropped", "digit_base_0x2f",
    "digit_test_signed", "flush_threshold_low", "flush_threshold_high",
    "flush_threshold_wrong", "no_mid_flush", "flush_count_off_by_one",
    "exit_count_off_by_one", "base_not_reset", "partial_not_reset",
    "flush_drops_partial", "flush_adds_first", "pow10_overflow_zero",
    "pow10_overflow_max", "pow10_exact_to_22", "acc_test_low_only",
    "acc_test_high_only", "exit_flush_dropped", "result_is_esi",
    "writes_string", "writes_tail", "writes_error_global", "high_slot_untouched",
    "ebx_clobbered", "esi_clobbered", "edi_clobbered", "ebp_clobbered",
)


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for index, name in enumerate(SAVED):
            if got[index] != want[index]:
                return f"{name}: got=0x{got[index]:08x} want=0x{want[index]:08x}"
        return "the saved registers differ but no field does"
    if key == "frame":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, rig.answer, mutation)
        if want["error_global"] is None:
            want["error_global"] = rig.error_global
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()