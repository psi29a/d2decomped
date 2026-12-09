# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00469450 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python key_flag_compare.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00469450

A three-way compare of two words, then a tie broken by a flag. `FUN_00469450`
(0x469450..0x469492, 66 bytes, the 34 instructions the Ghidra disassembly of
2026-12-05 decoded), read there:

    PUSH EBP; MOV EBP,ESP
    EDX = [EBP+8]        ; the first argument, a pointer
    EAX = [EDX]          ; its key
    PUSH ESI
    ESI = [EBP+0xc]      ; the second argument, a pointer
    ECX = [ESI]          ; its key
    CMP EAX,ECX; JGE tie_below
    OR  EAX,0xffffffff   ; the first key is smaller: -1
    POP ESI; POP EBP; RET
    tie_below:
    JLE tie              ; the keys are equal
    MOV EAX,1            ; the first key is larger: 1
    POP ESI; POP EBP; RET
    tie:
    CMP dword ptr [EDX + 6],0; JZ flag_only
    MOV EAX,[ESI+6]; NEG EAX; SBB EAX,EAX; NEG EAX; SUB EAX,1
                       ; (b != 0) - 1: 0 when the second flag is not 0, -1 when it is
    POP ESI; POP EBP; RET
    flag_only:
    XOR EAX,EAX; CMP dword ptr [ESI + 6],EAX; POP ESI; SETNZ AL; POP EBP; RET

Both arguments are stack words that the function reads and leaves: it ends on a
plain `RET`, so the caller cleans them. Its frame is the two `PUSH`ed registers
`EBP` and `ESI`, restored by the two `POP`s before each `RET`, and nothing else;
the function is a leaf and calls nothing. Watched memory is the 0x20 bytes from
`entry ESP - 0x10` to `entry ESP + 0x10`, planted as a sentinel pattern: the two
saved registers come back at entry ESP - 4 (`EBP`) and entry ESP - 8 (`ESI`), the
entry ESP holds `RET_MAGIC`, the two argument words above it keep the pointers the
case pushed and the words outside those keep the sentinel. Each of the two
argument blocks (16 bytes, the key at +0, the flag at +6, sentinel elsewhere) is
read back after the call, so a write into an argument shows. The registers kept
are `EBP` and `ESI`, which the two `POP`s restore, and `EAX`, the compare's
answer; `EDX` and `ECX` hold the keys the function loads and are not kept. The
model reads the flag of the first argument on the tie path only, which the fixed
cases reach with that flag at 0, 1, 0x80000000 and 0xffffffff.
`--mutation-check` plants one defect at a time in the model. `d2d` has no
counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
TARGET = 0x469450
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
BLOCK_BYTES = 16              # the key at +0, the flag at +6
KEY = 0
FLAG = 6
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
N_ARGS = 2
ENTRY_ESP = SP_INIT - 4 * (1 + N_ARGS)
ESP_AFTER_RET = ENTRY_ESP + 4  # a plain RET: the two argument words stay for the caller
FRAME_LOW = ENTRY_ESP - 0x10
FRAME_WORDS = 0x20 // 4
I_BELOW = (0x10 - 0x0C) // 4
I_ESI = (0x10 - 8) // 4
I_EBP = (0x10 - 4) // 4
I_RET = 0x10 // 4
I_ARG0 = I_RET + 1
I_ARG1 = I_ARG0 + 1
SAVED_EBP = 0x44444444
SAVED_ESI = 0x22222222
SAVED_EBX = 0x33333333
SAVED_EDI = 0x77777777
IN_ECX = 0x99999999
IN_EDX = 0x88888888
IN_EAX = 0x12345678
ENDS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
FLAGS = (0, 1, 0x80000000, 0xFFFFFFFF)


def signed(word):
    """The dword as the signed CMP reads it."""
    return word - 0x100000000 if word >= 0x80000000 else word


