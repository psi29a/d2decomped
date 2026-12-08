# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00460430 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python frame_cels_release.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00460430

The frame's three image words released, then the tail jump. `FUN_00460430`
(0x460430..0x46047f, 80 bytes, 16 instructions), disassembled 2026-12-05:

    MOV ECX,[0x7a523c]; TEST ECX,ECX; JZ next_b; CALL 0x478a00
    MOV dword ptr [0x7a523c],0
    next_b:
    MOV ECX,[0x7a5244]; TEST ECX,ECX; JZ next_a; CALL 0x478a00
    MOV dword ptr [0x7a5244],0
    next_a:
    MOV ECX,[0x7a5240]; TEST ECX,ECX; JZ jumped; CALL 0x478a00
    MOV dword ptr [0x7a5240],0
    jumped:
    JMP 0x454740

The three words are taken in the order `DAT_007a523c`, `DAT_007a5244`,
`DAT_007a5240`, which is not the address order, and each is handed to `0x478a00`
(the cel release, which `docs/research/re/mpq-archives.md` describes: it calls
`0x601a50` for null too and ends on a plain `RET`) in `ECX` before the word takes
the constant 0. A word that is already 0 is neither released nor written, so the
`TEST` and `JZ` of each block are the only test and both sides of it are reached.
`ECX` and `EDX` carry nothing in and no stack word is read.

