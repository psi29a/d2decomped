# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00627b70 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python seed_pick_in_range.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00627b70

`FUN_00627b70` (`0x627b70..0x627ba2`, 51 bytes, `DumpBytes 0x627b70 0x627ba3 0x33`,
2026-12-09):

    00627b70  PUSH EBP                        ; 55
    00627b71  MOV EBP,ESP                     ; 8b ec
    00627b73  MOV EAX,dword ptr [EBP+0xc]     ; 8b 45 0c   the holder, the second stack word
    00627b76  TEST EAX,EAX                    ; 85 c0
    00627b78  PUSH ESI                        ; 56         saves the incoming ESI
    00627b79  MOV ESI,ECX                     ; 8b f1      ESI = low
    00627b7b  JNZ 0x00627b82                  ; 75 05
    00627b7d  POP ESI; POP EBP; RET 0x8       ; 5e 5d c2 08 00    EAX is 0 here
    00627b82  MOV ECX,dword ptr [EAX]         ; 8b 08      the holder's first word
    00627b84  ADD ECX,0x20                    ; 83 c1 20   the seed block
    00627b87  CMP ESI,EDX                     ; 3b f2      low against high, signed
    00627b89  JL 0x00627b92                   ; 7c 07
    00627b8b  MOV EAX,ESI                     ; 8b c6      the answer is low
    00627b8d  POP ESI; POP EBP; RET 0x8       ; 5e 5d c2 08 00
    00627b92  SUB EDX,ESI                     ; 2b d6
    00627b94  ADD EDX,0x1                     ; 83 c2 01   count = high - low + 1
    00627b97  CALL 0x0045c3e0                 ; e8 44 48 e3 ff
    00627b9c  ADD EAX,ESI                     ; 03 c6      low plus the draw
    00627b9e  POP ESI; POP EBP; RET 0x8       ; 5e 5d c2 08 00

Two stack words and `RET 0x8`: the callee cleans them. `ECX` is the low end of the
range and `EDX` the high end, both signed, and `[EBP+0x8]` is read by nothing.
`[EBP+0xc]` is a holder whose first word is a base; the seed block the draw steps
is `*holder + 0x20`, the same `+0x20` the unit seed sits at elsewhere. A null
holder answers 0 with `ECX` and `EDX` left as they came. With `low >= high` (signed)
the answer is `low` and `ECX` still holds the seed block. Otherwise the count is
`high - low + 1` as a dword and `seed_rand_below` (`FUN_0045c3e0`, names.tsv:434)
draws from the block: one step `low * 0x6ac690c5 + high` stored back at `+0` and
`+4`, then for a count that is a power of two `(count - 1) & the new low word`,
which also leaves `ECX` holding that product, and otherwise `the new low word %
count`, the callee having done `XOR EDX,EDX` first so the dividend is the new low
word alone. The count here is a dword, so the signed range `low = 0x80000000,
high = 0x7fffffff` gives a count of 0 and the callee answers 0 without stepping,
as does a count of `0x80000000`. The answer is the draw plus `low`.

XrefsTo (2026-12-09) lists no call site for `FUN_00627b70`.

