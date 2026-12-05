# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00423c90 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sbig_bytes_copy_to_core.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00423c90

`FUN_00423c90` runs the SBig byte-array core on a number, then hands the bytes
that core leaves in the number to another array: three stack dwords, `RET 0xc`
(`0x423c90..0x423cdb`, 78 bytes). The number keeps its entry count at `+0x158`,
its used count at `+0x15c` and its buffer at `+0x160` (the byte array of
`sbig_bytes_copy_to`, source-frontier.md):

    PUSH EBP ; MOV EBP,ESP ; PUSH EDI ; MOV EDI,[EBP + 0x8]  ; a
    LEA EAX,[EDI + 0x158] ; CALL 0x00423770                   ; the core
    CMP dword ptr [EBP + 0x10],0x0 ; JZ 0x00423cc3            ; the third argument
    MOV EAX,[EDI + 0x160] ; MOV ECX,[EDI + 0x15c]             ; buffer, used count
    PUSH EAX ; PUSH ECX ; MOV ECX,[EBP + 0xc] ; CALL 0x004218b0
    POP EDI ; POP EBP ; RET 0xc                               ; sbig_bytes_append
    0x00423cc3 MOV EDX,[EDI + 0x160] ; MOV EAX,[EDI + 0x15c]
    MOV ECX,[EBP + 0xc] ; PUSH EDX ; PUSH EAX ; CALL 0x004219f0
    POP EDI ; POP EBP ; RET 0xc                               ; sbig_bytes_set_e

So the core `FUN_00423770` (the one `sbig_extract_pair` calls, source-sbig-api.md)
runs with `EAX` = a `+0x158` and `EDI` = a, `ECX` passing through from the
caller's `ECX`; its answer is dropped (nothing reads `EAX` before the reload at
`0x423ca8` / `0x423cc9`). Then the array's used count `+0x15c` and its buffer
`+0x160` go to the array of the second argument as n and source: appended by
`sbig_bytes_append` (`FUN_004218b0`) when the third argument is not 0, or set by
`sbig_bytes_set_e` (`FUN_004219f0`) when it is 0. Nothing reloads `EAX` before
the `ret`, so the answer of that callee is what the function returns. The saved
register is `EDI` here (`sbig_bytes_copy_to` saves `ESI`). XrefsTo: 0 callers
(2026-12-05).

