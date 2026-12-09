# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x611620 clear-then-dispatch of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python clear_then_dispatch_96bc28.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00611620

`FUN_00611620` (29 bytes, 0x611620..0x61163c) takes a pointer in `ECX`, a pointer
in `EDX` and one word on the stack. It reads the callback pointer at `0x96bc28`,
zeroes the byte `EDX` points at, and when that pointer is not null calls it with
the three words `ECX`, `EDX` and the stack word. The callback is reached through
`CALL EAX`, so the oracle installs its own stub slot and writes it into `0x96bc28`
per case; what the slot stands for is a case input, and the claim is about the
wrapper: the byte it zeroes, the three words it hands over, the words it saves and
the frame it leaves.

    00611623  MOV EAX,[0x0096bc28]
    00611628  TEST EAX,EAX
    0061162a  MOV byte ptr [EDX],0x0        ; before the test, so both paths clear it
    0061162d  JZ 0x00611639
    0061162f  PUSH ESI                      ; the incoming ESI, read back at 0x611638
    00611630  MOV ESI,dword ptr [EBP + 0x8]
    00611633  PUSH ESI                      ; the stack word
    00611634  PUSH EDX
    00611635  PUSH ECX
    00611636  CALL EAX
    00611638  POP ESI
    00611639  POP EBP
    0061163a  RET 0x4

`POP ESI` at `0x611638` reads back the word `PUSH ESI` left at `ESP-4` only when
the call left `ESP` four words up from where the three pushes put it, so the
callback pops the three words it is handed; the oracle's slot answers with
`nstack = 3` on that reading. `XrefsTo 0x611620` on 2026-12-09 lists no reference,
and `XrefsTo 0x96bc28` lists the read at `0x611623` as its only reference, so the
pointer has no static writer.

