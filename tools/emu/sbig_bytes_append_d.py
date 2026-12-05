# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00421f60 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sbig_bytes_append_d.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00421f60

`FUN_00421f60` appends bytes to a `.D` array: `ECX` the array, n and the source
on the stack, `RET 8` (`0x421f60..0x421fdb`, 119 bytes). An array keeps its
entry count at `+0`, its used count at `+4`, its buffer at `+8` and its grow
step at `+0xc` (source-sbig-arrays.md); apart from its two callees the code is
`sbig_bytes_append` (`FUN_004218b0`):

    PUSH EBP ; MOV EBP,ESP
    MOV EDX,[EBP + 0x8]               ; n, the first stack argument
    PUSH ESI ; PUSH EDI ; MOV EDI,ECX
    MOV ESI,[EDI + 0x4] ; ADD ESI,EDX ; CMP ESI,[EDI] ; JBE 0x421f9f
                                      ; used + n at or below the entry count: no growth
    MOV ECX,[EDI + 0xc] ; TEST ECX,ECX ; JNZ 0x421f84
    PUSH ESI ; MOV ECX,EDI ; CALL 0x00421240   ; sbig_bytes_grow_step_2(array, used + n)
    MOV ECX,EAX
    XOR EDX,EDX ; MOV EAX,ESI ; DIV ECX ; TEST EDX,EDX ; JZ 0x421f94
    SUB ECX,EDX ; ADD ECX,ESI ; MOV ESI,ECX    ; that count rounded up to the step
    PUSH ESI ; MOV ECX,EDI ; CALL 0x00421770   ; sbig_bytes_resize_d(array, rounded)
    MOV EDX,[EBP + 0x8]                ; n back in EDX
    XOR ECX,ECX ; TEST EDX,EDX ; JBE 0x421fc9  ; n = 0: no byte copied
    MOV ESI,[EBP + 0xc]                ; the source
    PUSH EBX
0x421fb0  MOV EAX,[EDI + 0x8] ; ADD EAX,ECX ; ADD EAX,[EDI + 0x4]
          JZ 0x421fbe         ; that address 0: this byte is not written
          MOV BL,[ESI] ; MOV byte ptr [EAX],BL
0x421fbe  ADD ECX,1 ; ADD ESI,1 ; CMP ECX,EDX ; JC 0x421fb0
          POP EBX
0x421fc9  ADD dword ptr [EDI + 0x4],EDX     ; the used count grows by n
          MOV EAX,[EDI + 0x4] ; POP EDI ; SUB EAX,EDX   ; the used count before it
          POP ESI ; POP EBP ; RET 0x8

Every case runs game.exe's own code with the two callees hooked, each answering
a fresh random value per case: `sbig_bytes_grow_step_2` (`RET 4`, so one stack
word) and `sbig_bytes_resize_d` (`RET 4`). The grow step answer has to be
non-zero: `DIV ECX` at 0x421f88 faults on 0. The resize answer is dropped, no
instruction reading EAX runs after the call at 0x421f97. The hooked resize does
not reallocate, so the copy walks the buffer the array holds at `+8`; the
destination of byte i is that pointer + the used count (read before the store at
0x421fc9) + i, and the source is the second argument walked one byte at a time.
`EAX` is reloaded at 0x421fcc on both paths, so the return is the used count the
array had before the append, whatever the caller left in EAX.

The observables of a case are the ordered hook events (the ECX and the stack
word each callee receives), EAX, ESP, the three saved registers, the array block
with its guard, the whole buffer region (the guard in front of the pointer too,
so a wrapped destination shows) and the whole source region, which is read only.
The fixed cases take both sides of the three tests (used + n against the entry
count, the grow step against 0, the remainder of the division against 0, n
against 0), the destination-0 skip, and the ends of the ranges. `--mutation-check`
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
FUNC = 0x421F60
GROW_STEP = 0x421240          # sbig_bytes_grow_step_2, RET 4
RESIZE = 0x421770             # sbig_bytes_resize_d, RET 4
COUNT, USED, BUFFER, STEP = 0x0, 0x4, 0x8, 0xC
ARRAY_BLOCK = 0x20            # the four fields, then 0x10 bytes of sentinel
BUFFER_BYTES = 0x200          # the region an array's +8 points into
SOURCE_BYTES = 0x200
GUARD = 0x100                 # bytes in front of and behind each block
REGION = BUFFER_BYTES + 2 * GUARD
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator with the two callees hooked; each case refills the array, the
    buffer region and the source, and re-rolls the two answers."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        machine = self.machine
        self.numbers = [machine.alloc(ARRAY_BLOCK + GUARD) for _ in range(2)]
        self.buffers = [machine.alloc(REGION) for _ in range(2)]
        self.sources = [machine.alloc(SOURCE_BYTES + GUARD) for _ in range(2)]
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

    def run(self, array, region, source, field8, used, entries, step, n,
            entry_eax, entry_esi, entry_ebx, entry_edi, seed):
        """Call FUN_00421f60; return what it did and left behind."""
        machine = self.machine
        mu = machine.mu
        self.events = []
        self.answers = {
            "grow_step": self.rng.getrandbits(32) or 1,   # DIV ECX needs a step
            "resize": self.rng.getrandbits(32),           # the function drops it
        }
        mu.mem_write(array, pattern(ARRAY_BLOCK + GUARD, seed & 0x7F))
        machine.w32(array + COUNT, entries)
        machine.w32(array + USED, used)
        machine.w32(array + BUFFER, field8)
        machine.w32(array + STEP, step)
        mu.mem_write(region, pattern(REGION, (seed * 7 + 3) & 0x7F))
        mu.mem_write(source, pattern(SOURCE_BYTES + GUARD, (seed * 13 + 5) & 0x7F))
        machine.call(FUNC, n, source, ecx=array, limit=CALL_LIMIT,
                     regs={"eax": entry_eax, "esi": entry_esi, "ebx": entry_ebx,
                           "edi": entry_edi})
        return {
            "events": tuple(self.events),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "saved": (mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EBX),
                      mu.reg_read(UC_X86_REG_EDI)),
            "array": bytes(machine.read(array, ARRAY_BLOCK + GUARD)),
            "buffer": bytes(machine.read(region, REGION)),
            "source": bytes(machine.read(source, SOURCE_BYTES + GUARD)),
        }


