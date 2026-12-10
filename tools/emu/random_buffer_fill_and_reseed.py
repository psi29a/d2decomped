# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x522bc0 random buffer fill of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python random_buffer_fill_and_reseed.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00522bc0

`FUN_00522bc0` (86 bytes, 0x522bc0..0x522c16) takes a buffer in `ECX` and a count
in `EDX`. It seeds the CRT with 5387, fills the buffer with `rand()` bytes until
`count - 1` of them are stored, writes a 0 at `buffer + count - 1` and then seeds
the CRT again with `time(NULL)`. A `rand()` whose low byte is 0 is dropped without
advancing the cursor, so the loop keeps calling until the cursor reaches
`count - 1`. `EAX` comes back holding the count.

    00522bc0  PUSH EBP
    00522bc1  MOV EBP,ESP
    00522bc3  PUSH ECX
    00522bc4  PUSH EBX
    00522bc5  PUSH ESI
    00522bc6  PUSH EDI
    00522bc7  MOV EBX,EDX                     ; the count
    00522bc9  PUSH 0x150b
    00522bce  MOV dword ptr [EBP - 0x4],EBX   ; over the saved ECX
    00522bd1  MOV EDI,ECX                     ; the buffer
    00522bd3  CALL 0x00687454                 ; srand(5387)
    00522bd8  ADD EBX,-0x1
    00522bdb  ADD ESP,0x4
    00522bde  XOR ESI,ESI
    00522be0  TEST EBX,EBX
    00522be2  JLE 0x00522bf7
    00522be4  CALL 0x00687461                 ; rand()
    00522be9  TEST AL,AL
    00522beb  JZ 0x00522bf3
    00522bed  MOV byte ptr [ESI + EDI*0x1],AL
    00522bf0  ADD ESI,0x1
    00522bf3  CMP ESI,EBX
    00522bf5  JL 0x00522be4
    00522bf7  PUSH 0x0
    00522bf9  CALL 0x006850e6                 ; time(NULL)
    00522bfe  PUSH EAX
    00522bff  CALL 0x00687454                 ; srand(answer)
    00522c04  MOV EAX,dword ptr [EBP - 0x4]
    00522c07  ADD ESP,0x8
    00522c0a  MOV byte ptr [EDI + EAX*0x1 - 0x1],0x0
    00522c0f  POP EDI
    00522c10  POP ESI
    00522c11  POP EBX
    00522c12  MOV ESP,EBP
    00522c14  POP EBP
    00522c15  RET

