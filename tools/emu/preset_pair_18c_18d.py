# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0067f7a0 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python preset_pair_18c_18d.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0067f7a0

`FUN_0067f7a0` (`0x67f7a0..0x67f7c4`, 37 bytes, `DumpBytes 0x67f7a0 0x67f7c6 0x10`,
2026-12-09):

    0067f7a0  PUSH EBP; MOV EBP,ESP    ; 55 8b ec
    0067f7a3  SUB ESP,0x8              ; 83 ec 08
    0067f7a6  PUSH 0x0                 ; 6a 00     every file: no
    0067f7a8  PUSH 0x2                 ; 6a 02     two presets
    0067f7aa  LEA EAX,[EBP-0x8]        ; 8d 45 f8  the list on its own frame
    0067f7ad  PUSH EAX                 ; 50
    0067f7ae  MOV dword [EBP-0x8],0x18c   ; c7 45 f8 8c 01 00 00
    0067f7b5  MOV dword [EBP-0x4],0x18d   ; c7 45 fc 8d 01 00 00
    0067f7bc  CALL 0x0067f470          ; e8 af fc ff ff   RET 0xc
    0067f7c1  MOV ESP,EBP; POP EBP     ; 8b e5 5d
    0067f7c4  RET                      ; c3

No stack words and a plain `RET`: the frame is torn down with `MOV ESP,EBP`. The
function builds a two element list of the preset ids 0x18c and 0x18d on its own
frame and hands it, with the count 2 and the every-file flag 0, to
`FUN_0067f470(list, n, every_file)` of drlg.md; the answer of that call is
dropped. There is no xref to it.

