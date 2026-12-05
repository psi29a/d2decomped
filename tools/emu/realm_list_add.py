# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004309c0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python realm_list_add.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004309c0

`FUN_004309c0` puts its one stack argument into the first free slot of the realm
list (`0x4309c0..0x430a1a`, 90 bytes, `RET 4`, the callee cleaning its own
argument):

    PUSH EBP ; MOV EBP,ESP
    MOV ECX,[0x00779988]                    ; the realm list
    TEST ECX,ECX ; JNZ scan
      PUSH 0x111f ; CALL 0x00408090         ; assert_caller_address (cdecl)
      PUSH EAX ; PUSH 0x6cc837 ; CALL 0x00408a60   ; the fatal report (cdecl)
      ADD ESP,0xc ; PUSH -0x1 ; CALL 0x00681e09    ; the exit, which does not return
    scan: MOV EDX,[0x0077998c]              ; the realm count
    XOR EAX,EAX ; TEST EDX,EDX ; JLE done   ; signed: a count of 0 or less scans nothing
      CMP dword ptr [ECX + EAX*4],0 ; JZ store
      ADD EAX,0x1 ; CMP EAX,EDX ; JL scan
    done: XOR EAX,EAX ; POP EBP ; RET 0x4
    store: MOV EDX,[EBP + 0x8] ; MOV [ECX + EAX*4],EDX
           MOV EAX,0x1 ; POP EBP ; RET 0x4

So a null `DAT_00779988` reports line 0x111f through `assert_caller_address`
(names.tsv, 4 bytes: it returns its own return address, and the pushed line is
its only argument) and `0x408a60` (the fatal report, which the caller cleans with
`ADD ESP,0xc`) with the string at `0x6cc837` and that answer, then exits -1;
`0x681e09` does not return, so that case ends in the exit hook. Otherwise the
first index below the signed count whose dword is 0 takes the argument and gives
1, and when no such index exists the function gives 0 and stores nothing.
XrefsTo: 1 caller, `d2d_realm_list_load` at 0x4341b1 (2026-12-05).

The three callees are hooked (`machine.hook`, 0, 0 and 0 stack words: the two
reports are cdecl and the frame cleans them). The assert hook answers a fresh
per-case value that becomes the fatal report's second argument, the fatal hook a
fresh per-case value the function drops, and the exit hook raises a private
exception so the case ends where the real one does not return.

