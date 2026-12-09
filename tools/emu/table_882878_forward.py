# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x882878 forwarder of game.exe 1.14d, against a model transcribed from
its disassembly.

Run: cd tools/emu && .venv/bin/python table_882878_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00524760

`FUN_00524760` (29 bytes, 0x524760..0x52477c) scales its incoming `ECX` by
`0x68`, adds `0x882878`, pushes that pointer, moves its incoming `EDX` into
`ECX`, loads its one stack word into `EDX` and calls `FUN_00524540`; the callee
pops the pushed pointer.

    00524760  PUSH EBP ; MOV EBP,ESP
    00524763  IMUL ECX,ECX,0x68                ; index * 0x68
    00524766  ADD ECX,0x882878                 ; the table entry
    0052476c  MOV EAX,EDX ; MOV EDX,[EBP + 8]
    00524771  PUSH ECX ; MOV ECX,EAX           ; the entry, then the value
    00524774  CALL 0x00524540
    0052477a  RET 0x4

`XrefsTo 0x524760` on 2026-12-09 lists two calls, `FUN_00522e10` at `0x522ee1`
and `FUN_00523060` at `0x5231de`. `FUN_00524540` is 505 bytes and is traced on
its own (BK194); this oracle hooks it, so what it claims is the forwarder only:
the entry pointer, the two registers the callee sees, the pushed pointer and the
frame the entry leaves. The stub answers `0x5a5a5a5a`, which `EAX` then carries.

The fixed cases walk nine index, value and stack-word triples; the random cases
draw a random index, value and stack word. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x524760
NAME = "table_882878_forward"
CALLEE = 0x524540                        # traced on its own, hooked here
TABLE = 0x882878
STRIDE = 0x68
ANSWER = 0x5A5A5A5A                      # what the hooked callee answers
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec6bc96881c178288800"
                      "8bc28b5508518bc8e8c7fdffff5dc20400")
STOCK_AT = FUNC
MASK = 0xFFFFFFFF
WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # the return word and the one stack argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CASES = ((0, 0, 0), (1, 1, 2), (2, 0x12345678, 0x9ABCDEF0),
         (3, MASK, MASK), (4, 0xDEADBEEF, 0), (5, 0, 0xFEEDFACE),
         (0x100, 7, 8), (0xFFFF, MASK, 1), (0x7FFFFFFF, 0x55AA55AA, 0x0F0F0F0F))


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(index, value, word):
    """The registers the entry sees: the index in ECX, the value in EDX."""
    return {"eax": (index ^ 0x11111111) & MASK, "ebx": 0x0C000000 + index,
            "ecx": index, "edx": value, "esi": (word ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Nine index, value and stack-word triples."""
    return [(index, value, word, incoming_of(index, value, word), index + word)
            for index, value, word in CASES]


def random_case(rng):
    """A random index, value and stack word."""
    index = rng.getrandbits(24)
    value = rng.getrandbits(32)
    word = rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["ecx"] = index
    incoming["edx"] = value
    return (index, value, word, incoming, rng.getrandbits(8))


def entry_of(index, mutation=None):
    """The pointer the forwarder pushes: the table entry of the index."""
    base = TABLE
    step = STRIDE
    if mutation == "table_base_is_below":
        base = TABLE - 4
    elif mutation == "table_base_is_above":
        base = TABLE + 4
    elif mutation == "stride_is_0x6c":
        step = 0x6C
    elif mutation == "stride_is_0x64":
        step = 0x64
    return (base + index * step) & MASK


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the pointer it pushes, the two registers the callee sees and the frame it
    leaves."""
    (index, value, word, incoming, seed) = case
    entry = entry_of(index, mutation)
    seen_ecx = value
    seen_edx = word
    pushed = entry
    if mutation == "ecx_takes_the_index":
        seen_ecx = index
    elif mutation == "edx_takes_the_incoming":
        seen_edx = value
    elif mutation == "edx_takes_the_index":
        seen_edx = index
    elif mutation == "entry_not_pushed":
        pushed = 0

    kept = dict(incoming)
    kept["eax"] = ANSWER
    kept["ecx"] = seen_ecx
    kept["edx"] = seen_edx
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == name + "_not_kept":
            kept[name] = 0
    if mutation == "eax_is_incoming":
        kept["eax"] = incoming["eax"]

    below = bytearray(pattern(WINDOW, seed))
    below[0x04:0x08] = dword(FUNC + 0x19)         # the return word the CALL left
    below[0x08:0x0C] = dword(pushed)              # the PUSH ECX, the entry
    below[0x0C:0x10] = dword(incoming["ebp"])     # the PUSH EBP at the entry
    if mutation == "below_caller_written":
        below[0x00:0x04] = dword(MASK)
    elif mutation == "pushed_slot_skipped":
        below[0x08:0x0C] = dword(0)
    elif mutation == "return_word_wrong":
        below[0x04:0x08] = dword(FUNC + 0x14)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)             # the return word the CALL left
    above[4:8] = dword(word)                      # the argument the case pushes
    if mutation == "above_caller_written":
        above[8:12] = dword(0)

    esp = ENTRY_ESP + 8                 # the RET 0x4 pops the return word and the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"entry": entry, "pushed": pushed, "seen_ecx": seen_ecx,
              "seen_edx": seen_edx, "below": bytes(below), "above": bytes(above),
              "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("entry", "pushed", "seen_ecx", "seen_edx", "below", "above",
               "esp") + REGISTERS

MUTATIONS = ("table_base_is_below", "table_base_is_above", "stride_is_0x6c",
             "stride_is_0x64", "ecx_takes_the_index", "edx_takes_the_incoming",
             "edx_takes_the_index", "entry_not_pushed", "below_caller_written",
             "pushed_slot_skipped", "return_word_wrong", "above_caller_written",
             "ebx_not_kept", "esi_not_kept", "edi_not_kept", "ebp_not_kept",
             "eax_is_incoming", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the callee hooked; each case re-rolls the index, the
    value, the stack word and the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        self.seen = []
        machine.hook(CALLEE, self.record, 1)

    def record(self, machine):
        """Take the callee's three inputs and answer a fixed word."""
        self.seen.append((machine.mu.reg_read(UC_X86_REG_ECX),
                          machine.mu.reg_read(UC_X86_REG_EDX),
                          machine.arg(0)))
        return ANSWER

    def run(self, case):
        """(index, value, word, incoming, seed): call the forwarder and return
        what the callee saw and what the entry left behind."""
        (index, value, word, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = []
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.call(FUNC, word, limit=1_000_000, regs=dict(incoming))
        result = {"below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        result["entry"] = self.seen[0][2] if len(self.seen) == 1 else None
        result["seen_ecx"] = self.seen[0][0] if len(self.seen) == 1 else None
        result["seen_edx"] = self.seen[0][1] if len(self.seen) == 1 else None
        result["pushed"] = self.seen[0][2] if len(self.seen) == 1 else None
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} index=0x{case[0]:x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 8:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 8:08x}")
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