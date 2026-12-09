# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00472240 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python seed_roll_mask.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00472240

A two-dword seed step that answers a masked word. `ECX` is the state block (`+0`
the low word, `+4` the high word), `EDX` is the word added to the answer, and one
word on the stack is the bound, which this function pops itself (`RET 0x4`), so
the caller cleans nothing. 0x472240..0x472271, 50 bytes, 25 instructions,
disassembled 2026-12-05:

    PUSH EBP; MOV EBP,ESP; EAX = [ECX]
    PUSH EBX; PUSH ESI; PUSH EDI
    EDI = EDX                        ; the word added to the answer
    EDX = 0x6ac690c5; EDX:EAX = EAX * EDX      ; MUL EDX, unsigned
    ESI = EAX                        ; the product's low word
    EAX = [ECX + 4]                  ; the state's high word
    EBX = 0
    ESI = ESI + EAX                  ; the new low word, and that sum's carry
    EAX = [EBP + 8]                  ; the bound, above the return word
    EDX = EDX + EBX                  ; the product's high word plus that carry
    EAX = EAX - 1; EAX = EAX & ESI
    EAX = EAX + EDI                  ; the answer
    POP EDI; MOV [ECX],ESI; POP ESI; MOV [ECX + 4],EDX; POP EBX; POP EBP; RET 0x4

So, mod 2**32: the new low word is `(low * 0x6ac690c5 & 0xffffffff) + high`, the
new high word is `(low * 0x6ac690c5 >> 32) + the carry of that sum`, both are
stored back at `+0` and `+4`, and the answer is `((bound - 1) & new low) + the
entered EDX`. The body holds no call and no import, so the oracle hooks nothing
and runs game.exe's own instructions. Watched memory is the 0x40 bytes from
entry ESP - 0x20 to entry ESP + 0x20, planted as a sentinel pattern: the four
saved registers come back at entry ESP - 0x10 (`EDI`), - 0xc (`ESI`), - 8 (`EBX`)
and - 4 (`EBP`), the entry ESP holds `RET_MAGIC`, and the bound the caller passed
sits above it at + 4. The state block (0x40 bytes, the two words at +0 and +4,
the sentinel elsewhere) is read back after the call, so a write into it or past
it shows. The registers kept are `EBX`, `ESI`, `EDI` and `EBP`, which the four
`POP`s restore, `ECX`, which still points at the block, `EDX`, which still holds
the new high word, and `EAX`, the answer. The `RET 0x4` pops the return word and
cleans the bound, so ESP leaves at entry ESP + 8. `--mutation-check` plants one
defect at a time in the model: a different multiplier, the high word or the carry
dropped from the step, the high word read at another offset, the mask or the
`- 1` or the added word dropped or taken from another word or applied in the other
order, a returned 0, the incoming `EAX`, the state's low word or the new high
word, `EDX` dropped or taken from the low word, one of the two stores dropped,
exchanged or written at another offset, a word expected in the block or in the
frame sentinels, an ESP that leaves the bound behind or cleans two words, and one
of the four kept registers not restored. `d2d` ports the step as `Rng::next` in
`components/rules/rules.hpp`; the added word is not in that port.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDRESS = 0x472240                # the traced function, 0x472240..0x472271
MAGIC = 0x6AC690C5                # MOV EDX, 0x6ac690c5 then MUL EDX
OTHER_MAGIC = 0x9E3779B9          # a decoy multiplier for the mutants
SEED_HIGH = 0x29A                 # 666, the high word of a fresh seed (rules.hpp)
M32 = 0xFFFFFFFF
SMALL = (0, 1, 2, 3, 0x100, 0x29A, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, M32)
STATE_A = (0x12345678, 0x9ABCDEF0)
STATES = ((0, 0), (0, 1), (1, 0), (1, M32), (M32, 0), (M32, M32),
          (0, M32), (M32, 1), (2, 0), STATE_A)
BLOCK = 0x40                      # the state block the case plants
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_TOP - 8            # the return word at entry ESP, the bound at + 4
FRAME_LOW = ENTRY_ESP - 0x20
FRAME_WORDS = 0x40 // 4
I_EDI = (0x20 - 0x10) // 4        # entry ESP - 0x10: the saved EDI
I_ESI = (0x20 - 0xC) // 4         # entry ESP - 0xc: the saved ESI
I_EBX = (0x20 - 8) // 4           # entry ESP - 8: the saved EBX
I_EBP = (0x20 - 4) // 4           # entry ESP - 4: the saved EBP
I_RET = 0x20 // 4                 # entry ESP: RET_MAGIC
I_BOUND = (0x20 + 4) // 4         # entry ESP + 4: the bound the callee cleans
SAVED_EBP = 0x44444444
SAVED_EBX = 0x33333333
SAVED_ESI = 0x22222222
SAVED_EDI = 0x55555555
IN_EAX = 0x12345678               # ECX carries the state block, not this