The observables of a case are the words the hooks were handed, the realm block
with a guard on each side (every slot, so a store one slot off shows), the two
globals read after the call and before anything is restored, the 0x40-byte stack
region (0x30 bytes of guard below the frame, the caller's words above), and
`EAX`, `ESP`, `EBP`. The fixed cases put the free slot first, last, at each of
the eight positions and absent, with counts 0, 1, the block length, the signed
extremes and a negative count against a free slot (the signed `JLE`'s own
bound), plus a null list, a null argument and a null incoming `EBP`;
`--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4309C0
LIST, COUNT = 0x779988, 0x77998C            # the realm list and its length
ASSERT = 0x408090            # assert_caller_address (cdecl), pops 0
FATAL = 0x408A60             # the fatal report (cdecl), pops 0
EXIT = 0x681E09              # the exit, which does not return, pops 0
LINE = 0x111F                # the line the fatal arm pushes
REPORT = 0x6CC837            # the string the fatal arm pushes
EXIT_CODE = 0xFFFFFFFF       # PUSH -0x1
RET_AFTER_FATAL = 0x22       # the CALL at 0x4309dd returns to FUNC + 0x22
RET_AFTER_EXIT = 0x2C        # the CALL at 0x4309e7 returns to FUNC + 0x2c
M32 = 0xFFFFFFFF
SLOTS = 10                             # dwords of realm block watched
BLOCK = 4 * SLOTS
GUARD = 0x40                           # bytes on each side that nothing may touch
BELOW = 0x30                           # bytes of stack region watched under ESP
FRAME = 0x40                           # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8            # emu.call pushes RET_MAGIC and the one argument
ESP_AFTER_RET = SP_INIT            # RET 0x4 over the frame and the argument
ESP_AT_EXIT = SP_INIT - 20         # where the exit callee is entered
OFF_ARG, OFF_RET, OFF_EBP = 0x2C, 0x28, 0x24
OFF_EXIT_CODE, OFF_EXIT_RET = 0x20, 0x1C
OFF_REPORT, OFF_FATAL_RET = 0x18, 0x14
MASK = 0xFFFFFFFF


class Exited(Exception):
    """The exit callee does not return: the case ends where the real one does."""


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the realm block and the globals."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK + 2 * GUARD)
        self.array = self.block + GUARD
        self.machine.hook(ASSERT, self.on_assert, 0)
        self.machine.hook(FATAL, self.on_fatal, 0)
        self.machine.hook(EXIT, self.on_exit, 0)
        self.calls = None
        self.frame_at_exit = None

    def on_assert(self, e):
        self.calls.append(("assert", e.arg(0)))
        return self.assert_value

    def on_fatal(self, e):
        self.calls.append(("fatal", e.arg(0), e.arg(1)))
        return self.fatal_value

    def on_exit(self, e):
        self.calls.append(("exit", e.arg(0)))
        self.frame_at_exit = bytes(self.machine.read(SP_INIT - BELOW, FRAME))
        self.exit_esp = self.machine.mu.reg_read(UC_X86_REG_ESP)
        raise Exited()

    def run(self, case):
        """(pointer, slots, count, argument, assert_value, fatal_value, ebp_in,
        seed): set the two globals, call FUN_004309c0 and return what it did and
        left behind. The globals are read here, before any case touches them
        again."""
        (pointer, slots, count, argument, assert_value, fatal_value, ebp_in,
         seed) = case
        machine = self.machine
        mu = machine.mu
        self.assert_value, self.fatal_value = assert_value, fatal_value
        self.calls, self.frame_at_exit = [], None
        machine.mu.mem_write(self.block, pattern(BLOCK + 2 * GUARD, seed & 0x7F))
        for index, value in enumerate(slots):
            machine.w32(self.array + 4 * index, value)
        machine.w32(LIST, pointer)
        machine.w32(COUNT, count)
        machine.mu.mem_write(SP_INIT - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        returned = True
        try:
            machine.call(FUNC, argument, regs={"ebp": ebp_in}, limit=CALL_LIMIT)
        except Exited:
            returned = False
        frame = self.frame_at_exit if not returned else bytes(
            machine.read(SP_INIT - BELOW, FRAME))
        return {
            "returned": returned,
            "calls": list(self.calls),
            "image": bytes(machine.read(self.block, BLOCK + 2 * GUARD)),
            "globals": (machine.r32(LIST), machine.r32(COUNT)),
            "frame": frame,
            "eax": None if not returned else mu.reg_read(UC_X86_REG_EAX),
            "esp": self.exit_esp if not returned else mu.reg_read(UC_X86_REG_ESP),
            "ebp": None if not returned else mu.reg_read(UC_X86_REG_EBP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }

FREE_AT = (0, 1, 3, SLOTS - 2, SLOTS - 1, -1)        # -1: no free slot
COUNTS = (0, 1, 2, 3, SLOTS - 1, SLOTS, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
          -1, -2)


def slots_with(free, taken=0x10000):
    """The realm block's dwords: one free slot (0) where the case says, filled
    elsewhere with values that cannot be confused with the argument."""
    return tuple(0 if slot == free else taken + slot for slot in range(SLOTS))


def fixed_cases(rig):
    """(pointer, slots, count, argument, assert_value, fatal_value, ebp_in,
    seed): the free slot at each position, and absent, against each count below,
    so the loop bound is reached from both sides and the signed JLE from both
    sides too; then two free slots at once, a null list, a null argument and a
    null incoming EBP. A count past the block is only paired with a free slot
    inside it, so the real scan cannot leave the watched block."""
    cases = []
    for index, count in enumerate(COUNTS):
        for position, free in enumerate(FREE_AT):
            if count > SLOTS and free < 0:
                continue
            cases.append((rig.array, slots_with(free), count, 0x20000 + index,
                          0x30000 + index, 0x40000 + index, 0x50000 + index,
                          index * 8 + position))
    cases += [
        (rig.array, (0, 0) + slots_with(-1)[2:], 2, 0x20000, 0x30000, 0x40000,
         0x50000, 300),
        (rig.array, (0,) + slots_with(1)[1:SLOTS - 1] + (0, 0), 4, 0x20001,
         0x30001, 0x40001, 0x50001, 301),
        (0, slots_with(-1), 0, 0x20002, 0x30002, 0x40002, 0x50002, 302),
        (rig.array, slots_with(-1), SLOTS, 0, 0x30003, 0x40003, 0x50003, 303),
        (rig.array, (0,) * SLOTS, 1, 0xFFFFFFFF, 0x30004, 0x40004, 0, 304),
        (rig.array, slots_with(3), 1, 0x20005, 0x30005, 0x40005, 0x70000, 305),
        (rig.array, slots_with(-1), 1, 0x20006, 0x30006, 0x40006, 0x70001, 306),
    ]
    return cases


def random_case(rng, rig):
    """Counts inside the watched block, a free slot three times out of four so
    both arms are reached, and a null list now and then."""
    count = rng.choice([0, 1, rng.randint(1, SLOTS), rng.randint(-4, -1),
                        0x7FFFFFFF, 0x80000000, rng.getrandbits(31)])
    free = rng.randrange(SLOTS) if rng.randrange(4) else -1
    if count > SLOTS and free < 0:
        free = rng.randrange(SLOTS)
    slots = tuple(0 if slot == free else rng.getrandbits(31) + 0x10000
                  for slot in range(SLOTS))
    return (rig.array if rng.randrange(8) else 0, slots, count,
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0, rng.getrandbits(32)]), rng.getrandbits(8))


def frame_image(writes, seed):
    """The stack region as the case should leave it: the pre-call pattern, the
    argument and the return address emu.call puts there, then each write."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    data[OFF_RET:OFF_RET + 4] = struct.pack('<I', emu.RET_MAGIC)
    for offset in sorted(writes):
        data[offset:offset + 4] = struct.pack('<I', writes[offset] & MASK)
    return bytes(data)


def block_image(slots, seed, store=None, overrun=False):
    """The realm block with its guards: the slots, one stored dword, and an
    optional write past the end that the guards then show."""
    data = bytearray(pattern(BLOCK + 2 * GUARD, seed & 0x7F))
    for index, value in enumerate(slots):
        data[GUARD + 4 * index:GUARD + 4 * index + 4] = struct.pack('<I', value & MASK)
    if store is not None:
        data[GUARD + store[0]:GUARD + store[0] + 4] = struct.pack('<I', store[1])
    if overrun:
        data[GUARD + BLOCK:GUARD + BLOCK + 4] = struct.pack('<I', 0x2A)
    return bytes(data)


def model(case, mutation=None):
    """What FUN_004309c0 should do, from the disassembly and the case only."""
    (pointer, slots, count, argument, assert_value, fatal_value, ebp_in,
     seed) = case
    if pointer == 0:
        calls = [("assert", LINE), ("fatal", REPORT, assert_value),
                 ("exit", EXIT_CODE)]
        writes = {OFF_ARG: argument, OFF_EBP: ebp_in, OFF_FATAL_RET: FUNC + RET_AFTER_FATAL,
                  OFF_REPORT: REPORT, OFF_EXIT_CODE: EXIT_CODE,
                  OFF_EXIT_RET: FUNC + RET_AFTER_EXIT}
        if mutation == "assert_line_plus_one":
            calls[0] = ("assert", LINE + 1)
        elif mutation == "fatal_report_plus_one":
            calls[1] = ("fatal", REPORT + 1, assert_value)
        elif mutation == "fatal_args_swapped":
            calls[1] = ("fatal", assert_value, REPORT)
        elif mutation == "assert_value_dropped":
            calls[1] = ("fatal", REPORT, 0)
        elif mutation == "exit_code_zero":
            calls[2] = ("exit", 0)
        elif mutation == "exit_not_called":
            del calls[2]
            del writes[OFF_EXIT_CODE], writes[OFF_EXIT_RET]
        elif mutation == "fatal_not_called":
            del calls[1:3]
            writes = {OFF_ARG: argument, OFF_EBP: ebp_in}
        if mutation == "argument_slot_clobbered":
            writes[OFF_ARG] = 0
        returns = mutation == "exit_not_called"    # the exit callee does not return
        return {"returned": returns, "calls": calls,
                "image": block_image(slots, seed), "globals": (0, count & MASK),
                "frame": frame_image(writes, seed),
                "eax": 0 if returns else None,
                "esp": ESP_AFTER_RET if returns else ESP_AT_EXIT,
                "ebp": ebp_in if returns else None}
    signed = count if count < 0x80000000 else count - 0x100000000
    scanning = ((count & MASK) > 0) if mutation == "count_unsigned" else signed > 0
    limit = (count & MASK) if mutation == "count_unsigned" else max(signed, 0)
    span = min(limit, len(slots))
    if mutation == "count_bound_off_by_one":
        span = min(span + 1, len(slots))
    found = None
    if scanning:
        order = (range(span) if mutation != "first_null_is_last"
                 else range(span - 1, -1, -1))
        for index in order:
            if slots[index] == 0:
                found = index
                break
    if mutation == "store_at_index_zero" and scanning:
        found = 0
    eax = 1 if found is not None else 0
    if mutation == "return_zero_when_stored" and found is not None:
        eax = 0
    elif mutation == "return_argument" and found is not None:
        eax = argument
    store = None
    if found is not None:
        offset = 4 * found
        value = argument
        if mutation == "store_offset_wrong":
            offset += 4
        elif mutation == "store_is_argument_plus_one":
            value = (argument + 1) & MASK
        if mutation != "store_not_done":
            store = (offset, value)
    kept = (count - 1) if mutation == "globals_count_decremented" else count
    globals_after = (pointer, kept & MASK)
    ebp = 0 if mutation == "ebp_not_restored" else ebp_in
    esp = ESP_AFTER_RET
    if mutation == "ret_word_not_popped":
        esp = ESP_AFTER_RET - 4
    elif mutation == "extra_word_popped":
        esp = ESP_AFTER_RET + 4
    writes = {OFF_ARG: argument, OFF_EBP: ebp_in}
    if mutation == "argument_slot_clobbered":
        writes[OFF_ARG] = 0
    return {"returned": True, "calls": [], "frame": frame_image(writes, seed),
            "image": block_image(slots, seed, store,
                                 mutation == "array_overrun_store"),
            "globals": globals_after, "eax": eax, "esp": esp, "ebp": ebp}


MUTATIONS = ("assert_line_plus_one", "fatal_report_plus_one",
             "fatal_args_swapped", "assert_value_dropped", "exit_code_zero",
             "exit_not_called", "fatal_not_called", "count_unsigned",
             "count_bound_off_by_one", "first_null_is_last",
             "store_at_index_zero", "store_offset_wrong",
             "store_is_argument_plus_one", "store_not_done",
             "return_zero_when_stored", "return_argument", "ebp_not_restored",
             "ret_word_not_popped", "extra_word_popped",
             "argument_slot_clobbered", "globals_count_decremented",
             "array_overrun_store")

OBSERVABLES = ("returned", "calls", "image", "globals", "frame", "eax", "esp",
               "ebp")


def describe(key, got, want):
    if key in ("image", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"call[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if want["returned"] and got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={got['eip']:08x}")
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} realm_list_add")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