There is no frame: no `PUSH`, no `EBP`, no `SUB ESP`, and the function ends on the
tail `JMP` to `0x454740`, so that function is entered with the return address at
the entry ESP and the words the caller pushed above it untouched. Watched memory is
the 0x20 bytes from `entry ESP - 0x10` to `entry ESP + 0x10`, planted as a
sentinel pattern: the function pushes nothing, and the one slot it writes is the
one below the entry ESP, where the last `0x478a00` call leaves its return address
(`0x460471`, or `0x460458` when the third word is 0, `0x46043f` when the second
and the third are, and the sentinel when all three are); the entry ESP holds
`RET_MAGIC` and the two words above it keep the words the case pushed. The 11
dwords `0x7a5234..0x7a525c` are planted as one block: the three released words
with the case's values, the neighbour `DAT_007a5238` and the five words
`DAT_007a5248..0x7a525c` with the sentinel, all read after the call and before
they are restored, so a write outside the three is caught. The registers kept are
`EBX`, `ESI`, `EDI` and `EBP`, which nothing touches, `EAX`, the answer of the
tail `0x454740`, and `ECX`, which the third block leaves holding the word
`DAT_007a5240` came in with, whatever that word is. Two callees are hooked:
`0x478a00` with the 0 stack words it pops, which records the return address it is
entered with, the pointer in `ECX` and the word it answers, and `0x454740` with
the 0 stack words this oracle gives it, which records the return address, the ESP
and `ECX` it is entered with, so the run ends at `RET_MAGIC` with the entry ESP +
4. Each answers one word of the case, so a call entered at another site or
answered by the wrong callee is a different event. `--mutation-check` plants one
defect at a time in the model. `d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
RELEASE = 0x478A00             # the cel release: the pointer in ECX, a plain RET
TAIL = 0x454740                # the tail jump's target
WORDS = (0x7A523C, 0x7A5244, 0x7A5240)   # the three, in the order they are taken
SITES = (0x46043F, 0x460458, 0x460471)   # the return address of each call
GLOBAL_BLOCK = 0x7A5234        # the three plus their neighbours, as one block
GLOBAL_WORDS = 11              # 0x7a5234..0x7a525c
TARGETS = tuple((address - GLOBAL_BLOCK) // 4 for address in WORDS)
NEIGHBOUR = (0x7A5238 - GLOBAL_BLOCK) // 4     # DAT_007a5238, the word below
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
N_ARGS = 2                     # the words the case pushes above the entry ESP
ENTRY_ESP = SP_INIT - 4 * (1 + N_ARGS)
ESP_AFTER_RET = ENTRY_ESP + 4  # the hooked tail target pops the return address only
FRAME_LOW = ENTRY_ESP - 0x10
FRAME_WORDS = 0x20 // 4
I_LAST_SITE = (0x10 - 0x04) // 4     # the slot the last release call writes
I_RET = 0x10 // 4                    # the entry ESP itself
I_ARG_A = I_RET + 1
I_ARG_B = I_ARG_A + 1
SAVED_EBP = 0x44444444
SAVED_EBX = 0x33333333
SAVED_ESI = 0x22222222
SAVED_EDI = 0x55555555
IN_ECX = 0x99999999
IN_EAX = 0x12345678
ENDS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)


def fixed_cases():
    """The three words on both sides of the TEST, inclusive: 0 and 1 at the bottom
    of the range and the ends of the dword above it, enumerated before the random
    cases."""
    return tuple(((a, b, c), (0x0C0C0004, 0x0C0C0005, 0x0C0C0006, 0x0C0C0007))
                 for a in ENDS for b in ENDS for c in ENDS)


def random_case(rng):
    """One word of three is 0 now and then, so the skip of a block is reached, and
    the rest run over the whole dword."""
    words = tuple(0 if rng.getrandbits(4) == 0 else rng.getrandbits(32)
                  for _ in range(3))
    answers = tuple(rng.getrandbits(32) for _ in range(4))
    return words, answers


class Rig:
    """One emulator with the globals block and the sentinel frame planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.saved = struct.unpack("<%dI" % GLOBAL_WORDS,
                                   self.machine.read(GLOBAL_BLOCK, 4 * GLOBAL_WORDS))
        self.releases = ()
        self.tails = ()
        self.answers = ()
        self.machine.hook(RELEASE, self.on_release, 0)
        self.machine.hook(TAIL, self.on_tail, 0)

    def on_release(self, e):
        """0x478a00: records the return address it is entered with, the pointer in
        ECX and the word it answers, one word of the case per call."""
        answer = self.answers[len(self.releases)]
        self.releases += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                           e.mu.reg_read(UC_X86_REG_ECX), answer),)
        return answer

    def on_tail(self, e):
        """0x454740, entered by the tail JMP: records the return address, the ESP
        and ECX it is entered with, and answers the tail word."""
        esp = e.mu.reg_read(UC_X86_REG_ESP)
        self.tails += ((e.r32(esp), esp, e.mu.reg_read(UC_X86_REG_ECX)),)
        return self.answers[3]

    def run(self, case, answers):
        """Plant the globals block and the sentinel frame, call the traced function
        once and return what it wrote and left behind."""
        machine = self.machine
        planted = [SENTINEL] * GLOBAL_WORDS
        for index, value in zip(TARGETS, case, strict=True):
            planted[index] = value
        machine.mu.mem_write(GLOBAL_BLOCK, struct.pack("<%dI" % GLOBAL_WORDS, *planted))
        frame = [SENTINEL] * FRAME_WORDS
        frame[I_RET] = emu.RET_MAGIC
        frame[I_ARG_A] = answers[0]
        frame[I_ARG_B] = answers[1]
        machine.mu.mem_write(FRAME_LOW, struct.pack("<%dI" % FRAME_WORDS, *frame))
        self.releases = ()
        self.tails = ()
        self.answers = answers
        machine.call(0x460430, answers[0], answers[1], ecx=IN_ECX, edx=0x88888888,
                     regs=dict(ebp=SAVED_EBP, ebx=SAVED_EBX, esi=SAVED_ESI,
                               edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        block = struct.unpack("<%dI" % GLOBAL_WORDS,
                              machine.read(GLOBAL_BLOCK, 4 * GLOBAL_WORDS))
        for address, value in zip(range(GLOBAL_BLOCK, GLOBAL_BLOCK + 4 * GLOBAL_WORDS, 4),
                                  self.saved, strict=True):
            machine.w32(address, value)
        return {
            "frame": machine.read(FRAME_LOW, FRAME_WORDS * 4),
            "globals": block,
            "releases": self.releases,
            "tails": self.tails,
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "ecx": machine.mu.reg_read(UC_X86_REG_ECX),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
        }


def plan(case, answers, mutation=None):
    """What the function should do and leave behind, from the disassembly and the
    case's inputs alone, before any call runs."""
    order = (0, 1, 2)
    if mutation == "order_swapped":
        order = (0, 2, 1)                                     # bug: the address order
    elif mutation == "third_skipped":
        order = (0, 1)                                        # bug: the third block gone
    elif mutation == "first_skipped":
        order = (1, 2)                                        # bug: the first block gone
    sites = SITES
    if mutation == "site_sibling":
        sites = (SITES[1], SITES[2], SITES[1])                # bug: another call's site
    releases = ()
    used = ()
    for slot, index in enumerate(order):
        if case[index] == 0:
            continue                                          # a 0 word is not released
        answer = answers[len(releases)]                       # one word per call
        pointer = case[index]
        if mutation == "release_answer_sibling":
            answer = answers[min(len(releases) + 1, 3)]       # bug: another call's word
        elif mutation == "release_pointer_sibling":
            pointer = case[order[(slot + 1) % len(order)]]    # bug: the wrong pointer
        releases += ((sites[slot], pointer, answer),)
        used += (sites[slot],)
    if mutation == "release_call_predicted":
        releases += ((SITES[2], case[2], answers[3]),)        # bug: a 0 word released
    stored = (0, 0, 0)
    if mutation == "zero_dropped":
        stored = None                                         # bug: no word zeroed
    elif mutation == "zero_one":
        stored = (1, 1, 1)                                    # bug: 1 stored
    elif mutation == "zero_from_first":
        stored = (case[0],) * 3                               # bug: the first word
    globals_after = [SENTINEL] * GLOBAL_WORDS
    for slot, index in enumerate(TARGETS):
        globals_after[index] = case[slot] if stored is None else stored[slot]
    if mutation == "zero_extra":
        globals_after[NEIGHBOUR] = 0                          # bug: DAT_007a5238 too
    frame = [SENTINEL] * FRAME_WORDS
    frame[I_LAST_SITE] = SENTINEL if not used or mutation == "last_site_dropped" \
        else used[-1]
    frame[I_RET] = emu.RET_MAGIC
    frame[I_ARG_A] = SENTINEL if mutation == "arg_word_dropped" else answers[0]
    frame[I_ARG_B] = answers[1]
    tails = ((emu.RET_MAGIC, ENTRY_ESP, case[2]),)
    if mutation == "tail_call_dropped":
        tails = ()                                            # bug: no tail predicted
    elif mutation == "tail_esp_sibling":
        tails = ((emu.RET_MAGIC, ENTRY_ESP + 8, case[2]),)    # bug: another ESP
    elif mutation == "tail_ecx_sibling":
        tails = ((emu.RET_MAGIC, ENTRY_ESP, case[0]),)        # bug: the first word
    eax = answers[3]
    if mutation == "returned_zero":
        eax = 0                                               # bug: EAX cleared
    elif mutation == "returned_incoming":
        eax = IN_EAX                                          # bug: EAX left alone
    elif mutation == "returned_release":
        eax = answers[2]                                      # bug: a release's word
    ecx = case[2]
    if mutation == "ecx_kept":
        ecx = IN_ECX                                          # bug: ECX left alone
    elif mutation == "ecx_zeroed":
        ecx = 0                                               # bug: ECX cleared
    elif mutation == "ecx_from_sibling":
        ecx = case[0]                                         # bug: the first word
    esp = ESP_AFTER_RET
    if mutation == "esp_tail_plain":
        esp = ENTRY_ESP                                       # bug: nothing popped
    elif mutation == "esp_tail_cleans":
        esp = ESP_AFTER_RET + 8                               # bug: the args cleaned
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *frame),
        "globals": tuple(globals_after),
        "releases": releases,
        "tails": tails,
        "esp": esp,
        "eax": eax,
        "ecx": ecx,
        "ebp": 0 if mutation == "ebp_not_kept" else SAVED_EBP,
        "ebx": answers[3] if mutation == "ebx_from_answer" else SAVED_EBX,
        "esi": 0 if mutation == "esi_not_kept" else SAVED_ESI,
        "edi": 0 if mutation == "edi_not_kept" else SAVED_EDI,
    }


MUTATIONS = (
    "order_swapped", "third_skipped", "first_skipped", "site_sibling",
    "release_answer_sibling", "release_pointer_sibling", "release_call_predicted",
    "zero_dropped", "zero_one", "zero_from_first", "zero_extra",
    "last_site_dropped", "arg_word_dropped", "tail_call_dropped",
    "tail_esp_sibling", "tail_ecx_sibling", "returned_zero", "returned_incoming",
    "returned_release", "ecx_kept", "ecx_zeroed", "ecx_from_sibling",
    "ebp_not_kept", "esi_not_kept", "edi_not_kept", "ebx_from_answer",
    "esp_tail_plain", "esp_tail_cleans",
)
KEYS = ("frame", "globals", "releases", "tails", "esp", "eax", "ecx", "ebp",
        "ebx", "esi", "edi")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, (case, answers) in enumerate(cases):
        got = rig.run(case, answers)
        want = plan(case, answers, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_00460430 frame_cels_release "
                        f"inputs={case!r} {key}: got={short(got[key])!r} "
                        f"want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_00460430 frame_cels_release did not "
                    f"return: eip={got['eip']:08x}")
    return None


def short(value):
    """An image is too long to print: show the dwords that differ from the
    sentinel."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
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
    print(f"ok: {args.count} cases for FUN_00460430 frame_cels_release")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_00460430.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()