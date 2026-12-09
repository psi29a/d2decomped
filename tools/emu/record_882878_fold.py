# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x882878 record fold of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python record_882878_fold.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00524540

`FUN_00524540` (505 bytes, 0x524540..0x52473a) reads four seed words out of the
struct `ECX` points at, walks a record of 52 words held in its one stack word and
writes four result words to the pointer `EDX` carries. `FUN_00524760`
(`table_882878_forward`) reaches it with `ECX` an output pointer of its own
caller, `EDX` the stack word it was given and the record `0x882878 + index*0x68`
pushed as the stack word, which is why the record stride is the 0x68 bytes this
function walks: eight rounds of six words plus the four words of the tail.

The eight rounds each fold two running seeds and two running sums over six words.
The fold is the shape used four times per round: with both sides nonzero the one
the `CMP` raises when the low half reads below the high half, less the high half,
plus the low half; with one side zero, 1 minus the other side.

    00524581  IMUL ECX,EDI                    ; the two words, multiplied
    00524584  MOVZX EDI,CX                    ; the low half
    00524587  SHR ECX,0x10                    ; the high half
    0052458a  CMP EDI,ECX
    0052458c  SBB EDX,EDX
    0052458e  NEG EDX
    00524590  SUB EDX,ECX
    00524592  ADD EDX,EDI                     ; the one, less the high half, plus the low half
    00524596  MOV EDX,0x1
    0052459b  SUB EDX,ECX                     ; one side zero: 1 - the other
    005245a6  MOVZX ECX,word ptr [ESI + 0x2]
    005245aa  ADD dword ptr [EBP + -0x4],ECX  ; the running sum
    005245bb  ADD EAX,ECX                     ; the running total
    00524677  SUB dword ptr [EBP + -0x8],0x1  ; the round counter, from 0x8
    00524681  JNZ 0x00524570
    00524711  RET 0x4

The tail reads the last four words: the first goes through the fold with the left
seed, the second and third are added to the running total and the running sum, the
fourth through the fold with the right seed. The four words land at the pointer
`EDX` brought, in that order, and `EAX` ends six bytes into it.

`XrefsTo 0x524540` on 2026-12-09 lists the one call in `FUN_00524760` at
`0x524774`. The fixed cases walk ten shapes, among them records of zero words,
records of 0xffff words and one built so the third fold of a round reads a zero
mix and takes its 1 - other branch. The random cases draw words over the whole
16 bit range. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x524540
NAME = "record_882878_fold"
ROUNDS = 8                                 # the counter the entry starts at
WORDS = 6                                  # words one round walks
RECORD_WORDS = 52                          # eight rounds of six, plus the four of the tail
RECORD_BYTES = RECORD_WORDS * 2            # 0x68, the stride FUN_00524760 scales by
HEADER_BYTES = 8                           # the four seed words
OUT_BYTES = 8                              # the four result words
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec83ec10"          # PUSH EBP, MOV EBP,ESP, SUB ESP,0x10
                      "0fb74102"              # MOVZX EAX,[ECX + 0x2]
                      "8955f0"                # MOV [EBP - 0x10],EDX, the result pointer
                      "0fb711"                # MOVZX EDX,[ECX]
                      "83c102"                # ADD ECX,0x2
                      "53"                    # PUSH EBX
                      "0fb75904"              # MOVZX EBX,[ECX + 0x4]
                      "56"                    # PUSH ESI
                      "8b7508"                # MOV ESI,[EBP + 0x8], the record
                      "83c102"                # ADD ECX,0x2
                      "8945fc"                # MOV [EBP - 0x4],EAX, the running sum
                      "0fb701"                # MOVZX EAX,[ECX]
                      "57"                    # PUSH EDI
                      "c745f808000000"        # MOV dword [EBP - 0x8],0x8
                      "eb04")                 # JMP into the round