def fixed_cases():
    """The two keys over the ends of the signed dword range, both sides of the
    CMP inclusive, each paired with the eight flag pairs that run all four
    arms of the tie path. A 0 left flag sends the case to 0x469487, whose
    `XOR`/`CMP`/`SETNZ` answers 0 when the right flag is 0 and 1 when it is
    not; a left flag that is not 0 sends it to 0x469478, whose
    `NEG`/`SBB`/`NEG`/`SUB EAX,1` answers -1 when the right flag is 0 and 0
    when it is not. The pairs are (0, 0), (0, 1), (0, 0x80000000), (1, 0),
    (0x80000000, 1), (0xffffffff, 1), (1, 0xffffffff) and
    (0x80000000, 0x80000000), so each flag takes 0, 1, 0x80000000 and
    0xffffffff; the cross product is enumerated before the random cases, 200
    of them. `CMP dword ptr [EDX + 6],0` at 0x469472 and the `JZ` at 0x469476
    are the test the left flag goes through."""
    return tuple((a, b, first, second)
                 for a in ENDS for b in ENDS
                 for first, second in ((0, 0), (0, 1), (0, 0x80000000),
                                       (1, 0), (0x80000000, 1),
                                       (0xFFFFFFFF, 1), (1, 0xFFFFFFFF),
                                       (0x80000000, 0x80000000)))


def random_case(rng):
    """One case in four is a tie, one is the first key larger and one is the first
    key smaller, so each arm is reached; the keys are drawn from the whole signed
    range and the flags are 0 half of the time."""
    roll = rng.getrandbits(2)
    a = rng.getrandbits(32)
    if roll == 0:
        b = a
    elif roll == 1:
        b = (a + 1) & 0xFFFFFFFF
    elif roll == 2:
        b = (a - 1) & 0xFFFFFFFF
    else:
        b = rng.getrandbits(32)
    return (a, b,
            rng.choice(FLAGS) if rng.getrandbits(1) else rng.getrandbits(32),
            rng.choice(FLAGS) if rng.getrandbits(1) else rng.getrandbits(32))


def block_image(key, flag):
    """An argument block as the case plants it: the key at +0, the flag at +6 and
    the sentinel elsewhere."""
    image = bytearray(struct.pack("<4I", SENTINEL, SENTINEL, SENTINEL, SENTINEL))
    image[KEY:KEY + 4] = struct.pack("<I", key)
    image[FLAG:FLAG + 4] = struct.pack("<I", flag)
    return bytes(image)


def block_written(image):
    """A mutant that writes an argument: the block with its key word changed."""
    return image[:KEY] + struct.pack("<I", 0xDEADBEEF) + image[KEY + 4:]


