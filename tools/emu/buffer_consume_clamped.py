# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041dec0 and FUN_0041df00 on game.exe 1.14d, against models written from
their disassembly.

Run: cd tools/emu && .venv/bin/python buffer_consume_clamped.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041dec0 FUN_0041df00

`FUN_0041dec0` is the clamped buffer read at `0x41dec0` and `FUN_0041df00` the
matching clamped buffer fill at `0x41df00`.  Both have one branch and the same
shape; they differ in the object offsets they read and in the direction of the
copy.  With a1, a2 = a pointer to the requested count and a3 = the buffer
object:

    FUN_0041dec0 (base +0xc, cursor +0x10, limit +0x14)
        PUSH EBP; MOV EBP,ESP; MOV EDX,[EBP+0xc]; PUSH ESI; MOV ESI,[EBP+0x10]
        MOV ECX,[ESI+0x10]; MOV EAX,[ESI+0x14]; PUSH EDI; MOV EDI,[EDX]
        SUB EAX,ECX; CMP EDI,EAX; JC keep; MOV EDI,EAX
        keep: MOV EAX,[ESI+0xc]; PUSH EDI; ADD EAX,ECX; MOV ECX,[EBP+0x8]
        PUSH EAX; PUSH ECX; CALL storm_mem_copy_memcpy     ; words: a1, base+cursor, EDI
        ADD [ESI+0x10],EDI; MOV EAX,EDI; POP EDI; POP ESI; POP EBP; RET

    FUN_0041df00 (base +0x0, cursor +0x4, limit +0x8)
        PUSH EBP; MOV EBP,ESP; MOV EDX,[EBP+0xc]; PUSH ESI; MOV ESI,[EBP+0x10]
        MOV ECX,[ESI+0x4]; MOV EAX,[ESI+0x8]; PUSH EDI; MOV EDI,[EDX]
        SUB EAX,ECX; CMP EDI,EAX; JC keep; MOV EDI,EAX
        keep: MOV EAX,[EBP+0x8]; MOV EDX,[ESI]; PUSH EDI; PUSH EAX
        ADD EDX,ECX; PUSH EDX; CALL storm_mem_copy_memcpy  ; words: base+cursor, a1, EDI
        ADD [ESI+0x4],EDI; POP EDI; POP ESI; POP EBP; RET

So `copied = min(*a2, limit - cursor)` (u32 wrap), `storm_mem_copy_memcpy`
`FUN_0041d2a0` (`RET 0xc`) moves that many bytes between a1 and `base + cursor`
— out of the buffer for `FUN_0041dec0`, into it for `FUN_0041df00` — the cursor
advances by `copied`, and the function returns `copied` in EAX.  The value the
callee returns in EAX: `FUN_0041dec0` drops it with `MOV EAX,EDI`, while
`FUN_0041df00` has no move after the call, so the value it returns is the one
`storm_mem_copy_memcpy` leaves in EAX.

