# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041dec0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python buffer_consume_clamped.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041dec0

`FUN_0041dec0` is the clamped buffer read at `0x41dec0`:

    PUSH EBP; MOV EBP,ESP; MOV EDX,[EBP+0xc]; PUSH ESI; MOV ESI,[EBP+0x10]
    MOV ECX,[ESI+0x10]; MOV EAX,[ESI+0x14]; PUSH EDI; MOV EDI,[EDX]
    SUB EAX,ECX; CMP EDI,EAX; JC keep; MOV EDI,EAX
    keep: MOV EAX,[ESI+0xc]; PUSH EDI; ADD EAX,ECX; MOV ECX,[EBP+0x8]
    PUSH EAX; PUSH ECX; CALL storm_mem_copy_memcpy (FUN_0041d2a0, RET 0xc)
    ADD [ESI+0x10],EDI; MOV EAX,EDI; POP EDI; POP ESI; POP EBP; RET

So with a1 = the caller's destination, a2 = a pointer to the requested count and
a3 = the buffer object (base at +0xc, cursor at +0x10, limit at +0x14), it
copies `min(*a2, limit - cursor)` bytes from `base + cursor` to a1 with
`storm_mem_copy_memcpy`, adds that count to the cursor and returns it.  The
value the callee returns in EAX is dropped: `MOV EAX,EDI` overwrites it.  There
is one branch (`JC keep` on `CMP EDI, EAX`, unsigned), so the count is clamped
whenever it reaches the remaining space.