`0x687454` is `srand` and `0x687461` is `rand` (crt.md); both end on a bare `RET`
and clean no word, which the `ADD ESP,0x4` and the `ADD ESP,0x8` confirm. `0x6850e6`
reads its one stack word at `[EBP+0x8]` and likewise cleans nothing. The count
store at `0x522bce` lands on the slot `PUSH ECX` wrote, and `MOV ESP,EBP` drops it,
so `ECX` keeps its incoming value. Both the loop test (`JLE`) and the back edge
(`JL`) are signed, so a count of 0 or 1 runs no `rand()` at all and still writes
the terminator, one byte below the buffer when the count is 0.
`XrefsTo 0x522bc0` on 2026-12-10 lists one caller, `FUN_005232b0` at `0x5232cb`,
which passes a 24-byte local and 20. `DumpBytes 0x522bc0 0x522c16 86` on
2026-12-10.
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
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x522BC0
NAME = "random_buffer_fill_and_reseed"
SEED_CALL = 0x687454                         # FUN_00687454, srand
RAND_CALL = 0x687461                         # FUN_00687461, rand
TIME_CALL = 0x6850E6                         # FUN_006850e6, time
FIRST_SEED = 0x150B                          # the seed the entry passes first
SEED_ANSWER = 0x5A1D0007                     # what the time stand-in answers
AREA = emu.HEAP + 0x100000                   # the region the case seeds
BUFFER_IN_AREA = 0x20                        # the buffer starts here, so buffer - 1 is inside
AREA_SIZE = 0x80                             # and the whole region is one observable
FIRST_CALL_RETURN = 0x522BD8                 # the address the CALL at 0x522bd3 left
LAST_CALL_RETURN = 0x522C04                  # the address the CALL at 0x522bff left
MASK = 0xFFFFFFFF
CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                      # the return word alone; ECX and EDX carry the arguments
ESP_AFTER_RET = ENTRY_ESP + 4
EBP_VALUE = ENTRY_ESP - 4                    # what PUSH EBP leaves
WIN_BASE = ENTRY_ESP - 0x20                  # the deepest slot the entry pushes
WIN_SIZE = 0x20                              # up to ENTRY_ESP - 0x4
FIRST_RET = 0x00                             # WIN_BASE, the CALL at 0x522bff's word
TIME_RET = 0x04                              # WIN_BASE + 0x4, the CALL at 0x522bf9's word
SEED_SLOT = 0x08                             # WIN_BASE + 0x8, the word srand's argument sits in
SAVED_EDI = 0x0C                             # WIN_BASE + 0xc
SAVED_ESI = 0x10                             # WIN_BASE + 0x10
SAVED_EBX = 0x14                             # WIN_BASE + 0x14
COUNT_SLOT = 0x18                            # WIN_BASE + 0x18, [EBP - 0x4]
SAVED_EBP = 0x1C                             # WIN_BASE + 0x1c, [EBP]
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies

STOCK = bytes.fromhex("".join((
    "55",                                     # PUSH EBP
    "8bec",                                   # MOV EBP,ESP
    "51",                                     # PUSH ECX
    "53",                                     # PUSH EBX
    "56",                                     # PUSH ESI
    "57",                                     # PUSH EDI
    "8bda",                                   # MOV EBX,EDX
    "680b150000",                             # PUSH 0x150b
    "895dfc",                                 # MOV dword ptr [EBP - 0x4],EBX
    "8bf9",                                   # MOV EDI,ECX
    "e87c481600",                             # CALL 0x00687454
    "83c3ff",                                 # ADD EBX,-0x1
    "83c404",                                 # ADD ESP,0x4
    "33f6",                                   # XOR ESI,ESI
    "85db",                                   # TEST EBX,EBX
    "7e13",                                   # JLE 0x00522bf7
    "e878481600",                             # CALL 0x00687461
    "84c0",                                   # TEST AL,AL
    "7406",                                   # JZ 0x00522bf3
    "88043e",                                 # MOV byte ptr [ESI + EDI*0x1],AL
    "83c601",                                 # ADD ESI,0x1
    "3bf3",                                   # CMP ESI,EBX
    "7ced",                                   # JL 0x00522be4
    "6a00",                                   # PUSH 0x0
    "e8e8241600",                             # CALL 0x006850e6
    "50",                                     # PUSH EAX
    "e850481600",                             # CALL 0x00687454
    "8b45fc",                                 # MOV EAX,dword ptr [EBP - 0x4]
    "83c408",                                 # ADD ESP,0x8
    "c64407ff00",                             # MOV byte ptr [EDI + EAX*0x1 - 0x1],0x0
    "5f",                                     # POP EDI
    "5e",                                     # POP ESI
    "5b",                                     # POP EBX
    "8be5",                                   # MOV ESP,EBP
    "5d",                                     # POP EBP
    "c3",                                     # RET
)))
assert len(STOCK) == 0x522C16 - FUNC, f"STOCK is {len(STOCK)} bytes"


def pattern(size, seed):
    """Deterministic non-zero bytes, so a missed write shows up."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed_word(value):
    """The count as the signed value the loop tests use."""
    return value - 0x100000000 if value >= 0x80000000 else value


def incoming_of(seed):
    """The registers the entry sees besides ECX and EDX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


