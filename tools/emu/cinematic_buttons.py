# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00434380, FUN_004343e0, FUN_00434440 and FUN_004344a0 on game.exe 1.14d,
against a model written from their disassembly.

Run: cd tools/emu && .venv/bin/python cinematic_buttons.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00434380
# gaps-runs: FUN_004343e0
# gaps-runs: FUN_00434440
# gaps-runs: FUN_004344a0

`FUNCS` holds one row per traced copy of this body, each with the movie string
it hands to the movie call, so a further copy joins with one more row. The
four disassemblies of 2026-12-05 (0x434380..0x4343d5, 0x4343e0..0x434435,
0x434440..0x434495, 0x4344a0..0x4344f5) give 28 instructions each and match
with the jump targets taken relative to each function's own start, the
`MOV EBX` immediate being the only difference (0x6d4bc4, 0x6d4be4, 0x6d4c04,
0x6d4c24 - the strings `%s\\video\\%s\\Act02start%s.bik`, `..Act03start..`,
`..Act04start..`, `..Act04end..`).

    PUSH EBP ; MOV EBP,ESP
    CALL 0x004fad70                        ; no argument, RET
    PUSH 0x0 ; XOR EDX,EDX ; MOV ECX,0x431a00
    CALL 0x004fad10                        ; fastcall + one stack word, RET 4
    TEST EAX,EAX ; JNZ play
      CALL 0x004fad70                     ; the same, once more
      MOV EAX,[0x007795d4] ; PUSH EAX ; PUSH 0x0
      MOV EDX,0x4342e0 ; MOV ECX,0x434220
      CALL 0x004faec0                     ; fastcall + two stack words, RET 8
      XOR EAX,EAX ; POP EBP ; RET 0x4
    play: MOV ECX,[EBP + 0x8] ; PUSH EBX ; PUSH ECX ; MOV EBX,<movie>
          CALL 0x00431870                 ; cinematic_play, RET 4
          MOV EAX,0x1 ; POP EBX ; POP EBP ; RET 0x4

`0x4fad70`, `0x4fad10` and `0x4faec0` have no names.tsv row, so the rows below
cite them by address; `0x431870` is `cinematic_play` (names.tsv). `0x4fad70`
takes no argument: it reads its own globals. The one word `0x4fad10` answers
picks the arm. With 0 the function closes again and runs the disc prompt pair
`0x434220` (ECX) / `0x4342e0` (EDX) with the pushed 0 first and the record at
`DAT_007795d4` second, then gives 0 without touching the argument. With any
other answer it takes the argument into `cinematic_play`, in ECX and as its one
stack word, with EBX holding that copy's movie string across the call, and
gives 1. Nothing is stored: the function reads `DAT_007795d4` and writes no
memory of its own, and the play arm saves and restores EBX.

The four callees are hooked (`machine.hook`, 0, 1, 2 and 1 stack words: the
two closes pop nothing, `0x4fad10` and `cinematic_play` their one word,
`0x4faec0` its two). Each answers a fresh per-case value; only the
`0x4fad10` answer is propagated, the rest the function drops.

The observables of a case are the calls with the registers and stack words each
callee is entered with plus the return address of its call site, `EAX`, `EBX`,
`EBP`, `ESP`, the record global and the dword after it, a watched block with a
guard on each side, and the stack region. XrefsTo: no code reference
(2026-12-05); the image holds a dword naming the function at 0x709720 and
0x709930 for 0x434380, 0x709750 / 0x709960 for 0x4343e0, 0x709780 /
0x709990 for 0x434440 and 0x7097b0 / 0x7099c0 for 0x4344a0 (image scan,
2026-12-05). The fixed cases put the
`0x4fad10` answer at 0 and at the low, the high and both signed extremes of the
other arm, the argument at 0 and its extremes, the record at 0 and at watched
blocks, and EBX / EBP at 0 and at values unlike the movie string;
`--mutation-check` plants one defect at a time in the model.