def step(low, high):
    """The state after the step, from the disassembly and the inputs: the new low
    word is the product's low word plus the high word, the new high word is the
    product's high word plus that sum's carry."""
    product = low * MAGIC
    total = (product & M32) + high
    return total & M32, ((product >> 32) + (total >> 32)) & M32, total >> 32


def fixed_cases():
    """The bound over the small domain it is masked with, the two state words at
    their ends, a case whose `ADD ESI,EAX` carries (so the `ADC EDX,EBX` adds 1)
    and a case whose `ADD EAX,EDI` wraps past 0xffffffff. Enumerated before the
    random cases."""
    cases = [(STATE_A[0], STATE_A[1], bound, SEED_HIGH) for bound in SMALL]
    cases += [(low, high, 0x100, 0) for low, high in STATES]
    carries = [state for state in STATES if step(*state)[2]]
    if not carries:
        raise AssertionError("the state fixtures leave the carry arm")
    carry = carries[0]
    cases.append((carry[0], carry[1], 1, 0x11))
    low, high, bound, add = 2, 0, 0, 0x80000000
    if (((bound - 1) & M32) & step(low, high)[0]) + add <= M32:
        raise AssertionError("the wrap fixture leaves the wrap arm")
    cases.append((low, high, bound, add))    # the answer wraps to 0x558d218a
    return tuple(cases)


def random_case(rng):
    """A state, a bound and the added word, each from the small domain or from
    anywhere in the dword range, so the carry arm and the wrap arm are both
    reached."""
    def word():
        return rng.choice(SMALL) if rng.getrandbits(1) else rng.getrandbits(32)
    return (word(), word(), word(), word())


