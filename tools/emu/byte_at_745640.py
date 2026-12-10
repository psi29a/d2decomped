# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0063e7c0 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python byte_at_745640.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0063e7c0

`FUN_0063e7c0` (`0x63e7c0..0x63e7d0`, 17 bytes, `DumpBytes 0x63e7c0 0x63e7d1 0x11`,
2026-12-09):

    0063e7c0  PUSH EBP                       ; 55
    0063e7c1  MOV EBP,ESP                    ; 8b ec
    0063e7c3  MOVZX EAX,byte ptr [EBP+0x8]   ; 0f b6 45 08    the low byte of the word
    0063e7c7  MOV AL,byte ptr [EAX+0x745640] ; 8a 80 40 56 74 00
    0063e7cd  POP EBP                        ; 5d
    0063e7ce  RET 0x4                        ; c2 04 00

One stack word and `RET 0x4`: the callee cleans it. `MOVZX` takes the word's low
byte into `EAX`, so the index is 0..255 and the upper bytes of `EAX` stay 0; the
byte at `0x745640 + index` then moves into `AL` and comes back as the answer.
Nothing else is read and nothing is written: the frame only saves and restores
`EBP`. `0x745640` is a `.data` byte table; `FUN_0063e780` carries the same 17 bytes
reading `0x7455c0` and the sibling at `0x63e7a0` reads `0x745600`, the 8-way step
table skills.md:2398 and act1-end.md:394 read.

XrefsTo (2026-12-09) lists no call site for `FUN_0063e7c0`.

The observables of a case: the 0x140-byte window over `0x745600` and this table at
`0x745640`, which the function only reads, the 4 bytes the frame leaves under the
entry ESP with the saved `EBP`, the 8 bytes at and above the entry ESP
(`RET_MAGIC` and the argument word), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the ESP the `RET 0x4`
leaves and `EIP == emu.RET_MAGIC`. The fixed cases take the index on 0, on 1, on
0x7f, on 0x80 and on 0xff and put the word's upper bytes on a pattern, so an index
taken from the wrong byte, a sign-extended read, a table one byte off and an
answer that is the index rather than the byte it fetches all differ.

`--mutation-check` plants one defect at a time in the model: the index
(`index_is_zero`, `index_is_the_high_byte`, `index_off_by_one`), the read
(`table_off_by_one`, `table_is_the_step_table`, `answer_is_the_index`,
`answer_is_zero`, `answer_sign_extended`), the registers and ESP (`ebx_is_zero`,
`esi_not_kept`, `edi_is_zero`, `ebp_not_restored`, `esp_off_by_four`) and the
words (`saved_ebp_word_missing`, `argument_word_clobbered`, `table_written`).

`d2d` has no counterpart of this getter (not compared).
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

FUNC = 0x63E7C0
NAME = "byte_at_745640"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
WINDOW_BASE = 0x745600                    # the lower of the two tables in the window
TABLE = 0x745640                          # the byte table this getter reads
TABLE_OFFSET = TABLE - WINDOW_BASE        # 0x40: where this table sits in the window
STOCK_AT, STOCK = FUNC, "558bec0fb64508"
READ_AT, READ = FUNC + 0x07, "8a8040567400"
TAIL_AT, TAIL = FUNC + 0x0D, "5dc20400"
ARGC = 1
TABLE_SIZE = 0x100                        # the index MOVZX allows
SPAN = 0x140                              # the window watched, both tables inside it
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x10
SAVED_EBP = 0x0C
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the argument
ESP_AFTER_RET = SP_INIT                   # RET 0x4 pops the return word and the argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere; the bank
    (i >> 7) moves the value too, so offsets 128 apart differ."""
    return bytes((((i * 7 + seed + (i >> 7)) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(word, seed): the index on 0, on 1, below and above 0x80 and on 0xff, with
    the upper bytes of the word filled so a wrong byte of the word differs."""
    return [(0x00000000, 0), (0x00000001, 1), (0x0000007F, 2),
            (0x12340080, 3), (0xABCD00FF, 4), (0x00000100, 5),
            (0x80000000 | 0x41, 6)]


