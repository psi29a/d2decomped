# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x61c390 indirect field read of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python field_28_through_field_4.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0061c390

`FUN_0061c390` (18 bytes, 0x61c390..0x61c3a1) takes one word on the stack, moves
it into `ECX`, calls `FUN_0061aa60` with it and reads `[EAX+0x28]` of whatever
that answers; it runs the read on the answer whatever that answer is. `FUN_0061aa60`
tests `ECX`, runs an assert path on null and otherwise answers `[ECX+4]` on a bare
`RET`, so it takes no stack word; the oracle hooks it, so what this claims is the
word the entry hands over, the offset it reads of the answer and the frame it
leaves.

    0061c390  PUSH EBP
    0061c391  MOV EBP,ESP
    0061c393  MOV ECX,dword ptr [EBP + 0x8]   ; the stack word becomes ECX
    0061c396  CALL 0x0061aa60
    0061c39b  MOV EAX,dword ptr [EAX + 0x28]
    0061c39e  POP EBP
    0061c39f  RET 0x4

`XrefsTo 0x61c390` on 2026-12-09 lists no reference at all. The fixed cases walk
six stack words, among them a zero word and both sign edges; the random cases draw
the word at random and hand the answer a block the case fills. `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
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

FUNC = 0x61C390
NAME = "field_28_through_field_4"
CALLEE = 0x61AA60                          # answers [ECX+4] on a bare RET
CALL_RET = FUNC + 0x0B                     # 0x61c39b, the word the CALL leaves
FIELD = 0x28                               # the offset read of the answer
BLOCK = 0x40                               # the block the answer points into
ANSWER_OFF = 8                             # where inside it the answer sits
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "8b4d08"             # MOV ECX,[EBP+0x8]
                      "e8c5e6ffff")        # CALL FUN_0061aa60
TAIL_AT = FUNC + 0x0B
TAIL = bytes.fromhex("8b4028"             # MOV EAX,[EAX+0x28]
                     "5dc20400")           # POP EBP, RET 0x4
MASK = 0xFFFFFFFF
WINDOW = 0x10                              # the frame the entry builds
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
    """The registers the entry sees."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x20000000 + seed, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def fixed_cases():
    """Six stack words: a zero one, a small one, both sign edges and three
    ordinary ones."""
    words = (0x11223344, 0x55667788, 0, MASK, 0x80000000, 0x7FFFFFFF)
    return [(word, incoming_of(seed), seed) for seed, word in enumerate(words, start=1)]


def random_case(rng):
    """A random stack word, zero once out of five times."""
    seed = rng.getrandbits(8)
    word = 0 if rng.randrange(5) == 0 else rng.getrandbits(32)
    return (word, incoming_of(seed), seed)


def resolve(rig, raw):
    """Attach the answer the callee gives: a block the case fills."""
    (word, incoming, seed) = raw
    return (word, dict(incoming), rig.block + ANSWER_OFF, seed)


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the word it hands over, the offset it reads of the answer and the frame."""
    (word, incoming, answer, seed) = case
    block = pattern(BLOCK, seed)

    def read_at(offset):
        return struct.unpack_from("<I", block, ANSWER_OFF + offset)[0]

    got = read_at(FIELD)
    if mutation == "eax_is_zero":
        got = 0
    elif mutation == "eax_is_the_answer":
        got = answer
    elif mutation == "field_is_plus_14":
        got = read_at(0x14)
    elif mutation == "field_is_plus_24":
        got = read_at(0x24)
    elif mutation == "field_is_plus_2c":
        got = read_at(0x2C)

    calls = [] if mutation == "call_not_made" else [("call", 0 if mutation == "word_is_zero" else word)]

    below = bytearray(pattern(WINDOW, seed))
    below[0x0C:0x10] = dword(incoming["ebp"])            # the PUSH EBP
    below[0x08:0x0C] = dword(FUNC + 0x0F if mutation == "return_word_wrong" else CALL_RET)
    if mutation == "below_caller_written":
        below[0x00:0x04] = dword(MASK)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0x00:0x04] = dword(emu.RET_MAGIC)              # the return word the CALL left
    above[0x04:0x08] = dword(word)                       # the stack word the caller left
    if mutation == "above_caller_written":
        above[0x08:0x0C] = dword(0)

    kept = dict(incoming)
    kept["eax"] = got
    kept["ecx"] = incoming["ecx"] if mutation == "ecx_not_the_word" else (0 if mutation == "word_is_zero" else word)
    for name in ("ebx", "edx", "esi", "edi"):
        if mutation == name + "_is_zero":
            kept[name] = 0
    if mutation == "ebp_not_restored":
        kept["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    whole = {"calls": tuple(calls), "below": bytes(below), "above": bytes(above),
             "block": block, "esp": esp}
    whole.update(kept)
    return whole


OBSERVABLES = ("calls", "below", "above", "block", "esp") + REGISTERS

MUTATIONS = ("call_not_made", "word_is_zero", "eax_is_zero", "eax_is_the_answer",
             "field_is_plus_14", "field_is_plus_24", "field_is_plus_2c",
             "return_word_wrong", "ecx_not_the_word", "ebx_is_zero", "edx_is_zero",
             "esi_is_zero", "edi_is_zero", "ebp_not_restored", "esp_off_by_four",
             "esp_off_by_eight", "below_caller_written", "above_caller_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "block"):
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
    """One emulator with the callee hooked; each case re-rolls the answer block
    and the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(TAIL_AT, len(TAIL))) != TAIL:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the bytes the oracle rebuilds")
        self.seen = []
        machine.hook(CALLEE, self.on_callee, 0)
        self.block = machine.alloc(BLOCK)

    def on_callee(self, machine):
        """Record the word the entry moved into ECX."""
        self.seen.append(("call", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.answer

    def run(self, case):
        """(word, ...): fill the answer block, call the entry and read back what
        it did."""
        (word, incoming, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen, self.answer = [], answer
        mu.mem_write(self.block, pattern(BLOCK, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.call(FUNC, word, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={"eax": incoming["eax"], "ebx": incoming["ebx"],
                           "esi": incoming["esi"], "edi": incoming["edi"],
                           "ebp": incoming["ebp"]}, limit=CALL_LIMIT)
        result = {"calls": tuple(self.seen),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "block": bytes(mu.mem_read(self.block, BLOCK)),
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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[3]:02x} {key}: "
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
