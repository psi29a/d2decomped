# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004f6110 of game.exe 1.14d, the performance frequency as a float, against
a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python perf_frequency_float.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004f6110

`FUN_004f6110` is 23 bytes. `DumpBytes 0x4f6110 0x4f6130 1` on 2026-12-10:

    55 8b ec 83 ec 08 8d 45 f8 50 ff 15 54 c2 6c 00 df 6d f8 8b e5 5d c3 cc ...

so the body is `PUSH EBP`, `MOV EBP,ESP`, `SUB ESP,0x8`, `LEA EAX,[EBP - 0x8]`,
`PUSH EAX`, `CALL dword ptr [0x006cc254]`, `FILD qword ptr [EBP - 0x8]`,
`MOV ESP,EBP`, `POP EBP` and `RET`, then nine `cc` bytes up to `FUN_004f6190`.

`0x006cc254` is the `QueryPerformanceFrequency` slot of the PE import directory;
it takes the address of a 64-bit counter and fills it, and it pops its own word,
which is why the block has no `ADD ESP` after the `CALL`. `FILD qword ptr` then
reads that counter as a signed integer and pushes it as an 80-bit float, so the
answer leaves in `ST(0)` and `EAX` keeps whatever the import gave. The `SUB
ESP,0x8` opens the eight bytes the import writes, and `MOV ESP,EBP` discards the
pushed pointer and the `CALL` word in one move.
`XrefsTo 0x4f6110` on 2026-12-10 lists no reference, code or data; its
neighbours `FUN_004f60f0` (`renderer_begin_frame`) and `FUN_004f6190`
(`renderer_present`, which names.tsv reads as the frame pacing sleep) carry the
`renderer_` rows of names.tsv.

The import is answered with a sentinel and the counter it writes is the case's
own, so the observables of a case are the calls the handler saw (the pointer it
was given, the `ESP` delta from the entry), the double `ST(0)` holds once the
block returns, the 0x20 bytes below and at the entry `ESP` (the pushed `EBP`,
the counter, the pushed pointer and the `CALL` return word) and the seven
registers. `ST(0)` is read by draining it with `FSTP qword ptr [buffer]` after
the block returns, which is why the counter values below 2^53 are the ones the
cases use: their float is exact, so the 80-bit intermediate and the double agree.

