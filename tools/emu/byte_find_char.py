# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006c9aff of game.exe 1.14d, a fastcall scan for one byte in a
NUL-terminated body, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python byte_find_char.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c9aff

`FUN_006c9aff` is 24 bytes. `DumpBytes 0x6c9aff 0x6c9b20 16` on 2026-12-10:

    56 8b f1 8a 09 33 c0 eb 09 3a ca 75 02 8b c6 46 8a 0e 84 c9 75 f3 5e c3

so the body is `PUSH ESI`, `MOV ESI,ECX`, the first byte loaded into `CL`,
`XOR EAX,EAX`, a `JMP` into the `TEST CL,CL` at the foot, and the loop
`CMP CL,DL` / `JNZ` past a `MOV EAX,ESI`, then `INC ESI`, the next byte into
`CL` and `JNZ` back to the compare, ending in `POP ESI` and `RET`. `MOV EAX,ESI`
runs on each match and nothing clears `EAX` again, so the answer is the pointer
of the **last** byte equal to `DL` and 0 when the body holds no such byte; a
`DL` of 0 answers 0 as well, because the foot test leaves the loop before the
compare. Each step writes only `CL`, so `ECX` comes back as the body pointer
with its low byte cleared by the terminating read.

`XrefsTo 0x6c9aff` on 2026-12-10 lists no reference. The gap map puts it in no
module; the rows around it in names.tsv are the GDI driver thunks
(`006c93a0` .. `006c9900`) and `006c9a38` (`str_len`, the `strlen`), and the
byte scan here is a second instance of the search `00413490` (`str_find_char`)
does for two stack words.

The oracle runs the original code, so what this claims is the whole function:
the answer for an empty body, for a body with no match and for one with a match
at the front, in the middle or twice, the `ECX` and `ESI` the `POP` and the
byte reads leave, the other five registers, the `ESP` the bare `RET` leaves, the
stack windows under and above the entry `ESP` and that the 0x40 bytes of the
body come out as they went in. `--mutation-check` plants one defect at a time
in the model: the answer (`answer_is_zero`, `answer_is_buffer`,
`answer_is_offset`, `answer_is_terminator`, `answer_is_first`,
`empty_answer_is_buffer`, `char_is_zero`), the registers (`ecx_not_terminated`, `ecx_is_zero`,
`esi_not_restored`, `ebx_clobbered`, `edi_clobbered`, `ebp_is_zero`,
`edx_clobbered`), memory it would write (`string_written`), the stack
(`esi_word_missing`, `below_written`, `above_written`) and an `ESP` off by four
or by none.

`d2d` has no counterpart of this scan (not compared).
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
FUNC = 0x006C9AFF
NAME = "byte_find_char"
BUFFER = emu.HEAP + 0x5003             # the body ECX points at; a low byte
                                       # that clears, so the scan's CL writes show
STOCK = ((FUNC, "568bf18a0933c0eb093aca75028bc6468a0e84c975f35ec3", "body"),)
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
BUFFER_WINDOW = 0x40
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # no stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def case_of(seed, index):
    """(char, body): the byte to look for and the bytes before its terminator.
    The low bits of the index put a match at the front and in the middle."""
    char = (index * 13 + seed) & 0xFF
    size = index & 0x1F
    body = bytearray(pattern(size, seed))
    if index & 0x20 and size:
        body[0] = char
    if index & 0x40 and size:
        body[size >> 1] = char
    return char, bytes(body)


def memory_of(seed, body):
    """The 0x40 bytes the body occupies: the bytes, the terminator, then slack."""
    return body + b"\0" + pattern(BUFFER_WINDOW - len(body) - 1, seed)


def incoming_of(index, char):
    """The registers the call is entered with; ECX is the body and EDX the byte,
    the rest one distinct value each so a dropped one shows."""
    low = index & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": BUFFER,
            "edx": char, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def answer_of(body, char, first=False):
    """The pointer of the last byte equal to char, 0 when the body holds none;
    a char of 0 answers 0, since the foot test leaves before the compare."""
    if char == 0:
        return 0
    found = 0
    for position, value in enumerate(body):
        if value == char:
            found = BUFFER + position
            if first:
                break
    return found


def fixed_cases():
    """(seed, index): five entry states covering an empty body, a body with no
    match, a match at the front, one in the middle and a zero byte to look for."""
    return ((0, 0x00), (1, 0x01), (2, 0x20), (3, 0x52), (4, 0x61))


def random_case(rng):
    """A seed and an index of its own."""
    index = rng.getrandbits(16)
    return (index, index)


def model(case, mutation):
    """What the scan should do, from the disassembly and the case inputs only."""
    (seed, index) = case
    (char, body) = case_of(seed, index)
    incoming = incoming_of(index, char)
    answer = answer_of(body, char)
    if mutation == "answer_is_zero":
        answer = 0
    if mutation == "answer_is_buffer":
        answer = BUFFER
    if mutation == "answer_is_offset":
        answer = 0 if not answer else answer + 1
    if mutation == "answer_is_first":
        answer = answer_of(body, char, first=True)
    if mutation == "answer_is_terminator":
        answer = BUFFER if not answer else answer
    if mutation == "empty_answer_is_buffer":
        answer = BUFFER if not body else answer
    if mutation == "char_is_zero":
        answer = answer_of(body, 0)
    registers = dict(incoming)
    registers["eax"] = answer
    registers["ecx"] = BUFFER & 0xFFFFFF00
    if mutation == "ecx_not_terminated":
        registers["ecx"] = BUFFER
    if mutation == "ecx_is_zero":
        registers["ecx"] = 0
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    for name, mutation_name in (("ebx", "ebx_clobbered"), ("edi", "edi_clobbered"),
                                ("edx", "edx_clobbered"), ("ebp", "ebp_is_zero")):
        if mutation == mutation_name:
            registers[name] = 0
    below = pattern(STACK_WINDOW - 4, seed) + dword(incoming["esi"])
    if mutation == "esi_word_missing":
        below = pattern(STACK_WINDOW, seed)
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    buffer_memory = memory_of(seed, body)
    if mutation == "string_written":
        buffer_memory = pattern(BUFFER_WINDOW, seed)
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    if mutation == "esp_off_by_zero":
        esp = ENTRY_ESP - 4
    return {"answer": answer, "esp": esp, "buffer": buffer_memory,
            "below": below, "above": above, **registers}


OBSERVABLES = ("answer", "esp", "buffer", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("answer_is_zero", "answer_is_buffer", "answer_is_offset",
             "answer_is_terminator", "answer_is_first", "empty_answer_is_buffer",
             "char_is_zero",
             "ecx_not_terminated", "ecx_is_zero", "esi_not_restored",
             "ebx_clobbered", "edi_clobbered", "ebp_is_zero", "edx_clobbered",
             "string_written", "esi_word_missing", "below_written",
             "above_written", "esp_off_by_four", "esp_off_by_zero")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "buffer"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the original code; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")

    def run(self, case):
        """(seed, index): run the scan and read back what it left."""
        (seed, index) = case
        machine = self.machine
        mu = machine.mu
        (char, body) = case_of(seed, index)
        incoming = incoming_of(index, char)
        mu.mem_write(BUFFER, memory_of(seed, body))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, limit=CALL_LIMIT, regs=dict(incoming))
        result = {"answer": mu.reg_read(UC_X86_REG_EAX),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "buffer": bytes(mu.mem_read(BUFFER, BUFFER_WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())