TAIL_AT = FUNC + 0x1F3
TAIL = bytes.fromhex("5b8be55dc20400")       # POP EBX, frame, POP EBP, RET 0x4
MASK = 0xFFFFFFFF
WORD = 0xFFFF
EDGE = 0x10                              # the bytes read on either side of a block
WINDOW = 0x28                            # the frame the entry builds
OUT_LOCAL = 0x14                         # [EBP - 0x10], the result pointer
TEMP_LOCAL = 0x18                        # [EBP - 0xc], the low half one fold saves
COUNT_LOCAL = 0x1C                       # [EBP - 0x8], the round counter
SUM_LOCAL = 0x20                         # [EBP - 0x4], the running sum
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # the return word and the one stack argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def word_at(block, offset):
    """The dword a block holds at an offset."""
    return struct.unpack("<I", block[offset:offset + 4])[0]


def words(values):
    """A tuple of 16 bit words packed the way the record holds them."""
    return struct.pack("<" + "H" * len(values), *[value & WORD for value in values])


def fold(left, right, mutation=None):
    """One fold: the product of two words, the one added when the low half reads
    below the high half, less the high half and the low half; 1 minus the other
    side when a side is zero."""
    left &= WORD
    right &= WORD
    rule = 0 if mutation == "fold_zero_is_zero" else 1
    if left == 0:
        return (rule - right) & MASK
    if right == 0:
        return (rule - left) & MASK
    product = left * right
    high = (product >> 16) & MASK
    low = product & WORD
    if mutation == "fold_drop_never":
        carry = 0
    elif mutation == "fold_drop_always":
        carry = 1
    elif mutation == "fold_drop_is_greater":
        carry = 1 if low > high else 0
    else:
        carry = 1 if low < high else 0
    if mutation == "fold_halves_swapped":
        return (carry - low + high) & MASK
    return (carry - high + low) & MASK


