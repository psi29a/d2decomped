# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00449890 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python cdkey_pairs_to_hex.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00449890

`cdkey_pairs_to_hex` (the gap map's 119 bytes at 0x449890, last instruction
the bare RET at 0x449910; ECX a 16-character CD key rewritten in place, EDX
an output dword):

    PUSH EBX ; PUSH ESI ; PUSH EDI
    MOV EDI,0x1 ; MOV [EDX],0x0             ; the pair's bit, and *out zeroed first
    LEA ESI,[ECX+1] ; LEA EBX,[EDI+7]       ; 8 iterations
  loop: MOVZX EAX,byte ptr [ESI-1]          ; the pair's first character
        MOVSX EAX,byte ptr [EAX+0x6d59f0]   ; its value from the alphabet table
        LEA ECX,[EAX+EAX*0x2]               ; x3 ...
        MOVZX EAX,byte ptr [ESI]            ; ... and the second character's
        MOVSX EAX,byte ptr [EAX+0x6d59f0]
        LEA EAX,[EAX+ECX*0x8]               ; value = first * 24 + second
        CMP EAX,0x100 ; JC keep             ; unsigned: at or over 0x100 it ...
        SUB EAX,0x100 ; OR [EDX],EDI        ; ... loses one and sets the bit
    keep: MOV ECX,EAX ; SHR ECX,4 ; AND ECX,0xf
        CMP ECX,0xa ; JC ten ; ADD ECX,0x37 ; JMP conv ; ten: ADD ECX,0x30
    conv: AND EAX,0xf ; CMP EAX,0xa ; MOV [ESI-1],CL   ; the high hex digit into
        JC ten2 ; ADD EAX,0x37 ; JMP done ; ten2: ADD EAX,0x30  ; the pair's first
    done: MOV [ESI],AL                                  ; character; likewise the
        ADD ESI,2 ; ADD EDI,EDI ; SUB EBX,1 ; JNZ loop  ; second at [ESI]
      POP EDI ; POP ESI ; POP EBX ; RET

So each of the key's eight pairs becomes two hex-digit characters (the value
's digits, `0`..`9` then `A`..`F`), and a pair whose value reached 0x100 also
sets its bit (1, 2, 4, ... over the pairs) in *out - which is zeroed before
the loop, so any preset there does not survive. The value is signed-byte
arithmetic on the alphabet table at 0x6d59f0 (chatdlg.md calls it "the
alphabet"; a snapshot of its 256 bytes is ALPHABET below, read from game.exe's
.rdata on 2026-12-24): digits `2 4 6 7 8 9` are 0..5 and the letters
`B C D E F G H J K M N P R T V W X Z` (upper and lower case alike) are 6..23,
every other character is -1. A value can be negative or over 0x1FF (a `ZZ`
pair is 575), so the single 0x100 subtraction can leave it out of digit range
too; the model mirrors the exact 32-bit arithmetic either way.

The one caller is FUN_00449920 at 0x44997b (XrefsTo on 2026-12-24), the CD
key decode chatdlg.md:92 describes; mcp-connect.md documents this row as its
first step, and FUN_0043e900's screen check (chatdlg.md) reads the result.

The oracle writes the key into a buffer with a canary past its 16 characters
and a preset out dword; the observables are the 20 key-region bytes and the
out dword. Every mutant is caught by a fixed case, so `--count 1` proves the
same as the full run. The mutants: carry_threshold_low, carry_no_bit_set,
carry_bit_reversed, signed_cmp, pair_offset_swap, weight_swap, upper_low_swap,
hex_base_wrong, loop_count_7, loop_count_9, out_not_reset. (Skipping the
0x100 subtraction is not among them as a mutant: it leaves bits 8 and up,
which no observable reads.)

Re-check: Ghidra headless `Disasm 0x449890 0x449910` and `XrefsTo 0x449890`.

`d2d` has no port of this yet (0 porté); the key screens are frontend.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x449890                  # cdkey_pairs_to_hex
KEY_SIZE = 16
CANARY_SIZE = 4
CALL_LIMIT = 10000

# The alphabet table's 256 signed bytes, .rdata at 0x6d59f0 (the digits '2'
# ..'9' then the letters B..Z are 0..23, upper and lower case alike; every
# other character is -1). Read from game.exe on 2026-12-24.
ALPHABET = bytes.fromhex(
    "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
    "ffffffffffffffffffffffffffffffffffff00ff01ff02030405ffffffffffff"
    "ffff060708090a0b0cff0d0eff0f10ff11ff12ff13ff141516ff17ffffffffff"
    "ffff060708090a0b0cff0d0eff0f10ff11ff12ff13ff141516ff17ffffffffff"
    "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
    "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
    "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
    "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff")

