# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041e000 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python scomp_explode_work.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041e000

`FUN_0041e000` is the SCOMP.CPP handler at `0x41e000` (119 bytes, 30
instructions):

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x18; PUSH EBX; PUSH ESI; PUSH EDI
    PUSH 0x0; PUSH 0x47b; PUSH 0x6cfeec; PUSH 0x3134
    MOV ESI,EDX; MOV EBX,ECX; CALL FUN_00413020            ; SMemAlloc(0x3134, tag, 0x47b, 0)
    MOV ECX,[EBP+0x8]; MOV EDX,[EBP+0xc]; MOV EDI,EAX
    MOV EAX,[ESI]; MOV [EBP-0x10],EAX                      ; ctx[0x8] = *a2
    LEA EAX,[EBP-0x18]; PUSH EAX; PUSH EDI; MOV [EBP-0x18],EBX
    XOR EBX,EBX; PUSH 0x41df00; PUSH 0x41dec0; MOV [EBP-0x14],EBX
    MOV [EBP-0xc],ECX; MOV [EBP-0x8],EBX; MOV [EBP-0x4],EDX
    CALL FUN_006b01b0; ADD ESP,0x10                        ; explode(read, write, work, &ctx)
    PUSH EBX; PUSH 0x48d; PUSH 0x6cfeec; PUSH EDI; CALL FUN_00412650   ; SMemFree(work, ...)
    MOV ECX,[EBP-0x14]; POP EDI; MOV [ESI],ECX             ; *a2 = ctx[0x4]
    POP ESI; POP EBX; MOV ESP,EBP; POP EBP; RET 0xc

Three stack words come in (`RET 0xc`); only the first two are read, so the third
travels nowhere.  The word `ECX` keeps is the first field of the six-dword
context at `[EBP-0x18]` and the word `EDX` is the pointer whose dword is read
into `ctx[0x8]` and written back from `ctx[0x4]` at the end.  Nothing sets EAX
after the free call, so the function returns what `FUN_00412650` leaves there.

Every case runs game.exe's own code with the three callees hooked and none of
them simulated: `FUN_00413020` (`RET 0x10`, `nstack` 4) answers a random work
pointer, `FUN_006b01b0` (cdecl, the caller adds `0x10`, `nstack` 0) answers a
random value and, like the write callback it runs, stores that value through
`user + 0x4`, and `FUN_00412650` (`RET 0x10`, `nstack` 4) answers a random
value that becomes the returned EAX.  The observables are the three hook events
(EAX, ECX, EDX, ESI, EBX, EDI, ESP and the four stack words each callee
receives), the returned EAX, EIP at the return sentinel, the ESP the frame and
the two `RET 0x10`s leave behind, the three caller words, the six context dwords
after the call, the two count cells and their neighbours, and two sentinels: a
heap buffer and the words above the frame.  `--mutation-check` plants one
defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41E000
ALLOC = 0x413020            # storm_mem_alloc, SMemAlloc(size, file, line, flags), RET 0x10
EXPLODE = 0x6B01B0          # the PKWARE explode, cdecl: the caller adds 0x10
FREE = 0x412650             # SMemFree(ptr, file, line, flags), RET 0x10
READ_CB = 0x41DEC0          # buffer_consume_cursor_0x10
WRITE_CB = 0x41DF00         # buffer_fill_cursor_0x04
TAG = 0x6CFEEC              # ".\SOURCE\SCOMP.CPP"
WORK_SIZE = 0x3134
ALLOC_LINE = 0x47B
FREE_LINE = 0x48D
CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
# emu.call pushes RET_MAGIC plus the three stack words, so it enters at SP_INIT-16.
ENTRY_ESP = SP_INIT - 16
FRAME_EBP = ENTRY_ESP - 4                        # after PUSH EBP; MOV EBP,ESP
SLOT_S1, SLOT_S2, SLOT_S3 = FRAME_EBP + 8, FRAME_EBP + 0xC, FRAME_EBP + 0x10
CTX = FRAME_EBP - 0x18                           # the six-dword context
HOOK_ESP_ALLOC = FRAME_EBP - 0x38                # SUB 0x18 + three pushes + four words
HOOK_ESP_EXPLODE = FRAME_EBP - 0x38              # the alloc's four words are back
HOOK_ESP_FREE = FRAME_EBP - 0x38                 # ADD ESP,0x10 then four pushes
ESP_AFTER_RET = ENTRY_ESP + 4 + 0xC              # POP EBP then RET 0xc
SENTINEL = 0x5A5A5A5A
KEYS = ("alloc", "explode", "free")


