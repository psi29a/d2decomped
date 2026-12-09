# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045c300 and FUN_0045c340 on game.exe 1.14d, against a model written from
their disassembly. The two are one family: the same ladder of reads through the
callee, one of them one arm longer.

Run: cd tools/emu && .venv/bin/python bits_prefix_read.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045c300, FUN_0045c340

0x45c300..0x45c338 (57 bytes, 27 instructions) and 0x45c340..0x45c362 (35 bytes,
17 instructions), disassembled 2026-12-05:

    FUN_0045c300                          FUN_0045c340
    PUSH ESI; MOV ESI,ECX                 PUSH ESI; MOV ESI,ECX
    PUSH 0x1; PUSH ESI; CALL 0x411020     PUSH 0x1; PUSH ESI; CALL 0x411020
    TEST EAX,EAX; JNZ probe               TEST EAX,EAX; JNZ probe
    PUSH 0x8; PUSH ESI; CALL 0x411020     PUSH 0x8; PUSH ESI; CALL 0x411020
    POP ESI; RET                          POP ESI; RET
    probe:                                probe:
    PUSH 0x1; PUSH ESI; CALL 0x411020     PUSH 0x10; PUSH ESI; CALL 0x411020
    TEST EAX,EAX; JNZ wide                POP ESI; RET
    PUSH 0x10; PUSH ESI; CALL 0x411020
    POP ESI; RET
    wide:
    PUSH 0x20; PUSH ESI; CALL 0x411020
    POP ESI; RET

`ECX` is the reader; there is no stack argument and the two functions end on a
plain `RET`, so the frame is only the `PUSH ESI` / `POP ESI` pair and the ESP the
call leaves is the entry ESP + 4. Each call pushes two words, the reader last:
the caller-side layout before the `CALL` is the reader at `[esp]` and the bit
count (1, 8, 0x10 or 0x20) at `[esp + 4]`. The `CALL` puts the return address on
top, so at the callee's entry the return address is at `[esp]`, the reader at
`[esp + 4]` and the count at `[esp + 8]`, which is the view `emu.arg` reads
(`0x411020` is a thunk to `bits_read` `FUN_00410f60`, which ends on `RET 0x8` and
pops the return address and both arguments). What the last call answers is the value
returned: EAX is left as the callee's EAX.

    FUN_0045c300: read 1 bit; when it is 0 read 8 bits; else read 1 bit again and,
    when that is 0, read 0x10 bits, else read 0x20 bits.
    FUN_0045c340: read 1 bit; when it is 0 read 8 bits, else read 0x10 bits.

Watched memory is the 0x40 bytes below the entry ESP (the saved `ESI` at -4, the
two argument words at -12 and -8 and the return address of the last call at -16,
the rest a sentinel), the 0x40 bytes above it, and a 64-byte arena holding the
reader when a case uses one: the traced functions read nothing from it and write
nothing to it. ESI comes back as it went in, and EBP and EDI are left as they
went in. `0x411020` is hooked: it records the return address it was called from
and the two words it is entered with, and answers the word the case asks for at
that call, one word per call. `--mutation-check` plants one defect at a time in
the model.

`d2d` has no counterpart of these functions.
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
READ = 0x411020            # a thunk to bits_read FUN_00410f60, which pops 2 words
ARENA = 64
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4        # emu.call pushes RET_MAGIC and no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4                     # POP ESI and the plain RET
WINDOW = 0x40
BELOW = WINDOW // 4         # the dwords at ENTRY_ESP - 0x40 .. ENTRY_ESP - 4
ABOVE = WINDOW // 4 - 1     # the dwords at ENTRY_ESP + 4 .. ENTRY_ESP + 0x40
BLANK = struct.pack("<%dI" % BELOW, *([SENTINEL] * BELOW))
SAVED_ESI = 0x22222222      # the incoming ESI, pushed and popped
SAVED_EBP = 0x44444444      # the incoming EBP, untouched here
SAVED_EDI = 0x55555555      # the incoming EDI, untouched here
# the addresses the CALL instructions leave in EIP and the bit count each pushes,
# read from the disassembly; SITES_B is the sibling's, planted as a decoy
SITE = {
    0x45C300: {"first": (0x45C30B, 1), "eight": (0x45C317, 8), "probe": (0x45C321, 1),
               "sixteen": (0x45C32D, 0x10), "thirtytwo": (0x45C337, 0x20)},
    0x45C340: {"first": (0x45C34B, 1), "eight": (0x45C357, 8), "sixteen": (0x45C361, 0x10)},
}
SITES_B = tuple(SITE[0x45C340][name] for name in ("first", "eight", "sixteen"))
FUNCS = (0x45C300, 0x45C340)
FIRST, EIGHT = 0, 1        # the call numbers the decoys quote
NAMES = {0x45C300: "bits_prefix_read_8_16_32", 0x45C340: "bits_prefix_read_8_16"}
# the words the first read and the probe read answer in the fixed cases: 0 and 1
# are the two sides of the TEST / JNZ and 0x7fffffff, 0x80000000 and 0xffffffff
# are the non-zero ends of the dword
FIRST_ANSWERS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
PROBE_ANSWERS = (0, 1, 0x80000000)
ARENA_BASE = [0]