def fixed_cases(numbers, buffers, sources):
    """(array, region, source, +8, used, entries, step, n, eax, esi, ebx, edi,
    seed): both sides of each test, the destination-0 skip, the ends of the
    ranges, and the three blocks."""
    a, b = numbers
    x, y = buffers
    s, t = sources
    x8, y8 = x + GUARD, y + GUARD          # what an array's +8 holds
    return [
        (a, x, s, x8, 0, 0, 0, 0, 0, 0, 0, 0, 0),               # n = 0, all fields 0
        (a, x, s, x8, 5, 8, 4, 0, 0xDEADBEEF, 1, 1, 1, 1),      # n = 0, no growth
        (a, x, s, x8, 0, 5, 8, 1, 1, 2, 3, 4, 2),               # one byte, no growth
        (a, x, s, x8, 0, 4, 8, 4, 0, 0, 0, 0, 3),               # used + n == entries
        (a, x, s, x8, 0, 4, 8, 5, 0xFFFFFFFF, 0xFFFFFFFF, 0, 0, 4),   # one above: grows
        (a, x, s, x8, 0, 0, 4, 8, 0x5A5A5A5A, 0x13579BDF, 7, 9, 5),   # no remainder
        (a, x, s, x8, 3, 0, 0, 2, 0x80000000, 1, 0x1234, 0x7FFFFFFF, 6),  # step 0
        (b, y, t, y8, 0, 0x1FF, 0, 0x1FF, 0, 0, 0, 0, 7),       # used + n is the top
        (b, y, t, y8, 0x1F, 0x20, 0x10, 0x21, 0, 0, 0, 0, 8),   # grows past both counts
        (a, x, s, 0, 0, 0, 4, 1, 0, 0, 0, 0, 9),                # +8 = 0: the byte is not written
        (a, x, s, 0x80000000, 0x80000000, 0, 0, 1, 0, 0, 0, 0, 10),   # +8 + used is 0
        (b, y, t, y8, 0xFFFFFFFF, 0, 4, 1, 0, 0, 0, 0, 11),     # used + n wraps to 0
        (a, x, s, x8, 0xFFFFFFFF, 0xFFFFFFFF, 0, 0, 0, 0, 0, 0, 12),  # the used count is the top
    ]


def random_case(rng, numbers, buffers, sources):
    """A copied byte stays inside the region, so n and the used count stay small
    when the copy runs; a case with n = 0 may use any used count."""
    array, region, source = rng.choice(numbers), rng.choice(buffers), rng.choice(sources)
    n = rng.choice([0, 1, 2, 3, rng.getrandbits(6)])
    used = (rng.choice([0, 1, 2, rng.getrandbits(6)]) if n else
            rng.choice([0, 1, rng.getrandbits(9), 0x7FFFFFFF, 0xFFFFFFFF]))
    entries = rng.choice([0, 1, rng.getrandbits(10), 0xFFFFFFFF])
    step = rng.choice([0, 1, 2, 4, rng.getrandbits(8), 0x7FFFFFFF, 0xFFFFFFFF])
    return (array, region, source, region + GUARD, used, entries, step, n,
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(8))


