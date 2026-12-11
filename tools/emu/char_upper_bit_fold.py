# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x51dcd0 character fold of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python char_upper_bit_fold.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051dcd0

`FUN_0051dcd0` (58 bytes, 0x51dcd0..0x51dd09) takes the character in `ESI`, the
bit source in `EDI` and one stack word, and leaves with `RET 0x4`. It
sign-extends the byte at `ESI` (`MOVSX EAX,byte ptr [ESI]`), pushes it to
`FUN_00685385`, and the callee folds ASCII: `LEA ECX,[EAX + -0x61]` /
`CMP ECX,0x19` / `JA` leaves anything outside `'a'..'z'` alone and `ADD EAX,-0x20`
turns a lower case letter into its upper case one. The gate the callee opens
first, `CMP dword ptr [0x0096dfe4],0x0`, reads zero in the emulator, so the
short path is the one that runs; the oracle lets the real callee run and claims
its answer through `EAX` and through the word `PUSH EAX` leaves below the entry
`ESP`. `EBL` picks up the argument's low byte (`MOV BL,byte ptr [EBP + 0x8]`)
while the callee runs.

    0051dcd0  PUSH EBP
    0051dcd1  MOV EBP,ESP
    0051dcd3  MOVSX EAX,byte ptr [ESI]      ; the character, sign extended
    0051dcd6  PUSH EBX
    0051dcd7  MOV BL,byte ptr [EBP + 0x8]   ; the argument's low byte
    0051dcda  PUSH EAX
    0051dcdb  CALL 0x00685385               ; the ASCII case fold
    0051dce0  ADD ESP,0x4
    0051dce3  CMP AL,0x37
    0051dce5  MOV byte ptr [ESI],AL         ; the fold, stored either way
    0051dce7  JG 0x0051dcfa                 ; signed: above '7'
    0051dce9  MOV CL,byte ptr [EDI]
    0051dceb  AND CL,0x7
    0051dcee  XOR CL,AL
    0051dcf0  MOV byte ptr [ESI],CL
    0051dcf2  SHR dword ptr [EDI],0x3       ; the bit source gives up three
    0051dcf5  POP EBX
    0051dcf6  POP EBP
    0051dcf7  RET 0x4
    0051dcfa  CMP AL,0x41
    0051dcfc  JGE 0x0051dd05                ; signed: at or above 'A', keep it
    0051dcfe  AND BL,0x1
    0051dd01  XOR BL,AL
    0051dd03  MOV byte ptr [ESI],BL
    0051dd05  POP EBX
    0051dd06  POP EBP
    0051dd07  RET 0x4

So a signed `AL` at or below `0x37` — the digits, the punctuation and every
byte with its high bit set — takes three bits out of the `EDI` dword and mixes
them into the character, and a signed `AL` above `0x37` mixes the argument's low
bit in when the folded character is below `'A'` and leaves the folded character
standing when it is at or above `'A'`. The fold makes `'a'..'z'` land at
`'A'..'Z'`, which is why the letters end up kept.

`XrefsTo 0x51dcd0` on 2026-12-10 lists no reference, call or data. A run claims
six registers, `ESP`, the 0x20 bytes below and at the entry `ESP` and two heap
buffers the entry writes only through `ESI` and `EDI`. `ECX` is scratch: the
callee's `LEA ECX,[EAX + -0x61]` and the `AND`/`XOR` pair both write it and the
entry does not restore it, so the oracle leaves it out. The fixed cases walk a
lower case letter, an upper case letter, a digit, a `0x80` byte, `'0'`, `'A'`
the two bytes just outside the fold's range and `'8'`; the random cases draw a
byte, an argument and a bit source at random. `--mutation-check` plants one defect at
a time in the model and requires each of them to be caught. Checks game.exe
only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