class Rig:
    """One emulator with the two argument blocks and the sentinel frame planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.blocks = tuple(self.machine.alloc(BLOCK_BYTES, zero=False)
                            for _ in range(2))

    def run(self, case):
        """Plant the two blocks and the frame, call the traced function once and
        return what it wrote and left behind."""
        machine = self.machine
        for block, (key, flag) in zip(self.blocks, ((case[0], case[2]),
                                                    (case[1], case[3])), strict=True):
            machine.mu.mem_write(block, block_image(key, flag))
        frame = [SENTINEL] * FRAME_WORDS
        frame[I_ESI] = SAVED_ESI
        frame[I_EBP] = SAVED_EBP
        frame[I_RET] = emu.RET_MAGIC
        frame[I_ARG0] = self.blocks[0]
        frame[I_ARG1] = self.blocks[1]
        machine.mu.mem_write(FRAME_LOW, struct.pack("<%dI" % FRAME_WORDS, *frame))
        machine.call(TARGET, self.blocks[0], self.blocks[1], ecx=IN_ECX, edx=IN_EDX,
                     regs=dict(ebp=SAVED_EBP, esi=SAVED_ESI, ebx=SAVED_EBX,
                               edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        return {
            "frame": machine.read(FRAME_LOW, FRAME_WORDS * 4),
            "blocks": tuple(machine.read(b, BLOCK_BYTES) for b in self.blocks),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
        }


def answer(a, b, first, second, mutation=None):
    """The three-way compare and its tie break, from the disassembly and the case
    alone."""
    left, right = signed(a), signed(b)
    if mutation == "compare_unsigned":
        left, right = a, b                                    # bug: an unsigned CMP
    elif mutation == "operands_swapped":
        left, right = right, left                             # bug: the order reversed
    if left < right:
        return 1 if mutation == "less_returns_one" else 0xFFFFFFFF
    if left > right:
        return 0 if mutation == "greater_returns_zero" else 1
    if mutation == "tie_returns_zero":
        return 0                                       # bug: the tie answer zeroed
    if mutation == "flag0_test_dropped":
        first = 1
    elif mutation == "flag0_test_inverted":
        first = 0
    if first != 0:
        if mutation == "sbb_dropped":
            return 1 if second != 0 else 0                    # bug: the SUB 1 dropped
        if mutation == "flag1_from_first":
            second = first                                    # bug: the other block's flag
        return 0 if second != 0 else 0xFFFFFFFF
    if mutation == "setz_instead_of_setnz":
        return 0 if second != 0 else 1                        # bug: the SETNZ inverted
    return 1 if second != 0 else 0


def plan(blocks, case, mutation=None):
    """What the function should do and leave behind, from the disassembly and the
    case's inputs alone, before any call runs."""
    a, b, first, second = case
    eax = answer(a, b, first, second, mutation)
    if mutation == "returned_zero":
        eax = 0
    elif mutation == "returned_left_key":
        eax = a
    elif mutation == "returned_incoming":
        eax = IN_EAX
    frame = [SENTINEL] * FRAME_WORDS
    frame[I_ESI] = SAVED_ESI
    frame[I_EBP] = SAVED_EBP
    if mutation == "esi_word_sibling":
        frame[I_ESI] = SAVED_EBP
    elif mutation == "ebp_word_dropped":
        frame[I_EBP] = SENTINEL
    elif mutation == "frame_word_written":
        frame[I_BELOW] = a
    frame[I_RET] = emu.RET_MAGIC
    frame[I_ARG0] = blocks[0]
    frame[I_ARG1] = blocks[1]
    if mutation == "arg_word_dropped":
        frame[I_ARG1] = SENTINEL
    elif mutation == "arg_word_sibling":
        frame[I_ARG0], frame[I_ARG1] = blocks[1], blocks[0]
    esp = ESP_AFTER_RET
    if mutation == "esp_plain":
        esp = ENTRY_ESP
    elif mutation == "esp_cleans":
        esp = ESP_AFTER_RET + 4 * N_ARGS
    elif mutation == "esp_arg_left":
        esp = ESP_AFTER_RET + 4
    blocks_after = (block_image(a, first), block_image(b, second))
    if mutation == "blocks_written":
        blocks_after = tuple(block_written(image) for image in blocks_after)
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *frame),
        "blocks": blocks_after,
        "esp": esp,
        "eax": eax,
        "ebp": 0 if mutation == "ebp_not_kept" else SAVED_EBP,
        "esi": SAVED_EBP if mutation == "esi_from_ebp" else
               (0 if mutation == "esi_not_kept" else SAVED_ESI),
        "ebx": 0 if mutation == "ebx_not_kept" else SAVED_EBX,
        "edi": 0 if mutation == "edi_not_kept" else SAVED_EDI,
    }


MUTATIONS = (
    "compare_unsigned", "operands_swapped", "less_returns_one",
    "greater_returns_zero", "tie_returns_zero", "flag0_test_dropped",
    "flag0_test_inverted", "flag1_from_first", "sbb_dropped",
    "setz_instead_of_setnz", "returned_zero", "returned_left_key",
    "returned_incoming", "esi_word_sibling", "ebp_word_dropped",
    "frame_word_written", "arg_word_dropped", "arg_word_sibling",
    "blocks_written", "esp_plain", "esp_cleans", "esp_arg_left",
    "ebp_not_kept", "esi_not_kept", "esi_from_ebp", "ebx_not_kept",
    "edi_not_kept",
)
KEYS = ("frame", "blocks", "esp", "eax", "ebp", "esi", "ebx", "edi")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = plan(rig.blocks, case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_00469450 key_flag_compare "
                        f"inputs={case!r} {key}: got={short(got[key])!r} "
                        f"want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_00469450 key_flag_compare did not "
                    f"return: eip={got['eip']:08x}")
    return None


def short(value):
    """An image is too long to print: show the dwords that differ from the
    sentinel."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    if isinstance(value, tuple) and value and isinstance(value[0], bytes):
        return tuple(short(part) for part in value)
    return value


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
    ran = max(args.count, len(fixed_cases()))
    print(f"ok: {ran} cases for FUN_00469450 key_flag_compare")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_00469450.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()