def incoming_of(seed):
    """The registers the entry sees: the seeds in ECX, the result pointer in EDX."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x20000000 + seed, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def fixed_cases():
    """Ten shapes: records of one word, of zero words, of 0xffff, and one built
    so the third fold of the first round reads a zero mix."""
    plain = (0x0001,) * RECORD_WORDS
    zero = (0x0000,) * RECORD_WORDS
    full = (0xFFFF,) * RECORD_WORDS
    mixed = ((0x1234, 0, 0xFFFF, 0x0100, 0x8000, 0x0002) * 9)[:RECORD_WORDS]
    zero_mix = (0, 0, 0, 1, 0, 0) + plain[6:]          # the third fold reads a zero mix
    right_zero = (1, 0, 0, 0, 1, 0) + plain[6:]        # the fourth fold reads a zero word
    wide = tuple((number * 0x0B5F + 0x11) & WORD for number in range(RECORD_WORDS))
    odd = tuple(0x8000 | (number & 0x7FFF) for number in range(RECORD_WORDS))
    header = ((1, 2, 3, 4), (0, 0, 0, 0), (0xFFFF,) * 4, (0, 0xFFFF, 0, 0xFFFF),
              (0x8000, 0x8000, 0x8000, 0x8000), (1, 0, 0, 1), (0, 0, 0, 0),
              (0x1234, 0x5678, 0x9ABC, 0xDEF0), (0, 0xFFFF, 0, 0),
              (0x0100, 0x0001, 0xFFFF, 0x0002))
    records = (plain, zero, full, mixed, zero_mix, right_zero, wide, odd, plain,
               (0x0000, 0x0001) * 26)
    return [(header[number], records[number], 0x1234 + number,
             incoming_of(number + 1), number + 1)
            for number in range(len(header))]


def random_case(rng):
    """Random seed words and a random record."""
    header = tuple(rng.getrandbits(16) for _ in range(4))
    record = tuple(rng.getrandbits(16) for _ in range(RECORD_WORDS))
    if rng.randrange(4) == 0:                        # a record with room to be sparse
        record = tuple(0 if rng.randrange(3) == 0 else value for value in record)
    seed = rng.getrandbits(8)
    return (header, record, 0, incoming_of(seed), seed)


def resolve(rig, raw):
    """Attach the three blocks the entry is given."""
    (header, record, _, incoming, seed) = raw
    registers = dict(incoming)
    registers["ecx"] = rig.header              # the four seed words
    registers["edx"] = rig.out                 # where the four result words go
    return (header, record, rig.out, rig.record, registers, seed)


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the four result words, the frame the entry leaves and the registers it keeps."""
    (header, record, out, record_ptr, incoming, seed) = case
    (left, running, total, right) = header
    if mutation == "header_words_swapped":
        running, total = total, running
    left &= WORD
    right &= WORD
    blank = pattern(WINDOW, seed)
    temp = word_at(blank, TEMP_LOCAL)
    rounds = 7 if mutation == "rounds_is_7" else ROUNDS
    stride = 5 if mutation == "round_stride_is_5" else WORDS
    for number in range(rounds):
        base = number * stride
        found = tuple(record[base + index] if base + index < len(record) else 0
                      for index in range(WORDS))
        first, second, third, fourth, fifth, sixth = found
        if mutation == "round_words_swapped":
            second, third = third, second
        left = fold(left, first, mutation)                        # EDX, the first seed
        running = (running + second) & MASK                       # the sum at EBP - 0x4
        total = (total + third) & MASK                            # the total at EBP + 0x8
        right = fold(right, fourth, mutation)                     # EBX, the second seed
        mixed_seed = (total ^ left) & WORD
        if mutation == "third_seed_is_running":
            mixed_seed = (running ^ left) & WORD
        mixed_fold = fold(mixed_seed, fifth, mutation)
        mix = ((right ^ running) + mixed_fold) & WORD           # AND EDI,0xffff before the test
        if mix and sixth:
            temp = (mix * sixth) & WORD                           # the low half saved at EBP - 0xc
        if mutation == "temp_not_stored":
            temp = word_at(blank, TEMP_LOCAL)
        added = (mixed_fold + fold(mix, sixth, mutation)) & MASK  # the two folds of the tail of the round
        old_sum = running
        old_total = total
        fresh_sum = (fold(mix, sixth, mutation) ^ old_total) & MASK
        if mutation == "assignments_not_swapped":
            running = (added ^ old_sum) & MASK
            total = fresh_sum
        else:
            running = fresh_sum
            total = (added ^ old_sum) & MASK
        new_left = (left ^ fold(mix, sixth, mutation)) & MASK
        new_right = (right ^ added) & MASK
        if mutation == "left_seed_kept":
            new_left = left
        if mutation == "right_xor_missing":
            new_right = right
        left = new_left
        right = new_right

    tail = rounds * WORDS                                   # the four words the entry ends on
    first_word = record[tail]
    if mutation == "out0_is_the_seed":
        first_out = left & WORD
    elif mutation == "final_fold_uses_sum":
        first_out = fold(running, first_word, mutation) & WORD
    else:
        first_out = fold(left, first_word, mutation) & WORD
    second_word = running if mutation == "out1_uses_running" else record[tail + 1]
    third_word = total if mutation == "out2_uses_total" else record[tail + 2]
    second_out = (second_word + total) & WORD
    third_out = (third_word + running) & WORD
    kept_right = right & WORD
    last_word = record[tail + 3]
    if mutation == "out3_is_the_seed":
        fourth_out = kept_right
        exit_ecx = kept_right
        exit_edx = last_word
    elif kept_right == 0:
        fourth_out = (1 - last_word) & WORD
        exit_ecx = (1 - last_word) & MASK
        exit_edx = last_word
    elif last_word == 0:
        fourth_out = (1 - kept_right) & WORD
        exit_ecx = kept_right
        exit_edx = (1 - kept_right) & MASK
    else:
        answer = fold(kept_right, last_word, mutation)
        fourth_out = answer & WORD
        exit_ecx = answer & MASK
        exit_edx = (kept_right * last_word) & WORD           # MOVZX EDX,CX keeps the low half

    result = words((first_out, second_out, third_out, fourth_out))
    below = bytearray(blank)
    below[0x08:0x0C] = struct.pack("<I", incoming["edi"])        # the PUSH EDI
    below[0x0C:0x10] = struct.pack("<I", incoming["esi"])        # the PUSH ESI
    below[0x10:0x14] = struct.pack("<I", incoming["ebx"])        # the PUSH EBX
    below[OUT_LOCAL:OUT_LOCAL + 4] = struct.pack("<I", out)      # the result pointer
    below[TEMP_LOCAL:TEMP_LOCAL + 4] = struct.pack("<I", temp)
    below[COUNT_LOCAL:COUNT_LOCAL + 4] = struct.pack("<I", (ROUNDS - rounds) & MASK)
    below[SUM_LOCAL:SUM_LOCAL + 4] = struct.pack("<I", running)
    below[0x24:0x28] = struct.pack("<I", incoming["ebp"])        # the PUSH EBP
    if mutation == "below_caller_written":
        below[0x00:0x04] = struct.pack("<I", MASK)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = struct.pack("<I", emu.RET_MAGIC)                # the return word
    above[4:8] = struct.pack("<I", total)                        # the stack word, reused as the total
    if mutation == "above_caller_written":
        above[8:12] = struct.pack("<I", 0)

    after_edge = pattern(EDGE, (seed + 3) & 0x7F)
    if mutation == "out_written_past":
        after_edge = struct.pack("<I", MASK) + after_edge[4:]

    kept = dict(incoming)
    kept["eax"] = (out + 6) & MASK                 # EAX walks six bytes into the result
    kept["ecx"] = exit_ecx
    kept["edx"] = exit_edx
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == name + "_not_kept":
            kept[name] = 0

    esp = ENTRY_ESP + 8                            # the RET 0x4 pops the return word and the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    whole = {"out": result, "before": pattern(EDGE, seed),
             "after_edge": after_edge, "header": words(header),
             "record": words(record), "below": bytes(below),
             "above": bytes(above), "esp": esp}
    whole.update(kept)
    return whole