`d2d` has the video list behind the same buttons, `kCinematicVideo`
(apps/d2d/frontend/frontend.hpp:177).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNCS = (
    (0x434380, "cinematic_button_act02_start", 0x6D4BC4),
    (0x4343E0, "cinematic_button_act03_start", 0x6D4BE4),
    (0x434440, "cinematic_button_act04_start", 0x6D4C04),
    (0x4344A0, "cinematic_button_act04_end", 0x6D4C24),
)
MOVIES = (0x6D4BC4, 0x6D4BE4, 0x6D4C04, 0x6D4C24)   # the family's movie strings
CLOSE = 0x4FAD70              # no argument, RET
ASK = 0x4FAD10                # fastcall (ECX, EDX) + one stack word, RET 4
PROMPT = 0x4FAEC0             # fastcall (ECX, EDX) + two stack words, RET 8
PLAY = 0x431870               # cinematic_play, fastcall + one stack word, RET 4
ASK_THIS = 0x431A00           # the handler 0x4fad10 is entered with
PROMPT_THIS = 0x434220        # 0x4faec0's ECX
PROMPT_THAT = 0x4342E0        # 0x4faec0's EDX
RECORD = 0x7795D4             # DAT_007795d4, the record the prompt arm reads
# the call sites, relative to the function's own start (the copies agree)
RET_CLOSE1, RET_ASK = 0x8, 0x16
RET_CLOSE2, RET_PROMPT, RET_PLAY = 0x1F, 0x36, 0x4B
M32 = 0xFFFFFFFF
SLOTS = 8                              # dwords of watched block
BLOCK = 4 * SLOTS
GUARD = 0x40                           # bytes on each side that nothing may touch
SENTINEL = 0x5A5A5A5A                  # the dword after the record
BELOW = 0x40                           # bytes of stack region watched under ESP
FRAME = 0x50                           # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8                # emu.call pushes RET_MAGIC and the argument
ESP_AFTER_RET = SP_INIT                # RET 4 over the frame and the argument
OFF_RET, OFF_ARG = 0x38, 0x3C          # RET_MAGIC and the argument in the region
# the slots the function's own pushes and calls leave behind (a pop reads a
# slot, it does not clear it), relative to the region's start
OFF_EBP_SAVE, OFF_SAVE_SLOT = 0x34, 0x30      # PUSH EBP, then PUSH EBX/record
OFF_ARG_WORD, OFF_CALL_SLOT = 0x2C, 0x28      # the second push, the CALL's word
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the watched block, the record and the stack."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK + 2 * GUARD)
        self.watched = self.block + GUARD
        self.machine.hook(CLOSE, self.on_close, 0)
        self.machine.hook(ASK, self.on_ask, 1)
        self.machine.hook(PROMPT, self.on_prompt, 2)
        self.machine.hook(PLAY, self.on_play, 1)
        self.calls = None
        self.answers = None
        self.closes = 0

    def site(self, e):
        """The return address the call site pushed: the hook runs on the stub."""
        mu = self.machine.mu
        return self.machine.r32(mu.reg_read(UC_X86_REG_ESP))

    def on_close(self, e):
        self.calls.append(("close", self.site(e)))
        value = self.answers[self.closes]
        self.closes += 1
        return value

    def on_ask(self, e):
        mu = self.machine.mu
        self.calls.append(("ask", mu.reg_read(UC_X86_REG_ECX),
                           mu.reg_read(UC_X86_REG_EDX), e.arg(0), self.site(e)))
        return self.answers[2]

    def on_prompt(self, e):
        mu = self.machine.mu
        self.calls.append(("prompt", mu.reg_read(UC_X86_REG_ECX),
                           mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1),
                           self.site(e)))
        return self.answers[3]

    def on_play(self, e):
        mu = self.machine.mu
        self.calls.append(("play", mu.reg_read(UC_X86_REG_ECX),
                           mu.reg_read(UC_X86_REG_EBX), e.arg(0), self.site(e)))
        return self.answers[4]

    def run(self, func, case):
        """(argument, record, ebx_in, ebp_in, answers, seed): set the record,
        call FUN_ and return what it did and left behind."""
        (argument, record, ebx_in, ebp_in, answers, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answers, self.closes, self.calls = answers, 0, []
        machine.mu.mem_write(self.block, pattern(BLOCK + 2 * GUARD, seed & 0x7F))
        machine.w32(RECORD, record)
        machine.w32(RECORD + 4, SENTINEL)
        machine.mu.mem_write(SP_INIT - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(func, argument, regs={"ebx": ebx_in, "ebp": ebp_in},
                     limit=CALL_LIMIT)
        return {
            "calls": list(self.calls),
            "image": bytes(machine.read(self.block, BLOCK + 2 * GUARD)),
            "globals": (machine.r32(RECORD), machine.r32(RECORD + 4)),
            "frame": bytes(machine.read(SP_INIT - BELOW, FRAME)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def frame_image(writes, seed):
    """The stack region as the case should leave it: the pre-call pattern with
    the return address and the argument emu.call put there."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    for offset in sorted(writes):
        data[offset:offset + 4] = struct.pack('<I', writes[offset] & MASK)
    return bytes(data)


def block_image(seed):
    """The watched block with its guards, as the call should leave it."""
    return pattern(BLOCK + 2 * GUARD, seed & 0x7F)


def poke(image, offset):
    """The image with one zero byte written where the mutant claims a write."""
    data = bytearray(image)
    data[offset] = 0
    return bytes(data)


ASK_ANSWERS = (0, 1, 2, 0x7FFFFFFF, 0x80000000, M32)   # the JNZ, both sides
ARGUMENTS = (0, 1, 0x7FFFFFFF, 0x80000000, M32)
# (0x4fad10 answer, argument, record, EBX, EBP): the answer on both sides of the
# test including its signed extremes, the argument at 0 and at each extreme, the
# record at 0 and at watched dwords, EBX at 0 and at values unlike the movie
# string, EBP at 0 and at plausible frame values.
FIXED = (
    (0, 0, 0, 0, 0),
    (0, M32, "watched", M32, 0x7FFE1234),
    (0, 0x80000000, "none", 0x12345678, 0x7FFE0000),
    (0, 1, "watched4", 0, 0x7FFE0004),
    (0, 0x7FFFFFFF, "watched", 0x6D4BC4, 0),
    (1, 0, "none", 0, 0),
    (1, M32, "watched", 0x12345678, 0x7FFE1234),
    (2, 0x80000000, "watched4", M32, 0x7FFE0000),
    (0x7FFFFFFF, 1, "none", 0x12345678, 0x7FFE0004),
    (0x80000000, 0, "watched", 0, 0x7FFE1234),
    (M32, 0x7FFFFFFF, "none", 0x6D4BC4, 0),
)


def record_of(rig, choice):
    """The record word a fixed case names: a number as written, 0, a watched
    dword or the block's first dword."""
    if isinstance(choice, int):
        return choice
    return {"none": 0, "watched": rig.watched, "watched4": rig.watched + 4,
            "block": rig.block}[choice]


def fixed_cases(rig):
    """(argument, record, ebx_in, ebp_in, answers, seed) for each fixed row;
    the four callee answers are fresh per case and the third is the arm's."""
    return [(argument, record_of(rig, record), ebx, ebp,
             (0x10000 + index, 0x20000 + index, ask, 0x30000 + index,
              0x40000 + index), index)
            for index, (ask, argument, record, ebx, ebp) in enumerate(FIXED)]


def random_case(rng, rig):
    """A non-zero answer four times out of five, so the play arm is the common
    path, with 0, the signed extremes and plain random values now and then."""
    ask = 0 if rng.randrange(5) == 0 else rng.choice(
        [M32, 0x80000000, 0x7FFFFFFF] if rng.randrange(4) == 0
        else [rng.getrandbits(31) | 1, rng.getrandbits(32)])
    argument = 0 if rng.randrange(4) == 0 else rng.getrandbits(32)
    record = rng.choice([0, rig.watched, rig.watched + 4, rig.block,
                         rng.getrandbits(32)])
    answers = [rng.getrandbits(32) for _ in range(5)]
    answers[2] = ask
    return (argument, record,
            rng.choice([0, 0x12345678, M32, rng.getrandbits(32)]),
            rng.choice([0, 0x7FFE1234, rng.getrandbits(32)]),
            tuple(answers), rng.getrandbits(8))


def model(row, case, mutation=None):
    """What the traced copy should do, from the disassembly and the case only."""
    func, name, movie = row
    (argument, record, ebx_in, ebp_in, answers, seed) = case
    sites = (func + RET_CLOSE1, func + RET_ASK, func + RET_CLOSE2,
             func + RET_PROMPT, func + RET_PLAY)
    ask_answer = answers[2]
    zero = ask_answer == 0
    if mutation == "test_inverted":
        zero = not zero
    elif mutation == "test_against_one":
        zero = ask_answer != 1
    elif mutation == "test_low_word":
        zero = (ask_answer & 0xFFFF) == 0
    elif mutation == "test_high_bit_only":
        zero = (ask_answer & M32) != 0x80000000
    ask_ecx, ask_edx, ask_word = ASK_THIS, 0, 0
    if mutation == "ask_handler_wrong":
        ask_ecx = ASK_THIS + 4
    elif mutation == "ask_handler_sibling":
        ask_ecx = PROMPT_THIS
    elif mutation == "ask_handler_is_movie":
        ask_ecx = movie
    elif mutation == "ask_edx_one":
        ask_edx = 1
    elif mutation == "ask_word_one":
        ask_word = 1
    elif mutation == "ask_word_is_record":
        ask_word = record
    calls = []
    if mutation != "close_first_dropped":
        calls.append(("close", sites[0]))
    calls.append(("ask", ask_ecx, ask_edx, ask_word, sites[1]))
    if zero:
        if mutation != "close_second_dropped":
            calls.append(("close", sites[2]))
        prompt_ecx, prompt_edx = PROMPT_THIS, PROMPT_THAT
        prompt_first, prompt_second = 0, record
        if mutation == "prompt_handler_sibling":
            prompt_ecx = PROMPT_THAT
        elif mutation == "prompt_handlers_swapped":
            prompt_ecx, prompt_edx = prompt_edx, prompt_ecx
        elif mutation == "prompt_handler_is_record":
            prompt_ecx = record
        elif mutation == "prompt_args_swapped":
            prompt_first, prompt_second = prompt_second, prompt_first
        elif mutation == "prompt_record_dropped":
            prompt_second = 0
        elif mutation == "prompt_first_word_one":
            prompt_first = 1
        elif mutation == "prompt_second_offset":
            prompt_second = (record + 4) & MASK
        if mutation != "prompt_not_called":
            calls.append(("prompt", prompt_ecx, prompt_edx, prompt_first,
                          prompt_second, sites[3]))
        if mutation == "prompt_called_twice":
            calls.append(("prompt", PROMPT_THIS, PROMPT_THAT, 0, record,
                          sites[3]))
        eax = 1 if mutation == "return_one_in_prompt_arm" else 0
        ebx = ebx_in
    else:
        if mutation == "close_second_added":
            calls.append(("close", sites[2]))
        play_ecx, play_word, play_ebx = argument, argument, movie
        if mutation == "play_ecx_dropped":
            play_ecx = 0
        elif mutation == "play_ecx_is_ebx":
            play_ecx = ebx_in
        elif mutation == "play_word_dropped":
            play_word = 0
        elif mutation == "play_word_plus_one":
            play_word = (argument + 1) & MASK
        elif mutation == "play_ebx_dropped":
            play_ebx = 0
        elif mutation == "play_ebx_sibling":
            play_ebx = next(m for m in MOVIES if m != movie)
        elif mutation == "play_ebx_plus_one":
            play_ebx = (movie + 1) & MASK
        if mutation != "play_not_called":
            calls.append(("play", play_ecx, play_ebx, play_word, sites[4]))
        eax = 0 if mutation == "return_zero_in_play_arm" else 1
        if mutation == "return_movie_value":
            eax = movie
        ebx = movie if mutation == "ebx_not_restored" else ebx_in
    # the frame the call leaves: the pattern with the words its pushes and its
    # calls left in the slots they used
    writes = {OFF_RET: emu.RET_MAGIC, OFF_ARG: argument,
              OFF_EBP_SAVE: ebp_in,
              OFF_CALL_SLOT: func + (RET_PROMPT if zero else RET_PLAY)}
    if zero:
        writes[OFF_ARG_WORD], writes[OFF_SAVE_SLOT] = 0, record
    else:
        writes[OFF_ARG_WORD], writes[OFF_SAVE_SLOT] = argument, ebx_in
        if mutation == "frame_saved_ebx_is_movie":
            writes[OFF_SAVE_SLOT] = movie
    if mutation == "frame_argument_clobbered":
        writes[OFF_ARG_WORD] = 0
    elif mutation == "frame_call_slot_dropped":
        del writes[OFF_CALL_SLOT]
    elif mutation == "frame_ebp_save_dropped":
        del writes[OFF_EBP_SAVE]
    globals_after = (record, SENTINEL)
    if mutation == "record_global_clobbered":
        globals_after = (0, SENTINEL)
    elif mutation == "record_neighbour_clobbered":
        globals_after = (record, 0)
    image = block_image(seed)
    if mutation == "heap_guard_written":
        image = poke(image, GUARD // 2)
    elif mutation == "heap_top_guard_written":
        image = poke(image, BLOCK + GUARD + GUARD // 2)
    ebp = 0 if mutation == "ebp_not_restored" else ebp_in
    esp = ESP_AFTER_RET
    if mutation == "ret_word_not_popped":
        esp = ESP_AFTER_RET - 4
    elif mutation == "extra_word_popped":
        esp = ESP_AFTER_RET + 4
    return {"calls": calls, "image": image, "globals": globals_after,
            "frame": frame_image(writes, seed), "eax": eax, "ebx": ebx,
            "ebp": ebp, "esp": esp, "eip": emu.RET_MAGIC}


MUTATIONS = ("test_inverted", "test_against_one", "test_low_word",
             "test_high_bit_only", "close_first_dropped", "close_second_dropped",
             "close_second_added", "prompt_called_twice", "ask_handler_wrong",
             "ask_handler_sibling", "ask_handler_is_movie", "ask_edx_one",
             "ask_word_one", "ask_word_is_record", "prompt_handler_sibling",
             "prompt_handlers_swapped", "prompt_handler_is_record",
             "prompt_args_swapped", "prompt_record_dropped",
             "prompt_first_word_one", "prompt_second_offset", "prompt_not_called",
             "play_ecx_dropped", "play_ecx_is_ebx", "play_word_dropped",
             "play_word_plus_one", "play_not_called", "play_ebx_dropped",
             "play_ebx_sibling", "play_ebx_plus_one", "return_zero_in_play_arm",
             "return_one_in_prompt_arm", "return_movie_value", "ebx_not_restored",
             "ebp_not_restored", "ret_word_not_popped", "extra_word_popped",
             "record_global_clobbered", "record_neighbour_clobbered",
             "frame_argument_clobbered", "frame_call_slot_dropped",
             "frame_ebp_save_dropped", "frame_saved_ebx_is_movie",
             "heap_guard_written", "heap_top_guard_written")

OBSERVABLES = ("calls", "eax", "ebx", "ebp", "esp", "image", "globals", "frame")


def describe(key, got, want):
    if key in ("image", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"call[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(row, rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    func = row[0]
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(func, case)
        want = model(row, case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{func:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{func:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{func:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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
    for row in FUNCS:
        difference = check(row, rig, args.seed, args.count)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        print(f"ok: {rig.cases_run} cases for FUN_{row[0]:08x} {row[1]}")
        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = check(row, rig, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught FUN_{row[0]:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