def block_words(low, high):
    """The state block as the call leaves it: the new low and high words at +0 and
    +4, the sentinel elsewhere."""
    words = [SENTINEL] * (BLOCK // 4)
    words[0], words[1] = low, high          # +0 the low word, +4 the high word
    return words


def state_image(low, high):
    """A state block as the case plants it."""
    return struct.pack("<%dI" % (BLOCK // 4), low, high, *[SENTINEL] * (BLOCK // 4 - 2))


def frame_image(bound):
    """The stack window as the case plants it."""
    frame = [SENTINEL] * FRAME_WORDS
    frame[I_EBP], frame[I_EBX], frame[I_ESI], frame[I_EDI] = (SAVED_EBP, SAVED_EBX,
                                                              SAVED_ESI, SAVED_EDI)
    frame[I_RET] = emu.RET_MAGIC
    frame[I_BOUND] = bound
    return frame


class Rig:
    """One emulator with the state block and the sentinel stack window planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.state = self.machine.alloc(BLOCK, zero=False)

    def run(self, case):
        """Plant the block and the window, call the traced function once and
        return what it wrote and left behind."""
        machine = self.machine
        low, high, bound, add = case
        machine.mu.mem_write(self.state, state_image(low, high))
        machine.mu.mem_write(FRAME_LOW, struct.pack("<%dI" % FRAME_WORDS,
                                                    *frame_image(bound)))
        machine.call(ADDRESS, bound, ecx=self.state, edx=add,
                     regs=dict(ebp=SAVED_EBP, ebx=SAVED_EBX, esi=SAVED_ESI,
                               edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        return {
            "frame": machine.read(FRAME_LOW, FRAME_WORDS * 4),
            "state": machine.read(self.state, BLOCK),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "ecx": machine.mu.reg_read(UC_X86_REG_ECX),
            "edx": machine.mu.reg_read(UC_X86_REG_EDX),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
        }


def plan(state, case, mutation=None):
    """What the function should do and leave behind, from the disassembly and the
    case's inputs alone, before the call runs; `state` is the block `ECX` gets."""
    low, high, bound, add = case
    product = low * (OTHER_MAGIC if mutation == "magic_sibling" else MAGIC)
    if mutation == "high_read_offset":
        high = SENTINEL                                    # bug: the word at +8
    total = (product & M32) + high
    new_low = total & M32
    if mutation == "add_high_dropped":
        new_low = product & M32                            # bug: no high word added
    new_high = ((product >> 32) + (total >> 32)) & M32
    if mutation == "carry_dropped":
        new_high = (product >> 32) & M32                   # bug: no carry added
    masked = ((bound - 1) & M32) & new_low
    if mutation == "mask_dropped":
        masked = (bound - 1) & M32                         # bug: no mask
    elif mutation == "bound_minus_one_dropped":
        masked = (bound & M32) & new_low                   # bug: no - 1
    elif mutation == "mask_from_state":
        masked = ((bound - 1) & M32) & high                # bug: the other word
    result = (masked + add) & M32
    if mutation == "add_dropped":
        result = masked                                    # bug: nothing added
    elif mutation == "add_from_seed_high":
        result = (masked + SEED_HIGH) & M32                # bug: 666 instead of EDX
    elif mutation == "add_before_mask":
        result = ((bound - 1) & M32) & ((new_low + add) & M32)   # bug: the order
    eax = result
    if mutation == "returned_zero":
        eax = 0
    elif mutation == "returned_incoming":
        eax = IN_EAX
    elif mutation == "returned_state_low":
        eax = low
    elif mutation == "returned_new_high":
        eax = new_high
    edx = new_high
    if mutation == "edx_dropped":
        edx = 0
    elif mutation == "edx_from_low":
        edx = new_low
    words = block_words(new_low, new_high)
    if mutation == "low_store_dropped":
        words[0] = low                                     # bug: no store at +0
    elif mutation == "high_store_dropped":
        words[1] = high                                    # bug: no store at +4
    elif mutation == "stores_swapped":
        words[0], words[1] = new_high, new_low             # bug: exchanged
    elif mutation == "state_offset_sibling":
        words[1], words[2] = high, new_high                # bug: the high at +8
    elif mutation == "block_word_written":
        words[2] = new_low                                 # bug: a word at +8
    frame = frame_image(bound)
    if mutation == "frame_word_written":
        frame[0] = new_low                                 # bug: below the frame
    elif mutation == "ebp_not_kept":
        frame[I_EBP] = SENTINEL
    elif mutation == "ebx_not_kept":
        frame[I_EBX] = SENTINEL
    elif mutation == "esi_not_kept":
        frame[I_ESI] = SENTINEL
    elif mutation == "edi_not_kept":
        frame[I_EDI] = SENTINEL
    esp = ENTRY_ESP + 8
    if mutation == "esp_plain":
        esp = ENTRY_ESP + 4                                # bug: the bound left
    elif mutation == "esp_cleans_two":
        esp = ENTRY_ESP + 12                               # bug: two words
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *frame),
        "state": struct.pack("<%dI" % (BLOCK // 4), *words),
        "esp": esp,
        "eax": eax,
        "ecx": state + 4 if mutation == "ecx_moved" else state,
        "edx": edx,
        "ebp": 0 if mutation == "ebp_not_kept" else SAVED_EBP,
        "ebx": 0 if mutation == "ebx_not_kept" else SAVED_EBX,
        "esi": 0 if mutation == "esi_not_kept" else SAVED_ESI,
        "edi": 0 if mutation == "edi_not_kept" else SAVED_EDI,
    }


MUTATIONS = (
    "magic_sibling", "add_high_dropped", "carry_dropped", "high_read_offset",
    "mask_dropped", "bound_minus_one_dropped", "mask_from_state", "add_dropped",
    "add_from_seed_high", "add_before_mask", "returned_zero",
    "returned_incoming", "returned_state_low", "returned_new_high",
    "edx_dropped", "edx_from_low", "low_store_dropped", "high_store_dropped",
    "stores_swapped", "state_offset_sibling", "block_word_written",
    "frame_word_written", "esp_plain", "esp_cleans_two", "ebp_not_kept",
    "ebx_not_kept", "esi_not_kept", "edi_not_kept", "ecx_moved",
)
KEYS = ("frame", "state", "esp", "eax", "ecx", "edx", "ebp", "ebx", "esi", "edi")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None, and the case count."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = plan(rig.state, case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDRESS:08x} inputs={case!r} {key}: "
                        f"got={short(got[key])!r} want={short(want[key])!r}"), len(cases)
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{ADDRESS:08x} did not return: "
                    f"eip={got['eip']:08x}"), len(cases)
    return None, len(cases)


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
    difference, ran = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {ran} cases for FUN_{ADDRESS:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught, _ran = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()