def model(case, answers, mutation=None):
    """What FUN_00421f60 should do, from the disassembly only.  The expected
    values are built from the case and the two hook answers, never from the
    hook log."""
    (array, region, source, field8, used, entries, step, n, entry_eax,
     entry_esi, entry_ebx, entry_edi, seed) = case
    events = []
    total = (used + n) & MASK                       # ADD ESI,EDX
    grows = total > entries                        # CMP ESI,[EDI]; JBE 0x421f9f
    if mutation == "grow_test_inverted":
        grows = not grows                          # bug: the JBE becomes the other way
    size = 0
    if grows:
        ask_step = step == 0                       # TEST ECX,ECX; JNZ 0x421f84
        if mutation == "grow_step_always":
            ask_step = True                        # bug: the step is not read
        elif mutation == "step_test_inverted":
            ask_step = step != 0                   # bug: the JNZ becomes the other way
        if ask_step:
            if mutation != "grow_step_event_dropped":
                events.append((
                    "grow_step",
                    0 if mutation == "grow_step_ecx_is_zero" else array,
                    (total + 1) & MASK if mutation == "grow_step_arg_plus_one" else total,
                ))
            grow_value = answers["grow_step"]
        else:
            grow_value = step
        _, remainder = divmod(total, grow_value)
        size = total if remainder == 0 else (grow_value - remainder + total) & MASK
        if mutation == "remainder_test_inverted":
            size = ((grow_value - remainder + total) & MASK if remainder == 0 else total)
        elif mutation == "round_up_dropped":
            size = total                           # bug: no rounding up
        elif mutation == "round_up_without_count":
            size = (grow_value - remainder) & MASK
        elif mutation == "round_up_plus_one":
            size = (size + 1) & MASK
        arg = size
        if mutation == "resize_arg_is_used":
            arg = used                             # bug: the used count, not the size
        elif mutation == "resize_arg_is_total":
            arg = total                            # bug: before the rounding up
        if mutation != "resize_event_dropped":
            events.append(("resize", 0 if mutation == "resize_ecx_is_zero" else array, arg))
    block = bytearray(pattern(ARRAY_BLOCK + GUARD, seed & 0x7F))
    for offset, value in ((COUNT, entries), (USED, used), (BUFFER, field8), (STEP, step)):
        block[offset:offset + 4] = value.to_bytes(4, "little")
    stored = (used + n) & MASK                     # ADD dword ptr [EDI + 0x4],EDX
    if mutation == "used_store_set_to_n":
        stored = n
    elif mutation == "used_store_set_to_zero":
        stored = 0
    if mutation != "used_store_dropped":
        block[USED:USED + 4] = stored.to_bytes(4, "little")
    if mutation == "entry_count_stored" and grows:
        block[COUNT:COUNT + 4] = size.to_bytes(4, "little")
    if mutation == "writes_past_fields":
        block[ARRAY_BLOCK:ARRAY_BLOCK + 4] = b"\0\0\0\0"
    buf = bytearray(pattern(REGION, (seed * 7 + 3) & 0x7F))
    src = bytearray(pattern(SOURCE_BYTES + GUARD, (seed * 13 + 5) & 0x7F))
    if mutation == "source_written":
        src[:] = b"\0" * len(src)                  # bug: claims the source was written
    for i in range(n + 1 if mutation == "copy_count_plus_one" else n):
        here = (field8 + used + i) & MASK          # +8 + the used count + i
        if mutation == "dest_ignores_used":
            here = (field8 + i) & MASK
        elif mutation == "dest_uses_total":
            here = (field8 + total + i) & MASK     # bug: the count after the append
        elif mutation == "dest_plus_one":
            here = (here + 1) & MASK
        if here == 0:                              # JZ 0x421fbe: nothing written
            continue
        offset = here - region
        if 0 <= offset < REGION:
            buf[offset] = src[i + 1 if mutation == "source_plus_one" else i]
    returned = (stored - n) & MASK                 # MOV EAX,[EDI + 0x4]; SUB EAX,EDX
    if mutation == "returns_new_used":
        returned = stored                          # bug: the SUB EAX,EDX is missing
    elif mutation == "returns_entry_eax":
        returned = entry_eax                       # bug: the caller's EAX
    elif mutation == "returns_zero":
        returned = 0
    elif mutation == "returns_rounded_size":
        returned = size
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
        "array": bytes(block),
        "buffer": bytes(buf),
        "source": bytes(src),
    }


MUTATIONS = (
    "grow_test_inverted", "grow_step_always", "step_test_inverted",
    "grow_step_event_dropped", "grow_step_arg_plus_one", "grow_step_ecx_is_zero",
    "resize_event_dropped", "resize_ecx_is_zero", "resize_arg_is_used",
    "resize_arg_is_total", "remainder_test_inverted", "round_up_dropped",
    "round_up_without_count", "round_up_plus_one", "entry_count_stored",
    "used_store_dropped", "used_store_set_to_n", "used_store_set_to_zero",
    "writes_past_fields", "copy_count_plus_one", "source_plus_one",
    "dest_ignores_used", "dest_uses_total", "dest_plus_one", "source_written",
    "returns_new_used", "returns_entry_eax", "returns_zero", "returns_rounded_size",
    "esi_not_restored", "ebx_not_restored", "edi_not_restored", "frame_not_popped",
)

OBSERVABLES = ("events", "returned", "esp", "saved", "array", "buffer", "source")


def describe(key, got, want):
    if key in ("array", "buffer", "source"):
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
    cases = fixed_cases(rig.numbers, rig.buffers, rig.sources)
    while len(cases) < count:
        cases.append(random_case(rng, rig.numbers, rig.buffers, rig.sources))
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sbig_bytes_append_d")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
