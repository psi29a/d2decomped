# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00421f10 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sbig_set_used_count.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00421f10

`FUN_00421f10` is the number's "used count becomes n" setter (`0x421f10..0x421f56`,
73 bytes), the dword counterpart of `sbig_bytes_set_used` (`FUN_00421980`). A
number keeps its entry count at `+0`, its used count at `+4`, its dword buffer
at `+8` and its grow step at `+0xc` (source-sbig.md):

    PUSH EBP ; MOV EBP,ESP ; PUSH ESI
    MOV ESI,[EBP + 0x8]            ; n, the stack argument
    PUSH EDI ; MOV EDI,ECX         ; EDI the number
    CMP ESI,[EDI + 0x4] ; JBE 0x421f50      ; n at or below the used count: no growth
    CMP ESI,[EDI] ; JBE 0x421f50            ; n at or below the entry count: no growth
    MOV ECX,[EDI + 0xc] ; TEST ECX,ECX ; JNZ 0x421f34
    PUSH ESI ; MOV ECX,EDI ; CALL 0x004210a0 ; sbig_grow_step(number, n)
    MOV ECX,EAX
    XOR EDX,EDX ; MOV EAX,ESI ; DIV ECX ; PUSH EBX ; MOV EBX,ESI
    TEST EDX,EDX ; JZ 0x421f47
    SUB ECX,EDX ; ADD ECX,ESI ; MOV EBX,ECX ; n rounded up to the step
    PUSH EBX ; MOV ECX,EDI ; CALL 0x004216e0 ; sbig_resize(number, rounded)
    POP EBX
    MOV dword ptr [EDI + 0x4],ESI  ; the used count becomes n, on both paths
    POP EDI ; POP ESI ; POP EBP ; RET 0x4

Every case runs game.exe's own code with the two callees hooked, each answering
a fresh random value per case: `sbig_grow_step` (`RET 4`, so one stack word) and
`sbig_resize` (`RET 4`). The grow step answer has to be non-zero: the real
`sbig_grow_step` returns at least 1 and `DIV ECX` at 0x421f38 faults on 0.
Unlike `sbig_set_used_plus_one` (`FUN_00421ea0`), which drops it, this function
leaves the resize answer in EAX: nothing reloads EAX after the call at
0x421f4a. The two skip paths do not write EAX at all (the `MOV EAX,ESI` of the
division at 0x421f36 sits inside the growth), so the return is that answer when
the number grew and the EAX the caller left when it did not.

