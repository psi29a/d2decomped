# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's notice setter FUN_0048bbe0 (notice_set) against a model
written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python notice_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0048bbe0

    0048bbe0  PUSH EBP                       ; fastcall ECX a text, one stack word (RET 0x4)
    0048bbe1  MOV EBP,ESP
    0048bbe3  MOV EDX,ECX                    ; the text becomes thiscall's argument
    0048bbe5  MOV ECX,0x7bcea8               ; and the global at 0x7bcea8 its destination
    0048bbea  CALL 0x005267e0                ; a wide copy: word by word to a zero word
    0048bbef  MOV EAX,dword ptr [EBP + 0x8]  ; the stack word
    0048bbf2  XOR EDX,EDX                    ; cleared
    0048bbf4  PUSH 0x0                       ; and a null word handed on
    0048bbf6  LEA ECX,[EDX + 0x25]           ; the kind, 0x25
    0048bbf9  MOV [0x007bcea4],EAX           ; the stack word lands in the global before it
    0048bbfe  CALL 0x00455f20
    0048bc03  POP EBP
    0048bc04  RET 0x4

(`Disasm 0048BBE0..0048BC40`, 36 bytes, read on 2026-12-21.) The copy at 0x5267e0 runs
here for real: `Disasm 005267E0..00526830` is a loop that stores one word of the
source at a time until it meets a zero word, so its length comes from the text and
nothing else bounds it. FUN_00455f20 takes that kind in ECX and asserts above 0x25
(`CMP EDI,0x26` / `JC`, `Disasm 00455F20..00455F70`), so this call is inside its range
by one. names.tsv:1117 and unnamed-frontier.md:150 call this function `notice_set`;
the single caller is `FUN_0049f490` at 0x49f8a6, which pushes a byte-extended `[esi+8]`
as the stack word.

A case fills the global region around DAT_007bcea4 with a pattern of its own, lays out
a source text followed by a zero word, and calls with that text in ECX and one stack
word. The observables are what FUN_00455f20 saw (ECX, EDX and its stack word), EAX at
this function's `RET`, EBX/ESI/EDI, EBP restored to the caller's, ESP, EIP ==
emu.RET_MAGIC and 0x40 bytes of the global region afterwards — which shows both the
copy and the stored word. `--mutation-check` plants one defect at a time in the model:
`id_word_off_by_four`, `id_word_not_stored`, `kind_wrong`, `second_argument_not_cleared`,
`pushed_word_is_the_id`, `copy_writes_bytes` and `ebp_not_popped`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x48BBE0
COPY = 0x5267E0                     # runs for real: a wide copy to a zero word
NOTIFY = 0x455F20                   # hooked; takes the kind in ECX and asserts above 0x25
KIND = 0x25                         # LEA ECX,[EDX + 0x25] with EDX cleared
BUFFER = 0x7BCEA8                   # the copy's destination, an absolute address
ID_WORD = 0x7BCEA4                  # where the stack word lands, four bytes before it
REGION = 0x40                       # the bytes read back around them
SOURCE_SIZE = 0x20

MASK32 = 0xFFFFFFFF
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts
INCOMING_EDX = 0x77                 # what a case puts in EDX; the function clears it


class Case:
    """One source text (a list of words, stopped by a zero word) and one stack word."""

    def __init__(self, words, ident):
        self.words = tuple(words)
        self.ident = ident & MASK32

    def __repr__(self):
        return f"words={[word & 0xFFFF for word in self.words]}, id={self.ident:#x}"


def fixed_cases():
    """An empty text, a short one, one with a non-ASCII word, the stack word taking each
    interesting value and one that equals the kind."""
    return (
        Case((), 0),
        Case((0x41,), 1),
        Case((0x41, 0x4E2D, 0x7F), 0xFFFFFFFF),
        Case((0xFFFF, 0), 0x80000000),                # a text whose first word is all ones
        Case((0x25, 0x26), KIND),                     # the stack word equal to the kind
        Case((0xDEAD, 0xBEEF, 0xCAFE, 0xF00D, 0, 0x4141), MASK32),
    )


