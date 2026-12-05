# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_0043e130 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python control_slots_release.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043e130

`FUN_0043e130` (`0x43e130..0x43e171`, 65 bytes, 17 instructions) has no frame of
its own and takes no argument; it releases three global control slots with
`FUN_004f95c0`:

    PUSH ESI
    MOV ESI,0x77b050
    0x43e136: CMP dword ptr [ESI],0x0        ; the handle in the slot
              JZ 0x43e147
              PUSH ESI                       ; the slot's address, not its handle
              CALL 0x004f95c0                ; control destroy, RET 0x4
              MOV dword ptr [ESI],0x0        ; the slot cleared by the caller
    0x43e147: ADD ESI,0x4
              CMP ESI,0x77b054
              JLE 0x43e136                   ; the slots 0x77b050 and 0x77b054
    0x43e152: CMP dword ptr [0x0077bc40],0x0
              POP ESI
              JZ 0x43e170
              PUSH 0x77bc40
              CALL 0x004f95c0
              MOV dword ptr [0x0077bc40],0x0
    0x43e170: RET

So the loop runs over the two adjacent dwords `DAT_0077b050` and
`DAT_0077b054` (the test reads the slot, and the `JLE` runs while `ESI` is
`0x77b054`), each handle passed by its address; a zero slot is passed to nothing
and keeps its 0. `DAT_0077bc40` then gets the same treatment on its own. The
function stores 0 in a slot it released, returns nothing and restores `ESI`.

