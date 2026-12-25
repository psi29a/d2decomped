# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00406940 (sfile_set_pointer_forward) of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python sfile_set_pointer_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00406940

`FUN_00406940` (22 bytes, 0x406940..0x406955) forwards a fastcall pair onto the
stdlib-style four-argument storm call. The listing below is `Disasm 0x406940
0x406956` of 2026-12-22.

    00406940  PUSH EBP                 ; frame
    00406941  MOV EBP,ESP
    00406943  MOV EAX,[EBP+0xc]        ; the second stack argument
    00406946  PUSH EAX                 ;   -> the fourth call word
    00406947  MOV EAX,[EBP+0x8]        ; the first stack argument
    0040694a  PUSH EAX                 ;   -> the third call word
    0040694b  PUSH EDX                 ;   -> the second call word
    0040694c  PUSH ECX                 ;   -> the first call word
    0040694d  CALL 0x004165a0          ; SFileSetFilePointer (storm-file.md:102)
    00406952  POP EBP
    00406953  RET 8                    ; it cleans its two stack words itself

The push order is what fixes the argument order: the last push lands lowest, so at the
call `[ESP+4]` holds ECX, `[ESP+8]` EDX, `[ESP+0xc]` the first stack argument and
`[ESP+0x10]` the second. `SFileSetFilePointer(handle, offset, high, method)` is what
storm-file.md:102 documents, and that is how the four words read here — a handle in
ECX, an offset in EDX, then two stack words through as the pointer pair and the
method. The function keeps whatever the storm call returns in EAX and cleans the two
words of its own frame with `RET 8`.

Two callers reach it (`XrefsTo 0x406940` on 2026-12-22), and both compare the result
against -1: `d2d_async_data_create` (`FUN_0040a620`, names.tsv) at 0x40a69c with ECX a
handle read out of a record and two zero words, and `file_seek_checked`
(`FUN_00516f14`, names.tsv) at 0x516f56 with ECX the storm handle it was handed, one of
its own stack words as the offset in EDX and two more words pushed."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x406940
NAME = "sfile_set_pointer_forward"
SET_FILE_POINTER = 0x4165A0           # SFileSetFilePointer, stdcall: it cleans its four words

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("55" "8bec" "8b450c" "50" "8b4508" "50" "52" "51"
                      "e84efc0000" "5d" "c20800")

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12              # two stack arguments plus the return word
# After `RET 8` the two argument slots are gone and ESP is back where the harness put
# the return word's slot from: the frame ends level with SP_INIT.
ESP_AFTER_RET = SP_INIT

# A handle the callers pass: d2d_async_data_create uses a record's field, and
# file_seek_checked forwards the storm handle it was handed.
HANDLE = 0x2000_1234
OFFSET = 0x56_78                      # a small positive offset
FIRST_STACK_WORD = 0x7d_0c_00         # a pointer-shaped word
SECOND_STACK_WORD = 2                 # a method word


class Rig:
    """One emulator with SFileSetFilePointer hooked, so the four words the wrapper hands
    over and the value it passes back are what the oracle observes."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.seen = []                # the four words of one SFileSetFilePointer call
        self.answer = 0

        def set_pointer(entry):
            """Record the four words and answer with the case's result."""
            self.seen.append([entry.arg(index) for index in range(4)])
            return self.answer

        machine.hook(SET_FILE_POINTER, set_pointer, 4)   # stdcall: it cleans its own words

    def run(self, handle, offset, first, second, answer):
        """Call the forwarder with one handle, one offset and two stack words."""
        machine = self.machine
        self.seen = []
        self.answer = answer
        result = machine.call(FUNC, first, second, ecx=handle, edx=offset, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "seen": [list(words) for words in self.seen],
            "eax": result & 0xFFFFFFFF,
            "slots": bytes(machine.read(ENTRY_ESP + 4, 8)),   # the two argument slots it left alone
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def model(handle, offset, first, second, answer, mutation=None):
    """What the forwarder should do from the disassembly and the case inputs only."""
    # the words are what the registers and stack slots held: unsigned machine words
    forwarded = [handle & 0xFFFFFFFF, offset & 0xFFFFFFFF, first & 0xFFFFFFFF, second & 0xFFFFFFFF]
    if mutation == "stack_words_swapped":                  # the two stack words exchange places
        forwarded[2], forwarded[3] = forwarded[3], forwarded[2]
    elif mutation == "registers_swapped":                  # EDX's word goes first instead of ECX's
        forwarded[0], forwarded[1] = forwarded[1], forwarded[0]
    elif mutation == "handle_not_from_ecx":                # as if the handle came from EDX
        forwarded[0] = offset
    elif mutation == "stack_words_dropped":                # as if it passed two zero words
        forwarded[2] = 0
        forwarded[3] = 0
    seen_out = [] if mutation == "callee_not_called" else [list(forwarded)]
    if mutation == "callee_called_twice":
        seen_out.append(list(forwarded))

    eax = answer & 0xFFFFFFFF
    if mutation == "result_zeroed":                        # as if the wrapper made its own result
        eax = 0

    slots = struct.pack("<II", first, second)
    if mutation == "argument_slots_zeroed":
        slots = b"\0" * 8

    esp = ESP_AFTER_RET
    if mutation == "stack_words_not_cleaned":              # as if the frame ended on a bare RET
        esp = SP_INIT - 8                                  # it left the two words behind
    return {
        "seen": seen_out,
        "eax": eax,
        "slots": slots,
        "esp": esp,
    }


OBSERVABLES = ("seen", "eax", "slots", "esp")

MUTATIONS = ("stack_words_swapped", "registers_swapped", "handle_not_from_ecx",
             "stack_words_dropped", "callee_not_called", "callee_called_twice",
             "result_zeroed", "argument_slots_zeroed", "stack_words_not_cleaned")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, list) and isinstance(want, list):
        if len(got) != len(want):
            return f"call count got={len(got)} want={len(want)}"
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return (f"call {index} words got=({a[0]:#x},{a[1]:#x},{a[2]:#x},{a[3]:#x}) "
                        f"want=({b[0]:#x},{b[1]:#x},{b[2]:#x},{b[3]:#x})")
        return None
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the model over the callers' shapes of inputs and random ones."""
    rng = random.Random(seed)
    rig = Rig(exe)
    cases = [(HANDLE, OFFSET, FIRST_STACK_WORD, SECOND_STACK_WORD, -1),
             (0, 0, 0, 0, 0xFFFFFFFF), (HANDLE, 0, 0, 0, 0)]
    while len(cases) <= max(count, 6):
        cases.append((rng.getrandbits(32), rng.getrandbits(32),
                      rng.getrandbits(32), rng.randrange(0, 4), rng.getrandbits(32)))
    for case_index, (handle, offset, first, second, answer) in enumerate(cases):
        got = rig.run(handle, offset, first, second, answer)
        want = model(handle, offset, first, second, answer, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} "
                        f"(handle=0x{handle:x}, offset=0x{offset & 0xFFFFFFFF:x}, "
                        f"w1=0x{first:x}, w2=0x{second:x}) {key}: {difference}")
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = 3
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()
