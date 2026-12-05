# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00423ce0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sbig_bytes_copy_clamped_to.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00423ce0

`FUN_00423ce0` copies the head of a number's byte array into a caller buffer, at
most a requested count of them: four stack dwords, `RET 0x10`
(`0x423ce0..0x423d1f`, 66 bytes). The number keeps its entry count at `+0x158`,
its used count at `+0x15c` and its buffer at `+0x160` (the byte array of
`sbig_bytes_copy_to`, source-frontier.md):

    PUSH EBP ; MOV EBP,ESP ; PUSH ESI ; PUSH EDI ; MOV EDI,[EBP + 0x8]  ; a
    LEA EAX,[EDI + 0x158] ; CALL 0x00423770                            ; the core
    MOV EAX,[EDI + 0x15c] ; MOV ESI,[EBP + 0x10]                       ; used count, the limit
    CMP EAX,ESI ; JNC 0x00423d02 ; MOV ESI,EAX                         ; ESI = min(used, limit)
    MOV EAX,[EDI + 0x160] ; MOV ECX,[EBP + 0xc]                        ; buffer, dst
    PUSH ESI ; PUSH EAX ; PUSH ECX ; CALL 0x0041d2a0                   ; memcpy, RET 0xc
    MOV EAX,[EBP + 0x14] ; TEST EAX,EAX ; JZ 0x00423d1c
    MOV dword ptr [EAX],ESI                                            ; the count out, when not null
    POP EDI ; POP ESI ; POP EBP ; RET 0x10

So the core `FUN_00423770` (the one `sbig_extract_pair` calls, source-sbig-api.md)
runs with `EAX` = a `+0x158` and `EDI` = a, `ECX` passing through from the caller's
`ECX`, and its answer is dropped. Then `storm_mem_copy_memcpy` (`FUN_0041d2a0`)
takes the destination pushed last, the source `+0x160` and the size `ESI` = the
used count `+0x15c` when it is below the third argument, else that argument (the
comparison is unsigned, `JNC`). The fourth argument, when not null, receives that
same `ESI`; `EAX` is reloaded with the pointer at `0x423d13` before the `ret`, so
the function returns the fourth argument and the memcpy's answer is dropped.
XrefsTo: 0 callers (2026-12-05).

