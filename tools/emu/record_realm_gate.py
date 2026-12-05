# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0043dc30 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python record_realm_gate.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043dc30

`FUN_0043dc30` (`0x43dc30..0x43dc4e`, 30 bytes, 8 instructions) has no frame and
takes no argument; it reads the frontend record and one byte of it:

    MOV EAX,[0x0077bbd8]                  ; the frontend record (FUN_00442150 keeps it)
    CMP byte ptr [EAX + 0x22d],0x0        ; no null test on the record
    JZ 0x0043dc4b
    CALL 0x00449b30                       ; the realm test chatdlg.md:179 uses, RET
    TEST EAX,EAX
    JNZ 0x0043dc4b
    OR EAX,0xffffffff                     ; -1
    RET
    0x43dc4b: XOR EAX,EAX                 ; 0
    RET

So the answer is -1 only when the record's `+0x22d` byte is nonzero and
`0x449b30` answers 0; a zero byte, or a nonzero answer of `0x449b30`, gives 0.
`0x449b30` (no names.tsv row) takes no stack word and pops nothing, so its hook
is entered with 0 stack words and answers a fresh per-case value; `frontend-mainmenus.md:165`
clears that `+0x22d` byte on one teardown of the record.

The callee is hooked. The observables of a case are the hook event (its call
site, and the fact that a zero byte skips the call), `EAX`, `EBX`, `ECX`, `EDX`,
`ESI`, `EBP`, `ESP`, `EIP == emu.RET_MAGIC`, the four dwords around
`DAT_0077bbd8`, the record block (`0x300` bytes with a guard on each side, of
which only `+0x22d` was written before the call) and the 0x50-byte stack region
(0x40 bytes below the incoming `ESP`, so 0x10 bytes above it are a guard) holding
the `RET_MAGIC` `emu.call` put there and, on the called path, the return address
the `CALL` left. The fixed cases put each of the 256 byte values against an
answer of 0 and four of them (`0`, `1`, `0x80`, `0xff`) against a nonzero
answer; `--mutation-check` plants one defect at a time in the model.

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
FUNC = 0x43DC30
REALM = 0x449B30               # the realm test: no stack word, plain RET
RECORD = 0x77BBD8              # the frontend record pointer
FIELD = 0x22D                  # the byte of it the test reads
SITE_CALL = 0x43DC43           # past the CALL to 0x449b30
RECORD_SIZE = 0x300            # big enough to hold +0x22d
GUARD = 0x40                           # bytes on each side that nothing may touch
BELOW = 0x40                           # bytes of stack region watched under ESP
FRAME = 0x50                           # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes RET_MAGIC and no argument
ESP_AFTER_RET = SP_INIT            # the plain RET over the return word pops it
OFF_RET, OFF_CALL = BELOW, BELOW - 4        # RET_MAGIC, the return address
SENTINEL = 0x5A5A5A5A
MASK = 0xFFFFFFFF
WATCH = (RECORD - 8, RECORD - 4, RECORD, RECORD + 4)
NEIGHBOURS = (0x0BAD0001, 0x0BAD0002, 0x0BAD0003)   # the dwords around RECORD


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the record block, the globals and the
    stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.record = self.machine.alloc(RECORD_SIZE + 2 * GUARD)
        self.machine.hook(REALM, self.on_realm, 0)
        self.events = None
        self.answer = None

    def on_realm(self, e):
        esp = e.mu.reg_read(UC_X86_REG_ESP)
        self.events.append((self.machine.r32(esp), esp - ENTRY_ESP))   # the CALL's own word
        return self.answer

    def run(self, case):
        """(byte, answer, ecx, edx, ebp, seed): set the record's byte and the
        sentinels, call FUN_0043dc30 and return what it did and left behind."""
        (value, answer, ecx_in, edx_in, ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.answer = [], answer
        machine.mu.mem_write(self.record, pattern(RECORD_SIZE + 2 * GUARD,
                                                  seed & 0x7F))
        machine.mu.mem_write(self.record + GUARD + FIELD, bytes([value]))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        neighbours = iter(NEIGHBOURS)
        for address in WATCH:
            machine.w32(address, self.record + GUARD if address == RECORD
                        else next(neighbours))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in, regs={"ebp": ebp_in},
                     limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "image": bytes(machine.read(self.record, RECORD_SIZE + 2 * GUARD)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "globals": tuple(machine.r32(a) for a in WATCH),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def record_image(value, seed):
    """The record block as the case should leave it: the pattern with only the
    tested byte written before the call."""
    data = bytearray(pattern(RECORD_SIZE + 2 * GUARD, seed & 0x7F))
    data[GUARD + FIELD] = value
    return bytes(data)


def frame_image(called, seed):
    """The stack region as the call should leave it: the pre-call pattern with
    the return address emu.call put there and, when the realm test ran, the
    return address its CALL left."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    data[OFF_RET:OFF_RET + 4] = struct.pack('<I', emu.RET_MAGIC)
    if called:
        data[OFF_CALL:OFF_CALL + 4] = struct.pack('<I', SITE_CALL)
    return bytes(data)


def poke(image, offset):
    """The image with one zero byte written where the mutant claims a write."""
    data = bytearray(image)
    data[offset] = 0
    return bytes(data)


BYTES = (0, 1, 0x80, 0xFF)


def fixed_cases():
    """(byte, answer, ebp, seed): the 256 byte values against a zero answer,
    then the four named bytes against a nonzero answer, so both arms of the
    TEST and both arms of the CMP byte run."""
    return [(value, 0, value, 0x40000000 + value, 0x7FFE0000 + value, value)
            for value in range(256)] + [
        (value, 0x00AB0000 + value, 0x40000000 + value, value,
         0x7FFE0000 + value, 0x100 + value) for value in BYTES]


def random_case(rng):
    """A zero byte once in five times and a zero answer once in five times, so
    both arms of the two tests are reached."""
    value = 0 if rng.randrange(5) == 0 else rng.getrandbits(8)
    answer = 0 if rng.randrange(5) == 0 else rng.getrandbits(32)
    return (value, answer, rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0, MASK, 0x7FFE1234, rng.getrandbits(32)]),
            rng.getrandbits(8))


def model(case, mutation=None):
    """What FUN_0043dc30 should do, from the disassembly and the case only."""
    (value, answer, ecx_in, edx_in, ebp_in, seed) = case
    set_byte = value != 0
    if mutation == "byte_test_inverted":
        set_byte = value == 0
    elif mutation == "byte_test_low_bit":
        set_byte = bool(value & 1)
    elif mutation == "byte_test_dropped":
        set_byte = True
    elif mutation == "byte_test_always_clear":
        set_byte = False
    called = set_byte
    if mutation == "realm_not_called":
        called = False
    result = MASK if (called and answer == 0) else 0
    if mutation == "answer_test_inverted":
        result = MASK if (called and answer != 0) else 0   # the test inverted, the byte path kept
    elif mutation == "result_is_zero":
        result = 0
    elif mutation == "result_is_minus_one":
        result = MASK
    elif mutation == "result_is_one":
        result = 1
    elif mutation == "result_off_by_one":
        result = (MASK - 1) if result == MASK else result + 1
    events = [(SITE_CALL, -4)] if called else []
    if mutation == "realm_site_is_sibling":
        events = [(SITE_CALL + 4, -4)] if called else []
    image = record_image(value, seed)
    if mutation == "record_guard_written":
        image = poke(image, GUARD // 2)
    elif mutation == "record_field_clobbered":
        image = poke(image, GUARD + FIELD)
    elif mutation == "record_word_written":
        image = poke(image, GUARD + 0x230)
    frame = frame_image(called, seed)
    if mutation == "call_word_dropped":
        frame = frame_image(False, seed)
    elif mutation == "frame_word_written":
        frame = poke(frame, BELOW - 12)
    # DAT_0077bbd8 keeps the record pointer the case wrote, its neighbours stay
    neighbours = iter(NEIGHBOURS)
    globals_after = tuple(emu.HEAP + GUARD if address == RECORD else next(neighbours)
                          for address in WATCH)
    if mutation == "globals_clobbered":
        globals_after = globals_after[:2] + (SENTINEL,) + globals_after[3:]
    elif mutation == "record_neighbour_clobbered":
        globals_after = globals_after[:3] + (SENTINEL,)
    eax = result
    if mutation == "eax_is_answer":
        eax = answer
    return {"events": events, "image": image, "frame": frame,
            "globals": globals_after, "eax": eax, "ebx": 0,
            "ecx": 0 if mutation == "ecx_dropped" else ecx_in,
            "edx": 0 if mutation == "edx_dropped" else edx_in,
            "esi": 0x1234 if mutation == "esi_set" else 0,
            "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
            "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four"
            else ESP_AFTER_RET,
            "eip": emu.RET_MAGIC}


MUTATIONS = ("byte_test_inverted", "byte_test_low_bit", "byte_test_dropped",
             "byte_test_always_clear", "realm_not_called",
             "realm_site_is_sibling", "answer_test_inverted", "result_is_zero",
             "result_is_minus_one", "result_is_one", "result_off_by_one",
             "eax_is_answer", "record_guard_written", "record_field_clobbered",
             "record_word_written", "call_word_dropped", "frame_word_written",
             "ecx_dropped", "edx_dropped", "esi_set", "ebp_not_restored",
             "esp_off_by_four", "globals_clobbered",
             "record_neighbour_clobbered")

OBSERVABLES = ("events", "eax", "ebx", "ecx", "edx", "esi", "ebp", "esp",
               "image", "frame", "globals")


def describe(key, got, want):
    if key in ("image", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key in ("events", "globals"):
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} record_realm_gate")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