def random_case(rng):
    """A random word whose low byte is the index; a third of them keep the upper
    bytes non-zero so the MOVZX is what picks the index."""
    word = rng.getrandbits(32)
    if rng.randrange(3):
        word &= 0xFF
    return (word, rng.getrandbits(8))


def table_image(seed, clobber=False):
    """The table window as the case leaves it: the pattern over both tables, which
    the function only reads."""
    data = bytearray(pattern(SPAN, seed))
    if clobber:
        data[TABLE_OFFSET] = 0x00
    return bytes(data)


def frame_image(seed, incoming, keep=True):
    """The stack under the entry ESP as the call should leave it: the pattern with
    the entry EBP the frame pushes at its last word."""
    data = bytearray(pattern(WINDOW, seed))
    if keep:
        data[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    return bytes(data)


def above_image(word, clobber=False):
    """The words at and above the entry ESP: the return address the caller pushed
    and the argument word, which nothing writes."""
    return dword(emu.RET_MAGIC) + dword(0 if clobber else word)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (word, seed) = case
    incoming = incoming_of(seed)
    index = word & 0xFF
    if mutation == "index_is_zero":
        index = 0
    elif mutation == "index_is_the_high_byte":
        index = (word >> 8) & 0xFF
    elif mutation == "index_off_by_one":
        index = (index + 1) & 0xFF
    offset = TABLE_OFFSET + index
    if mutation == "index_bit_7_cleared":
        offset = TABLE_OFFSET + (index & 0x7F)    # the byte of the bank below
    if mutation == "table_off_by_one":
        offset += 1
    elif mutation == "table_is_the_step_table":
        offset = index
    byte = pattern(SPAN, seed)[offset]
    eax = byte
    if mutation == "answer_is_the_index":
        eax = index
    elif mutation == "answer_is_zero":
        eax = 0
    elif mutation == "answer_sign_extended":
        eax = byte - 0x100 if byte & 0x80 else byte
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    return {
        "table": table_image(seed, clobber=mutation == "table_written"),
        "frame": frame_image(seed, incoming, keep=mutation != "saved_ebp_word_missing"),
        "above": above_image(word, clobber=mutation == "argument_word_clobbered"),
        "eax": eax & MASK,
        "ebx": 0 if mutation == "ebx_is_zero" else incoming["ebx"],
        "ecx": incoming["ecx"],
        "edx": incoming["edx"],
        "esi": 0x7A061C if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0 if mutation == "edi_is_zero" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": esp,
    }


OBSERVABLES = ("table", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("index_is_zero", "index_is_the_high_byte", "index_off_by_one",
             "index_bit_7_cleared",
             "table_off_by_one", "table_is_the_step_table", "answer_is_the_index",
             "answer_is_zero", "answer_sign_extended", "ebx_is_zero",
             "esi_not_kept", "edi_is_zero", "ebp_not_restored", "esp_off_by_four",
             "saved_ebp_word_missing", "argument_word_clobbered", "table_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("table", "frame", "above"):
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
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[1]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator; each case refills the table window and the stack region
    under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_AT, STOCK, "head"), (READ_AT, READ, "read"),
                                (TAIL_AT, TAIL, "tail")):
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        if len(bytes(machine.read(WINDOW_BASE, SPAN))) != SPAN:
            raise SystemExit(f"0x{WINDOW_BASE:x} is not mapped for {SPAN} bytes")

    def run(self, case):
        """(word, seed): fill the table window, call the function and read back
        what it did and left behind."""
        (word, seed) = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(WINDOW_BASE, pattern(SPAN, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        incoming = incoming_of(seed)
        machine.call(FUNC, word, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={name: incoming[name] for name in ("eax", "ebx", "esi",
                                                              "edi", "ebp")},
                     limit=CALL_LIMIT)
        result = {"table": bytes(mu.mem_read(WINDOW_BASE, SPAN)),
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