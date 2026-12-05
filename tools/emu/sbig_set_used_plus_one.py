# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00421ea0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sbig_set_used_plus_one.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00421ea0

`FUN_00421ea0` is the number's "used count becomes n + 1" setter with an
optional zero fill of the part it adds (`0x421ea0..0x421f0b`, 110 bytes). A
number keeps its entry count at `+0`, its used count at `+4`, its dword buffer
at `+8` and its grow step at `+0xc` (source-sbig.md):

    MOV EAX,[EBP + 0x8]            ; n, the first stack argument
    PUSH EDI ; MOV EDI,ECX         ; EDI the number
    CMP EAX,[EDI + 0x4] ; JC 0x421f09       ; n below the used count: nothing
    PUSH ESI ; LEA ESI,[EAX + 1]
    CMP ESI,[EDI] ; JBE 0x421ee6            ; n + 1 within the entry count: no growth
    MOV ECX,[EDI + 0xc] ; TEST ECX,ECX ; JNZ 0x421ec7
    PUSH ESI ; MOV ECX,EDI ; CALL 0x004210a0 ; sbig_grow_step(number, n + 1)
    MOV ECX,EAX
    XOR EDX,EDX ; MOV EAX,ESI ; DIV ECX ; PUSH EBX ; MOV EBX,ESI
    TEST EDX,EDX ; JZ 0x421eda
    SUB ECX,EDX ; ADD ECX,ESI ; MOV EBX,ECX ; n + 1 rounded up to the step
    PUSH EBX ; MOV ECX,EDI ; CALL 0x004216e0 ; sbig_resize(number, rounded)
    MOV EAX,[EBP + 0x8] ; POP EBX
    CMP dword ptr [EBP + 0xc],0x0 ; JZ 0x421f05      ; the second argument, the flag
    MOV ECX,[EDI + 0x4] ; MOV EDX,[EDI + 0x8]
    SUB EAX,ECX ; LEA EAX,[EAX * 0x4 + 0x4]
    PUSH EAX ; LEA EAX,[EDX + ECX * 0x4] ; PUSH EAX
    CALL 0x0041d300                    ; memset(buffer + used * 4, 0, that size)
    MOV dword ptr [EDI + 0x4],ESI      ; the used count becomes n + 1
    POP ESI ; POP EDI ; POP EBP ; RET 0x8

Every case runs game.exe's own code with the three callees hooked, each
answering a fresh random value per case: `sbig_grow_step` (`RET 4`, so one
stack word), `sbig_resize` (`RET 4`) and the zero-fill wrapper `FUN_0041d300`
(`RET 8`, two stack words; the hook zeroes where its arguments say, as the real
wrapper does through the memset at 0x681ef0). The grow step answer has to be
non-zero: the real `sbig_grow_step` returns at least 1 and `DIV ECX` at
0x421ecb faults on 0. The resize answer and the grow step answer are dropped
(the code reloads EAX from the stack at 0x421ee2), while the zero-fill answer
is what the function returns, since nothing reloads EAX after 0x421f00.

The observables of a case are the ordered hook events (the ECX and the stack
word each callee receives, and for the fill the destination and the size), the
EAX of the return, ESP, the four saved registers, the whole number block and
the whole buffer block with its guard behind it. The fixed cases take both
sides of the five tests: n against the used count, n + 1 against the entry
count, the grow step against 0, the remainder of the division against 0, and
the flag against 0, plus the wrapping n = 0xffffffff. `--mutation-check`
plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x421EA0
GROW_STEP = 0x4210A0          # sbig_grow_step, RET 4
RESIZE = 0x4216E0             # sbig_resize, RET 4
ZERO_FILL = 0x41D300          # the memset wrapper, RET 8
COUNT, USED, BUFFER, STEP = 0x0, 0x4, 0x8, 0xC
NUMBER_BLOCK = 0x20           # the four fields, then 0x10 bytes of sentinel
BUFFER_DWORDS = 0x200
GUARD = 0x100                 # bytes behind each block that nothing may touch
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF


