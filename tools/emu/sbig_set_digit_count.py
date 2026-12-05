# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004220d0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sbig_set_digit_count.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004220d0

`FUN_004220d0` sets a number's digit count: `ECX` the number, n on the stack,
`RET 4` (`0x4220d0..0x42211b`, 76 bytes). A number keeps its entry count at `+0`,
its used count at `+4`, its dword buffer at `+8`, its grow step at `+0xc` and its
first digit's index at `+0x10` (source-sbig.md, source-sbig-arrays.md); the used
count minus that index is the digit count, so this gives the number n digits:

    PUSH EBP ; MOV EBP,ESP ; PUSH ESI ; PUSH EDI ; MOV EDI,ECX
    MOV ESI,[EDI + 0x10] ; ADD ESI,[EBP + 0x8]   ; the first digit index plus n
    CMP ESI,[EDI + 0x4] ; JBE 0x422113   ; at or below the used count: no growth
    CMP ESI,[EDI] ; JBE 0x422113         ; at or below the entry count: no growth
    MOV ECX,[EDI + 0xc] ; TEST ECX,ECX ; JNZ 0x4220f7
    PUSH ESI ; MOV ECX,EDI ; CALL 0x004210a0 ; sbig_grow_step(number, index + n)
    MOV ECX,EAX
    XOR EDX,EDX ; MOV EAX,ESI ; DIV ECX ; PUSH EBX ; MOV EBX,ESI
    TEST EDX,EDX ; JZ 0x42210a
    SUB ECX,EDX ; ADD ECX,ESI ; MOV EBX,ECX ; that count rounded up to the step
    PUSH EBX ; MOV ECX,EDI ; CALL 0x004216e0 ; sbig_resize(number, rounded)
    POP EBX
    MOV dword ptr [EDI + 0x4],ESI  ; the used count becomes index + n
    POP EDI ; POP ESI ; POP EBP ; RET 0x4

The same two callees as `sbig_set_used_count` (`FUN_00421f10`) and
`sbig_set_used_first_index` (`FUN_00422080`), hooked the same way, each answering
a fresh random value per case: `sbig_grow_step` (`RET 4`, so one stack word) and
`sbig_resize` (`RET 4`). The grow step answer has to be non-zero: `DIV ECX` at
0x4220fb faults on 0. This function leaves the resize answer in EAX, nothing
reloads EAX after the call at 0x42210d; the two skip paths do not write EAX at
all, so there the return is the EAX the caller left.