The fixed cases walk six shapes, among them the pointer installed and clear, and
a zero stack word; the random cases draw the pointer, the words and the answer at
random. `--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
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

FUNC = 0x611620
NAME = "clear_then_dispatch_96bc28"
GLOBAL = 0x96BC28                          # the callback pointer the entry reads
CALL_RET = FUNC + 0x18                     # 0x611638, the word CALL EAX leaves
ARITY = 3                                  # the words the callback is handed and pops
BLOCK = 32                                 # the bytes around the one EDX points at
EDX_OFF = 4                                # where EDX points inside that block
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "a128bc9600"         # MOV EAX,[0x96bc28]
                      "85c0"               # TEST EAX,EAX
                      "c60200")            # MOV byte ptr [EDX],0
TAIL_AT = FUNC + 0x18
TAIL = bytes.fromhex("5e5dc20400")         # POP ESI, POP EBP, RET 0x4
MASK = 0xFFFFFFFF
WINDOW = 0x20                              # the frame the entry builds
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # the return word and the one stack argument
ESP_AFTER_RET = ENTRY_ESP + 8              # the RET 0x4 pops the return word and the argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees: ECX and EDX are pointers the case fills in."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x20000000 + seed, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def fixed_cases():
    """Six shapes: the pointer installed and clear, a zero stack word, a stack
    word with both sign edges set."""
    seeds = (1, 2, 3, 4, 5, 6)
    installed = (True, False, True, True, False, True)
    words = (0x11223344, 0x55667788, 0, MASK, 0x80000000, 0x7FFFFFFF)
    return [(installed[index], words[index], incoming_of(seed),
             0x50000000 + seed * 16 + 3, seed)
            for index, seed in enumerate(seeds)]


def random_case(rng):
    """A random pointer, stack word and answer."""
    seed = rng.getrandbits(8)
    installed = rng.randrange(2) == 0
    word = rng.choice((0, 1)) if rng.randrange(5) == 0 else rng.getrandbits(32)
    return (installed, word, incoming_of(seed), 0x50000000 + rng.getrandbits(24), seed)


def resolve(rig, raw):
    """Point EDX at the block the case watches."""
    (installed, word, incoming, answer, seed) = raw
    registers = dict(incoming)
    registers["edx"] = rig.block + EDX_OFF
    return (installed, word, registers, answer, seed)


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the byte it zeroes, the words it hands the callback, the registers and frame."""
    (installed, word, incoming, answer, seed) = case
    taken = installed
    if mutation == "dispatch_never":
        taken = False
    elif mutation == "dispatch_always":
        taken = True

    block = bytearray(pattern(BLOCK, seed))
    if mutation != "byte_clear_skipped":
        block[EDX_OFF] = 0
    if mutation == "byte_clear_at_plus_one":
        block[EDX_OFF + 1] = 0
    elif mutation == "byte_clear_far":
        block[EDX_OFF + 20] = 0

    first, second, third = incoming["ecx"], incoming["edx"], word
    if mutation == "arg_word_is_zero":
        third = 0
    elif mutation == "pushed_words_swapped":
        first, second = second, first

    calls = [("dispatch", first, second, third, -0x18)] if taken else []

    below = bytearray(pattern(WINDOW, seed))
    below[0x1C:0x20] = dword(incoming["ebp"])            # the PUSH EBP
    if taken:
        if mutation != "saved_esi_word_missing":
            below[0x18:0x1C] = dword(incoming["esi"])    # the PUSH ESI
        below[0x14:0x18] = dword(third)
        below[0x10:0x14] = dword(second)
        below[0x0C:0x10] = dword(first)
        below[0x08:0x0C] = dword(FUNC + 0x16 if mutation == "return_word_wrong" else CALL_RET)
    if mutation == "saved_ebp_word_missing":
        below[0x1C:0x20] = dword(0)
    if mutation == "below_caller_written":
        below[0x00:0x04] = dword(MASK)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0x00:0x04] = dword(emu.RET_MAGIC)              # the return word the CALL left
    above[0x04:0x08] = dword(word)                       # the stack word the caller left
    if mutation == "above_caller_written":
        above[0x08:0x0C] = dword(0)

    kept = dict(incoming)
    kept["edx"] = incoming["edx"]
    if mutation == "eax_is_incoming":
        kept["eax"] = incoming["eax"]
    elif mutation == "eax_is_zero":
        kept["eax"] = 0
    else:
        kept["eax"] = answer if taken else 0
    for name in ("ebx", "ecx", "esi", "edi"):
        if mutation == name + "_is_zero":
            kept[name] = 0
    if mutation == "esi_not_kept":
        kept["esi"] = 0
    if mutation == "ebp_not_restored":
        kept["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    whole = {"block": bytes(block), "calls": tuple(calls),
             "below": bytes(below), "above": bytes(above), "esp": esp}
    whole.update(kept)
    return whole


OBSERVABLES = ("block", "calls", "below", "above", "esp") + REGISTERS

MUTATIONS = ("dispatch_never", "dispatch_always", "byte_clear_skipped",
             "byte_clear_at_plus_one", "byte_clear_far", "arg_word_is_zero",
             "pushed_words_swapped", "saved_esi_word_missing",
             "saved_ebp_word_missing", "return_word_wrong", "eax_is_incoming",
             "eax_is_zero", "ebx_is_zero", "ecx_is_zero", "esi_not_kept",
             "edi_is_zero", "ebp_not_restored", "esp_off_by_four",
             "esp_off_by_eight", "below_caller_written", "above_caller_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("block", "below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "calls":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"{key}[{index}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the callback slot installed; each case re-rolls the
    pointer at 0x96bc28, the watched block and the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(TAIL_AT, len(TAIL))) != TAIL:
            raise SystemExit(f"FUN_{FUNC:08x} does not end with the bytes the oracle rebuilds")
        self.seen = []
        self.answer = 0
        # the slot Emu.hook would take next, so CALL EAX reaches the callback below
        self.slot = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[self.slot] = ("hook_dispatch", lambda e: (self.on_dispatch(e), ARITY))
        self.block = machine.alloc(BLOCK)

    def on_dispatch(self, machine):
        """Record the three words the entry handed over and the ESP it left."""
        self.seen.append(("dispatch", machine.arg(0), machine.arg(1), machine.arg(2),
                          machine.mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP))
        return self.answer

    def run(self, case):
        """(installed, ...): install or clear the pointer, call the entry and read
        back what it did."""
        (installed, word, incoming, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen, self.answer = [], answer
        mu.mem_write(self.block, pattern(BLOCK, seed))
        machine.w32(GLOBAL, self.slot if installed else 0)
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.call(FUNC, word, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={"eax": incoming["eax"], "ebx": incoming["ebx"],
                           "esi": incoming["esi"], "edi": incoming["edi"],
                           "ebp": incoming["ebp"]}, limit=CALL_LIMIT)
        result = {"block": bytes(mu.mem_read(self.block, BLOCK)),
                  "calls": tuple(self.seen),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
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
    cases.extend(resolve(rig, random_case(rng))
                 for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[4]:02x} {key}: "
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