`FUN_004f95c0` takes one stack word (the slot's address) and pops it (`RET 0x4`,
read at `0x4f95cf`), so its hook is entered with 1 stack word and answers a fresh
per-case value. The observables of a case are the hook events (the slot address,
the handle it held, the ESP and the return address of the call site), the two
watched global regions with the slots inside them (their bytes outside the slots
keep a pattern that has no zero byte), the three slot dwords after the call,
`EAX` (the answer of the last release, 0 when no slot was released), `EBX`,
`ECX`, `EDX`, `ESI`, `EBP`, `ESP`, `EIP == emu.RET_MAGIC` and the 0x50-byte stack
region holding the `RET_MAGIC` `emu.call` put there, the saved `ESI` and, for the
two loop slots, the last slot's address and the return address of the loop's
`CALL`; the third release runs after `POP ESI`, so its pushed address lands on the
saved `ESI` word and its return address one word below. The
fixed cases enumerate the 27 combinations of 0, 1 and 0x80000000 over the three
slots plus the two remaining boundaries (0x7fffffff, 0xffffffff) in each slot;
`--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43E130
DESTROY = 0x4F95C0             # control destroy: RET 0x4 at 0x4f95cf
DESTROY_STACK = 1
SLOT_A, SLOT_B = 0x77B050, 0x77B054     # the two slots of the loop
SLOT_C = 0x77BC40                        # the slot after the loop
SLOT_THIRD = 0x77BC44                    # a sibling address for a mutant
SITE_LOOP, SITE_THIRD = 0x43E141, 0x43E166    # past their CALL
REGION_A, REGION_B = 0x77B040, 0x77BC30      # watched regions holding the slots
REGION_SIZE = 0x30
REGION_B_SIZE = 0x20
OFFSET_A, OFFSET_B, OFFSET_C = SLOT_A - REGION_A, SLOT_B - REGION_A, SLOT_C - REGION_B
BELOW = 0x40                           # bytes of stack region watched under ESP
FRAME = 0x50                           # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4                # emu.call pushes RET_MAGIC and no argument
ESP_AFTER_RET = SP_INIT                # the plain RET over the return word pops it
OFF_RET = BELOW                        # RET_MAGIC
OFF_SAVED, OFF_SLOT = BELOW - 4, BELOW - 8       # PUSH ESI, the slot address pushed
OFF_CALL = BELOW - 12                  # the return address the CALL left
HOOK_LOOP, HOOK_THIRD = -12, -8        # where the two CALL sites enter the hook
MASK = 0xFFFFFFFF
VALUES = (0, 1, 0x80000000, 0x7FFFFFFF, MASK)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))

class Rig:
    """One emulator; each case refills the two regions, the stack region and the
    answers the destroy hook gives."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(DESTROY, self.on_destroy, DESTROY_STACK)
        self.events = None
        self.answers = None

    def on_destroy(self, machine):
        slot = machine.arg(0)
        handle = machine.r32(slot)
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        self.events.append((slot, handle, esp - ENTRY_ESP,
                            machine.r32(esp)))
        index = len(self.events) - 1
        return self.answers[min(index, len(self.answers) - 1)]

    def run(self, case):
        """(a, b, c, answers, ecx, edx, esi, ebp, seed): set the three slots and
        the sentinels, call FUN_0043e130 and return what it did and left behind."""
        (a, b, c, answers, ecx_in, edx_in, esi_in, ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.answers = [], answers
        machine.mu.mem_write(REGION_A, pattern(REGION_SIZE, seed & 0x7F))
        machine.mu.mem_write(REGION_B, pattern(REGION_B_SIZE, (seed + 1) & 0x7F))
        for address, value in ((SLOT_A, a), (SLOT_B, b), (SLOT_C, c)):
            machine.w32(address, value)
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 2) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"esi": esi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "region_a": bytes(machine.read(REGION_A, REGION_SIZE)),
            "region_b": bytes(machine.read(REGION_B, REGION_B_SIZE)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "slots": tuple(machine.r32(address)
                           for address in (SLOT_A, SLOT_B, SLOT_C)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def region_image(size, seed, entries):
    """A watched region as the call should leave it: the pattern with each slot
    dword set to the value the case left there, 0 for a slot it released."""
    data = bytearray(pattern(size, seed & 0x7F))
    for offset, value in entries:
        data[offset:offset + 4] = struct.pack('<I', value & MASK)
    return bytes(data)


def stack_writes(calls, esi_in):
    """(offset, value) pairs the call leaves in the stack region: the loop slots
    are pushed under the saved ESI, the third one after POP ESI has taken it back
    and overwrites that word."""
    writes = [(OFF_RET, emu.RET_MAGIC), (OFF_SAVED, esi_in)]
    loop_calls = [call for call in calls if call[2] == SITE_LOOP]
    if loop_calls:
        writes += [(OFF_SLOT, loop_calls[-1][0]), (OFF_CALL, SITE_LOOP)]
    if any(call[2] == SITE_THIRD for call in calls):
        writes += [(OFF_SAVED, SLOT_C), (OFF_SLOT, SITE_THIRD)]
    return writes


def frame_image(calls, esi_in, seed, drop=()):
    """The stack region as the call should leave it: the pre-call pattern with
    each word the call writes."""
    data = bytearray(pattern(FRAME, (seed + 2) & 0x7F))
    for offset, value in stack_writes(calls, esi_in):
        if offset not in drop:
            data[offset:offset + 4] = struct.pack('<I', value & MASK)
    return bytes(data)


def poke(image, offset):
    """The image with one zero byte written where the mutant claims a write."""
    data = bytearray(image)
    data[offset] = 0
    return bytes(data)


TRIPLES = [(a, b, c) for a in VALUES[:3] for b in VALUES[:3] for c in VALUES[:3]]
TRIPLES += [(value, 0, 0) for value in VALUES[3:]]
TRIPLES += [(0, value, 0) for value in VALUES[3:]]
TRIPLES += [(0, 0, value) for value in VALUES[3:]]


def fixed_cases():
    """(a, b, c, answers, ecx, edx, esi, ebp, seed): the 27 combinations of 0, 1
    and 0x80000000 over the three slots, then 0x7fffffff and 0xffffffff in one
    slot at a time, so the loop test and the third slot's test each run with a
    zero slot, with a set one and on the signed boundaries."""
    return [(a, b, c, tuple(0x10000000 + index * 16 + step for step in range(3)),
             0x40000000 + index, 0x50000000 + index, 0x60000000 + index,
             0x7FFE0000 + index, index)
            for index, (a, b, c) in enumerate(TRIPLES)]


def random_case(rng):
    """A zero slot once in three times and a boundary value now and then, so the
    loop test and the third slot's test reach both arms most of the time."""
    values = []
    for _ in range(3):
        if rng.randrange(3) == 0:
            values.append(0)
        elif rng.randrange(4) == 0:
            values.append(rng.choice(VALUES[1:]))
        else:
            values.append(rng.getrandbits(32))
    return (*values, tuple(rng.getrandbits(32) for _ in range(3)),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0, MASK, 0x7FFE1234, rng.getrandbits(32)]),
            rng.getrandbits(8))


def model(case, mutation=None):
    """What FUN_0043e130 should do, from the disassembly and the case only."""
    (a, b, c, answers, ecx_in, edx_in, esi_in, ebp_in, seed) = case
    calls = []
    for address, value in ((SLOT_A, a), (SLOT_B, b)):
        if mutation == "loop_test_inverted":
            take = value == 0
        elif mutation == "loop_test_low_bit":
            take = bool(value & 1)
        elif mutation == "loop_test_dropped":
            take = True
        elif mutation == "loop_runs_once":
            take = value != 0 and address == SLOT_A
        else:
            take = value != 0
        if take:
            calls.append((address, value, SITE_LOOP))
    if mutation == "loop_order_swapped":
        calls.reverse()
    third, third_address = c != 0, SLOT_C
    if mutation == "third_test_inverted":
        third = c == 0
    elif mutation == "third_not_released":
        third = False
    elif mutation == "third_slot_is_sibling":
        third_address = SLOT_THIRD
    if third:
        calls.append((third_address, c, SITE_THIRD))
    used = list(answers)[:len(calls)]
    if mutation == "answer_order_swapped":
        used.reverse()
    events = [(address, value, HOOK_THIRD if site == SITE_THIRD else HOOK_LOOP, site)
              for address, value, site in calls]
    released = {address for address, _, _ in calls}
    def left(address, value):
        """The dword a slot holds after the call: 0 when it was released."""
        cleared = address in released and mutation != "slot_store_dropped"
        if mutation == "third_store_dropped" and address == SLOT_C:
            cleared = False                # only the third release's own clear
        return 0 if cleared else value

    entries_a = [(offset, left(address, value))
                 for address, offset, value in ((SLOT_A, OFFSET_A, a), (SLOT_B, OFFSET_B, b))]
    entries_b = [(OFFSET_C, left(SLOT_C, c))]
    image_a = region_image(REGION_SIZE, seed, entries_a)
    image_b = region_image(REGION_B_SIZE, seed + 1, entries_b)
    if mutation == "region_a_guard_written":
        image_a = poke(image_a, 4)
    elif mutation == "region_b_guard_written":
        image_b = poke(image_b, REGION_B_SIZE - 4)
    frame = frame_image(calls, esi_in, seed)
    if mutation == "saved_esi_dropped":
        frame = frame_image(calls, esi_in, seed, drop=(OFF_SAVED,))
    elif mutation == "third_word_dropped":
        frame = frame_image(calls, esi_in, seed, drop=(OFF_SAVED, OFF_SLOT)) \
            if any(call[2] == SITE_THIRD for call in calls) else frame
    elif mutation == "call_word_dropped":
        frame = frame_image(calls, esi_in, seed, drop=(OFF_CALL,))
    elif mutation == "call_word_is_sibling_site":
        frame = frame_image([(address, value, SITE_THIRD if site == SITE_LOOP else SITE_LOOP)
                             for address, value, site in calls], esi_in, seed)
    elif mutation == "frame_word_written":
        frame = poke(frame, BELOW - 16)
    slots_after = tuple(left(address, value)
                        for address, value in ((SLOT_A, a), (SLOT_B, b), (SLOT_C, c)))
    eax = used[-1] if used else 0
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_first_answer":
        eax = used[0] if used else 0
    elif mutation == "eax_is_ecx":
        eax = ecx_in
    return {"events": events, "region_a": image_a, "region_b": image_b,
            "frame": frame, "slots": slots_after, "eax": eax,
            "ebx": 0x1234 if mutation == "ebx_set" else 0,
            "ecx": 0 if mutation == "ecx_dropped" else ecx_in,
            "edx": 0 if mutation == "edx_dropped" else edx_in,
            "esi": 0x77B058 if mutation == "esi_not_restored" else esi_in,
            "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
            "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
            "eip": emu.RET_MAGIC}


MUTATIONS = ("loop_test_inverted", "loop_test_low_bit", "loop_test_dropped",
             "loop_runs_once", "loop_order_swapped", "third_test_inverted",
             "third_not_released", "third_slot_is_sibling", "slot_store_dropped",
             "third_store_dropped", "answer_order_swapped", "eax_is_zero",
             "eax_is_first_answer", "eax_is_ecx", "region_a_guard_written",
             "region_b_guard_written", "saved_esi_dropped", "third_word_dropped",
             "call_word_dropped", "call_word_is_sibling_site",
             "frame_word_written", "ebx_set", "ecx_dropped", "edx_dropped",
             "esi_not_restored", "ebp_not_restored", "esp_off_by_four")

OBSERVABLES = ("events", "region_a", "region_b", "frame", "slots", "eax",
               "ebx", "ecx", "edx", "esi", "ebp", "esp")


def describe(key, got, want):
    if key in ("region_a", "region_b", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key in ("events", "slots"):
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} control_slots_release")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