The callee is hooked, so the oracle checks the list the function builds and the
two flags it passes, and leaves the placement to drlg.md. The hook writes `EAX`,
`ESP` and `EIP` only, and the following `MOV ESP,EBP` makes `ESP` irrelevant, so
the observables that matter are the record of the call and the frame. The
observables of a case: the record of the call with the registers, the three words
and the two dwords the list holds, the 0x1c bytes the frame leaves under the
entry ESP — the return word the `CALL` pushed at index 0x00, the list pointer
at 0x04, the count at 0x08, the flag at 0x0c, the first preset at 0x10, the
second at 0x14 and the saved `EBP` at 0x18 — the 4 bytes at and above the entry ESP
(`RET_MAGIC`, which nothing writes), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`,
`EBP` and the ESP the `RET` leaves, with `EIP == emu.RET_MAGIC`.
`--mutation-check` plants one defect at a time in the model: the words of the
call (`count_is_one`, `every_file_is_one`, `list_is_the_second_word`,
`list_first_is_the_second`, `list_second_is_the_first`,
`first_id_is_the_count`, `second_id_is_the_first`) and the frame and
registers (`frame_omits_return_word`, `saved_ebp_word_missing`,
`ebp_not_restored`, `esp_off_by_four`, `answer_is_zero`).

`d2d` has no counterpart of this wrapper (not compared).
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
FUNC = 0x67F7A0
NAME = "preset_pair_18c_18d"
CALLEE = 0x67F470                     # FUN_0067f470(list, n, every_file), RET 0xc
STOCK = ((FUNC, "558bec83ec086a006a028d45f850", "head"),
         (FUNC + 0x0E, "c745f88c010000", "the first preset id"),
         (FUNC + 0x15, "c745fc8d010000", "the second preset id"),
         (FUNC + 0x1C, "e8affcffff", "the call"),
         (FUNC + 0x21, "8be55dc3", "tail"))
ARGC = 0
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x1C                         # the call return word up to the saved EBP
I_CALL_RET = 0x00                     # the return word the CALL pushed
I_LIST = 0x04                         # the pointer the call carried
I_COUNT = 0x08                        # 2
I_EVERY = 0x0C                        # 0
I_ID_FIRST = 0x10                     # 0x18c, the lower of the two
I_ID_SECOND = 0x14                    # 0x18d
I_SAVED_EBP = 0x18
RET_CALL = FUNC + 0x21                # the word the CALL pushes
FIRST_ID = 0x18C
SECOND_ID = 0x18D
COUNT = 2
EVERY = 0
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and no words
ESP_AFTER_RET = SP_INIT                   # the plain RET pops the return word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(the answer the callee gives, seed): a zero answer, a wide one and one with
    its low half zero, so a dropped or clobbered answer differs. Enumerated before
    the random cases."""
    return ((0, 0), (M32, 1), (0x00007F00, 2), (0x5A5A0000, 3))


def random_case(rng):
    """An answer from anywhere in the dword range."""
    return (rng.getrandbits(32), rng.getrandbits(8))


def run_of(case, mutation=None):
    """(the call the function makes, if any), read off the disassembly."""
    answer, seed = case
    pointer = (ENTRY_ESP - 8 if mutation == "list_is_the_second_word"
               else ENTRY_ESP - 0xC)
    count = 1 if mutation == "count_is_one" else COUNT
    every = EVERY if mutation != "every_file_is_one" else 1
    if mutation == "list_first_is_the_second":
        first = SECOND_ID
    elif mutation == "first_id_is_the_count":
        first = count
    else:
        first = FIRST_ID
    if mutation == "list_second_is_the_first":
        second = first
    elif mutation == "second_id_is_the_first":
        second = FIRST_ID
    else:
        second = SECOND_ID
    incoming = incoming_of(seed)
    record = ("call", incoming["ecx"], incoming["edx"], pointer, pointer,
              count, every, first, second)
    return ((record,), answer)


def frame_image(seed, calls, saved_ebp=True, ret_word=True):
    """The stack under the entry ESP as the call should leave it: the return word
    the `CALL` pushed, the three words it carried, the two preset ids of the list
    and above them the saved `EBP`. The `frame_omits_return_word` defect leaves
    the return word as the rig wrote it."""
    data = bytearray(pattern(WINDOW, seed))
    if saved_ebp:
        data[I_SAVED_EBP:I_SAVED_EBP + 4] = dword(incoming_of(seed)["ebp"])
    for call in calls:
        _, _ecx, _edx, pointer, _eax, count, every, first, second = call
        if ret_word:
            data[I_CALL_RET:I_CALL_RET + 4] = dword(RET_CALL)
        data[I_LIST:I_LIST + 4] = dword(pointer)
        data[I_COUNT:I_COUNT + 4] = dword(count)
        data[I_EVERY:I_EVERY + 4] = dword(every)
        data[I_ID_FIRST:I_ID_FIRST + 4] = dword(first)
        data[I_ID_SECOND:I_ID_SECOND + 4] = dword(second)
    return bytes(data)


def above_image():
    """The word at and above the entry ESP: the return address the caller pushed,
    which nothing writes."""
    return dword(emu.RET_MAGIC)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    answer, seed = case
    incoming = incoming_of(seed)
    calls, callee_answer = run_of(case, mutation)
    if mutation == "answer_is_zero":
        callee_answer = 0
    return {
        "calls": calls,
        "frame": frame_image(seed, calls,
                            saved_ebp=mutation != "saved_ebp_word_missing",
                            ret_word=mutation != "frame_omits_return_word"),
        "above": above_image(),
        "eax": (0 if mutation == "answer_is_zero" else callee_answer) & M32,
        "ebx": incoming["ebx"],
        "ecx": incoming["ecx"],
        "edx": incoming["edx"],
        "esi": incoming["esi"],
        "edi": incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("calls", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("count_is_one", "every_file_is_one", "frame_omits_return_word",
             "list_is_the_second_word", "list_first_is_the_second",
             "list_second_is_the_first", "first_id_is_the_count",
             "second_id_is_the_first", "saved_ebp_word_missing",
             "ebp_not_restored", "esp_off_by_four", "answer_is_zero")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return (f"call {i}: got={left!r} want={right!r} "
                        f"(count {len(got)}/{len(want)})")
        return f"count got={len(got)} want={len(want)}"
    if key in ("frame", "above"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[1]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator with the placement callee hooked; each case refills the stack
    region under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = ()
        self.answer = 0
        machine.hook(CALLEE, self.on_call, 3)

    def on_call(self, machine):
        """Record the registers, the three words and the two dwords of the list."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(3))
        listed = tuple(int.from_bytes(bytes(mu.mem_read(words[0] + 4 * i, 4)), "little")
                       for i in range(2))
        self.seen += (("call", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_EAX))
                      + words + listed,)
        return self.answer

    def run(self, case):
        """(the answer the callee gives, seed): call the function and read back
        what it did and left behind."""
        answer, seed = case
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        self.answer = answer
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        incoming = incoming_of(seed)
        machine.call(FUNC, regs=incoming, limit=CALL_LIMIT)
        result = {"calls": self.seen,
                  "frame": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC))),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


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