Every case runs game.exe's own code with `storm_mem_copy_memcpy` hooked; it is
never simulated, so it answers a fresh random value and copies nothing.  The
observables are the copy event (the three words it receives and ESP), the
returned EAX, the ESP after the `ret`, the whole object block (only the cursor
dword changes), the requested-count word and two buffers: the caller's and the
internal one.  `--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of these functions.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
COPY = 0x41D2A0                # storm_mem_copy_memcpy: memcpy(dst, src, size), RET 0xc
# The traced functions: address, object offsets (base, cursor, limit), the order
# of the three words handed to the copy, and where the returned EAX comes from.
CALLER_WORDS, BUFFER_WORD, SIZE_WORD = "caller", "buffer", "size"
FUNCS = (
    (0x41DEC0, 0xC, 0x10, 0x14, (CALLER_WORDS, BUFFER_WORD, SIZE_WORD), "copied"),
    (0x41DF00, 0x0, 0x4, 0x8, (BUFFER_WORD, CALLER_WORDS, SIZE_WORD), "callee"),
)
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
# emu.call pushes RET_MAGIC plus the three stack words a1..a3.
ENTRY_ESP = SP_INIT - 16
FRAME_EBP = ENTRY_ESP - 4                         # after PUSH EBP; MOV EBP,ESP
HOOK_ESP = ENTRY_ESP - 28                         # three frame pushes, three words, the call
ESP_AFTER_RET = ENTRY_ESP + 4                     # POP x3 then RET (the callee cleaned 0xc)
OBJ_WORDS = 8                                     # the object block is 0x20 bytes
BUF_SIZE = 64
SENTINEL = 0x5A5A5A5A


class Rig:
    """One emulator with storm_mem_copy_memcpy hooked; each case re-rolls the
    value the hook answers with."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answer = 0
        self.machine.hook(COPY, self.copier, 3)   # RET 0xc at 0x41d2b8
        self.source = self.machine.alloc(BUF_SIZE)
        self.dest = self.machine.alloc(BUF_SIZE)
        self.pattern = bytes((i * 7 + 3) & 0xFF for i in range(BUF_SIZE))
        self.machine.mu.mem_write(self.source, self.pattern)
        self.machine.mu.mem_write(self.dest, self.pattern)
        self.object = self.machine.alloc(OBJ_WORDS * 4)
        self.count = self.machine.alloc(4)

    def copier(self, machine):
        self.events.append((machine.arg(0), machine.arg(1), machine.arg(2),
                            machine.mu.reg_read(UC_X86_REG_ESP)))
        return self.answer

    def run(self, func, case):
        """Call one of the traced functions; return what it did and left behind."""
        machine = self.machine
        entry_ecx, entry_edx, requested, cursor, limit = case
        self.events = []
        self.answer = self.rng.getrandbits(32)
        base_off, cursor_off, limit_off, _, _ = fields(func)
        machine.w32(self.count, requested)
        machine.w32(self.object + base_off, self.source)
        machine.w32(self.object + cursor_off, cursor)
        machine.w32(self.object + limit_off, limit)
        for word in range(OBJ_WORDS):              # sentinel the three fields do not cover
            if word * 4 not in (base_off, cursor_off, limit_off):
                machine.w32(self.object + word * 4, SENTINEL)
        machine.call(func, self.dest, self.count, self.object,
                     ecx=entry_ecx, edx=entry_edx, limit=CALL_LIMIT)
        return {
            "events": tuple(self.events),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "object": tuple(machine.r32(self.object + w * 4) for w in range(OBJ_WORDS)),
            "count": machine.r32(self.count),
            "dest": bytes(machine.read(self.dest, BUF_SIZE)) == self.pattern,
            "source": bytes(machine.read(self.source, BUF_SIZE)) == self.pattern,
        }


def fields(func):
    """(base, cursor, limit, word order, returned value) of one traced function."""
    for spec in FUNCS:
        if spec[0] == func:
            return spec[1:]
    raise KeyError(f"FUN_{func:08x} is not traced here")


def fixed_cases():
    """(entry ECX, entry EDX, requested, cursor, limit).  Both functions have the
    same one unsigned test, so both sides of it and the wrap of
    `limit - cursor` are covered: equal counts, one apart, a zero request and a
    cursor past the limit."""
    return [
        (0, 0, 0, 0, 0),                            # both zero: the clamp arm, count 0
        (0, 0, 0, 0, 8),                            # the keep arm with a zero request
        (0, 0, 1, 0, 1),                            # requested == remaining: clamp
        (0, 0, 1, 0, 0),                            # requested > remaining == 0: clamp to 0
        (0, 0, 8, 0, 9),                            # requested < remaining: keep
        (0, 0, 9, 0, 9),                            # requested == remaining: clamp
        (0, 0, 0xFFFFFFFF, 0, 0xFFFFFFFF),          # the largest word on both sides
        (0, 0, 0x80000000, 0x80000000, 0),          # remaining wraps to 0x80000000
        (0, 0, 1, 0xFFFFFFFF, 0),                   # remaining == 1, cursor wraps to 0
        (0, 0, 0xFFFFFFFF, 0xFFFFFFFF, 0),          # requested huge, remaining 1
        (0, 0, 0x100, 0x10, 0x4),                   # cursor past the limit: remaining 0xfffffff4
        (0x12345678, 0x9ABCDEF0, 3, 1, 64),         # the entry ECX/EDX are not read
        (SENTINEL, SENTINEL, 0x7FFFFFFF, 0, 0x7FFFFFFF),
    ]


def random_case(rng):
    words = (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    pool = lambda: words + (rng.getrandbits(32),)
    return (rng.choice(pool()), rng.choice(pool()), rng.choice(pool()),
            rng.choice(pool()), rng.choice(pool()))


def model(rig, func, case, answer, mutation=None):
    """What the function should do, from the disassembly only.  The expected
    values are built from the inputs and the hook answer, never from the log."""
    base_off, cursor_off, limit_off, order, returned_kind = fields(func)
    _, _, requested, cursor, limit = case
    remaining = (limit - cursor) & 0xFFFFFFFF
    copied = requested if requested < remaining else remaining
    if mutation == "clamp_signed":                  # bug: the CMP read as signed
        signed = lambda v: v - 0x100000000 if v >= 0x80000000 else v
        copied = requested if signed(requested) < signed(remaining) else remaining
    elif mutation == "clamp_dropped":               # bug: the count is never limited
        copied = requested
    elif mutation == "clamp_off_by_one":            # bug: the bound is remaining - 1
        copied = min(requested, (remaining - 1) & 0xFFFFFFFF)
    buffer = (rig.source + cursor) & 0xFFFFFFFF
    words = {"caller": rig.dest, "buffer": buffer, "size": copied}
    if mutation == "copy_size_is_remaining":
        words["size"] = remaining                   # bug: the unclamped remaining
    if mutation == "copy_buffer_without_cursor":
        words["buffer"] = rig.source                # bug: the cursor is not added
    elif mutation == "copy_buffer_is_caller":
        words["buffer"] = rig.dest                  # bug: the object's own buffer
    elif mutation == "copy_caller_is_buffer":
        words["caller"] = buffer                    # bug: the caller word points inside
    received = [words[kind] for kind in order]
    if mutation == "copy_words_swapped":
        received[0], received[1] = received[1], received[0]   # bug: the two pointers exchanged
    events = (tuple(received + [HOOK_ESP]),)
    if mutation == "copy_skipped_when_zero":
        events = () if copied == 0 else events      # bug: a zero count skips the call
    elif mutation == "copy_called_twice":
        events = events * 2                         # bug: the call made twice
    elif mutation == "hook_esp_wrong":
        events = (tuple(received + [HOOK_ESP + 4]),)
    cursor_after = (cursor + copied) & 0xFFFFFFFF
    if mutation == "cursor_not_advanced":
        cursor_after = cursor                       # bug: the ADD [cursor],EDI dropped
    elif mutation == "cursor_is_limit":
        cursor_after = limit                        # bug: the cursor set to the limit
    if returned_kind == "copied":                   # FUN_0041dec0: MOV EAX,EDI
        returned = copied
        if mutation == "return_from_callee":
            returned = answer                       # bug: the callee's EAX, which is dropped
        elif mutation == "return_remaining":
            returned = remaining                    # bug: the remaining space
        elif mutation == "return_requested":
            returned = requested                    # bug: the unclamped request
        elif mutation == "return_zero":
            returned = 0
    else:                                           # FUN_0041df00: EAX is the callee's result
        returned = answer                           # no MOV EAX follows the call
        if mutation == "return_copied":
            returned = copied                       # bug: assumes the twin's MOV EAX,EDI
        elif mutation == "return_zero":
            returned = 0
    esp = ESP_AFTER_RET
    if mutation == "callee_cleanup_ignored":
        esp = ESP_AFTER_RET - 12                    # bug: the callee's RET 0xc not counted
    elif mutation == "frame_not_popped":
        esp = FRAME_EBP                             # bug: the three pushes left on the stack
    spare = next(w for w in range(OBJ_WORDS) if w * 4 not in (base_off, cursor_off, limit_off))
    object_after = [SENTINEL] * OBJ_WORDS
    object_after[base_off // 4] = rig.source
    object_after[cursor_off // 4] = cursor_after
    object_after[limit_off // 4] = limit
    if mutation == "object_extra_field_written":
        object_after[spare] = copied                # bug: claims a write in a spare word
    elif mutation == "cursor_written_twice":
        object_after[(cursor_off + 4) // 4] = copied
    count = requested
    if mutation == "count_word_zeroed":
        count = 0                                   # bug: claims the request word is consumed
    dest_ok = not mutation == "caller_written"
    source_ok = not mutation == "buffer_written"
    return {
        "events": events,
        "returned": returned,
        "esp": esp,
        "object": tuple(object_after),
        "count": count,
        "dest": dest_ok,
        "source": source_ok,
    }


MUTATIONS = (
    "clamp_signed", "clamp_dropped", "clamp_off_by_one",
    "copy_size_is_remaining", "copy_buffer_without_cursor", "copy_buffer_is_caller",
    "copy_caller_is_buffer", "copy_words_swapped", "copy_skipped_when_zero",
    "copy_called_twice", "hook_esp_wrong", "return_from_callee", "return_remaining",
    "return_requested", "return_zero", "return_copied", "callee_cleanup_ignored",
    "frame_not_popped", "cursor_not_advanced", "cursor_is_limit",
    "object_extra_field_written", "cursor_written_twice", "count_word_zeroed",
    "caller_written", "buffer_written",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones for each traced function; return a
    (label, message) pair on the first difference, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    for func, _, _, _, _, _ in FUNCS:
        label = f"FUN_{func:08x}" + (f".{mutation}" if mutation else "")
        cases = fixed_cases()
        while len(cases) < count:
            cases.append(random_case(rng))
        rig.cases_run = len(cases)                      # what the ok line reports
        for number, case in enumerate(cases):
            got = rig.run(func, case)
            want = model(rig, func, case, rig.answer, mutation)
            for key in ("events", "returned", "esp", "object", "count", "dest", "source"):
                if got[key] != want[key]:
                    return (label, f"case {number} FUN_{func:08x} inputs={case!r} {key}: "
                                   f"got={got[key]!r} want={want[key]!r}")
            if got["eip"] != emu.RET_MAGIC:
                return (label, f"case {number} FUN_{func:08x} did not return: eip={got['eip']:08x}")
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
    for func, _, _, _, _, _ in FUNCS:
        print(f"ok: {rig.cases_run} cases for FUN_{func:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {caught[0]}: {caught[1][:140]}")


if __name__ == "__main__":
    main()