The observables of a case are the ordered hook events (the ECX and the stack
word each callee receives), the EAX of the return, ESP, the three saved
registers, the whole number block and the whole buffer block with its guard
behind it, which no call writes: the function's own store is the used count
`+4`, and the hooked `sbig_resize` does not reallocate. The fixed cases take
both sides of the four tests (n against the used count, n against the entry
count, the grow step against 0, the remainder of the division against 0) plus
n = 0 and the wrapping n = 0xffffffff. `--mutation-check` plants one defect at
a time in the model.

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
FUNC = 0x421F10
GROW_STEP = 0x4210A0          # sbig_grow_step, RET 4
RESIZE = 0x4216E0             # sbig_resize, RET 4
COUNT, USED, BUFFER, STEP = 0x0, 0x4, 0x8, 0xC
NUMBER_BLOCK = 0x20           # the four fields, then 0x10 bytes of sentinel
BUFFER_DWORDS = 0x40
GUARD = 0x100                 # bytes behind each block that nothing may touch
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator with the two callees hooked; each case refills the number
    and the buffer and re-rolls the two answers."""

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

    def run(self, number, buffer, used, entries, step, n,
            entry_eax, entry_esi, entry_ebx, entry_edi, seed):
        """Call FUN_00421f10; return what it did and left behind."""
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
    """(number, buffer, used, entries, step, n, eax, esi, ebx, edi, seed): both
    sides of each test, the two ends of the range, and the two blocks."""
    a, b = numbers
    x, y = buffers
    return [
        (a, x, 0, 0, 0, 0, 0, 0, 0, 0, 0),                 # n == used == entries == 0
        (a, x, 5, 8, 4, 5, 0xDEADBEEF, 1, 1, 1, 1),        # n == the used count
        (a, x, 5, 8, 4, 6, 1, 2, 3, 4, 2),                 # one above it, no growth
        (a, x, 0, 5, 8, 5, 0, 0, 0, 0, 3),                 # n == the entry count
        (a, x, 0, 5, 8, 6, 0xFFFFFFFF, 0xFFFFFFFF, 0, 0, 4),   # one above it, grows
        (a, x, 0, 0, 4, 8, 0x5A5A5A5A, 0x13579BDF, 7, 9, 5),   # no remainder
        (a, x, 0, 0, 4, 9, 0x80000000, 1, 0x1234, 0x7FFFFFFF, 6),  # remainder 1
        (a, x, 0, 0, 0, 1, 0, 0, 0, 0, 7),                 # step from the answer
        (a, x, 0, 0, 0, 0xFFFFFFFF, 0, 0, 0, 0, 8),        # n + 1 would wrap here
        (b, y, 0, 0, 1, 0x100, 0, 0, 0, 0, 9),             # the step 1
        (b, y, 0x1F, 0x20, 0x10, 0x21, 0, 0, 0, 0, 10),    # grows past both counts
        (a, x, 0, 0x1FF, 0, 0x1FF, 0, 0, 0, 0, 11),        # the entry count is the top
    ]


def random_case(rng, numbers, buffers):
    return (rng.choice(numbers), rng.choice(buffers),
            rng.choice([0, 1, rng.getrandbits(9), 0xFFFFFFFF]),
            rng.choice([0, 1, rng.getrandbits(9), 0xFFFFFFFF]),
            rng.choice([0, 1, 2, 4, rng.getrandbits(8), 0x7FFFFFFF, 0xFFFFFFFF]),
            rng.choice([0, 1, rng.getrandbits(9), rng.getrandbits(32)]),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(8))


def model(case, answers, mutation=None):
    """What FUN_00421f10 should do, from the disassembly only.  The expected
    values are built from the case and the two hook answers, never from the
    hook log."""
    (number, buffer, used, entries, step, n, entry_eax, entry_esi,
     entry_ebx, entry_edi, seed) = case
    events = []
    skips = n <= used                      # CMP ESI,[EDI + 4]; JBE 0x421f50
    grows = n > entries                    # CMP ESI,[EDI]; JBE 0x421f50
    if mutation == "used_test_inverted":
        skips = not skips                  # bug: the JBE becomes the other way
    if mutation == "entry_test_inverted":
        grows = not grows                  # bug: the second JBE becomes the other way
    grown = grows and not skips
    size = 0
    if grown:
        if step == 0 or mutation == "grow_step_always":    # TEST ECX,ECX; JNZ 0x421f34
            if mutation != "grow_step_event_dropped":
                events.append((
                    "grow_step",
                    0 if mutation == "grow_step_ecx_is_zero" else number,
                    (n + 1) & MASK if mutation == "grow_step_arg_plus_one" else n,
                ))
            grow_value = answers["grow_step"]
        else:
            grow_value = step
        _, remainder = divmod(n, grow_value)
        size = n if remainder == 0 else (grow_value - remainder + n) & MASK
        if mutation == "remainder_test_inverted":
            size = (grow_value - remainder + n) & MASK if remainder == 0 else n
        elif mutation == "round_up_dropped":
            size = n                       # bug: no rounding up
        elif mutation == "round_up_without_count":
            size = (grow_value - remainder) & MASK
        if mutation != "resize_event_dropped":
            events.append((
                "resize",
                0 if mutation == "resize_ecx_is_zero" else number,
                size,
            ))
    block = bytearray(pattern(NUMBER_BLOCK + GUARD, seed & 0x7F))
    for offset, value in ((COUNT, entries), (USED, used), (BUFFER, buffer), (STEP, step)):
        block[offset:offset + 4] = value.to_bytes(4, "little")
    if mutation != "used_store_dropped":                 # MOV [EDI + 0x4],ESI
        stored = (n + 1) & MASK if mutation == "used_stored_as_plus_one" else n
        block[USED:USED + 4] = stored.to_bytes(4, "little")
    if mutation == "entry_count_stored" and grown:
        block[COUNT:COUNT + 4] = size.to_bytes(4, "little")
    if mutation == "writes_past_fields":
        block[NUMBER_BLOCK:NUMBER_BLOCK + 4] = b"\0\0\0\0"
    buf = bytearray(pattern(BUFFER_DWORDS * 4 + GUARD, (seed * 7 + 3) & 0x7F))
    if mutation == "buffer_written":
        buf[:] = b"\0" * len(buf)       # bug: claims the buffer was zeroed
    # nothing reloads EAX after 0x421f4a, and the skip paths leave the entry EAX
    returned = answers["resize"] if grown else entry_eax
    if mutation == "returns_resize_dropped":
        returned = entry_eax            # bug: the resize answer is dropped
    elif mutation == "returns_zero":
        returned = 0
    elif mutation == "returns_size":
        returned = size
    elif mutation == "returns_n":
        returned = n                    # bug: the argument rather than the answer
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
    "used_test_inverted", "entry_test_inverted", "grow_step_always",
    "grow_step_event_dropped", "grow_step_arg_plus_one", "grow_step_ecx_is_zero",
    "resize_event_dropped", "resize_ecx_is_zero", "round_up_dropped",
    "round_up_without_count", "remainder_test_inverted", "entry_count_stored",
    "used_store_dropped", "used_stored_as_plus_one", "buffer_written",
    "writes_past_fields", "returns_resize_dropped", "returns_zero",
    "returns_size", "returns_n", "esi_not_restored", "ebx_not_restored", "edi_not_restored",
    "frame_not_popped",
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sbig_set_used_count")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