class Rig:
    """One emulator with the arena and the hooked reader."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.arena = self.machine.alloc(ARENA)
        self.calls = ()
        self.answers = ()
        self.machine.hook(READ, self.on_read, 2)

    def on_read(self, e):
        """0x411020: records the return address and the two words it is entered
        with, and answers the word the case asks for at this call."""
        self.calls += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)), e.arg(0), e.arg(1)),)
        return self.answers[len(self.calls) - 1]

    def run(self, func, obj, answers):
        """Call one of the two traced functions; return what it did and left behind."""
        machine = self.machine
        machine.mu.mem_write(self.arena, BLANK[:ARENA])
        machine.mu.mem_write(ENTRY_ESP - WINDOW, BLANK)
        machine.mu.mem_write(ENTRY_ESP + 4, BLANK[:4 * ABOVE])
        self.calls = ()
        self.answers = answers
        machine.call(func, ecx=obj, limit=CALL_LIMIT,
                     regs=dict(esi=SAVED_ESI, ebp=SAVED_EBP, edi=SAVED_EDI))
        return {
            "calls": self.calls,
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "saved": machine.mu.reg_read(UC_X86_REG_ESI),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "arena": machine.read(self.arena, ARENA),
            "stack": tuple(machine.r32(ENTRY_ESP - WINDOW + 4 * i) for i in range(BELOW)),
            "above": tuple(machine.r32(ENTRY_ESP + 4 + 4 * i) for i in range(ABOVE)),
        }


def fixed_cases():
    """(the function, the reader, the five words the calls answer). The first read
    and the probe read take each arm with 0, 1 and the non-zero ends of the
    dword, and the reader runs over the ends of the dword and over the arena."""
    cases = []
    objects = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, ARENA_BASE[0])
    for obj in objects:
        for first in FIRST_ANSWERS:
            plain = (first, 1, 1, 1, 1)
            cases.append((0x45C300, obj, plain))
            cases.append((0x45C340, obj, plain))
            if first:
                for probe in PROBE_ANSWERS:
                    # the probe is the second call, so its word sits at index 1
                    cases.append((0x45C300, obj, (first, probe, 1, 1, 1)))
                    cases.append((0x45C340, obj, (first, probe, 1, 1, 1)))
    return cases


def random_case(rng):
    """A reader of 0, of the arena or of a random word; the first read and the
    probe read answer 0 half of the time, so both arms of both functions are
    reached."""
    obj = rng.choice((0, ARENA_BASE[0]) + FIRST_ANSWERS[1:])
    if rng.getrandbits(4) == 0:
        obj = rng.getrandbits(32)
    answers = tuple(0 if rng.getrandbits(1) == 0 else rng.getrandbits(32)
                    for _ in range(5))
    return (rng.choice(FUNCS), obj, answers)


def model(func, case, mutation=None):
    """What one of the two functions should do, from the disassembly and the words
    the case says the calls answer."""
    obj, answers = case
    sites = SITE[func]
    log = []

    def ask(name):
        """One call: the site and the bit count the disassembly puts on the stack,
        and the word the case says that call answers."""
        site, width = sites[name]
        seen_obj = obj
        if mutation == "arg0_not_object":
            seen_obj = 0                             # bug: the reader word read as 0
        elif mutation == "arg0_from_arena":
            seen_obj = ARENA_BASE[0]                 # bug: the arena, not the reader
        seen_width = width
        if mutation == "arg1_from_object":
            seen_width = seen_obj                    # bug: the reader in the count word
        if mutation == "site_sibling":
            site = SITES_B[len(log)]                 # bug: the sibling's call sites
        log.append((site, seen_obj, seen_width))
        return answers[len(log) - 1]

    def count_of(name, planted, wrong):
        """The bit count of the last call, with another count planted in it."""
        if mutation == planted:
            log[-1] = (log[-1][0], log[-1][1], wrong)

    if func == 0x45C300:
        first = ask("first")
        wide = first != 0
        if mutation == "test_inverted":
            wide = first == 0                        # bug: the JNZ read the other way
        elif mutation == "test_signed":
            wide = 0 < first < 0x80000000            # bug: a sign test, not a zero test
        elif mutation == "ladder_shorter":
            wide = False                             # bug: the sibling's two arms only
        if not wide:
            returned = ask("eight")
            count_of("eight", "width_eight_is_sixteen", 0x10)
        else:
            if mutation == "ladder_shorter":
                returned = ask("sixteen")
            elif mutation == "probe_dropped":
                # bug: the second 1-bit read skipped, the arm taken from the probe word
                returned = ask("sixteen") if answers[EIGHT] == 0 else ask("thirtytwo")
            else:
                probe = ask("probe")
                if mutation == "probe_answer_from_first":
                    probe = answers[FIRST]           # bug: the first call's word
                wide = probe != 0
                if wide:
                    returned = ask("thirtytwo")
                    count_of("thirtytwo", "width_thirtytwo_is_sixteen", 0x10)
                else:
                    returned = ask("sixteen")
                    count_of("sixteen", "width_sixteen_is_thirtytwo", 0x20)
    else:
        first = ask("first")
        if first != 0:
            returned = ask("sixteen")
            count_of("sixteen", "width_sixteen_is_thirtytwo", 0x20)
        else:
            returned = ask("eight")
            count_of("eight", "width_eight_is_sixteen", 0x10)
    if mutation == "calls_empty":
        log = ()                                     # bug: the calls predicted as none
    elif mutation == "call_duplicated" and log:
        log = tuple([log[0]] * len(log))             # bug: the first call taken twice
    if mutation == "returned_first":
        returned = answers[FIRST]                    # bug: the first call's word
    elif mutation == "returned_second":
        returned = answers[EIGHT]                    # bug: the second call's word
    elif mutation == "returned_zero":
        returned = 0                                 # bug: EAX cleared before the ret
    stack = [SENTINEL] * BELOW
    if log:
        site, seen_obj, seen_width = log[-1]
        stack[BELOW - 4] = site                      # the return address of the last call
        stack[BELOW - 3] = seen_obj                  # PUSH ESI, the reader
        if mutation != "stack_word_dropped":
            stack[BELOW - 2] = seen_width            # PUSH the bit count
        if mutation == "stack_site_dropped":
            stack[BELOW - 4] = SENTINEL              # bug: the return address not stored
    stack[BELOW - 1] = 0 if mutation == "esi_not_restored" else SAVED_ESI
    esp = ESP_AFTER_RET
    if mutation == "esp_ret_cleans":
        esp = ESP_AFTER_RET + 4                      # bug: the plain RET read as ret 4
    elif mutation == "esp_ret_pops_frame":
        esp = ESP_AFTER_RET - 4                      # bug: the POP ESI dropped
    above = (SENTINEL,) * ABOVE
    if mutation == "above_frame_written":
        above = (SENTINEL,) * (ABOVE - 1) + (obj,)   # bug: a word above the entry ESP
    return {
        "calls": tuple(log),
        "returned": returned,
        "esp": esp,
        "saved": 0 if mutation == "esi_not_restored" else SAVED_ESI,
        "ebp": SAVED_EBP,
        "edi": SAVED_EDI,
        "arena": BLANK[:ARENA],
        "stack": tuple(stack),
        "above": above,
    }


MUTATIONS = (
    "test_inverted", "test_signed", "ladder_shorter", "probe_dropped",
    "probe_answer_from_first", "width_eight_is_sixteen", "width_sixteen_is_thirtytwo",
    "width_thirtytwo_is_sixteen", "site_sibling", "arg0_not_object",
    "arg0_from_arena", "arg1_from_object", "calls_empty", "call_duplicated",
    "returned_first", "returned_second", "returned_zero", "esi_not_restored",
    "stack_word_dropped", "stack_site_dropped", "esp_ret_cleans",
    "esp_ret_pops_frame", "above_frame_written",
)

KEYS = ("calls", "returned", "esp", "saved", "ebp", "edi", "arena", "stack",
        "above")


def check(seed, count, mutation=None):
    """Run the fixed cases then random ones, for both functions; return a message
    on the first difference between the run and the model, else None."""
    global ARENA_BASE
    ARENA_BASE = [RIG.arena]
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        func, obj, answers = case
        got = RIG.run(func, obj, answers)
        want = model(func, (obj, answers), mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{func:08x} {NAMES[func]} inputs={case!r} "
                        f"{key}: got={short(got[key])!r} want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{func:08x} {NAMES[func]} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def short(value):
    """A byte image is too long to print: show the dwords that differ."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    return value


RIG = None


def main():
    global RIG, ARENA_BASE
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
    ARENA_BASE = [RIG.arena]
    difference = check(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    ran = max(args.count, len(fixed_cases()))
    print(f"ok: {ran} cases for "
          + ", ".join(f"FUN_{f:08x} {NAMES[f]}" for f in FUNCS))
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()