The observables of a case are the ordered hook events (the ECX and the stack word
each callee receives), EAX, ESP, the three saved registers, the whole number
block and the whole buffer block with its guard behind it, which no call writes:
the function's own store is the used count `+4`, and the hooked `sbig_resize`
does not reallocate, so the buffer at `+8` is only read as a pointer it never
dereferences. The fixed cases take both sides of the three tests (the index plus
n against the used count, against the entry count, the grow step against 0, the
remainder of the division against 0), n = 0, the sum wrapping past 2^32, and the
ends of the ranges. `--mutation-check` plants one defect at a time in the model.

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
FUNC = 0x4220D0
GROW_STEP = 0x4210A0          # sbig_grow_step, RET 4
RESIZE = 0x4216E0             # sbig_resize, RET 4
COUNT, USED, BUFFER, STEP, FIRST = 0x0, 0x4, 0x8, 0xC, 0x10
NUMBER_BLOCK = 0x20           # the five fields +0..+0x13, then 0xc bytes of sentinel
BUFFER_DWORDS = 0x40
GUARD = 0x100                 # bytes behind each block that nothing may touch
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator with the two callees hooked; each case refills the number and
    the buffer and re-rolls the two answers."""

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

    def grow_step(self, machine):
        self.events.append(("grow_step", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.arg(0)))
        return self.answers["grow_step"]

    def resize(self, machine):
        self.events.append(("resize", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.arg(0)))
        return self.answers["resize"]

    def run(self, number, buffer, used, entries, step, first, n,
            entry_eax, entry_esi, entry_ebx, entry_edi, seed):
        """Call FUN_004220d0; return what it did and left behind."""
        machine = self.machine
        mu = machine.mu
        self.events = []
        self.answers = {
            "grow_step": self.rng.getrandbits(32) or 1,   # DIV ECX needs a step
            "resize": self.rng.getrandbits(32) or 1,
        }
        mu.mem_write(number, pattern(NUMBER_BLOCK + GUARD, seed & 0x7F))
        machine.w32(number + COUNT, entries)
        machine.w32(number + USED, used)
        machine.w32(number + BUFFER, buffer)
        machine.w32(number + STEP, step)
        machine.w32(number + FIRST, first)
        mu.mem_write(buffer, pattern(BUFFER_DWORDS * 4 + GUARD, (seed * 7 + 3) & 0x7F))
        machine.call(FUNC, n, ecx=number, limit=CALL_LIMIT,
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


def fixed_cases(numbers, buffers):
    """(number, buffer, used, entries, step, first, n, eax, esi, ebx, edi, seed):
    both sides of each test, n = 0, the sum wrapping, the two ends of the range,
    and the two blocks."""
    a, b = numbers
    x, y = buffers
    return [
        (a, x, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),             # index and n 0, fields 0
        (a, x, 5, 8, 4, 5, 0, 0xDEADBEEF, 1, 1, 1, 1),    # n = 0, count == the used count
        (a, x, 5, 8, 4, 4, 2, 1, 2, 3, 4, 2),             # above it, at or below the entries
        (a, x, 0, 5, 8, 4, 1, 0, 0, 0, 0, 3),             # count == the entry count
        (a, x, 0, 5, 8, 4, 2, 0xFFFFFFFF, 0xFFFFFFFF, 0, 0, 4),   # above both: grows
        (a, x, 0, 0, 4, 6, 2, 0x5A5A5A5A, 0x13579BDF, 7, 9, 5),   # no remainder
        (a, x, 0, 0, 0, 3, 1, 0x80000000, 1, 0x1234, 0x7FFFFFFF, 6),  # step from the answer
        (a, x, 0, 0, 0, 0xFFFFFFFF, 2, 0, 0, 0, 0, 7),    # index + n wraps to 1
        (a, x, 0, 1, 4, 0xFFFFFFFF, 2, 0, 0, 0, 0, 8),    # the wrapped count is at the entries
        (a, x, 0, 0, 0, 0xFFFFFFFF, 1, 0, 0, 0, 0, 9),    # the wrapped count is 0
        (b, y, 0, 0, 1, 0, 0x100, 0, 0, 0, 0, 10),        # the step 1
        (b, y, 0x1F, 0x20, 0x10, 0x10, 0x21, 0, 0, 0, 0, 11),   # grows past both counts
        (a, x, 0, 0x7FFFFFFF, 4, 0x80000000, 1, 0, 0, 0, 0, 12),  # grows to the high half
    ]


def random_case(rng, numbers, buffers):
    return (rng.choice(numbers), rng.choice(buffers),
            rng.choice([0, 1, rng.getrandbits(9), 0xFFFFFFFF]),
            rng.choice([0, 1, rng.getrandbits(9), 0x7FFFFFFF, 0xFFFFFFFF]),
            rng.choice([0, 1, 2, 4, rng.getrandbits(8), 0x7FFFFFFF, 0xFFFFFFFF]),
            rng.choice([0, 1, rng.getrandbits(9), 0x80000000, rng.getrandbits(32)]),
            rng.choice([0, 1, 2, rng.getrandbits(9), rng.getrandbits(32)]),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(8))


def model(case, answers, mutation=None):
    """What FUN_004220d0 should do, from the disassembly only.  The expected
    values are built from the case and the two hook answers, never from the
    hook log."""
    (number, buffer, used, entries, step, first, n, entry_eax, entry_esi,
     entry_ebx, entry_edi, seed) = case
    events = []
    target = (first + n) & MASK                     # ADD ESI,[EBP + 0x8]
    if mutation == "target_from_used":
        target = used                               # bug: reads +4 instead of +0x10
    elif mutation == "target_without_n":
        target = first                              # bug: the stack argument is not added
    skips = target <= used                          # CMP ESI,[EDI + 0x4]; JBE 0x422113
    grows = target > entries                        # CMP ESI,[EDI]; JBE 0x422113
    if mutation == "used_test_inverted":
        skips = not skips                           # bug: the first JBE the other way
    if mutation == "entry_test_inverted":
        grows = not grows                           # bug: the second JBE the other way
    grown = grows and not skips
    size = 0
    if grown:
        if step == 0 or mutation == "grow_step_always":    # TEST ECX,ECX; JNZ 0x4220f7
            if mutation != "grow_step_event_dropped":
                events.append((
                    "grow_step",
                    0 if mutation == "grow_step_ecx_is_zero" else number,
                    (target + 1) & MASK if mutation == "grow_step_arg_plus_one" else target,
                ))
            grow_value = answers["grow_step"]
        else:
            grow_value = step
        if mutation == "step_from_buffer":
            grow_value = buffer                     # bug: reads +8 instead of +0xc
        _, remainder = divmod(target, grow_value)
        size = target if remainder == 0 else (grow_value - remainder + target) & MASK
        if mutation == "remainder_test_inverted":
            size = ((grow_value - remainder + target) & MASK if remainder == 0 else target)
        elif mutation == "round_up_dropped":
            size = target                           # bug: no rounding up
        elif mutation == "round_up_without_count":
            size = (grow_value - remainder) & MASK
        elif mutation == "round_up_plus_one":
            size = (size + 1) & MASK
        if mutation != "resize_event_dropped":
            events.append((
                "resize",
                0 if mutation == "resize_ecx_is_zero" else number,
                target if mutation == "resize_arg_not_rounded" else size,
            ))
    block = bytearray(pattern(NUMBER_BLOCK + GUARD, seed & 0x7F))
    for offset, value in ((COUNT, entries), (USED, used), (BUFFER, buffer),
                          (STEP, step), (FIRST, first)):
        block[offset:offset + 4] = value.to_bytes(4, "little")
    stored = target                                 # MOV [EDI + 0x4],ESI
    if mutation == "used_stored_as_plus_one":
        stored = (target + 1) & MASK
    elif mutation == "used_stored_as_size":
        stored = size
    if mutation != "used_store_dropped":
        block[USED:USED + 4] = stored.to_bytes(4, "little")
    if mutation == "entry_count_stored" and grown:
        block[COUNT:COUNT + 4] = size.to_bytes(4, "little")
    if mutation == "writes_past_fields":
        block[NUMBER_BLOCK:NUMBER_BLOCK + 4] = b"\0\0\0\0"
    buf = bytearray(pattern(BUFFER_DWORDS * 4 + GUARD, (seed * 7 + 3) & 0x7F))
    if mutation == "buffer_written":
        buf[:] = b"\0" * len(buf)                   # bug: claims the buffer was zeroed
    # nothing reloads EAX after 0x42210d, and the skip paths leave the entry EAX
    returned = answers["resize"] if grown else entry_eax
    if mutation == "returns_resize_dropped":
        returned = entry_eax                        # bug: the resize answer is dropped
    elif mutation == "returns_zero":
        returned = 0
    elif mutation == "returns_target":
        returned = target                           # bug: the stored count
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
        "esp": SP_INIT - (4 if mutation == "frame_not_popped" else 0),
        "saved": saved,
        "number": bytes(block),
        "buffer": bytes(buf),
    }


MUTATIONS = (
    "used_test_inverted", "entry_test_inverted", "target_from_used",
    "target_without_n", "grow_step_always", "step_from_buffer",
    "grow_step_event_dropped", "grow_step_arg_plus_one", "grow_step_ecx_is_zero",
    "resize_event_dropped", "resize_ecx_is_zero", "resize_arg_not_rounded",
    "round_up_dropped", "round_up_without_count", "round_up_plus_one",
    "remainder_test_inverted", "entry_count_stored", "used_store_dropped",
    "used_stored_as_plus_one", "used_stored_as_size", "writes_past_fields",
    "buffer_written", "returns_resize_dropped", "returns_zero", "returns_target",
    "esi_not_restored", "ebx_not_restored", "edi_not_restored", "frame_not_popped",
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sbig_set_digit_count")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