The observables of a case: the 0x200-byte block holding the holder at `+0` and the
seed block at `+0x100` with its state at `+0x120`, which the function reads and the
callee steps; the 0x40 bytes the frame leaves under the entry ESP, where the saved
`EBP` comes back at - 4, the saved `ESI` at - 8, the word the `CALL` at 0x627b97
leaves at - 0xc and, on the drawn arm, the three words the callee pushes at - 0x10
(the caller's `ESI`, which is `low`), - 0x14 (the caller's `EBX`) and - 0x18 (the
caller's `EDI`); the 12 bytes at and above the entry ESP (`RET_MAGIC` and the two
stack words); `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the ESP the `RET 0x8`
leaves and `EIP == emu.RET_MAGIC`. The callee runs for real, so the model carries
its step and its remainder. The fixed cases put the range on `low == high`, on
`low > high`, on the one pair whose count wraps to 0, on a count of `0x80000000`,
on a count of 2 with a state whose step carries, and on a null holder, so a swapped
compare, a count off by one, a dropped `+ low`, a draw the callee did not make and
a holder taken as null all differ.

`--mutation-check` plants one defect at a time in the model: the arms
(`holder_is_null`, `compare_is_swapped`), the seed block the model reads
(`holder_word_is_the_holder`, `state_not_plus_0x20`, `seed_state_off_by_four`,
`state_words_missing`), the count (`count_off_by_one`, `count_is_the_high`), the
answer (`low_not_added`, `answer_is_the_high`, `callee_answer_is_zero`), the step
(`seed_step_dropped`, `seed_step_drops_high`, `seed_step_wrong_magic`), the
registers and ESP (`ebx_not_kept`, `esi_not_kept`, `edi_not_kept`,
`ebp_not_restored`, `esp_off_by_four`) and the words (`saved_ebp_word_missing`,
`saved_esi_word_missing`, `call_return_word_missing`, `callee_pushes_missing`,
`argument_word_clobbered`, `holder_word_clobbered`).

`d2d` has no counterpart of this picker (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x627B70
NAME = "seed_pick_in_range"
CALLEE = 0x45C3E0                    # seed_rand_below, the draw added to low
MAGIC = 0x6AC690C5                   # MOV EDX, 0x6ac690c5 then MUL EDX in the callee
OTHER_MAGIC = 0x9E3779B9             # a decoy multiplier for the mutants
BLOCKS = 0x21000000                  # the holder block and the seed block a case plants
HOLDER = BLOCKS                      # the holder the second stack word points at
SEED_BASE = BLOCKS + 0x100           # the word the holder's first word holds
STATE_AT = SEED_BASE + 0x20          # ADD ECX,0x20 before the call
SPAN = 0x200                         # the window watched over the holder and the seed block
ARGC = 2
M32 = 0xFFFFFFFF
STOCK = ((FUNC, "558bec8b450c85c0568bf17505", "head"),
         (FUNC + 0x0D, "5e5dc20800", "null tail"),
         (FUNC + 0x12, "8b0883c120", "seed load"),
         (FUNC + 0x17, "3bf27c07", "compare"),
         (FUNC + 0x1B, "8bc65e5dc20800", "low tail"),
         (FUNC + 0x22, "2bd683c201", "count"),
         (FUNC + 0x27, "e84448e3ff", "call"),
         (FUNC + 0x2C, "03c65e5dc20800", "tail"))
RETURN_ADDRESS = FUNC + 0x2C         # the word the CALL at 0x627b97 leaves
CALL_LIMIT = 100000
WINDOW = 0x40
SAVED_EBP = WINDOW - 0x04
SAVED_ESI = WINDOW - 0x08
CALL_RETURN = WINDOW - 0x0C
PUSHED_ESI = WINDOW - 0x10
PUSHED_EBX = WINDOW - 0x14
PUSHED_EDI = WINDOW - 0x18
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the two words
ESP_AFTER_RET = SP_INIT                   # RET 0x8 pops the return word and both words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SMALL = (0, 1, 2, 3, 0x7F, 0x100, 0x7FFFFFFE, 0x7FFFFFFF, 0x80000000,
         0xFFFFFFFE, M32)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def signed(value):
    """A dword read as a signed word, the way CMP and JG read it."""
    value &= M32
    return value - 0x100000000 if value & 0x80000000 else value


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def step(seed_low, seed_high, magic=MAGIC, keep_high=True):
    """The state after the callee's step: the product's low word plus the state's
    high word, the product's high word plus that sum's carry."""
    product = seed_low * magic
    total = product + (seed_high if keep_high else 0)
    return total & M32, (total >> 32) & M32


def block_word(seed, offset):
    """The dword a planted block holds at `offset` inside it, for the mutants that
    read the state from another offset."""
    return struct.unpack_from("<I", blocks_image(seed, 0, 0), offset)[0]


def fixed_cases():
    """(low, high, unused word, null holder, state low, state high, seed): the
    range on a draw of 2, on `low == high`, on `low > high`, on the one pair whose
    count wraps to 0, on a count of `0x80000000`, on a wide count with a state
    whose step carries, and a null holder. Enumerated before the random cases."""
    cases = ((0x00000000, 0x00000001, 0x11111111, False, 0x00000000, 0x00000000, 0),
             (0x00000000, 0x00000001, 0x22222222, False, 0x00000002, 0xFFFFFFFF, 1),
             (0xFFFFFFFF, 0x00000000, 0x33333333, False, 0x00000002, 0x00000000, 2),
             (0x00000005, 0x00000005, 0x44444444, False, 0x00000003, 0x0000029A, 3),
             (0x00000007, 0x00000003, 0x55555555, False, 0x00000003, 0x0000029A, 4),
             (0x80000000, 0x7FFFFFFF, 0x66666666, False, 0x12345678, 0x9ABCDEF0, 5),
             (0x00000000, 0x7FFFFFFE, 0x77777777, False, 0xABCDEF01, 0x0000029A, 6),
             (0x00000000, 0x7FFFFFFF, 0x88888888, False, 0x12345678, 0x9ABCDEF0, 7),
             (0xFFFFFFFE, 0xFFFFFFFF, 0x99999999, False, 0x00000001, 0x00000000, 8),
             (0x00000003, 0x00000009, 0xAAAAAAAA, True, 0x00000001, 0x00000000, 9),
             (0x80000001, 0x7FFFFFFF, 0xBBBBBBBB, False, 0x00000001, 0x00000000, 10))
    return tuple(cases)


def random_case(rng):
    """A low and a high from the small domain or from anywhere in the dword range,
    a state from the same two domains, and once in twelve a null holder. The
    callee's `DIV` reads the new low word alone, so no state needs ruling out."""
    def word():
        return rng.choice(SMALL) if rng.getrandbits(1) else rng.getrandbits(32)
    return (word(), word(), rng.getrandbits(32), rng.randrange(12) == 0,
            word(), word(), rng.getrandbits(8))


def blocks_image(seed, seed_low, seed_high, at=STATE_AT, holder_word=SEED_BASE,
                 plant=True):
    """The block as a case leaves it: the pattern over the whole window, the
    holder's first word, and the two state words the draw reads."""
    data = bytearray(pattern(SPAN, seed))
    data[0:4] = dword(holder_word)
    if plant:
        data[at - BLOCKS:at - BLOCKS + 4] = dword(seed_low)
        data[at - BLOCKS + 4:at - BLOCKS + 8] = dword(seed_high)
    return bytes(data)


def frame_image(seed, incoming, low, saved_esi=True, call=False, deep=False,
                saved_ebp=True, pushes=True, retword=True):
    """The stack under the entry ESP as the call should leave it: the pattern with
    the saved `EBP` and `ESI` the frame pushes, and on the drawn arm the word the
    `CALL` leaves and the three the callee pushes."""
    data = bytearray(pattern(WINDOW, seed))
    if saved_ebp:
        data[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if saved_esi:
        data[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if call:
        if retword:
            data[CALL_RETURN:CALL_RETURN + 4] = dword(RETURN_ADDRESS)
        if pushes:
            data[PUSHED_ESI:PUSHED_ESI + 4] = dword(low)
            if deep:
                data[PUSHED_EBX:PUSHED_EBX + 4] = dword(incoming["ebx"])
                data[PUSHED_EDI:PUSHED_EDI + 4] = dword(incoming["edi"])
    return bytes(data)


def above_image(unused, holder, clobber=False):
    """The words at and above the entry ESP: the return address the caller pushed
    and the two stack words, which nothing writes."""
    if clobber:
        return dword(emu.RET_MAGIC) + dword(unused) + dword(0)
    return dword(emu.RET_MAGIC) + dword(unused) + dword(holder)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (low, high, unused, holder_null, seed_low, seed_high, seed) = case
    incoming = incoming_of(seed)
    seed_ptr = SEED_BASE + 0x20
    count = (high - low + 1) & M32
    arm = "null" if holder_null else ("roll" if signed(low) < signed(high) else "low")
    if mutation == "holder_is_null":
        arm = "null"
    elif mutation == "compare_is_swapped":
        arm = {"null": "null", "roll": "low", "low": "roll"}[arm]
    read_at = STATE_AT
    if mutation == "holder_word_is_the_holder":
        read_at = HOLDER + 0x20
    elif mutation == "state_not_plus_0x20":
        read_at = SEED_BASE
    elif mutation == "seed_state_off_by_four":
        read_at = STATE_AT + 4
    read_low, read_high = seed_low, seed_high
    if read_at != STATE_AT:
        read_low = block_word(seed, read_at - BLOCKS)
        read_high = block_word(seed, read_at - BLOCKS + 4)
    stepped = False
    new_low = new_high = 0
    draw = 0
    n = count
    ecx_out = seed_ptr
    edx_out = high
    if arm == "roll":
        if mutation == "count_off_by_one":
            n = (high - low) & M32
        elif mutation == "count_is_the_high":
            n = high
        if signed(n) >= 1:
            magic = OTHER_MAGIC if mutation == "seed_step_wrong_magic" else MAGIC
            new_low, new_high = step(read_low, read_high, magic,
                                     mutation != "seed_step_drops_high")
            stepped = mutation != "seed_step_dropped"
            if n & (n - 1):
                draw = 0 if mutation == "callee_answer_is_zero" else new_low % n
                edx_out = draw
            else:
                draw = 0 if mutation == "callee_answer_is_zero" else (n - 1) & new_low
                ecx_out = draw
                edx_out = new_high
        else:
            edx_out = n
    image = bytearray(blocks_image(seed, read_low, read_high, read_at,
                                   holder_word=HOLDER if mutation == "holder_word_is_the_holder"
                                   else SEED_BASE,
                                   plant=mutation != "state_words_missing"))
    if mutation == "holder_word_clobbered":
        image[0:4] = dword(0)
    if stepped:
        image[read_at - BLOCKS:read_at - BLOCKS + 4] = dword(new_low)
        image[read_at - BLOCKS + 4:read_at - BLOCKS + 8] = dword(new_high)
    if arm == "null":
        eax = 0
        ecx = low
        edx = high
        frame = frame_image(seed, incoming, low, call=False,
                            saved_ebp=mutation != "saved_ebp_word_missing")
    elif arm == "low":
        eax = low
        ecx = seed_ptr
        edx = high
        frame = frame_image(seed, incoming, low, call=False,
                            saved_esi=mutation != "saved_esi_word_missing",
                            saved_ebp=mutation != "saved_ebp_word_missing")
    else:
        deep = signed(n) >= 1
        eax = (draw + low) & M32
        if mutation == "low_not_added":
            eax = draw
        elif mutation == "answer_is_the_high":
            eax = high
        ecx = ecx_out
        edx = edx_out
        frame = frame_image(seed, incoming, low, call=True, deep=deep,
                            pushes=mutation != "callee_pushes_missing",
                            retword=mutation != "call_return_word_missing",
                            saved_esi=mutation != "saved_esi_word_missing",
                            saved_ebp=mutation != "saved_ebp_word_missing")
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    return {
        "blocks": bytes(image),
        "frame": frame,
        "above": above_image(unused, 0 if holder_null else HOLDER,
                             clobber=mutation == "argument_word_clobbered"),
        "eax": eax & M32,
        "ebx": 0 if mutation == "ebx_not_kept" else incoming["ebx"],
        "ecx": ecx & M32,
        "edx": edx & M32,
        "esi": 0x7A061C if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0 if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": esp,
    }


OBSERVABLES = ("blocks", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("holder_is_null", "compare_is_swapped", "holder_word_is_the_holder",
             "state_not_plus_0x20", "seed_state_off_by_four", "state_words_missing",
             "count_off_by_one", "count_is_the_high", "low_not_added",
             "answer_is_the_high", "callee_answer_is_zero", "seed_step_dropped",
             "seed_step_drops_high", "seed_step_wrong_magic", "ebx_not_kept",
             "esi_not_kept", "edi_not_kept", "ebp_not_restored", "esp_off_by_four",
             "saved_ebp_word_missing", "saved_esi_word_missing",
             "call_return_word_missing", "callee_pushes_missing",
             "argument_word_clobbered", "holder_word_clobbered")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("blocks", "frame", "above"):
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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[6]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator; each case refills the block window and the stack region under
    the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        if len(bytes(machine.read(BLOCKS, SPAN))) != SPAN:
            raise SystemExit(f"0x{BLOCKS:x} is not mapped for {SPAN} bytes")

    def run(self, case):
        """(low, high, unused, null holder, state low, state high, seed): fill the
        block and the frame, call the function and read back what it did and left
        behind."""
        (low, high, unused, holder_null, seed_low, seed_high, seed) = case
        machine = self.machine
        mu = machine.mu
        holder = 0 if holder_null else HOLDER
        mu.mem_write(BLOCKS, blocks_image(seed, 0, 0, plant=False))
        state = machine.view("seed", STATE_AT)          # the two words the draw steps
        state.low = seed_low
        state.high = seed_high
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        incoming = incoming_of(seed)
        machine.call(FUNC, unused, holder, ecx=low, edx=high,
                     regs={name: incoming[name] for name in ("eax", "ebx", "esi",
                                                              "edi", "ebp")},
                     limit=CALL_LIMIT)
        result = {"blocks": bytes(mu.mem_read(BLOCKS, SPAN)),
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()