The three callees are hooked and answer a fresh random value per case; the first
two answers are dropped and the third one is the return. In some cases the core hook
also stores a new used count and buffer field in the number, which the copy must
read after the core ran; the others leave them as they were (the control). The observables of a
case are the ordered hook events (the core's `EAX`, `EDI` and incoming `ECX`,
then the `ECX` and the two stack words of the byte copy), `EAX`, `ESP`, `EBP`,
the saved `ESI`/`EBX`/`EDI`, and the three watched blocks with their guard bytes:
the number, the destination array and the buffer the `+0x160` field points at all
keep their bytes, since the callees are hooked and the function stores nothing
itself. The fixed cases take both sides of the third argument (0, 1, 0x7fffffff
and 0xffffffff), the used count 0 and its top, the buffer field 0, 1 and a real
block, a null destination, and non-zero incoming `ECX` and saved registers.
`--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x423C90
CORE = 0x423770                   # the SBig byte-array core, plain RET
APPEND = 0x4218B0                 # sbig_bytes_append, RET 8
SET = 0x4219F0                    # sbig_bytes_set_e, RET 8
ENTRIES, USED, SOURCE = 0x158, 0x15C, 0x160
OBJECT_BLOCK = 0x170              # up to +0x163, then 0xc bytes of sentinel
ARRAY_BLOCK = 0x40
GUARD = 0x100                     # bytes behind each block that nothing may touch
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def object_bytes(entries, used, source, seed):
    """The number block the rig writes: its three byte-array fields over a pattern."""
    block = bytearray(pattern(OBJECT_BLOCK + GUARD, seed & 0x7F))
    for offset, value in ((ENTRIES, entries), (USED, used), (SOURCE, source)):
        block[offset:offset + 4] = value.to_bytes(4, "little")
    return bytes(block)

class Rig:
    """One emulator with the three callees hooked; each case refills the number
    and re-rolls the three answers."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        self.rewrite = None
        machine = self.machine
        self.objects = [machine.alloc(OBJECT_BLOCK + GUARD) for _ in range(2)]
        self.arrays = [machine.alloc(ARRAY_BLOCK + GUARD) for _ in range(2)]
        self.buffers = [machine.alloc(ARRAY_BLOCK + GUARD) for _ in range(2)]
        machine.hook(CORE, self.core, 0)
        machine.hook(APPEND, self.append, 2)
        machine.hook(SET, self.set_e, 2)

    def core(self, machine):
        mu = machine.mu
        number = mu.reg_read(UC_X86_REG_EDI)
        self.events.append(("core", mu.reg_read(UC_X86_REG_EAX), number,
                            mu.reg_read(UC_X86_REG_ECX)))
        if self.rewrite is not None:                # the core leaves new fields in the number
            machine.w32(number + USED, self.rewrite[0])
            machine.w32(number + SOURCE, self.rewrite[1])
        return self.answers["core"]

    def append(self, machine):
        self.events.append(("append", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.arg(0), machine.arg(1)))
        return self.answers["append"]

    def set_e(self, machine):
        self.events.append(("set", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.arg(0), machine.arg(1)))
        return self.answers["set"]

    def run(self, number, dst, buffer, entries, used, source, mode, ecx_in,
            entry_eax, entry_ebx, entry_esi, entry_edi, entry_ebp, seed, rewrite):
        """Call FUN_00423c90; return what it did and left behind. `rewrite` is None
        or the (used, source) the core hook leaves in the number."""
        machine = self.machine
        mu = machine.mu
        self.events = []
        self.rewrite = rewrite
        self.answers = {"core": self.rng.getrandbits(32),
                        "append": self.rng.getrandbits(32),
                        "set": self.rng.getrandbits(32)}
        mu.mem_write(number, object_bytes(entries, used, source, seed))
        if dst:                                     # a null destination has no block
            mu.mem_write(dst, pattern(ARRAY_BLOCK + GUARD, (seed * 3 + 1) & 0x7F))
        mu.mem_write(buffer, pattern(ARRAY_BLOCK + GUARD, (seed * 5 + 2) & 0x7F))
        machine.call(FUNC, number, dst, mode, ecx=ecx_in, limit=CALL_LIMIT,
                     regs={"eax": entry_eax, "ebx": entry_ebx, "esi": entry_esi,
                           "edi": entry_edi, "ebp": entry_ebp})
        return {
            "events": tuple(self.events),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "saved": (mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EBX),
                      mu.reg_read(UC_X86_REG_EDI)),
            "number": bytes(machine.read(number, OBJECT_BLOCK + GUARD)),
            "dst": (bytes(machine.read(dst, ARRAY_BLOCK + GUARD)) if dst else None),
            "buffer": bytes(machine.read(buffer, ARRAY_BLOCK + GUARD)),
        }


def fixed_cases(rig):
    """(number, dst, buffer, entries, used, source, mode, ecx_in, eax, ebx, esi,
    edi, ebp, seed, rewrite): both sides of the third argument, the used count 0 and its
    top, the buffer field 0, 1 and a real block, a null destination, a non-zero
    incoming ECX (it reaches the core) and non-zero saved registers; `rewrite` is
    None (the core changes nothing, the control) or the (used, source) the core
    hook stores in the number, which the copy must read after the call."""
    a, b = rig.objects
    x, y = rig.arrays
    p, q = rig.buffers
    plain = [
        (a, x, p, 0, 0, p, 0, 0, 0, 0, 0, 0, 0, 0),          # mode 0: the set path
        (a, x, p, 0, 0, p, 1, 0xDEADBEEF, 1, 1, 1, 1, 1, 1),  # mode 1: the append
        (b, y, q, 4, 0x10, q, 2, 0x11111111, 0, 0, 0x1111, 0, 2, 2),
        (b, y, q, 4, 0x10, q, 0xFFFFFFFF, 0, 0, 0, 0, 0, 0, 3),   # the largest mode
        (a, x, p, 0x7FFFFFFF, 0, p, 1, 0x80000000, 0, 0, 0, 0, 0, 4),  # the used count 0
        (a, x, p, 8, 0xFFFFFFFF, p, 0, 0, 0, 0, 0, 0, 0, 5),  # the used count at its top
        (a, x, p, 8, 4, 0, 1, 0x22222222, 0, 0, 0x2222, 0, 6, 6),  # a null buffer field
        (a, x, p, 8, 4, 1, 0, 0, 0, 0, 0, 0, 0, 7),         # a buffer field of 1
        (b, 0, q, 8, 4, q, 1, 0x33333333, 0, 0, 0x3333, 0, 8, 8),  # a null destination
        (b, 0, q, 8, 4, q, 0, 0, 0, 0, 0, 0, 0, 9),         # a null destination, mode 0
        (a, x, q, 8, 0x40, p, 1, 0x44444444, 0x1234, 0x5678, 0x9ABC, 0xDEF0, 0x10, 10),
        (a, y, p, 0, 1, p, 0, 0x55555555, 0, 0, 0x4444, 0, 11, 11),  # the entries apart
    ]
    return [case + (None,) for case in plain] + [
        # the core replaces the used count and the buffer field: both arms read them after
        (a, x, p, 8, 4, p, 0, 0x66666666, 0, 0, 0x6666, 0, 12, 12, (0x24, q)),
        (b, y, q, 8, 4, q, 1, 0x77777777, 0, 0, 0x7777, 0, 13, 13, (0xFFFFFFFF, 0)),
    ]


def random_case(rng, rig):
    return (rng.choice(rig.objects), rng.choice(rig.arrays),
            rng.choice(rig.buffers),
            rng.choice([0, 1, rng.getrandbits(9), 0x7FFFFFFF, 0xFFFFFFFF]),
            rng.choice([0, 1, rng.getrandbits(9), 0x80000000, 0xFFFFFFFF]),
            rng.choice([0, 1, rng.choice(rig.buffers)]),
            rng.choice([0, 1, 2, rng.getrandbits(32)]),
            rng.choice([0, 1, rng.getrandbits(32)]),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(8),
            rng.choice([None, None, (rng.getrandbits(9), rng.choice(rig.buffers))]))


def model(case, answers, mutation=None):
    """What FUN_00423c90 should do, from the disassembly only.  The expected
    values are built from the case and the three hook answers, never from the
    hook log."""
    (number, dst, buffer, entries, used, source, mode, ecx_in, entry_eax,
     entry_ebx, entry_esi, entry_edi, entry_ebp, seed, rewrite) = case
    events = []
    entry_used, entry_source = used, source
    if rewrite is not None:                             # what the core left in the number
        used, source = rewrite
    if mutation != "core_event_dropped":
        address = (number + ENTRIES) & MASK             # LEA EAX,[EDI + 0x158]
        core_ecx = ecx_in                               # ECX passes through
        core_edi = number
        if mutation == "core_eax_is_number":
            address = number
        elif mutation == "core_eax_plus_4":
            address = (address + 4) & MASK
        elif mutation == "core_eax_zero":
            address = 0
        elif mutation == "core_edi_zero":
            core_edi = 0
        elif mutation == "core_ecx_is_zero":
            core_ecx = 0
        elif mutation == "core_ecx_is_number":
            core_ecx = number
        events.append(("core", address, core_edi, core_ecx))
    append = mode != 0                                  # CMP [EBP + 0x10],0 ; JZ
    if mutation == "mode_test_inverted":
        append = not append
    elif mutation == "mode_test_is_arg2":
        append = dst != 0
    count = entry_used if mutation == "count_read_before_core" else used    # +0x15c
    if mutation == "count_from_entries":
        count = entries                                 # bug: +0x158
    elif mutation == "count_is_zero":
        count = 0
    origin = entry_source if mutation == "source_read_before_core" else source   # +0x160
    if mutation == "source_from_count":
        origin = used
    elif mutation == "source_is_zero":
        origin = 0
    target = dst                                        # MOV ECX,[EBP + 0xc]
    if mutation == "target_is_number":
        target = number
    elif mutation == "target_is_zero":
        target = 0
    if mutation == "append_and_source_swapped":
        count, origin = origin, count
    returned = answers["append"] if append else answers["set"]
    if mutation == "append_event_dropped" and append:
        pass                                            # bug: the append is not seen
    elif mutation == "set_event_dropped" and not append:
        pass                                            # bug: the set is not seen
    else:
        events.append(("append" if append else "set", target, count, origin))
    if mutation == "returns_zero":
        returned = 0
    elif mutation == "returns_core_answer":
        returned = answers["core"]                      # bug: the dropped answer
    elif mutation == "returns_count":
        returned = count
    elif mutation == "returns_entry_eax":
        returned = entry_eax
    num = bytearray(object_bytes(entries, used, source, seed))
    if mutation == "number_zeroed":
        num[:] = b"\0" * len(num)
    elif mutation == "writes_past_fields":
        num[OBJECT_BLOCK:OBJECT_BLOCK + 4] = b"\0\0\0\0"
    if dst == 0:
        dst_bytes = None
    elif mutation == "dst_zeroed":
        dst_bytes = b"\0" * (ARRAY_BLOCK + GUARD)
    else:
        dst_bytes = pattern(ARRAY_BLOCK + GUARD, (seed * 3 + 1) & 0x7F)
    buf_bytes = (b"\0" * (ARRAY_BLOCK + GUARD) if mutation == "buffer_zeroed"
                 else pattern(ARRAY_BLOCK + GUARD, (seed * 5 + 2) & 0x7F))
    saved = (entry_esi, entry_ebx, entry_edi)
    if mutation == "esi_not_saved":
        saved = (0, entry_ebx, entry_edi)
    elif mutation == "ebx_not_saved":
        saved = (entry_esi, 0, entry_edi)
    elif mutation == "edi_not_saved":
        saved = (entry_esi, entry_ebx, 0)
    ebp = 0 if mutation == "ebp_not_restored" else entry_ebp
    return {
        "events": tuple(events),
        "returned": returned,
        "esp": SP_INIT - (4 if mutation == "frame_not_popped" else 0),
        "ebp": ebp,
        "saved": saved,
        "number": bytes(num),
        "dst": dst_bytes,
        "buffer": buf_bytes,
    }


MUTATIONS = (
    "core_event_dropped", "core_eax_is_number", "core_eax_plus_4", "core_eax_zero",
    "core_edi_zero", "core_ecx_is_zero", "core_ecx_is_number",
    "mode_test_inverted", "mode_test_is_arg2",
    "count_from_entries", "count_is_zero", "count_read_before_core",
    "source_read_before_core", "source_from_count", "source_is_zero",
    "target_is_number", "target_is_zero", "append_and_source_swapped",
    "append_event_dropped", "set_event_dropped", "returns_zero",
    "returns_core_answer", "returns_count", "returns_entry_eax", "number_zeroed",
    "writes_past_fields", "dst_zeroed", "buffer_zeroed", "esi_not_saved",
    "ebx_not_saved", "edi_not_saved", "ebp_not_restored", "frame_not_popped",
)

OBSERVABLES = ("events", "returned", "esp", "ebp", "saved", "number", "dst",
               "buffer")


def describe(key, got, want):
    if key in ("number", "dst", "buffer"):
        if got is None or want is None:
            return f"got={got!r} want={want!r}"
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
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sbig_bytes_copy_to_core")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