DRAW_BOUND = 1 << 16


def draw(cycle, index):
    """The value the rand stand-in answers on draw `index`."""
    return cycle[index % len(cycle)]


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the calls it
    makes, the stack window, the seeded region and the word above the entry."""
    count, cycle, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers["ecx"] = AREA + BUFFER_IN_AREA
    registers["edx"] = count
    registers["eax"] = count
    buffer = AREA + BUFFER_IN_AREA
    limit = signed_word(count) - 1

    runs = limit > 0
    single = False
    if mutation == "small_count_test_is_unsigned":
        single = limit < 0
    if mutation == "rand_stop_is_not_count_minus_one":
        limit = count
    if mutation == "rand_call_missing":
        runs = False
    if mutation == "rand_stops_one_early":
        limit -= 1

    body = bytearray()
    index = 0
    if runs:
        while len(body) < limit and index < DRAW_BOUND:
            value = draw(cycle, index)
            index += 1
            if value & 0xFF:
                body.append(value & 0xFF)
    elif single:
        # an unsigned entry test would run the loop once with a negative bound
        value = draw(cycle, index)
        index += 1
        if value & 0xFF:
            body.append(value & 0xFF)
    if mutation == "zero_bytes_are_stored":
        body = bytearray(draw(cycle, k) & 0xFF for k in range(index))
    if mutation == "stored_byte_is_the_second_byte":
        body = bytearray((draw(cycle, k) >> 8) & 0xFF for k in range(len(body)))
    if mutation == "cursor_starts_at_one":
        body = body[1:] + body[:1]
    calls_to_rand = index
    area = bytearray(pattern(AREA_SIZE, seed))
    area[BUFFER_IN_AREA:BUFFER_IN_AREA + len(body)] = body

    tail = signed_word(count) - 1
    if mutation == "terminator_index_is_not_minus_one":
        tail = signed_word(count)
    if mutation == "terminator_missing":
        pass
    elif mutation == "terminator_is_not_zero":
        area[BUFFER_IN_AREA + tail] = 1
    else:
        area[BUFFER_IN_AREA + tail] = 0
    if mutation == "terminator_written_below_the_region":
        area = bytearray(pattern(AREA_SIZE, seed))
        area[BUFFER_IN_AREA:BUFFER_IN_AREA + len(body)] = body

    calls = []
    if mutation != "first_seed_missing":
        calls.append(("srand", 0 if mutation == "first_seed_is_not_the_constant"
                      else FIRST_SEED))
    for _ in range(calls_to_rand):
        calls.append(("rand",))
    if mutation != "time_call_missing":
        calls.append(("time", 1 if mutation == "time_argument_is_not_null" else 0))
    if mutation != "second_seed_missing":
        calls.append(("srand", 0 if mutation == "second_seed_is_not_the_time_answer"
                      else SEED_ANSWER))

    esp = ESP_AFTER_RET
    if mutation == "ret_pops_a_word":
        esp = ENTRY_ESP
    if mutation == "srand_takes_its_word_off":
        esp = ESP_AFTER_RET - 4
    win = bytearray(pattern(WIN_SIZE, seed))
    win[FIRST_RET:FIRST_RET + 4] = dword(
        0x522C00 if mutation == "second_call_site_is_wrong" else LAST_CALL_RETURN)
    win[TIME_RET:TIME_RET + 4] = dword(SEED_ANSWER)
    win[SEED_SLOT:SEED_SLOT + 4] = dword(
        FIRST_SEED if mutation == "seed_slot_keeps_the_first_seed" else 0)
    if mutation != "saved_edi_missing":
        win[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    if mutation != "saved_esi_missing":
        win[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_ebx_missing":
        win[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
    win[COUNT_SLOT:COUNT_SLOT + 4] = dword(
        0 if mutation == "count_slot_is_not_the_count" else count)
    if mutation != "saved_ebp_missing":
        win[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    for name in ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp"):
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    if mutation == "eax_is_not_the_count":
        registers["eax"] = 0
    above = bytearray(dword(emu.RET_MAGIC))
    if mutation == "return_word_written":
        above = dword(0)
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "win": bytes(win), "area": bytes(area), "above": bytes(above)}


MUTATIONS = ("first_seed_missing", "first_seed_is_not_the_constant",
             "rand_call_missing", "small_count_test_is_unsigned",
             "rand_stop_is_not_count_minus_one", "rand_stops_one_early",
             "zero_bytes_are_stored",
             "stored_byte_is_the_second_byte", "cursor_starts_at_one",
             "terminator_missing", "terminator_is_not_zero",
             "terminator_index_is_not_minus_one",
             "terminator_written_below_the_region", "time_call_missing",
             "time_argument_is_not_null", "second_seed_missing",
             "second_seed_is_not_the_time_answer", "srand_takes_its_word_off",
             "second_call_site_is_wrong", "seed_slot_keeps_the_first_seed",
             "saved_edi_missing", "saved_esi_missing", "saved_ebx_missing",
             "count_slot_is_not_the_count", "saved_ebp_missing",
             "ret_pops_a_word", "return_word_written", "eax_is_not_the_count",
             "eax_clobbered", "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "calls":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return f"record {index}: got={got[index]!r} want={want[index]!r}"
        return f"got={len(got)} records want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry with the three CRT helpers hooked and the
    region the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.cycle = (0x41,)
        self.draws = 0
        machine.hook(SEED_CALL, self.on_seed, 0)
        machine.hook(RAND_CALL, self.on_rand, 0)
        machine.hook(TIME_CALL, self.on_time, 0)

    def on_seed(self, current):
        """srand: the seed on the stack, and nothing else to observe."""
        self.calls.append(("srand", current.arg(0)))
        return 0

    def on_rand(self, current):
        """rand: answers from the case's cycle, one draw per call."""
        self.calls.append(("rand",))
        value = self.cycle[self.draws % len(self.cycle)]
        self.draws += 1
        return value

    def on_time(self, current):
        """time: the argument on the stack and a fixed answer."""
        self.calls.append(("time", current.arg(0)))
        return SEED_ANSWER

    def run(self, case):
        """(the count, the rand cycle, the seed)."""
        machine = self.machine
        mu = machine.mu
        count, cycle, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        self.cycle = cycle
        self.draws = 0
        mu.mem_write(AREA, pattern(AREA_SIZE, seed))
        machine.call(FUNC, limit=CALL_LIMIT,
                     ecx=AREA + BUFFER_IN_AREA, edx=count,
                     regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "win": bytes(mu.mem_read(WIN_BASE, WIN_SIZE)),
                "area": bytes(mu.mem_read(AREA, AREA_SIZE)),
                "above": bytes(mu.mem_read(ENTRY_ESP, 4))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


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
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} count={case[0]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


CYCLES = ((0x41,), (0x0000AB00, 0x42), (0x00, 0x00, 0x7F, 0x12345678),
          (0x00000000, 0x00000000, 0x01), (0xDEADBEEF, 0x0000FF00, 0, 0x05))


def fixed_cases():
    """Five shapes: a plain cycle, one whose low byte is often 0, one that is 0
    for two draws in a row, a count of 0 that writes below the buffer, and a
    count of 1 that stores nothing."""
    return [(20, CYCLES[0], 3), (12, CYCLES[2], 5), (8, CYCLES[3], 7),
            (0, CYCLES[4], 11), (1, CYCLES[1], 13)]


def random_case(rng):
    """A count, a rand cycle and the seed."""
    count = rng.choice((0, 1, 2, 3, 5, 0x10, rng.getrandbits(6)))
    cycle = rng.choice(CYCLES)
    return (count, cycle, rng.getrandbits(24))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()