OBSERVABLES = ("out", "before", "after_edge", "header", "record", "below",
               "above", "esp") + REGISTERS

MUTATIONS = ("rounds_is_7", "round_stride_is_5", "round_words_swapped",
             "header_words_swapped", "third_seed_is_running", "left_seed_kept",
             "right_xor_missing", "assignments_not_swapped", "temp_not_stored",
             "fold_zero_is_zero", "fold_drop_never", "fold_drop_always",
             "fold_drop_is_greater", "fold_halves_swapped", "out0_is_the_seed",
             "final_fold_uses_sum",
             "out1_uses_running", "out2_uses_total", "out3_is_the_seed",
             "out_written_past", "below_caller_written", "above_caller_written",
             "ebx_not_kept", "esi_not_kept", "edi_not_kept", "ebp_not_kept",
             "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("out", "before", "after_edge", "header", "record", "below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case re-rolls the seed words, the record and the
    sentinels around the three blocks."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(TAIL_AT, len(TAIL))) != TAIL:
            raise SystemExit(f"FUN_{FUNC:08x} does not end with the bytes the oracle rebuilds")
        self.header = machine.alloc(HEADER_BYTES + 2 * EDGE) + EDGE
        self.record = machine.alloc(RECORD_BYTES + 2 * EDGE) + EDGE
        self.out = machine.alloc(OUT_BYTES + 2 * EDGE) + EDGE

    def run(self, case):
        """(header, record, out, record_ptr, ...): write the seed words and the
        record, call the entry and read back what it did."""
        (header, record, out, record_ptr, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(self.header, words(header))
        mu.mem_write(self.record, words(record))
        mu.mem_write(self.out - EDGE, pattern(EDGE, seed))
        mu.mem_write(self.out, pattern(OUT_BYTES, (seed + 1) & 0x7F))
        mu.mem_write(self.out + OUT_BYTES, pattern(EDGE, (seed + 3) & 0x7F))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.call(FUNC, record_ptr, limit=CALL_LIMIT, regs=dict(incoming))
        result = {"out": bytes(mu.mem_read(out, OUT_BYTES)),
                  "before": bytes(mu.mem_read(out - EDGE, EDGE)),
                  "after_edge": bytes(mu.mem_read(out + OUT_BYTES, EDGE)),
                  "header": bytes(mu.mem_read(self.header, HEADER_BYTES)),
                  "record": bytes(mu.mem_read(record_ptr, RECORD_BYTES)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = [resolve(rig, raw) for raw in fixed_cases()]
    cases.extend(resolve(rig, random_case(rng))
                 for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0][0]:04x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 8:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 8:08x}")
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


if __name__ == "__main__":    main()
