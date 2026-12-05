# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045fbc0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python frame_pair_draw.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045fbc0

0x45fbc0..0x45fc5b (155 bytes, 44 instructions), disassembled 2026-12-05:

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x48
    PUSH 0x48; LEA EAX,[EBP-0x48]; PUSH 0; PUSH EAX; CALL 0x681ef0; ADD ESP,0xc
    CMP dword ptr [EBP+8],0; JZ pick_b
    MOV ECX,[0x7a523c]; MOV [EBP-0x14],ECX; JMP drawn
    pick_b:
    MOV EDX,[0x7a5244]; MOV [EBP-0x14],EDX
    drawn:
    MOV ECX,[0x7a2858]; PUSH 0; PUSH 5; PUSH -1; MOV EAX,0x148; SUB EAX,[0x7a285c]
    ADD ECX,0xbc; PUSH EAX; PUSH ECX; LEA EDX,[EBP-0x48]; PUSH EDX
    MOV dword ptr [EBP-8],0; MOV dword ptr [EBP-0x48],0; CALL 0x4f6480
    MOV ECX,[0x7a2858]; PUSH 0; PUSH 5; PUSH -1; MOV EAX,0x148; SUB EAX,[0x7a285c]
    ADD ECX,0x1bc; PUSH EAX; PUSH ECX; LEA EDX,[EBP-0x48]; PUSH EDX
    MOV dword ptr [EBP-0x48],1; CALL 0x4f6480
    MOV ESP,EBP; POP EBP; RET 4

`ECX`/`EDX` carry nothing in: the one argument is the stack word `first` (argument
on the stack, cleaned by the function, `ret 4`), read through `[ebp+8]`. The frame
is a 0x48-byte buffer at `ebp-0x48` that `0x681ef0` (the memset, a plain `RET`, so
the caller cleans its three words with `ADD ESP,0xc`) fills with the byte it is
given, 0. A non-zero `first` stores `DAT_007a523c` at buffer `+0x34`, a zero `first`
stores `DAT_007a5244` there. Both draws take six stack words the callee pops
(`0x4f6480` pops 6, so no `ADD ESP` follows): the buffer, `DAT_007a2858 + 0xbc`
then `+ 0x1bc`, `0x148 - DAT_007a285c` (an unsigned subtraction), `0xffffffff`, 5
and 0. The buffer word at `+0` is stored 0 before the first draw and 1 before the
second, and buffer `+0x40` is stored 0 before the first one.

