# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6107b0 record unlink and head clear of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_records_head_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006107b0

`FUN_006107b0` (20 bytes, 0x6107b0..0x6107c3) takes an object in `ECX` and no
stack word. It runs `FUN_0060f950` on the object, zeroes the three dwords at
`+0x0`, `+0x4` and `+0x8`, and returns on a bare `RET` with `EAX` at 0.

    006107b0  PUSH ESI                    ; 56
    006107b1  MOV ESI,ECX                 ; 8bf1
    006107b3  CALL 0x0060f950             ; e8 98f1ffff
    006107b8  XOR EAX,EAX                 ; 31c0
    006107ba  MOV dword ptr [ESI],EAX     ; 8906
    006107bc  MOV dword ptr [ESI+0x4],EAX ; 894604
    006107bf  MOV dword ptr [ESI+0x8],EAX ; 894608
    006107c2  POP ESI                     ; 5e
    006107c3  RET                         ; c3

`FUN_0060f950` is the record-array unlinker `FUN_00610080`
(`stpl_records_free_thunk`) jumps to: it walks the `[EDI+4]` entries of the
`[EDI+8]` array at stride 0xC, unlinks the list node held at `entry+4` of each,
and frees the array with `FUN_00412650`. It ends on `MOV ESP,EBP; POP EBP; RET`,
a bare `RET` that cleans no word, so the hook takes 0 stack words. `POP ESI` puts
the incoming `ESI` back, so the entry leaves `EAX` at 0 and the other registers
as they came.

`XrefsTo 0x6107b0` on 2026-12-09 lists no reference at all. The entry writes
through `ECX`, so a null object would fault on the first `MOV` and the fixed cases
keep the same block under five register sets while the random cases draw the
registers at random. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x6107B0
NAME = "stpl_records_head_clear"
CLEAR = 0x60F950                          # the record-array unlinker stpl_records_free_thunk jumps to
CLEAR_ANSWER = 0x5A5A5A5A
OBJECT = 0x28                             # the bytes around the object
HEAD_WORDS = 3                            # the dwords at +0x0, +0x4 and +0x8
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("56"                # PUSH ESI
                      "8bf1"              # MOV ESI,ECX
                      "e898f1ffff")       # CALL FUN_0060f950
TAIL_AT = FUNC + 0x0A
TAIL = bytes.fromhex("8906" "894604" "894608" "5ec3")
MASK = 0xFFFFFFFF
EDGE = 0x10                               # the bytes read on either side of the object
WINDOW = 0x10                             # the frame the entry builds: PUSH ESI and the return word
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # the return word and no stack argument
CALL_RET = FUNC + 0x08                     # 0x6107b8, the word after the CALL
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees: the object in ECX."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x20000000 + seed, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def fixed_cases():
    """Five shapes: the same block under five different register sets. The entry
    writes through ECX, so a null object would fault on the first MOV and is not
    one of the shapes."""
    return [(0x1234 + number, incoming_of(number + 1), number + 1)
            for number in range(5)]


def random_case(rng):
    """Random incoming registers over the same block."""
    seed = rng.getrandbits(8)
    return (0, incoming_of(seed), seed)


def resolve(rig, raw):
    """Attach the object block the entry writes through."""
    (_, incoming, seed) = raw
    registers = dict(incoming)
    registers["ecx"] = rig.object
    return (rig.object, registers, seed)


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the call it makes, the dwords it zeroes and the frame it leaves."""
    (object, incoming, seed) = case
    calls = []
    if mutation != "clear_call_not_made":
        calls.append(("clear", object, None))

    kept = dict(incoming)
    kept["eax"] = incoming["eax"] if mutation == "eax_is_incoming" else (
        object if mutation == "eax_is_object" else 0)
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == name + "_not_kept":
            kept[name] = 0
    if mutation == "edx_not_kept":
        kept["edx"] = 0
    if mutation == "ecx_is_zero":
        kept["ecx"] = 0

    below = bytearray(pattern(WINDOW, seed))
    below[0x0C:0x10] = dword(incoming["esi"])        # the PUSH ESI of the entry
    below[0x08:0x0C] = dword(CALL_RET)               # the return word the CALL left
    if mutation == "below_caller_written":
        below[0x00:0x04] = dword(MASK)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)                # the return word the CALL left
    if mutation == "above_caller_written":
        above[4:8] = dword(0)

    esp = ENTRY_ESP + 4                              # the bare RET pops the return word only
    if mutation == "esp_off_by_four":
        esp -= 4

    data = bytearray(pattern(OBJECT + 2 * EDGE, seed)[EDGE:EDGE + OBJECT])
    first, count = 0, HEAD_WORDS
    if mutation == "head_first_word_kept":
        count = HEAD_WORDS - 1
    elif mutation == "head_last_word_kept":
        count = HEAD_WORDS - 1
    elif mutation == "head_words_shifted":
        first = 4
    elif mutation == "head_words_not_zeroed":
        count = 0
    for index in range(first, first + 4 * count, 4):
        data[index:index + 4] = dword(0)
    if mutation == "object_beyond_written":
        data[0x20:0x24] = dword(MASK)

    whole = {"object": bytes(data),
             "below": bytes(below),
             "above": bytes(above), "calls": calls, "esp": esp}
    whole.update(kept)
    return whole


OBSERVABLES = ("object", "below", "above", "calls", "esp") + REGISTERS

MUTATIONS = ("clear_call_not_made", "head_first_word_kept", "head_last_word_kept",
             "head_words_shifted", "head_words_not_zeroed", "object_beyond_written",
             "eax_is_object", "eax_is_incoming", "ecx_is_zero", "edx_not_kept",
             "below_caller_written", "above_caller_written", "ebx_not_kept",
             "esi_not_kept", "edi_not_kept", "ebp_not_kept", "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("object", "below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the unlinker hooked; each case re-rolls the object block
    and the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(TAIL_AT, len(TAIL))) != TAIL:
            raise SystemExit(f"FUN_{FUNC:08x} does not end with the bytes the oracle rebuilds")
        self.seen = []
        machine.hook(CLEAR, self.clear_call, 0)
        self.object = machine.alloc(OBJECT + 2 * EDGE) + EDGE

    def clear_call(self, machine):
        """Take the object the entry hands to the unlinker."""
        ecx = machine.mu.reg_read(x86_const.UC_X86_REG_ECX)
        self.seen.append(("clear", ecx, None))
        return CLEAR_ANSWER

    def run(self, case):
        """(object, ...): write the object, call the entry and read back what it
        did."""
        (object, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = []
        mu.mem_write(object - EDGE, pattern(OBJECT + 2 * EDGE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.call(FUNC, limit=CALL_LIMIT, regs=dict(incoming))
        result = {"object": bytes(mu.mem_read(object, OBJECT)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "calls": list(self.seen),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = [resolve(rig, raw) for raw in fixed_cases()]
    cases.extend(resolve(rig, random_case(rng)) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 4:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 4:08x}")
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