class Rig:
    """One emulator with the three callees hooked; each case re-rolls the
    values those hooks answer with."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        machine = self.machine
        machine.hook(ALLOC, self.allocator, 4)    # RET 0x10 at 0x4130ef
        machine.hook(EXPLODE, self.explode, 0)    # cdecl, the caller adds 0x10
        machine.hook(FREE, self.freer, 4)         # RET 0x10 at 0x412700
        self.cells = machine.alloc(32)            # two count cells and their neighbours
        self.buffer = machine.alloc(32)
        self.pattern = bytes((i * 11 + 5) & 0xFF for i in range(32))

    def _event(self, name, machine):
        mu = machine.mu
        registers = [mu.reg_read(reg) for reg in (UC_X86_REG_EAX, UC_X86_REG_ECX,
                                                  UC_X86_REG_EDX, UC_X86_REG_ESI,
                                                  UC_X86_REG_EBX, UC_X86_REG_EDI)]
        self.events.append((name, *registers, mu.reg_read(UC_X86_REG_ESP),
                            tuple(machine.arg(i) for i in range(4))))

    def allocator(self, machine):
        self._event("alloc", machine)
        return self.answers["alloc"]

    def explode(self, machine):
        self._event("explode", machine)
        # The real callee runs the write callback, which advances the cursor
        # field at user + 0x4 (ADD [a3+0x4],EDI at 0x41df96 in FUN_0041df00).
        machine.w32(machine.arg(3) + 4, self.answers["explode"])
        return self.answers["explode"]

    def freer(self, machine):
        self._event("free", machine)
        return self.answers["free"]

    def run(self, case):
        """Call FUN_0041e000; return what it did and left behind."""
        (entry_eax, a1, which, count, s1, s2, s3,
         ebx0, esi0, edi0, fixed_answers) = case
        machine = self.machine
        self.events = []
        drawn = {key: self.rng.getrandbits(32) for key in KEYS}
        if fixed_answers is not None:
            drawn.update(zip(KEYS, fixed_answers, strict=True))
        self.answers = drawn
        cell = self.cells + (4 if which else 0)
        other = self.cells + (0 if which else 4)
        for offset in range(0, 32, 4):
            machine.w32(self.cells + offset, SENTINEL)
        machine.w32(cell, count)
        machine.mu.mem_write(self.buffer, self.pattern)
        for offset in range(0, 0x40, 4):         # the caller's words above the frame
            machine.w32(SP_INIT + offset, SENTINEL)
        for offset in range(0, 0x18, 4):         # the context, before the stores
            machine.w32(CTX + offset, SENTINEL)
        for slot, value in ((SLOT_S1, s1), (SLOT_S2, s2), (SLOT_S3, s3)):
            machine.w32(slot, value)
        machine.call(FUNC, s1, s2, s3, ecx=a1, edx=cell,
                     regs={"eax": entry_eax, "ebx": ebx0, "esi": esi0, "edi": edi0},
                     limit=CALL_LIMIT)
        return {
            "events": tuple(self.events),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "regs": tuple(machine.mu.reg_read(reg) for reg in
                          (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI)),
            "slots": tuple(machine.r32(slot) for slot in (SLOT_S1, SLOT_S2, SLOT_S3)),
            "ctx": tuple(machine.r32(CTX + offset) for offset in range(0, 0x18, 4)),
            "count": machine.r32(cell),
            "other": machine.r32(other),
            "neighbours": tuple(machine.r32(self.cells + offset)
                                for offset in range(8, 32, 4)),
            "buffer": bytes(machine.read(self.buffer, 32)) == self.pattern,
            "above": tuple(machine.r32(SP_INIT + offset) for offset in range(0, 0x40, 4)),
        }


def fixed_cases():
    """(entry EAX, a1, the count cell index, *a2, s1, s2, s3, saved EBX, saved
    ESI, saved EDI, hook answers or None).  The function has no branch, so the
    bounds are on the words that travel: the small and large value of each
    argument and of each callee answer."""
    extremes = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    big = (0xFFFFFFFF,) * 10
    cases = [
        (*([0] * 10), (0, 0, 0)),                     # every word zero
        (*([0] * 10), (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF)),
        (*big, (1, 1, 1)),
        (0x80000000, 0x80000000, 0, 0, 1, 0, 1, 1, 0, 1, (0, 0x80000000, 1)),
        (0x12345678, 0x9ABCDEF0, 1, 0x2468ACE0, 0x11111111, 0x22222222, 0x33333333,
         0x44444444, 0x55555555, 0x66666666, None),
        (*([SENTINEL] * 10), (SENTINEL, SENTINEL, SENTINEL)),
        (0, 0, 1, 0x7FFFFFFF, 0, 0, 0, 0, 0, 0, (0x7FFFFFFF, 0x7FFFFFFF, 0)),
        (*([0] * 10), None),                          # random answers
        # the write-back changes nothing: ctx[0x4] comes back as it went in
        (0, 0, 1, 0x1000, 0, 0, 0, 0, 0, 0, (0, 0x1000, 0)),
    ]
    for position in range(10):                         # one extreme word at a time
        for value in extremes:
            case = [0] * 10 + [None]
            case[position] = value & 1 if position == 2 else value
            cases.append(tuple(case))
    for answer in extremes:                            # the work pointer
        cases.append((*([0] * 10), (answer, 0x2468ACE0, answer)))
    return cases


def random_case(rng):
    words = [0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]
    def pick():
        return rng.choice(words + [rng.getrandbits(32)])
    return (pick(), pick(), rng.getrandbits(32) & 1, pick(), pick(), pick(), pick(),
            pick(), pick(), pick(), tuple(pick() for _ in range(3)))


def model(case, answers, cells, mutation=None):
    """What FUN_0041e000 should do, from the disassembly only.  The expected
    values are built from the inputs and the hook answers, never from the log."""
    (entry_eax, a1, which, count, s1, s2, s3,
     ebx0, esi0, edi0, _) = case
    cell = cells + (4 if which else 0)
    work = answers["alloc"]
    written = answers["explode"]          # the callee advances the cursor at user + 0x4
    freed = answers["free"]
    alloc_args = (WORK_SIZE, TAG, ALLOC_LINE, 0)
    explode_args = (READ_CB, WRITE_CB, work, CTX)
    free_args = (work, TAG, FREE_LINE, 0)
    ctx_before = (a1, 0, count, s1, 0, s2)
    if mutation == "alloc_line_free":
        alloc_args = (WORK_SIZE, TAG, FREE_LINE, 0)     # decoy: the free's line
    elif mutation == "alloc_size_implode":
        alloc_args = (0x400, TAG, ALLOC_LINE, 0)        # decoy: the implode's size
    elif mutation == "alloc_file_other":
        alloc_args = (WORK_SIZE, 0x708434, ALLOC_LINE, 0)
    elif mutation == "alloc_flags_one":
        alloc_args = (WORK_SIZE, TAG, ALLOC_LINE, 1)
    elif mutation == "alloc_args_reversed":
        alloc_args = tuple(reversed(alloc_args))        # decoy: the PUSH order
    if mutation == "explode_cb_swapped":
        explode_args = (WRITE_CB, READ_CB, work, CTX)   # decoy: the two callbacks
    elif mutation == "explode_work_is_ctx":
        explode_args = (READ_CB, WRITE_CB, CTX, CTX)    # wrong pointer
    elif mutation == "explode_user_is_work":
        explode_args = (READ_CB, WRITE_CB, work, work)
    elif mutation == "explode_user_zero":
        explode_args = (READ_CB, WRITE_CB, work, 0)
    if mutation == "explode_ctx_first_zero":
        ctx_before = (0, *ctx_before[1:])               # a1 not stored
    elif mutation == "explode_ctx_count_from_s1":
        ctx_before = (a1, 0, s1, s1, 0, s2)             # the wrong word for ctx[0x8]
    elif mutation == "explode_ctx_third_from_ecx":
        ctx_before = (a1, 0, count, a1, 0, s2)
    elif mutation == "explode_ctx_fifth_not_zero":
        ctx_before = (a1, 0, count, s1, a1, s2)         # the zero store dropped
    elif mutation == "explode_ctx_last_zero":
        ctx_before = (a1, 0, count, s1, 0, 0)           # s2 not stored
    if mutation == "free_ptr_is_ctx":
        free_args = (CTX, TAG, FREE_LINE, 0)            # wrong pointer
    elif mutation == "free_line_alloc":
        free_args = (work, TAG, ALLOC_LINE, 0)          # decoy: the alloc's line
    elif mutation == "free_flags_one":
        free_args = (work, TAG, FREE_LINE, 1)
    elif mutation == "free_args_reversed":
        free_args = tuple(reversed(free_args))
    # nothing writes EDI before the alloc call, so it still carries the incoming one
    alloc_event = ("alloc", entry_eax, a1, cell, cell, a1, edi0, HOOK_ESP_ALLOC, alloc_args)
    explode_event = ("explode", CTX, s1, s2, cell, 0, work, HOOK_ESP_EXPLODE, explode_args)
    free_event = ("free", written, s1, s2, cell, 0, work, HOOK_ESP_FREE, free_args)
    events = (alloc_event, explode_event, free_event)
    if mutation == "alloc_reg_swap":
        alloc_event = ("alloc", entry_eax, cell, a1, a1, cell, edi0, HOOK_ESP_ALLOC, alloc_args)
        events = (alloc_event, explode_event, free_event)
    elif mutation == "free_eax_zero":
        free_event = ("free", 0, s1, s2, cell, 0, work, HOOK_ESP_FREE, free_args)
        events = (alloc_event, explode_event, free_event)
    elif mutation == "explode_esp_high":
        explode_event = ("explode", CTX, s1, s2, cell, 0, work, HOOK_ESP_EXPLODE + 4, explode_args)
        events = (alloc_event, explode_event, free_event)
    elif mutation == "calls_swapped":
        events = (explode_event, alloc_event, free_event)
    returned = freed
    if mutation == "returned_from_alloc":
        returned = work           # bug: the work pointer instead of the free's EAX
    elif mutation == "returned_zero":
        returned = 0              # bug: EAX cleared before the ret
    ctx_after = (ctx_before[0], written, *ctx_before[2:])
    if mutation == "ctx_cleared":
        ctx_after = (0,) * 6      # bug: the frame wiped before the ret
    final_count = written
    if mutation == "count_stale":
        final_count = count       # bug: the write-back from ctx[0x4] dropped
    elif mutation == "count_zero":
        final_count = 0
    elif mutation == "count_from_s2":
        final_count = s2          # bug: the second stack word
    esp = ESP_AFTER_RET
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP           # bug: the POP EBP dropped
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4       # bug: the RET 0xc argument cleanup ignored
    elif mutation == "ret_extra_cleanup":
        esp = ESP_AFTER_RET + 0x10    # bug: the explode's ADD ESP counted again
    slots = (s1, s2, s3)
    if mutation == "slot_s3_cleared":
        slots = (s1, s2, 0)       # bug: the unread third word written
    other = SENTINEL
    if mutation == "other_cell_written":
        other = written           # bug: the write goes to the other cell
    neighbours = (SENTINEL,) * 6
    if mutation == "neighbour_written":
        neighbours = (written,) + (SENTINEL,) * 5
    buffer = True
    if mutation == "heap_written":
        buffer = False            # bug: the work buffer is touched by the caller
    above = (SENTINEL,) * 16
    if mutation == "above_frame_written":
        above = (SENTINEL,) * 15 + (0,)
    regs = (ebx0, esi0, edi0)
    if mutation == "saved_ebx_not_restored":
        regs = (0, esi0, edi0)    # bug: the PUSH EBX / POP EBX pair
    return {
        "events": events,
        "returned": returned,
        "esp": esp,
        "regs": regs,
        "slots": slots,
        "ctx": ctx_after,
        "count": final_count,
        "other": other,
        "neighbours": neighbours,
        "buffer": buffer,
        "above": above,
    }


MUTATIONS = (
    "alloc_line_free", "alloc_size_implode", "alloc_file_other", "alloc_flags_one",
    "alloc_args_reversed", "alloc_reg_swap", "explode_cb_swapped", "explode_work_is_ctx",
    "explode_user_is_work", "explode_user_zero", "explode_esp_high", "calls_swapped",
    "explode_ctx_first_zero", "explode_ctx_count_from_s1", "explode_ctx_third_from_ecx",
    "explode_ctx_fifth_not_zero", "explode_ctx_last_zero", "free_ptr_is_ctx",
    "free_line_alloc", "free_flags_one", "free_args_reversed", "free_eax_zero",
    "returned_from_alloc", "returned_zero", "ctx_cleared", "count_stale", "count_zero",
    "count_from_s2", "frame_not_popped", "ret_no_cleanup", "ret_extra_cleanup",
    "slot_s3_cleared", "other_cell_written", "neighbour_written", "heap_written",
    "above_frame_written", "saved_ebx_not_restored",
)

def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.answers, rig.cells, mutation)
        for key in ("events", "returned", "esp", "regs", "slots", "ctx", "count",
                    "other", "neighbours", "buffer", "above"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()