Watched memory is the 0xb0 bytes from `entry ESP - 0x70` to `entry ESP + 0x40`,
written as a sentinel pattern before the call: the last draw's return address and
its six words at -0x68..-0x64, the buffer's 18 dwords at -0x4c..-0x08, the saved
EBP at -0x04, the return address at the entry ESP, the argument word above it and
a sentinel elsewhere. The registers kept are EBP (restored by `MOV ESP,EBP; POP
EBP`), ESI and EDI (not touched) and EAX, which the last draw's answer leaves. The
ESP the call leaves is the entry ESP + 8: the `ret 4` pops the return address and
the argument word. The four globals are read, not written, and are checked after
the call and before they are restored. `--mutation-check` plants one defect at a
time in the model. `d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45FBC0
MEMSET = 0x681EF0             # memset(buf, byte, count), a plain RET
DRAW = 0x4F6480               # the frame draw: six stack words the callee pops
BASE = 0x7A2858               # DAT_007a2858, added to 0xbc and to 0x1bc
TOP = 0x7A285C                # DAT_007a285c, subtracted from 0x148
PICK_A = 0x7A523C             # the word stored at buffer +0x34 when first is nonzero
PICK_B = 0x7A5244             # the word stored there when first is 0
GLOBALS = (BASE, TOP, PICK_A, PICK_B)
X_OFFSETS = (0xBC, 0x1BC)
BUFFER_SIZE = 0x48
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8        # emu.call pushes RET_MAGIC and the one stack argument
ESP_AFTER_RET = ENTRY_ESP + 8  # POP EBP and RET 4: the argument word too
FRAME_LOW = ENTRY_ESP - 0x70
FRAME_WORDS = 0xB0 // 4        # up to ENTRY_ESP + 0x40
BUFFER = ENTRY_ESP - 0x4C      # ebp - 0x48 with ebp = ENTRY_ESP - 4
# the dword index of each slot of the frame, from FRAME_LOW
I_SITE2 = (0x70 - 0x68) // 4   # the return address of the last draw call
I_ARGS = I_SITE2 + 1           # the last draw's six words, +0x64 down to +0x50
I_BUFFER = (0x70 - 0x4C) // 4
I_SAVED_EBP = I_BUFFER + BUFFER_SIZE // 4
I_RET = I_BUFFER + BUFFER_SIZE // 4 + 1     # the entry ESP itself
SAVED_EBP = 0x44444444        # the incoming EBP, pushed and popped
SAVED_ESI = 0x22222222        # the incoming ESI, not touched
SAVED_EDI = 0x55555555        # the incoming EDI, not touched
IN_EAX = 0x12345678           # the incoming EAX, overwritten by the last draw
# the two sides of the CMP [ebp+8] and the ends of the dword
FIRSTS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
# (first, base, top, the word of DAT_007a523c, the word of DAT_007a5244)
FIXED = (
    (1, 0x100, 0xFFFFFFC4, 0x11111111, 0x22222222),
    (0, 0x100, 0xFFFFFFC4, 0x33333333, 0x44444444),
    (0, 0, 0, 0, 0),
    (1, 0, 0, 0, 0),
    (0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF, 0x80000000),
    (0x80000000, 0x80000000, 0x80000000, 1, 2),
    (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0),
    (1, 1, 1, 3, 7),
    (0, 0x300, 0xFFFFFFFF, 0x5A5A5A5A, 0x12345678),
    (1, 0x300, 0xFFFFFFFF, 0x12345678, 0x5A5A5A5A),
    (0, 0x200, 5, 0x0F0F0F0F, 0xF0F0F0F0),
    (1, 0x200, 5, 0xF0F0F0F0, 0x0F0F0F0F),
)


class Rig:
    """One emulator with the four globals planted and the frame watched."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.saved_globals = tuple(self.machine.r32(address) for address in GLOBALS)
        self.memsets = ()
        self.draws = ()
        self.answers = ()
        self.machine.hook(MEMSET, self.on_memset, 0)
        self.machine.hook(DRAW, self.on_draw, 6)

    def on_memset(self, e):
        """0x681ef0: records the return address it is entered with and the three
        words it takes, fills the count bytes with the byte, and returns the buffer."""
        buf, byte, count = e.arg(0), e.arg(1), e.arg(2)
        self.memsets += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)), buf, byte, count),)
        e.mu.mem_write(buf, bytes([byte & 0xFF]) * count)
        return buf

    def on_draw(self, e):
        """0x4f6480: records the return address it is entered with and the six
        words it takes, and answers one word per call taken from the case."""
        self.draws += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),)
                       + tuple(e.arg(i) for i in range(6)),)
        return self.answers[len(self.draws) - 1]

    def run(self, first, base, top, pick_a, pick_b, answers):
        """Plant the globals and the sentinel frame, call the traced function once
        and return what it wrote and left behind."""
        machine = self.machine
        for address, value in zip(GLOBALS, (base, top, pick_a, pick_b)):
            machine.w32(address, value)
        machine.mu.mem_write(FRAME_LOW, struct.pack("<%dI" % FRAME_WORDS,
                                                    *([SENTINEL] * FRAME_WORDS)))
        self.memsets = ()
        self.draws = ()
        self.answers = answers
        machine.call(FUNC, first, ecx=0x99999999, edx=0x88888888,
                     regs=dict(ebp=SAVED_EBP, esi=SAVED_ESI, edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        left = tuple(machine.r32(address) for address in GLOBALS)
        for address, value in zip(GLOBALS, self.saved_globals):
            machine.w32(address, value)
        return {
            "frame": machine.read(FRAME_LOW, FRAME_WORDS * 4),
            "memsets": self.memsets,
            "draws": self.draws,
            "left": left,
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
        }


def fixed_cases():
    """The cases of FIXED with two answers each: the stack word takes each arm
    with 0 and 1 and reaches the ends of the dword on the nonzero side, and the
    three globals run over 0, 1 and the ends of the dword."""
    return [(case, (0xAAAA0001, 0xBBBB0002)) for case in FIXED]


def random_case(rng):
    """The stack word 0 half of the time, so both arms of the CMP are reached; the
    globals run over the ends of the dword, so the two x words, the y word and the
    buffer word at +0x34 each take their ends."""
    ends = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    first = 0 if rng.getrandbits(1) == 0 else rng.choice(FIRSTS[1:])
    if rng.getrandbits(4) == 0:
        first = rng.getrandbits(32)
    words = tuple(rng.choice(ends) if rng.getrandbits(2) else rng.getrandbits(32)
                  for _ in range(4))
    answers = tuple(rng.getrandbits(32) for _ in range(2))
    return ((first,) + words, answers)


def frame_model(case, answers, mutation=None):
    """The 0xb0 bytes of the frame the function should leave, from the disassembly
    and the case's inputs."""
    first, base, top, pick_a, pick_b = case
    picked = pick_a if first != 0 else pick_b
    if mutation == "picked_global_swapped":
        picked = pick_b if first != 0 else pick_a      # bug: the other global
    elif mutation == "picked_global_zero":
        picked = 0                                     # bug: the word dropped
    buffer = [0] * (BUFFER_SIZE // 4)
    if mutation == "memset_dropped":
        buffer = [SENTINEL] * len(buffer)              # bug: the fill not applied
    elif mutation == "memset_size_sibling":
        buffer = [SENTINEL] + buffer[1:]               # bug: 0x44 bytes filled
    elif mutation == "memset_fill_one":
        buffer = [0xFF] * len(buffer)                  # bug: another fill byte
    if mutation == "picked_store_dropped":
        buffer[0x34 // 4] = SENTINEL                   # bug: no store at +0x34
    else:
        buffer[0x34 // 4] = picked
    if mutation == "frame_word_dropped":
        buffer[0x40 // 4] = SENTINEL                   # bug: no store at +0x40
    else:
        buffer[0x40 // 4] = 0
    if mutation == "word_one_is_zero":
        buffer[0] = 0                                  # bug: the second setup stores 0
    else:
        buffer[0] = 1
    y = (0x148 - top) & 0xFFFFFFFF
    if mutation == "y_sign_dropped":
        y = (0x148 + top) & 0xFFFFFFFF                # bug: the SUB read as an ADD
    elif mutation == "y_from_base":
        y = (0x148 - base) & 0xFFFFFFFF               # bug: the wrong global
    elif mutation == "y_constant":
        y = 0x148                                      # bug: the global not read
    x = ((base + X_OFFSETS[0]) & 0xFFFFFFFF, (base + X_OFFSETS[1]) & 0xFFFFFFFF)
    if mutation == "x_offset_sibling":
        x = (x[1], x[1])                               # bug: the sibling's offset twice
    elif mutation == "x_offsets_swapped":
        x = (x[1], x[0])                               # bug: the two draws swapped
    elif mutation == "x_no_offset":
        x = (base, base)                               # bug: the ADD dropped
    alpha, kind, palette = 0xFFFFFFFF, 5, 0
    if mutation == "alpha_zero":
        alpha = 0                                      # bug: -1 read as 0
    elif mutation == "kind_four":
        kind = 4                                       # bug: the sibling's draw type
    elif mutation == "palette_one":
        palette = 1                                    # bug: the palette word
    buffer_arg = BUFFER
    if mutation == "buffer_pointer_off":
        buffer_arg = BUFFER + 4                        # bug: the wrong buffer offset
    words = [SENTINEL] * FRAME_WORDS
    site_two = 0x45FC55
    if mutation == "draw_site_sibling":
        site_two = 0x45FC26                            # bug: the first call's site
    words[I_SITE2] = SENTINEL if mutation == "site_dropped" else site_two
    # both draws push at the same six slots, so the second call's words are there
    for index, value in enumerate((buffer_arg, x[1], y, alpha, kind, palette)):
        words[I_ARGS + index] = value
    for index, value in enumerate(buffer):
        words[I_BUFFER + index] = value
    words[I_SAVED_EBP] = SENTINEL if mutation == "ebp_not_pushed" else SAVED_EBP
    words[I_RET] = emu.RET_MAGIC
    words[I_RET + 1] = SENTINEL if mutation == "arg_word_dropped" else first
    return struct.pack("<%dI" % FRAME_WORDS, *words)


def calls_model(case, answers, mutation=None):
    """The memset log and the two draw logs, computed from the disassembly and the
    case's inputs before any call runs."""
    first, base, top, pick_a, pick_b = case
    if mutation == "calls_empty":
        return ((), ())
    if mutation == "memset_dropped":
        memsets = ()
    else:
        memsets = ((0x45FBD3, BUFFER, 0, BUFFER_SIZE),)
        if mutation == "memset_size_sibling":
            memsets = ((0x45FBD3, BUFFER, 0, 0x44),)
    y = (0x148 - top) & 0xFFFFFFFF
    if mutation == "y_sign_dropped":
        y = (0x148 + top) & 0xFFFFFFFF
    elif mutation == "y_from_base":
        y = (0x148 - base) & 0xFFFFFFFF
    elif mutation == "y_constant":
        y = 0x148
    x = ((base + X_OFFSETS[0]) & 0xFFFFFFFF, (base + X_OFFSETS[1]) & 0xFFFFFFFF)
    if mutation == "x_offset_sibling":
        x = (x[1], x[1])
    elif mutation == "x_offsets_swapped":
        x = (x[1], x[0])
    elif mutation == "x_no_offset":
        x = (base, base)
    alpha, kind, palette = 0xFFFFFFFF, 5, 0
    if mutation == "alpha_zero":
        alpha = 0
    elif mutation == "kind_four":
        kind = 4
    elif mutation == "palette_one":
        palette = 1
    buffer_arg = BUFFER
    if mutation == "buffer_pointer_off":
        buffer_arg = BUFFER + 4
    sites = (0x45FC26, 0x45FC55)
    if mutation == "draw_site_sibling":
        sites = (sites[0], sites[0])
    if mutation == "site_dropped":
        sites = (sites[0], SENTINEL)
    draws = tuple((sites[call], buffer_arg, x[call], y, alpha, kind, palette)
                  for call in range(2))
    if mutation == "draw_call_duplicated":
        draws = (draws[0], draws[0])                   # bug: the first call twice
    return (memsets, draws)


def model(case, answers, mutation=None):
    """What the function should do and leave behind."""
    _, _, top, _, _ = case
    memsets, draws = calls_model(case, answers, mutation)
    eax = answers[1]
    if mutation == "returned_first":
        eax = answers[0]                               # bug: the first draw's answer
    elif mutation == "returned_zero":
        eax = 0                                        # bug: EAX cleared
    elif mutation == "returned_incoming":
        eax = IN_EAX                                   # bug: EAX left alone
    esp = ESP_AFTER_RET
    if mutation == "esp_ret_plain":
        esp = ESP_AFTER_RET - 4                        # bug: the ret 4 read as a RET
    elif mutation == "esp_ret_cleans_two":
        esp = ESP_AFTER_RET + 4                        # bug: the argument read as two
    elif mutation == "esp_no_mov_esp":
        esp = ESP_AFTER_RET - BUFFER_SIZE              # bug: MOV ESP,EBP dropped
    return {
        "frame": frame_model(case, answers, mutation),
        "memsets": memsets,
        "draws": draws,
        "left": (case[1], case[2], case[3], case[4]),   # the globals are read, not written
        "esp": esp,
        "eax": eax,
        "ebp": 0 if mutation == "ebp_not_restored" else SAVED_EBP,
        "esi": SAVED_ESI,
        "edi": SAVED_EDI,
    }


MUTATIONS = (
    "memset_dropped", "memset_size_sibling", "memset_fill_one", "picked_global_swapped",
    "picked_global_zero", "picked_store_dropped", "frame_word_dropped", "word_one_is_zero",
    "y_sign_dropped", "y_from_base", "y_constant", "x_offset_sibling", "x_offsets_swapped",
    "x_no_offset", "alpha_zero", "kind_four", "palette_one", "buffer_pointer_off",
    "draw_site_sibling", "site_dropped", "calls_empty", "draw_call_duplicated",
    "returned_first", "returned_zero", "returned_incoming", "ebp_not_restored",
    "ebp_not_pushed", "arg_word_dropped", "esp_ret_plain", "esp_ret_cleans_two",
    "esp_no_mov_esp",
)

KEYS = ("frame", "memsets", "draws", "left", "esp", "eax", "ebp", "esi", "edi")


def check(seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        inputs, answers = case
        got = RIG.run(*inputs, answers=answers)
        want = model(inputs, answers, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={short(got[key])!r} want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def short(value):
    """A frame image is too long to print: show the dwords that differ from the
    sentinel."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    return value


RIG = None


def main():
    global RIG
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
    RIG = Rig(str(exe))
    difference = check(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} frame_pair_draw")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()