`--mutation-check` plants one defect at a time in the model. Checks game.exe
only: d2d has no counterpart of this read (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F6110
NAME = "perf_frequency_float"
QPF_IMPORT = 0x006CC254               # the QueryPerformanceFrequency slot
RETURN_WORD = FUNC + 0x10             # the FILD, the instruction after the CALL
SNIPPET = emu.STUB + 0x8000           # free stub room: FSTP qword ptr [buffer]
M64 = 0xFFFFFFFFFFFFFFFF
MASK = 0xFFFFFFFF
WINDOW = 0x20
BUFFER = 0x20
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # no stack word: the bare RET pops it alone
ESP_AFTER_RET = ENTRY_ESP + 4
LOCAL_AT = ENTRY_ESP - 12             # [EBP - 0x8], the counter the import fills
PUSHED_AT = ENTRY_ESP - 16            # the LEA word the block pushes
EVENT_DELTA = -20                     # SUB ESP, PUSH, then the CALL word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
COUNTERS = (0, 1, -1, 795968, 1 << 52, -(1 << 52), (1 << 53) - 1, 10000000,
            0x7FFFFFFF, -0x7FFFFFFF, 12345678901, -987654321, 1 << 40,
            -(1 << 40), 4294967296, -2)
ANSWERS = (0x00000000, 0x00000001, 0xFFFFFFFF, 0x00000007, 0x7FFFFFFF,
           0x80000000, 0x00000408, 0x12345678, 0xDEADBEEF, 0x00000055,
           0x6B6B6B6B, 0x0F0F0F0F, 0x00000002, 0x0C0C0C0C, 0x2A2A2A2A,
           0x51515151)


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def qword(value):
    return struct.pack("<Q", value & M64)


def incoming_of(seed):
    """The registers the block is entered with."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(counter, answer, seed): zero, one, the sign extremes, the frequency a
    1.14d machine reports and values around 2^53 where the float stops being
    exact."""
    return [(COUNTERS[index], ANSWERS[index], index + 5)
            for index in range(len(COUNTERS))]


def random_case(rng):
    """A counter under 2^53 so its float is exact, an answer and a seed."""
    counter = rng.getrandbits(52)
    if rng.randrange(2):
        counter = -counter
    return (counter, rng.getrandbits(32), rng.getrandbits(16))


def model(case, mutation=None):
    """(counter, answer, seed)."""
    (counter, answer, seed) = case
    incoming = incoming_of(seed)
    kept = dict(incoming)
    kept["eax"] = 0 if mutation == "eax_is_zero" else answer
    if mutation == "ebx_clobbered":
        kept["ebx"] = 0
    elif mutation == "ecx_clobbered":
        kept["ecx"] = 0
    elif mutation == "edx_clobbered":
        kept["edx"] = 0
    elif mutation == "esi_clobbered":
        kept["esi"] = 0
    elif mutation == "edi_clobbered":
        kept["edi"] = 0
    elif mutation == "ebp_not_restored":
        kept["ebp"] = 0

    if mutation == "event_not_recorded":
        events = ()
    else:
        pointer = LOCAL_AT
        delta = EVENT_DELTA
        if mutation == "event_pointer_off_by_four":
            pointer = LOCAL_AT + 4
        elif mutation == "event_esp_delta_zero":
            delta = 0
        elif mutation == "event_esp_delta_off_by_four":
            delta = EVENT_DELTA - 4
        events = ((pointer, delta, pointer),)

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 4:WINDOW] = dword(incoming["ebp"])         # the PUSH EBP word
    below[WINDOW - 12:WINDOW - 4] = qword(counter)            # the counter, low then high
    below[WINDOW - 16:WINDOW - 12] = dword(LOCAL_AT)          # the pushed pointer
    below[WINDOW - 20:WINDOW - 16] = dword(RETURN_WORD)       # the CALL return word
    if mutation == "below_ebp_not_pushed":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, seed)[WINDOW - 4:WINDOW]
    elif mutation == "below_counter_missing":
        below[WINDOW - 12:WINDOW - 4] = pattern(WINDOW, seed)[WINDOW - 12:WINDOW - 4]
    elif mutation == "below_counter_halves_swapped":
        below[WINDOW - 12:WINDOW - 4] = qword(counter)[4:] + qword(counter)[:4]
    elif mutation == "below_pointer_missing":
        below[WINDOW - 16:WINDOW - 12] = pattern(WINDOW, seed)[WINDOW - 16:WINDOW - 12]
    elif mutation == "below_return_missing":
        below[WINDOW - 20:WINDOW - 16] = pattern(WINDOW, seed)[WINDOW - 20:WINDOW - 16]
    elif mutation == "below_order_swapped":
        below[WINDOW - 16:WINDOW - 12] = dword(RETURN_WORD)
        below[WINDOW - 20:WINDOW - 16] = dword(LOCAL_AT)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_written":
        above[4:8] = dword(counter & MASK)

    st0 = struct.pack("<d", float(counter))
    if mutation == "st0_is_zero":
        st0 = struct.pack("<d", 0.0)
    elif mutation == "st0_is_one":
        st0 = struct.pack("<d", 1.0)
    elif mutation == "st0_is_negative":
        st0 = struct.pack("<d", -float(abs(counter)))
    elif mutation == "st0_is_the_qword":
        st0 = qword(counter)

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"events": events, "below": bytes(below), "above": bytes(above),
              "st0": st0, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "below", "above", "st0", "esp") + REGISTERS

MUTATIONS = ("event_not_recorded", "event_pointer_off_by_four",
             "event_esp_delta_zero", "event_esp_delta_off_by_four",
             "eax_is_zero", "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_not_restored",
             "below_ebp_not_pushed", "below_counter_missing",
             "below_counter_halves_swapped", "below_pointer_missing",
             "below_return_missing", "below_order_swapped", "above_written",
             "st0_is_zero", "st0_is_one", "st0_is_negative", "st0_is_the_qword",
             "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "st0"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case answers the import with its own counter."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((FUNC, "558bec83ec088d45f850ff1554c26c00df6df88be55dc3", "body"),
                                (FUNC + 23, "cc" * 9, "padding")):
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.current = None
        self.events = ()
        self.buffer = machine.alloc(BUFFER)
        machine.mu.mem_write(SNIPPET, bytes.fromhex("dd1d") + struct.pack("<I", self.buffer)
                             + b"\xf4")
        slot = machine.r32(QPF_IMPORT)
        machine.slots[slot] = ("QueryPerformanceFrequency", self.on_frequency)

    def on_frequency(self, _emu_obj):
        """QueryPerformanceFrequency: write the case's counter and answer."""
        mu = self.machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        (counter, answer, _seed) = self.current
        pointer = self.machine.r32(esp + 4)
        self.events += ((pointer, esp - ENTRY_ESP,
                         mu.reg_read(UC_X86_REG_EAX)),)
        self.machine.w32(pointer, counter & MASK)
        self.machine.w32(pointer + 4, (counter >> 32) & MASK)
        return answer, 1

    def run(self, case):
        """(counter, answer, seed): run the block, drain ST(0) and read back what
        it left."""
        (counter, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.current = case
        incoming = incoming_of(seed)
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.buffer, pattern(BUFFER, seed))
        machine.call(FUNC, limit=CALL_LIMIT, regs=dict(incoming))
        stopped = mu.reg_read(UC_X86_REG_EIP)
        mu.emu_start(SNIPPET, SNIPPET + 7, count=10)
        result = {"events": self.events,
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "st0": bytes(mu.mem_read(self.buffer, 8)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": stopped}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[2]:04x} {key}: "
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
    parser.add_argument("--count", type=int, default=300)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()