FUNC = 0x51DCD0
NAME = "char_upper_bit_fold"
FOLDER = 0x685385                          # the CRT ASCII case fold
CALL_RETURN = 0x0051DCE0                   # the address the CALL pushes
LOWER_FIRST = 0x61                         # 'a', the fold's first letter
LOWER_LAST = 0x7A                          # 'z', the fold's last letter
CASE_STEP = 0x20                           # what a lower case letter loses
LOW_LIMIT = 0x37                           # '7', the signed threshold
UPPER_LIMIT = 0x41                         # 'A', the keep threshold
ARG_BIT_MASK = 0x01                        # the argument's one used bit
BITS_MASK = 0x07                           # the bit source's three used bits
BITS_SHIFT = 0x03                          # what the bit source gives up
CHARS = emu.HEAP + 0x50000                 # the character buffer ESI names
WORDS = emu.HEAP + 0x60000                 # the bit source buffer EDI names
GUARD = emu.HEAP + 0x70000                 # a buffer the entry must not touch
CHAR_AT = 0x08                             # where inside CHARS the byte sits
WORD_AT = 0x08                             # where inside WORDS the dword sits
CHAR_BUFFER = 0x40
WORD_BUFFER = 0x40
GUARD_SIZE = 0x40
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "0fbe06"             # MOVSX EAX,byte ptr [ESI]
                      "53"                 # PUSH EBX
                      "8a5d08"             # MOV BL,byte ptr [EBP+0x8]
                      "50"                 # PUSH EAX
                      "e8a5761600"         # CALL FUN_00685385
                      "83c404"             # ADD ESP,0x4
                      "3c37"               # CMP AL,0x37
                      "8806"               # MOV byte ptr [ESI],AL
                      "7f11"               # JG 0x51dcfa
                      "8a0f"               # MOV CL,byte ptr [EDI]
                      "80e107"             # AND CL,0x7
                      "32c8"               # XOR CL,AL
                      "880e"               # MOV byte ptr [ESI],CL
                      "c12f03"             # SHR dword ptr [EDI],0x3
                      "5b5d"               # POP EBX, POP EBP
                      "c20400"             # RET 0x4
                      "3c41"               # CMP AL,0x41
                      "7d07"               # JGE 0x51dd05
                      "80e301"             # AND BL,0x1
                      "32d8"               # XOR BL,AL
                      "881e"               # MOV byte ptr [ESI],BL
                      "5b5d"               # POP EBX, POP EBP
                      "c20400")            # RET 0x4
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # the return word and the argument
ESP_AFTER_RET = ENTRY_ESP + 8              # RET 0x4 pops both
SAVED_EBP = 28                             # the PUSH EBP word, ENTRY_ESP - 0x4
SAVED_EBX = 24                             # the PUSH EBX word, ENTRY_ESP - 0x8
PUSHED_SEED = 20                           # the PUSH EAX word, ENTRY_ESP - 0xc
CALL_WORD = 16                             # the CALL's return address, -0x10
ARG_INDEX = 4                              # the argument, above the return word
REGISTERS = ("eax", "ebx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed_byte(value):
    """A byte read as a signed number, the way CMP AL/JG read it."""
    return value - 0x100 if value >= 0x80 else value


def sign_extended(value):
    """A 32 bit word read as a signed number."""
    return value - 0x100000000 if value >= 0x80000000 else value


def incoming_of(seed):
    """The registers the entry sees; ESI and EDI are overwritten with the
    buffers by entry_registers."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def entry_registers():
    """The two pointers the convention puts in registers."""
    return {"esi": CHARS + CHAR_AT, "edi": WORDS + WORD_AT}


def folded_value(char_byte, mutation):
    """What FUN_00685385 answers for one incoming byte: sign extended, and
    0x20 less when it is a lower case letter."""
    value = char_byte
    if mutation != "sign_extend_is_zero_extend":
        value = signed_byte(char_byte)
    if mutation == "folder_not_called":
        return value & MASK
    low = value & 0xFF
    first, last = LOWER_FIRST, LOWER_LAST
    if mutation == "fold_range_is_one_low":
        first -= 1
    if mutation == "fold_range_is_one_high":
        last += 1
    if mutation == "fold_is_lower":
        return (value + CASE_STEP) & MASK if 0x41 <= low <= 0x5A else value & MASK
    return (value - CASE_STEP) & MASK if first <= low <= last else value & MASK


def fixed_cases():
    """Ten shapes: a lower case letter, an upper case letter, the two digits
    around the threshold, a byte with its high bit set, '0', 'A', the two bytes
    just outside the fold's range, and a byte between the thresholds with an
    argument whose second bit is set, so only the masked argument path can
    answer."""
    return [(0x6B, 0x00000001, 0x80000001, 1), (0x4B, 0x00000001, 0x00000001, 2),
            (0x37, 0x00000000, 0xFFFFFFFF, 3), (0x80, 0x00000001, 0x00000007, 4),
            (0x30, 0x00000002, 0x00000000, 5), (0x41, 0x00000001, 0x00000000, 6),
            (0x60, 0x00000001, 0x00000003, 7), (0x7B, 0x00000000, 0x0000001F, 8),
            (0x38, 0x00000001, 0x0000000F, 9), (0x39, 0x00000002, 0x00000000, 10)]


def random_case(rng):
    """A character (often a letter or a high byte), an argument and a source."""
    char_byte = rng.choice((rng.randrange(0x100), rng.randrange(0x41, 0x5B),
                            rng.randrange(0x61, 0x7B), rng.randrange(0x80, 0x100)))
    argument = rng.choice((0, 1, 2, 3, rng.getrandbits(32)))
    source = rng.choice((0, 7, 0x80000000, 0x7FFFFFFF, rng.getrandbits(32)))
    return (char_byte, argument, source, rng.getrandbits(24))


def model(case, mutation=None):
    """What the entry should leave: the registers, ESP, the two stack windows,
    the two buffers and the guard."""
    (char_byte, argument_word, source_word, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers.update(entry_registers())
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]

    chars = bytearray(pattern(CHAR_BUFFER, seed))
    chars[CHAR_AT] = char_byte           # what the rig writes before the entry
    words = bytearray(pattern(WORD_BUFFER, seed))
    struct.pack_into("<I", words, WORD_AT, source_word)
    source = struct.unpack_from("<I", words, WORD_AT)[0]
    mix_source = source
    if mutation == "source_read_is_plus_4":
        mix_source = int.from_bytes(words[WORD_AT + 4:WORD_AT + 8], "little")

    seeded = signed_byte(char_byte)
    if mutation == "sign_extend_is_zero_extend":
        seeded = char_byte
    answer = folded_value(char_byte, mutation)
    folded = answer & 0xFF
    signed = signed_byte(folded)
    argument = argument_word & 0xFF
    if mutation == "argument_byte_is_zero":
        argument = 0

    above = signed > LOW_LIMIT
    if mutation == "low_limit_is_one_below":
        above = signed > LOW_LIMIT - 1
    elif mutation == "low_limit_is_one_above":
        above = signed > LOW_LIMIT + 1
    elif mutation == "low_compare_is_unsigned":
        above = folded > LOW_LIMIT
    if mutation == "branches_swapped":
        above = not above

    written = chars[CHAR_AT]
    if mutation != "first_store_dropped":
        written = folded
    shifted = source
    if above:
        keep = signed >= UPPER_LIMIT
        if mutation == "keep_compare_is_strictly_above":
            keep = signed > UPPER_LIMIT
        if not keep:
            mask = argument & ARG_BIT_MASK
            if mutation == "argument_mask_is_two":
                mask = argument & 0x02
            elif mutation == "argument_mask_dropped":
                mask = argument
            written = (mask & folded) if mutation == "argument_xor_is_and" \
                else (mask ^ folded)
    else:
        mask = mix_source & BITS_MASK
        if mutation == "source_mask_is_f":
            mask = mix_source & 0x0F
        elif mutation == "source_mask_dropped":
            mask = mix_source
        written = (mask & folded) if mutation == "source_xor_is_and" \
            else (mask ^ folded)
        if mutation == "shift_is_one":
            shifted = source >> 1
        elif mutation == "shift_is_left":
            shifted = (source << BITS_SHIFT) & MASK
        elif mutation == "shift_is_arithmetic":
            shifted = (sign_extended(source) >> BITS_SHIFT) & MASK
        elif mutation == "source_not_shifted":
            shifted = source
        else:
            shifted = source >> BITS_SHIFT
    if mutation == "esi_store_dropped":
        written = folded                # the first store's value stands
    elif mutation == "esi_store_is_the_argument":
        written = argument
    chars[CHAR_AT] = written & 0xFF
    struct.pack_into("<I", words, WORD_AT, shifted)

    registers["eax"] = (answer & 0xFF) if mutation == "eax_is_the_byte" else answer
    for name in ("ebx", "edx", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = ENTRY_ESP - 4

    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "saved_ebx_missing":
        below[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
    if mutation != "pushed_seed_missing":
        below[PUSHED_SEED:PUSHED_SEED + 4] = dword(seeded & MASK)
    call_word = CALL_RETURN + 5 if mutation == "call_word_is_five_off" \
        else CALL_RETURN
    if mutation != "folder_not_called":
        below[CALL_WORD:CALL_WORD + 4] = dword(call_word)
    if mutation == "below_written":
        below[0:4] = dword(0)

    above_window = bytearray(pattern(STACK_WINDOW, seed))
    above_window[0:4] = dword(emu.RET_MAGIC)
    above_window[ARG_INDEX:ARG_INDEX + 4] = dword(argument_word)
    if mutation == "above_written":
        above_window[0:4] = dword(0)

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    bundle = {"registers": dict((name, registers[name]) for name in REGISTERS),
              "esp": esp, "below": bytes(below),
              "above": bytes(above_window), "chars": bytes(chars),
              "words": bytes(words), "guard": guard}
    return bundle


MUTATIONS = ("folder_not_called", "sign_extend_is_zero_extend", "fold_is_lower",
             "fold_range_is_one_low", "fold_range_is_one_high",
             "first_store_dropped", "esi_store_dropped",
             "esi_store_is_the_argument", "low_limit_is_one_below",
             "low_limit_is_one_above", "low_compare_is_unsigned",
             "keep_compare_is_strictly_above", "branches_swapped",
             "argument_byte_is_zero", "argument_mask_is_two",
             "argument_mask_dropped", "argument_xor_is_and",
             "source_mask_is_f", "source_mask_dropped", "source_xor_is_and",
             "source_read_is_plus_4", "shift_is_one", "shift_is_left",
             "shift_is_arithmetic", "source_not_shifted", "eax_is_the_byte",
             "ebx_clobbered", "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_not_restored", "saved_ebp_missing", "saved_ebx_missing",
             "pushed_seed_missing", "call_word_is_five_off", "esp_off_by_four",
             "below_written", "above_written", "guard_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator; the CRT fold at FUN_00685385 runs for real."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        head = bytes(machine.read(FOLDER, 7))
        if head != b"\x83\x3d\xe4\xdf\x96\x00\x00":
            raise SystemExit(f"FUN_{FOLDER:08x} does not open with the gate the "
                             f"oracle assumes: {head.hex()}")

    def run(self, case):
        """(the character, the argument word, the source word, the seed)."""
        machine = self.machine
        mu = machine.mu
        (char_byte, argument_word, source_word, seed) = case
        registers = dict(incoming_of(seed))
        registers.update(entry_registers())
        mu.mem_write(CHARS, pattern(CHAR_BUFFER, seed))
        mu.mem_write(WORDS, pattern(WORD_BUFFER, seed))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        mu.mem_write(CHARS + CHAR_AT, bytes([char_byte]))
        mu.mem_write(WORDS + WORD_AT, dword(source_word))
        machine.call(FUNC, argument_word, limit=CALL_LIMIT, regs=registers)
        bundle = {"esp": mu.reg_read(UC_X86_REG_ESP),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                  "chars": bytes(mu.mem_read(CHARS, CHAR_BUFFER)),
                  "words": bytes(mu.mem_read(WORDS, WORD_BUFFER)),
                  "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE))}
        bundle["registers"] = dict(
            (name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
            for name in REGISTERS)
        return bundle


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
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[3]:08x} "
                        f"char=0x{case[0]:02x} arg=0x{case[1]:08x} "
                        f"source=0x{case[2]:08x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    fixed = len(fixed_cases())
    print(f"ok: {max(options.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if not message:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {message}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()