def pattern_at(at, size, seed):
    """`size` pattern bytes as they sit at block offset `at`."""
    return bytes(((((at + i) * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return pattern_at(0, size, seed)


class Rig:
    """One emulator with the three callees hooked; each case refills the number
    and the buffer and re-rolls the three answers."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        machine = self.machine
        self.numbers = [machine.alloc(NUMBER_BLOCK + GUARD) for _ in range(2)]
        self.buffers = [machine.alloc(BUFFER_DWORDS * 4 + GUARD) for _ in range(2)]
        machine.hook(GROW_STEP, self.grow_step, 1)
        machine.hook(RESIZE, self.resize, 1)
        machine.hook(ZERO_FILL, self.zero_fill, 2)

    def grow_step(self, machine):
        self.events.append(("grow_step", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.arg(0)))
        return self.answers["grow_step"]

    def resize(self, machine):
        self.events.append(("resize", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.arg(0)))
        return self.answers["resize"]

    def zero_fill(self, machine):
        dst, size = machine.arg(0), machine.arg(1)
        self.events.append(("zero_fill", dst, size))
        machine.mu.mem_write(dst, b"\0" * size)      # what the wrapper does
        return self.answers["zero_fill"]

    def run(self, number, buffer, used, entries, step, n, flag,
            entry_eax, entry_esi, entry_ebx, entry_edi, seed):
        """Call FUN_00421ea0; return what it did and left behind."""
        machine = self.machine
        mu = machine.mu
        self.events = []
        self.answers = {
            "grow_step": self.rng.getrandbits(32) or 1,   # DIV ECX needs a step
            "resize": self.rng.getrandbits(32) or 1,
            "zero_fill": self.rng.getrandbits(32) or 1,
        }
        block = pattern(NUMBER_BLOCK + GUARD, seed & 0x7F)
        mu.mem_write(number, block)
        machine.w32(number + COUNT, entries)
        machine.w32(number + USED, used)
        machine.w32(number + BUFFER, buffer)
        machine.w32(number + STEP, step)
        mu.mem_write(buffer, pattern(BUFFER_DWORDS * 4 + GUARD, (seed * 7 + 3) & 0x7F))
        machine.call(FUNC, n, flag, ecx=number, limit=CALL_LIMIT,
                     regs={"eax": entry_eax, "esi": entry_esi, "ebx": entry_ebx,
                           "edi": entry_edi})
        return {
            "events": tuple(self.events),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "saved": (mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EBX),
                      mu.reg_read(UC_X86_REG_EDI)),
            "number": bytes(machine.read(number, NUMBER_BLOCK + GUARD)),
            "buffer": bytes(machine.read(buffer, BUFFER_DWORDS * 4 + GUARD)),
        }


def fill_request(buffer, used, n):
    """(destination, size) the zero fill asks for, from the disassembly."""
    return (buffer + used * 4) & MASK, ((n - used) * 4 + 4) & MASK


def safe(case):
    """False when a case would send the fill past the end of its buffer block,
    which the hook of FUN_0041d300 writes for real."""
    _, buffer, used, _, _, n, flag = case[:7]
    if not flag or n < used:
        return True
    dst, size = fill_request(buffer, used, n)
    return dst + size <= buffer + BUFFER_DWORDS * 4


def fixed_cases(numbers, buffers):
    """(number, buffer, used, entries, step, n, flag, eax, esi, ebx, edi, seed):
    both sides of each of the five tests, the wrapping n, and the two blocks."""
    a, b = numbers
    x, y = buffers
    return [
        (a, x, 5, 8, 4, 4, 1, 0, 0, 0, 0, 0),                    # n below +4
        (a, x, 5, 8, 4, 5, 1, 0x7FFFFFFF, 1, 1, 1, 1),           # n == +4
        (a, x, 0, 0, 0, 0, 1, 0xDEADBEEF, 2, 3, 4, 2),           # grows, step 0
        (a, x, 0, 1, 8, 0, 0, 0, 0, 0, 0, 3),                    # n + 1 == +0
        (a, x, 0, 0, 8, 0, 0, 0xFFFFFFFF, 0xFFFFFFFF, 0, 0, 4),  # one above +0
        (a, x, 0, 0, 4, 7, 0, 1, 0x80000000, 1, 0x1234, 5),      # no remainder
        (a, x, 0, 0, 4, 9, 0, 0x5A5A5A5A, 0x13579BDF, 7, 9, 6),  # remainder 2
        (a, x, 0, 0, 0, 1, 0, 0, 0, 0, 0, 7),                    # step above n + 1
        (a, x, 3, 0x10, 0x10, 0x1F, 1, 0, 0, 0, 0, 8),           # grows and fills
        (b, y, 0, 0, 0, 0xFFFFFFFF, 0, 0, 0, 0, 0, 9),           # n + 1 wraps
        (b, y, 0, 0, 0, 0xFFFFFFFF, 1, 0, 0, 0, 0, 10),          # and a size that wraps
        (a, x, 0, 0, 0, 0x80000000, 0, 0, 0, 0, 0, 11),          # the top bit set
        (a, x, 1, 0, 1, 1, 1, 0, 0, 0, 0, 12),                   # step 1
        (b, y, 0, 0x1FF, 0, 0x1FE, 1, 0, 0, 0, 0, 13),           # the whole buffer
    ]


def random_case(rng, numbers, buffers):
    for _ in range(64):
        case = (rng.choice(numbers), rng.choice(buffers),
                rng.choice([0, 1, rng.getrandbits(9), 0xFFFFFFFF]),
                rng.choice([0, 1, rng.getrandbits(9), 0xFFFFFFFF]),
                rng.choice([0, 1, 2, 4, rng.getrandbits(8), 0x7FFFFFFF, 0xFFFFFFFF]),
                rng.choice([0, 1, rng.getrandbits(9), rng.getrandbits(32)]),
                rng.getrandbits(1), rng.getrandbits(32), rng.getrandbits(32),
                rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(8))
        if safe(case):
            return case
    return fixed_cases(numbers, buffers)[3]


def model(case, answers, mutation=None):
    """What FUN_00421ea0 should do, from the disassembly only.  The expected
    values are built from the case and the three hook answers, never from the
    hook log."""
    (number, buffer, used, entries, step, n, flag, entry_eax, entry_esi,
     entry_ebx, entry_edi, seed) = case
    events = []
    count = (n + 1) & MASK
    skipped = n < used                       # CMP EAX,[EDI + 4]; JC 0x421f09
    grows = count > entries                  # CMP ESI,[EDI]; JBE 0x421ee6
    if mutation == "early_test_inverted":
        skipped = not skipped                # bug: the JC becomes the other way
    if mutation == "growth_test_inverted":
        grows = not grows                    # bug: the JBE becomes the other way
    size = 0
    if grows and not skipped:
        if step == 0:                        # TEST ECX,ECX; JNZ 0x421ec7
            if mutation != "grow_step_event_dropped":
                events.append((
                    "grow_step",
                    0 if mutation == "grow_step_ecx_is_zero" else number,
                    n if mutation == "grow_step_arg_is_n" else count,
                ))
            grow_value = answers["grow_step"]
        else:
            grow_value = step
        _, remainder = divmod(count, grow_value)
        size = count if remainder == 0 else (grow_value - remainder + count) & MASK
        if mutation == "remainder_test_inverted":
            size = (grow_value - remainder + count) & MASK if remainder == 0 else count
        elif mutation == "round_up_dropped":
            size = count                     # bug: no rounding up
        elif mutation == "round_up_without_count":
            size = (grow_value - remainder) & MASK
        if mutation != "resize_event_dropped":
            events.append((
                "resize",
                0 if mutation == "resize_ecx_is_zero" else number,
                size,
            ))
    filled = flag != 0 and not skipped       # CMP dword ptr [EBP + 0xc],0x0
    if mutation == "flag_test_inverted":
        filled = not filled                  # bug: the JZ becomes the other way
    dst = fill_size = 0
    if filled:
        dst, fill_size = fill_request(buffer, used, n)
        if mutation == "fill_dst_one_late":
            dst = (dst + 4) & MASK          # bug: the used count taken as + 1
        elif mutation == "fill_size_one_dword_short":
            fill_size = (fill_size - 4) & MASK
        elif mutation == "fill_hits_guard":
            dst = buffer + BUFFER_DWORDS * 4
        events.append(("zero_fill", dst, fill_size))
    block = bytearray(pattern(NUMBER_BLOCK + GUARD, seed & 0x7F))
    for offset, value in ((COUNT, entries), (USED, used), (BUFFER, buffer), (STEP, step)):
        block[offset:offset + 4] = value.to_bytes(4, "little")
    if not skipped and mutation != "used_store_dropped":
        stored = n if mutation == "used_stored_as_n" else count
        block[USED:USED + 4] = stored.to_bytes(4, "little")
    if mutation == "entry_count_stored" and grows:
        block[COUNT:COUNT + 4] = size.to_bytes(4, "little")
    if mutation == "writes_past_fields":
        block[NUMBER_BLOCK:NUMBER_BLOCK + 4] = b"\0\0\0\0"
    buf = bytearray(pattern(BUFFER_DWORDS * 4 + GUARD, (seed * 7 + 3) & 0x7F))
    if filled and mutation != "fill_not_applied":
        for i in range(fill_size // 4):
            at = (dst - buffer) // 4 * 4 + i * 4
            if at + 4 <= len(buf):
                buf[at:at + 4] = b"\0\0\0\0"
    returned = answers["zero_fill"] if filled else n
    if mutation == "returns_resize_answer":
        returned = answers["resize"]         # bug: the resize answer is kept
    elif mutation == "returns_entry_eax":
        returned = entry_eax                 # bug: the entry EAX
    elif mutation == "returns_zero":
        returned = 0
    elif mutation == "returns_count":
        returned = count                     # bug: n + 1 rather than n
    saved = (entry_esi, entry_ebx, entry_edi)
    if mutation == "esi_not_restored":
        saved = (0, entry_ebx, entry_edi)
    elif mutation == "ebx_not_restored":
        saved = (entry_esi, 0, entry_edi)
    elif mutation == "edi_not_restored":
        saved = (entry_esi, entry_ebx, 0)
    return {
        "events": tuple(events),
        "returned": returned,
        "esp": SP_INIT - (8 if mutation == "frame_not_popped" else 0),
        "saved": saved,
        "number": bytes(block),
        "buffer": bytes(buf),
    }


MUTATIONS = (
    "early_test_inverted", "growth_test_inverted", "grow_step_event_dropped",
    "grow_step_arg_is_n", "grow_step_ecx_is_zero", "resize_event_dropped",
    "resize_ecx_is_zero", "round_up_dropped", "round_up_without_count",
    "remainder_test_inverted", "entry_count_stored", "used_store_dropped",
    "used_stored_as_n", "flag_test_inverted", "fill_not_applied",
    "fill_dst_one_late", "fill_size_one_dword_short", "fill_hits_guard",
    "writes_past_fields", "returns_resize_answer", "returns_entry_eax",
    "returns_zero", "returns_count", "esi_not_restored", "ebx_not_restored",
    "edi_not_restored", "frame_not_popped",
)


OBSERVABLES = ("events", "returned", "esp", "saved", "number", "buffer")


def describe(key, got, want):
    if key in ("number", "buffer"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases(rig.numbers, rig.buffers)
    while len(cases) < count:
        cases.append(random_case(rng, rig.numbers, rig.buffers))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, rig.answers, mutation)
        for key in OBSERVABLES:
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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sbig_set_used_plus_one")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