Both callees are hooked and answer a fresh random value per case; the memcpy hook
records (dst, src, size) and its answer is dropped. The observables of a case are
the ordered hook events (the core's `EAX`, `EDI` and incoming `ECX`, then the
memcpy's three arguments), the dword written at the fourth argument or the absence
of that write, `EAX`, `ESP`, `EBP`, the saved `ESI`/`EDI`, and the three watched
blocks with their guard bytes: the number, the destination buffer and the source
buffer the `+0x160` field points at all keep their bytes, since the memcpy is
hooked and the function itself stores nothing but the count out. The fixed cases
take both sides of the clamp (used 0, 1, limit 0, 1, used == limit - 1, used ==
limit, used == limit + 1, and both ends 0x7fffffff/0x80000000/0xffffffff), the
buffer field 0, 1 and a real block, a null count out, and non-zero incoming `ECX`
and saved registers. `--mutation-check` plants one defect at a time in the model.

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
FUNC = 0x423CE0
CORE = 0x423770                   # the SBig byte-array core, plain RET
COPY = 0x41D2A0                   # storm_mem_copy_memcpy: memcpy(dst, src, size), RET 0xc
ENTRIES, USED, SOURCE = 0x158, 0x15C, 0x160
OBJECT_BLOCK = 0x170              # up to +0x163, then 0xc bytes of sentinel
BUFFER_BLOCK = 0x40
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

SENTINEL = 0xEFEFBEBE             # what the count-out dword holds before the call


class Rig:
    """One emulator with the two callees hooked; each case refills the number,
    the two buffers and the count-out dword, and re-rolls the two answers."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        machine = self.machine
        self.objects = [machine.alloc(OBJECT_BLOCK + GUARD) for _ in range(2)]
        self.dests = [machine.alloc(BUFFER_BLOCK + GUARD) for _ in range(2)]
        self.sources = [machine.alloc(BUFFER_BLOCK + GUARD) for _ in range(2)]
        self.outs = [machine.alloc(8 + GUARD) for _ in range(2)]
        machine.hook(CORE, self.core, 0)
        machine.hook(COPY, self.copier, 3)

    def core(self, machine):
        mu = machine.mu
        self.events.append(("core", mu.reg_read(UC_X86_REG_EAX),
                            mu.reg_read(UC_X86_REG_EDI),
                            mu.reg_read(UC_X86_REG_ECX)))
        return self.answers["core"]

    def copier(self, machine):
        self.events.append(("copy", machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.answers["copy"]

    def run(self, number, dst, source, entries, used, source_field, limit, ecx_in,
            entry_eax, entry_ebx, entry_esi, entry_edi, entry_ebp, out, seed):
        """Call FUN_00423ce0; return what it did and left behind."""
        machine = self.machine
        mu = machine.mu
        self.events = []
        self.answers = {"core": self.rng.getrandbits(32),
                        "copy": self.rng.getrandbits(32)}
        mu.mem_write(number, object_bytes(entries, used, source_field, seed))
        if dst:                                      # a null destination has no block
            mu.mem_write(dst, pattern(BUFFER_BLOCK + GUARD, (seed * 3 + 1) & 0x7F))
        if source:                                   # a null buffer field has no block
            mu.mem_write(source, pattern(BUFFER_BLOCK + GUARD, (seed * 5 + 2) & 0x7F))
        if out:
            mu.mem_write(out, SENTINEL.to_bytes(4, "little"))
            mu.mem_write(out + 4, pattern(GUARD, (seed * 7 + 3) & 0x7F))
        machine.call(FUNC, number, dst, limit, out, ecx=ecx_in, limit=CALL_LIMIT,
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
            "count_out": (machine.r32(out) if out else None),
            "out_tail": (bytes(machine.read(out + 4, GUARD)) if out else None),
            "number": bytes(machine.read(number, OBJECT_BLOCK + GUARD)),
            "dst": (bytes(machine.read(dst, BUFFER_BLOCK + GUARD)) if dst else None),
            "source": (bytes(machine.read(source, BUFFER_BLOCK + GUARD)) if source else None),
        }


def fixed_cases(rig):
    """(number, dst, source, entries, used, source_field, limit, ecx_in, eax,
    ebx, esi, edi, ebp, out, seed): both sides of the clamp (used 0, 1, limit 0
    and 1, used == limit, used == limit +/- 1, the ends of the unsigned range),
    the buffer field 0, 1 and a real block, a null count out and a null
    destination, and non-zero incoming ECX and saved registers."""
    a, b = rig.objects
    x, y = rig.dests
    p, q = rig.sources
    o, r = rig.outs
    return [
        (a, x, p, 0, 0, p, 1, 0, 0, 0, 0, 0, 0, o, 0),         # used 0 below limit 1
        (a, x, p, 0, 1, p, 1, 0xDEADBEEF, 1, 1, 1, 1, 1, o, 1),  # used == limit == 1
        (b, y, q, 4, 0, q, 0, 0x11111111, 0, 0, 0x1111, 0, 2, r, 2),   # limit 0
        (b, y, q, 4, 0xFFFFFFFF, q, 0xFFFFFFFF, 0, 0, 0, 0, 0, 0, o, 3),  # both at the top
        (a, x, p, 0x7FFFFFFF, 4, p, 5, 0x80000000, 0, 0, 0, 0, 0, r, 4),  # used == limit - 1
        (a, x, p, 8, 5, p, 5, 0, 0, 0, 0, 0, 0, o, 5),         # used == limit
        (a, x, p, 8, 6, p, 5, 0x22222222, 0, 0, 0x2222, 0, 6, r, 6),  # used == limit + 1
        (a, x, p, 8, 0x80000000, p, 0x7FFFFFFF, 0, 0, 0, 0, 0, 0, o, 7),  # the top above 0x7fffffff
        (a, x, p, 8, 0x7FFFFFFF, p, 0x80000000, 0x33333333, 0, 0, 0x3333, 0, 8, r, 8),  # below it
        (a, x, p, 8, 4, 0, 1, 0, 0, 0, 0, 0, 0, o, 9),         # a null buffer field
        (a, x, p, 8, 4, 1, 9, 0, 0, 0, 0x4444, 0, 10, r, 10),  # a buffer field of 1
        (b, 0, q, 8, 4, q, 9, 0x55555555, 0, 0, 0x5555, 0, 11, o, 11),  # a null destination
        (a, x, p, 8, 4, p, 9, 0, 0, 0, 0, 0, 0, 0, 12),        # a null count out
        (a, y, q, 0, 1, q, 0, 0, 0x1234, 0x5678, 0x9ABC, 0xDEF0, 0x10, 0, 13),  # limit 0, null out
    ]


def random_case(rng, rig):
    return (rng.choice(rig.objects), rng.choice(rig.dests + [0]),
            rng.choice(rig.sources),
            rng.choice([0, 1, rng.getrandbits(9), 0x7FFFFFFF, 0xFFFFFFFF]),
            rng.choice([0, 1, rng.getrandbits(9), 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]),
            rng.choice([0, 1, rng.choice(rig.sources)]),
            rng.choice([0, 1, rng.getrandbits(9), 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]),
            rng.choice([0, 1, rng.getrandbits(32)]),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32),
            rng.choice(rig.outs + [0]), rng.getrandbits(8))


def model(case, answers, mutation=None):
    """What FUN_00423ce0 should do, from the disassembly only.  The expected
    values are built from the case and the two hook answers, never from the
    hook log."""
    (number, dst, source, entries, used, source_field, limit, ecx_in, entry_eax,
     entry_ebx, entry_esi, entry_edi, entry_ebp, out, seed) = case
    events = []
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
    count = used if used < limit else limit             # CMP used,limit ; JNC ; MOV ESI,EAX
    if mutation == "clamp_dropped":
        count = used                                    # bug: the limit is not applied
    elif mutation == "clamp_always":
        count = limit                                   # bug: the used count is not read
    elif mutation == "clamp_test_inverted":
        count = limit if used < limit else used          # bug: JNC read as JC
    elif mutation == "clamp_from_entries":
        count = min(entries, limit)                     # bug: +0x158 instead of +0x15c
    elif mutation == "clamp_plus_one":
        count = (min(used, limit) + 1) & MASK
    elif mutation == "clamp_signed":
        signed_used = used - (1 << 32) * (used >> 31)
        signed_limit = limit - (1 << 32) * (limit >> 31)
        count = signed_used if signed_used < signed_limit else signed_limit
        count &= MASK
    origin = source_field                               # +0x160
    if mutation == "copy_src_from_count":
        origin = count
    elif mutation == "copy_src_is_zero":
        origin = 0
    elif mutation == "copy_src_is_limit":
        origin = limit
    target = dst                                        # MOV ECX,[EBP + 0xc]
    if mutation == "copy_dst_from_number":
        target = number
    elif mutation == "copy_dst_is_zero":
        target = 0
    elif mutation == "copy_dst_is_source":
        target = source_field
    if mutation == "copy_size_and_src_swapped":
        count, origin = origin, count
    returned = out                                      # MOV EAX,[EBP + 0x14]
    if mutation != "copy_event_dropped":
        events.append(("copy", target, origin, count))
    stored = count
    if out:
        if mutation == "out_store_used":
            stored = used
        elif mutation == "out_store_limit":
            stored = limit
        elif mutation == "out_store_zero":
            stored = 0
    if mutation == "out_test_inverted":
        stored_here = not out                           # bug: JZ read as JNZ
    elif mutation == "out_test_skipped":
        stored_here = False
    else:
        stored_here = bool(out)
    if mutation == "returns_zero":
        returned = 0
    elif mutation == "returns_core_answer":
        returned = answers["core"]                      # bug: the dropped answer
    elif mutation == "returns_copy_answer":
        returned = answers["copy"]                      # bug: the dropped answer
    elif mutation == "returns_count":
        returned = count
    elif mutation == "returns_entry_eax":
        returned = entry_eax
    num = bytearray(object_bytes(entries, used, source_field, seed))
    if mutation == "number_zeroed":
        num[:] = b"\0" * len(num)
    elif mutation == "writes_past_fields":
        num[OBJECT_BLOCK:OBJECT_BLOCK + 4] = b"\0\0\0\0"
    dst_bytes = None if dst == 0 else (
        b"\0" * (BUFFER_BLOCK + GUARD) if mutation == "dst_zeroed"
        else pattern(BUFFER_BLOCK + GUARD, (seed * 3 + 1) & 0x7F))
    source_bytes = None if source == 0 else (
        b"\0" * (BUFFER_BLOCK + GUARD) if mutation == "source_zeroed"
        else pattern(BUFFER_BLOCK + GUARD, (seed * 5 + 2) & 0x7F))
    if out == 0:
        count_out, out_tail = None, None
    elif not stored_here:
        count_out, out_tail = SENTINEL, pattern(GUARD, (seed * 7 + 3) & 0x7F)
    elif mutation == "out_store_past":
        count_out, out_tail = SENTINEL, stored.to_bytes(4, "little") + pattern(GUARD - 4, (seed * 7 + 3) & 0x7F)
    else:
        count_out, out_tail = stored, pattern(GUARD, (seed * 7 + 3) & 0x7F)
    if mutation == "out_tail_zeroed":
        out_tail = b"\0" * (len(out_tail) if out_tail else 0)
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
        "count_out": count_out,
        "out_tail": out_tail,
        "number": bytes(num),
        "dst": dst_bytes,
        "source": source_bytes,
    }


MUTATIONS = (
    "core_event_dropped", "core_eax_is_number", "core_eax_plus_4", "core_eax_zero",
    "core_edi_zero", "core_ecx_is_zero", "core_ecx_is_number",
    "clamp_dropped", "clamp_always", "clamp_test_inverted", "clamp_from_entries",
    "clamp_plus_one", "clamp_signed",
    "copy_src_from_count", "copy_src_is_zero", "copy_src_is_limit",
    "copy_dst_from_number", "copy_dst_is_zero", "copy_dst_is_source",
    "copy_size_and_src_swapped", "copy_event_dropped",
    "out_test_inverted", "out_test_skipped", "out_store_used", "out_store_limit",
    "out_store_zero", "out_store_past", "out_tail_zeroed",
    "returns_zero", "returns_core_answer", "returns_copy_answer",
    "returns_count", "returns_entry_eax", "number_zeroed", "writes_past_fields",
    "dst_zeroed", "source_zeroed", "esi_not_saved", "ebx_not_saved",
    "edi_not_saved", "ebp_not_restored", "frame_not_popped",
)

OBSERVABLES = ("events", "returned", "esp", "ebp", "saved", "count_out",
               "out_tail", "number", "dst", "source")

BYTES_KEYS = ("out_tail", "number", "dst", "source")


def describe(key, got, want):
    if key in BYTES_KEYS:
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sbig_bytes_copy_clamped_to")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