Every case runs game.exe's own code with `storm_mem_copy_memcpy` hooked; it is
never simulated, so it answers a fresh random value and copies nothing.  The
observables are the copy event (the three words it receives and ESP), the
returned EAX, the ESP after the `ret`, the cursor after the call, the whole
object block (the cursor is the only dword that changes), the requested-count
word and two buffers: the destination (the hooked callee copies nothing) and the
source.  `--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function.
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
BASE_OFF, CURSOR_OFF, LIMIT_OFF = 0xC, 0x10, 0x14      # fields of the object in a3
FUNCS = (0x41DEC0,)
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
        machine.w32(self.count, requested)
        machine.w32(self.object + BASE_OFF, self.source)
        machine.w32(self.object + CURSOR_OFF, cursor)
        machine.w32(self.object + LIMIT_OFF, limit)
        for word in range(OBJ_WORDS):              # sentinel the three fields do not cover
            if word * 4 not in (BASE_OFF, CURSOR_OFF, LIMIT_OFF):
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


def fixed_cases():
    """(entry ECX, entry EDX, requested, cursor, limit).  The function has one
    unsigned test, so both sides of it and the wrap of `limit - cursor` are
    covered: equal counts, one apart, zero requested and a cursor past the
    limit."""
    return [
        (0, 0, 0, 0, 0),                            # both zero: the clamp branch, count 0
        (0, 0, 0, 0, 8),                            # the keep branch with a zero request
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
    return (rng.choice(pool()),
            rng.choice(pool()),
            rng.choice(pool()),
            rng.choice(pool()),
            rng.choice(pool()))


def model(rig, func, case, answer, mutation=None):
    """What the function should do, from the disassembly only.  The expected
    values are built from the inputs and the hook answer, never from the log."""
    _, _, requested, cursor, limit = case
    remaining = (limit - cursor) & 0xFFFFFFFF
    copied = requested
    clamped = requested >= remaining
    if clamped:
        copied = remaining
    if mutation == "clamp_signed":                  # bug: the CMP read as signed
        signed = lambda v: v - 0x100000000 if v >= 0x80000000 else v
        copied = requested if signed(requested) < signed(remaining) else remaining
    elif mutation == "clamp_dropped":               # bug: the count is never limited
        copied = requested
    elif mutation == "clamp_off_by_one":            # bug: the bound is remaining - 1
        copied = min(requested, (remaining - 1) & 0xFFFFFFFF)
    size = copied
    source = (rig.source + cursor) & 0xFFFFFFFF
    dest = rig.dest
    if mutation == "copy_size_is_remaining":
        size = remaining                            # bug: the unclamped remaining
    elif mutation == "copy_src_without_cursor":
        source = rig.source                         # bug: the cursor is not added
    elif mutation == "copy_src_is_dest":
        source = dest                               # bug: the source pointer
    elif mutation == "copy_dst_is_base":
        dest = rig.source                           # bug: writes over the source
    elif mutation == "copy_words_swapped":
        dest, source = source, dest                 # bug: the two pointers exchanged
    cursor_after = (cursor + copied) & 0xFFFFFFFF
    if mutation == "cursor_not_advanced":
        cursor_after = cursor                       # bug: the ADD [ESI+0x10],EDI dropped
    elif mutation == "cursor_is_limit":
        cursor_after = limit                        # bug: the cursor set to the limit
    # The copy call happens on both arms of the clamp, also with a zero count.
    events = ((dest, source, size, HOOK_ESP),)
    if mutation == "copy_skipped_when_zero":
        events = () if size == 0 else events        # bug: a zero count skips the call
    elif mutation == "copy_called_twice":
        events = events * 2                         # bug: the call made twice
    elif mutation == "hook_esp_wrong":
        events = ((dest, source, size, HOOK_ESP + 4),)
    returned = copied
    if mutation == "return_from_callee":
        returned = answer                           # bug: the callee's EAX, which is dropped
    elif mutation == "return_remaining":
        returned = remaining                        # bug: the remaining space
    elif mutation == "return_requested":
        returned = requested                        # bug: the unclamped request
    elif mutation == "return_zero":
        returned = 0
    esp = ESP_AFTER_RET
    if mutation == "callee_cleanup_ignored":
        esp = ESP_AFTER_RET - 12                    # bug: the callee's RET 0xc not counted
    elif mutation == "frame_not_popped":
        esp = FRAME_EBP                             # bug: the three pushes left on the stack
    object_after = [SENTINEL] * OBJ_WORDS
    object_after[BASE_OFF // 4] = rig.source
    object_after[CURSOR_OFF // 4] = cursor_after
    object_after[LIMIT_OFF // 4] = limit
    if mutation == "object_extra_field_written":
        object_after[0] = copied                    # bug: claims a write at +0x0
    elif mutation == "cursor_written_twice":
        object_after[(CURSOR_OFF + 4) // 4] = copied
    count = requested
    if mutation == "count_word_zeroed":
        count = 0                                   # bug: claims the request word is consumed
    dest_ok = not mutation == "dest_written"
    source_ok = not mutation == "source_written"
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
    "copy_size_is_remaining", "copy_src_without_cursor", "copy_src_is_dest",
    "copy_dst_is_base", "copy_words_swapped", "copy_skipped_when_zero",
    "copy_called_twice", "hook_esp_wrong", "return_from_callee",
    "return_remaining", "return_requested", "return_zero",
    "callee_cleanup_ignored", "frame_not_popped", "cursor_not_advanced",
    "cursor_is_limit", "object_extra_field_written", "cursor_written_twice",
    "count_word_zeroed", "dest_written", "source_written",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones for each traced function; return a
    message on the first difference between the run and the model."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    for func in FUNCS:
        cases = fixed_cases()
        while len(cases) < count:
            cases.append(random_case(rng))
        for number, case in enumerate(cases):
            got = rig.run(func, case)
            want = model(rig, func, case, rig.answer, mutation)
            for key in ("events", "returned", "esp", "object", "count", "dest", "source"):
                if got[key] != want[key]:
                    return (f"case {number} FUN_{func:08x} inputs={case!r} {key}: "
                            f"got={got[key]!r} want={want[key]!r}")
            if got["eip"] != emu.RET_MAGIC:
                return f"case {number} FUN_{func:08x} did not return: eip={got['eip']:08x}"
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
    for func in FUNCS:
        print(f"ok: {args.count} cases for FUN_{func:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNCS[0]:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()