MUTATIONS = ("carry_threshold_low", "carry_no_bit_set", "carry_bit_reversed",
             "signed_cmp", "pair_offset_swap", "weight_swap", "upper_low_swap",
             "hex_base_wrong", "loop_count_7", "loop_count_9", "out_not_reset")

OBSERVABLES = ("key", "out")


def pattern(size, seed):
    """A canary fill whose every byte differs from its neighbours'."""
    return bytes([(seed + 7 * index) & 0xFF for index in range(size)])


class Rig:
    """One emulator; each case writes its key and a preset out dword, calls
    the function once and reads back the key region and the output."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def setup(self, case):
        m = self.machine
        self.key = m.alloc(KEY_SIZE + CANARY_SIZE)
        m.mu.mem_write(self.key, case["key"])
        m.mu.mem_write(self.key + KEY_SIZE, pattern(CANARY_SIZE, 0xD1))
        self.out = m.alloc(4)
        m.w32(self.out, case.get("out_pre", 0xFFFFFFFF))
        return self.key, self.out

    def run(self, key, out):
        m = self.machine
        m.call(FUNC, ecx=key, edx=out, limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")

    def observe(self):
        m = self.machine
        return {"key": bytes(m.read(self.key, KEY_SIZE + CANARY_SIZE)),
                "out": m.r32(self.out)}


def hex_digit(value):
    """One nibble as the character game.exe writes: 0x30 or 0x37 plus it."""
    return (0x37 if value >= 0xA else 0x30) + value


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    image = bytearray(case["key"])
    image.extend(pattern(CANARY_SIZE, 0xD1))
    out = case.get("out_pre", 0xFFFFFFFF) & 0xFFFFFFFF \
        if mutation == "out_not_reset" else 0
    count = {"loop_count_7": 7, "loop_count_9": 9}.get(mutation, 8)
    for pair in range(count):
        first_at = 2 * pair
        second_at = first_at + 1
        if mutation == "pair_offset_swap":
            first_at, second_at = second_at, first_at
        # the table entries are signed bytes; the characters index unsigned
        first_value = ALPHABET[image[first_at]]
        first_value -= 256 if first_value >= 128 else 0
        second_value = ALPHABET[image[second_at]]
        second_value -= 256 if second_value >= 128 else 0
        value = (first_value * 24 + second_value) & 0xFFFFFFFF \
            if mutation != "weight_swap" else (second_value * 24 + first_value) & 0xFFFFFFFF
        threshold = 0x80 if mutation == "carry_threshold_low" else 0x100
        over = value >= threshold if mutation != "signed_cmp" \
            else (value - 0x100000000 if value >= 0x80000000 else value) >= threshold
        if over:
            value = (value - 0x100) & 0xFFFFFFFF
            bit = 1 << ((7 - pair) if mutation == "carry_bit_reversed" else pair)
            if mutation != "carry_no_bit_set":
                out = (out | bit) & 0xFFFFFFFF
        high, low = (value >> 4) & 0xF, value & 0xF
        if mutation == "upper_low_swap":
            high, low = low, high
        if mutation == "hex_base_wrong":
            image[first_at] = 0x30 + high
            image[second_at] = 0x30 + low
        else:
            image[first_at] = hex_digit(high)
            image[second_at] = hex_digit(low)
    return {"key": bytes(image), "out": out}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    cases = []
    cases.append({"key": b"Z" * 16})                                  # every pair carries:
    #                                                    value 575 -> 319, "3F" x8, out 0xFF
    cases.append({"key": b"Z2" + b"2Z" + b"ZZ" + b"CC" * 5})          # carrying pairs at bits
    #                                                    0 and 2 only: catches the bit order
    cases.append({"key": b"!" * 16})                                  # every character invalid:
    #                                                    value -25, carries everywhere, "E7" x8
    cases.append({"key": b"CF" * 8})                                  # no carry with a letter in
    #                                                    both digits: 0xB7 -> "B7" x8
    cases.append({"key": b"B" * 16, "out_pre": 0xFFFFFFFF})           # the preset out does not
    #                                                    survive: out ends 0
    cases.append({"key": b"9M" * 8, "out_pre": 0x5A5A5A5A})           # value 135, "87" x8, out 0
    return cases


VALID = [ord(c) for c in "246789BCDEFGHJKMNPRTVWXZbcdeghjkmnprtvwxz"]


def random_case(rng):
    """A random key of alphabet characters, invalid ones and stray bytes."""
    pool = VALID + [0x21, 0xFF]
    key = bytes(rng.choice(pool if rng.random() < 0.85 else range(256))
                for _ in range(KEY_SIZE))
    case = {"key": key}
    if rng.random() < 0.5:
        case["out_pre"] = rng.randrange(0, 4294967296)
    return case


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            key, out = rig.setup(case)
            rig.run(key, out)
            got = rig.observe()
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} {brief(case)}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} cdkey_pairs_to_hex")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()