def random_case(rng):
    length = rng.randrange(0, 6)
    words = tuple(rng.getrandbits(16) for _ in range(length))
    return Case(words, rng.choice((0, 1, KIND, MASK32, 0x80000000, rng.getrandbits(32))))


class Rig:
    """One emulator; FUN_00455f20 is hooked and the copy at 0x5267e0 runs for real."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.seen = []                     # what FUN_00455f20 saw, this case only
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_notify(self, machine):
        """FUN_00455f20: record the kind in ECX, EDX and the word handed on."""
        base = machine.mu.reg_read(UC_X86_REG_ESP) + 4
        self.seen.append((machine.mu.reg_read(UC_X86_REG_ECX),
                          machine.mu.reg_read(UC_X86_REG_EDX), machine.r32(base)))
        return 0

    def run(self, case, seed):
        """Fill the global region, lay out the text and call FUN_0048bbe0."""
        machine = self.machine
        pattern = bytes(((seed * 0x2F) + 0xB0 + offset) & 0xFF for offset in range(REGION))
        machine.mu.mem_write(ID_WORD, pattern)
        block = machine.alloc(SOURCE_SIZE + 16)
        text = bytearray(SOURCE_SIZE)
        for index, word in enumerate(case.words):
            text[2 * index:2 * index + 2] = (word & 0xFFFF).to_bytes(2, "little")
        text[len(case.words) * 2:] = b"\x00" * (SOURCE_SIZE - len(case.words) * 2)
        machine.mu.mem_write(block, bytes(text))

        self.seen.clear()
        text_before = bytes(text)
        returned = machine.call(FUNC, case.ident, ecx=block, regs={"edx": INCOMING_EDX}, limit=1000)
        read = machine.mu.reg_read
        return {
            "calls": tuple(self.seen),
            "pattern": pattern,
            "text": bytes(machine.read(block, SOURCE_SIZE)),
            "text_before": text_before,
            "region": bytes(machine.read(ID_WORD, REGION)),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


def model(case, got, mutation=None):
    """What notice_set leaves behind: the text copied word by word to its zero word at
    DAT_007bcea8, the stack word stored at DAT_007bcea4, and one call to FUN_00455f20
    with kind KIND, a cleared EDX and a null word."""
    region = bytearray(got["pattern"])
    offset = BUFFER - ID_WORD                           # the copy starts four bytes past it
    copied = []                                         # the loop stops at the first zero word,
    for word in case.words:                            # and it stores that one too
        copied.append(word)
        if word == 0:
            break
    else:
        copied.append(0)
    for index, word in enumerate(copied):
        if mutation == "copy_writes_bytes":              # a byte-wise port: half lands
            region[offset + 2 * index] = word & 0xFF
        else:
            region[offset + 2 * index:offset + 2 * index + 2] = (word & 0xFFFF).to_bytes(2, "little")
    stores_here = mutation not in ("id_word_not_stored", "id_word_off_by_four")
    if stores_here:                                     # a port that forgets the store
        region[0:4] = case.ident.to_bytes(4, "little")

    kind = KIND + 1 if mutation == "kind_wrong" else KIND     # 0x26, one past its range
    pushed = case.ident if mutation == "pushed_word_is_the_id" else 0
    second = INCOMING_EDX if mutation == "second_argument_not_cleared" else 0

    return {
        "calls": ((kind, second, pushed),),
        "pattern": got["pattern"],
        "text": got["text_before"],                     # the source is only read
        "region": bytes(region),
        "eax": 0,
        "ecx": KIND,                                    # ECX still holds the kind it passed
        "edx": second,
        "ebx": 0,
        "esi": 0,
        "edi": 0,
        "ebp": SP_TOP - 8 if mutation == "ebp_not_popped" else 0,
        "esp": SP_TOP,
        "eip": emu.RET_MAGIC,
    }


MUTATIONS = (
    "id_word_off_by_four", "id_word_not_stored", "kind_wrong", "second_argument_not_cleared",
    "pushed_word_is_the_id", "copy_writes_bytes", "ebp_not_popped",
)

KEYS = ("calls", "text", "region", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp",
        "esp", "eip")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case, seed + number)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} notice_set")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()