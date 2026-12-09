# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00627830 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python unit_stat_total_if_queued.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00627830

`FUN_00627830` (`0x627830..0x62785a`, 43 bytes, `DumpBytes 0x627830 0x62785b 0x2b`,
2026-12-09):

    00627830  PUSH EBP                       ; 55
    00627831  MOV EBP,ESP                    ; 8b ec
    00627833  MOV EAX,[EBP+0x8]              ; 8b 45 08     the unit
    00627836  MOV ECX,[EAX+0x5c]             ; 8b 48 5c     its stat list
    00627839  TEST ECX,ECX                   ; 85 c9
    0062783b  JNZ 0x00627843                 ; 75 06
    0062783d  XOR EAX,EAX                    ; 33 c0
    0062783f  POP EBP                        ; 5d
    00627840  RET 0x8                        ; c2 08 00
    00627843  TEST dword ptr [ECX+0x10],0x80000000 ; f7 41 10 00 00 00 80
    0062784a  JZ 0x0062783d                  ; 74 f1
    0062784c  MOV EDX,[EBP+0xc]              ; 8b 55 0c     the stat
    0062784f  SHL EDX,0x10                   ; c1 e2 10
    00627852  CALL 0x00626200                ; e8 a9 e9 ff ff
    00627857  POP EBP                        ; 5d
    00627858  RET 0x8                        ; c2 08 00

Two stack words, a unit and a stat, and `RET 0x8`: the callee cleans them. The
stat list at unit +0x5c is the one stats.md:3 opens with; the answer of this
function is 0 unless that list is there and its flags at +0x10 carry bit 31, the
bit stats.md:19 reads as the list keeping a changed-stat queue. With both true the
function calls `FUN_00626200`, which char-panel.md:593 reads as a stat's total
taking `ECX` the list and `EDX` the key `stat << 16 | param` with `param` 0 here;
`FUN_00626200` ends on a bare `RET` at `0x62623c`, so the hook takes 0 stack
words and only `ECX` and `EDX` carry in. `EBX`, `ECX`, `EDX`, `ESI`, `EDI` and
`EBP` otherwise pass through: `ECX` holds the list on both paths because
`0x627836` runs before the test, `EDX` holds the key only on the called path, and
the skip path zeroes `EAX`.

XrefsTo (2026-12-09) lists no call site for `FUN_00627830`.

The observables of a case: the hook event (the `ECX` and `EDX` the call carried),
the unit block and the list block as the case left them, the 0x10-byte stack
region under the entry ESP, which holds the saved `EBP` the frame leaves and, on
the called path, the return address the `CALL` to `0x626200` leaves at
`ENTRY_ESP-8`, then the 12 bytes at
and above the entry ESP (`RET_MAGIC` and the two argument words), `EAX`, `EBX`,
`ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the ESP the `RET 0x8` leaves and
`EIP == emu.RET_MAGIC`. The fixed cases cover a missing list, bit 31 clear, bit 31
set, both flags together, and the stat on 0, 1, `0x80000000` and `0xFFFFFFFF`, so
a missing null test, a missing or inverted bit test, an unshifted key and a wrong
source word all differ.

`--mutation-check` plants one defect at a time in the model: the two tests
(`list_null_ignored`, `flag_bit_ignored`, `flag_bit_inverted`), the call
(`answer_is_zero`, `key_unshifted`, `key_uses_first_word`, `ecx_is_first_word`,
`key_is_incoming_edx`), the skip path (`eax_left_on_skip`), the registers and ESP
(`ebx_is_zero`, `edi_is_zero`, `esi_not_kept`, `ebp_not_restored`,
`esp_off_by_four`, `esp_off_by_eight`), the stack and heap words
(`saved_ebp_word_missing`, `return_word_missing`, `argument_word_clobbered`,
`unit_written`, `list_written`) .

`d2d` has no counterpart of this function (not compared).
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

FUNC = 0x627830
NAME = "unit_stat_total_if_queued"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CALLEE = 0x626200                          # a stat's total, bare RET at 0x62623c
STOCK_AT, STOCK = FUNC, "558bec8b45088b485c85c97506"
SKIP_AT, SKIP = FUNC + 0x0D, "33c05dc20800"
TAIL_AT, TAIL = FUNC + 0x27, "5dc20800"
ARGC = 2
UNIT_FIELD = 0x5C                          # the unit's stat list
FLAG_FIELD = 0x10                          # the list's flags
FLAG_BIT = 0x80000000                      # the bit stats.md:19 reads as a queue
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
BLOCK, WINDOW = 0x80, 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the arguments
ESP_AFTER_RET = SP_INIT                   # RET 0x8 pops the return word and the two arguments
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the caller had: the five custom ones plus the two the
    calling convention carries in."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(has_list, flags, stat, answer, seed): the missing list, the bit clear,
    the bit set, both flags at once, and the stat on its edges."""
    rows = [(False, 0, 0, 0x5A5A5A5A, 0),
            (False, FLAG_BIT, 7, 0x5B5B5B5B, 1),
            (True, 0, 0, 0x5C5C5C5C, 2),
            (True, 0x7FFFFFFF, 0x80000000, 0x5D5D5D5D, 3),
            (True, FLAG_BIT, 0, 0x5E5E5E5E, 4),
            (True, FLAG_BIT, 1, 0x5F5F5F5F, 5),
            (True, FLAG_BIT | 1, 0xFFFFFFFF, 0x60606060, 6),
            (True, 0x00008000, 0x00010000, 0x61616161, 7)]
    return rows


def random_case(rng):
    """A list present nine times out of ten, a flag word that carries bit 31 a
    third of the time, and a random stat."""
    has_list = rng.randrange(10) != 0
    flags = rng.getrandbits(32)
    if rng.randrange(3) == 0:
        flags |= FLAG_BIT
    else:
        flags &= ~FLAG_BIT
    stat = rng.choice((0, 1, 0x80000000, MASK)) if rng.randrange(4) == 0 \
        else rng.getrandbits(32)
    return (has_list, flags, stat, 0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def resolve(rig, raw):
    """Attach the two heap blocks the case runs on to a raw row."""
    has_list, flags, stat, answer, seed = raw
    return (has_list, flags, stat, answer, seed, rig.unit, rig.list)


class Rig:
    """One emulator with the total lookup hooked; each case refills the unit and
    the list block and the stack region under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_AT, STOCK, "head"), (SKIP_AT, SKIP, "skip"),
                                (TAIL_AT, TAIL, "tail")):
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = ()
        self.answer = 0
        machine.hook(CALLEE, self.on_callee, 0)
        self.unit = machine.alloc(BLOCK)
        self.list = machine.alloc(BLOCK)

    def on_callee(self, machine):
        """Record the list and the key the call carried."""
        self.seen += (("total", machine.mu.reg_read(UC_X86_REG_ECX),
                       machine.mu.reg_read(UC_X86_REG_EDX)),)
        return self.answer

    def run(self, case):
        """(has_list, flags, stat, answer, seed, unit, list): fill the two blocks,
        call the function and read back what it did and left behind."""
        (has_list, flags, stat, answer, seed, unit, list_at) = case
        machine = self.machine
        mu = machine.mu
        self.seen, self.answer = (), answer
        mu.mem_write(unit, pattern(BLOCK, seed))
        mu.mem_write(list_at, pattern(BLOCK, (seed + 1) & 0x7F))
        machine.w32(unit + UNIT_FIELD, list_at if has_list else 0)
        machine.w32(list_at + FLAG_FIELD, flags)
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        incoming = incoming_of(seed)
        machine.call(FUNC, unit, stat, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={name: incoming[name] for name in ("eax", "ebx", "esi",
                                                              "edi", "ebp")},
                     limit=CALL_LIMIT)
        result = {"calls": self.seen,
                  "unit": bytes(mu.mem_read(unit, BLOCK)),
                  "list": bytes(mu.mem_read(list_at, BLOCK)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC))),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def unit_image(seed, has_list, list_at, zero=False):
    """The unit block as the case leaves it: the pattern with the stat list at
    +0x5c, which the function only reads."""
    data = bytearray(pattern(BLOCK, seed))
    data[UNIT_FIELD:UNIT_FIELD + 4] = dword(0 if zero else (list_at if has_list else 0))
    return bytes(data)


def list_image(seed, flags, clobber=False):
    """The list block as the case leaves it: the pattern with the flags at +0x10,
    which the function only reads."""
    data = bytearray(pattern(BLOCK, (seed + 1) & 0x7F))
    data[FLAG_FIELD:FLAG_FIELD + 4] = b"\x00" * 4 if clobber else dword(flags)
    return bytes(data)


def below_image(seed, ebp_in, called, keep=True):
    """The stack under the entry ESP as the call should leave it: the pattern with
    the entry EBP the frame pushes at its last word, and, on the called path, the
    return address the CALL to the total lookup leaves at ENTRY_ESP-8."""
    data = bytearray(pattern(WINDOW, seed))
    if called:
        data[WINDOW - 8:WINDOW - 4] = dword(FUNC + 0x27)
    if keep:
        data[WINDOW - 4:WINDOW] = dword(ebp_in)
    return bytes(data)


def above_image(unit, stat, clobber=None, drop_return=False):
    """The words at and above the entry ESP: the return address the caller pushed
    and the two argument words, which the callee pops and leaves as they came."""
    data = b"" if drop_return else dword(emu.RET_MAGIC)
    for index, value in enumerate((unit, stat)):
        data += dword(0 if clobber == index else value)
    return data


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the answer of the callee is an input of the model, never read back from the
    hook."""
    (has_list, flags, stat, answer, seed, unit, list_at) = case
    incoming = incoming_of(seed)
    missing = not has_list
    bit_set = (flags & FLAG_BIT) != 0
    if mutation == "list_null_ignored":
        missing = False
    elif mutation == "flag_bit_ignored":
        bit_set = True
    elif mutation == "flag_bit_inverted":
        bit_set = not bit_set
    called = not missing and bit_set
    calls = ()
    if called:
        key = (stat << 16) & MASK
        if mutation == "key_unshifted":
            key = stat & MASK
        elif mutation == "key_uses_first_word":
            key = (unit << 16) & MASK
        elif mutation == "key_is_incoming_edx":
            key = incoming["edx"]
        list_arg = unit if mutation == "ecx_is_first_word" else (0 if missing else list_at)
        calls = (("total", list_arg, key),)
    eax = answer if called else 0
    if mutation == "answer_is_zero":
        eax = 0
    elif mutation == "eax_left_on_skip":
        eax = incoming["eax"] if not called else answer
    ecx = 0 if missing else list_at
    edx = ((stat << 16) & MASK) if called else incoming["edx"]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8
    return {
        "calls": calls,
        "unit": unit_image(seed, has_list, list_at,
                           zero=mutation == "unit_written"),
        "list": list_image(seed, flags, clobber=mutation == "list_written"),
        "below": below_image(seed, incoming["ebp"], called, keep=mutation != "saved_ebp_word_missing"),
        "above": above_image(unit, stat,
                             clobber=0 if mutation == "argument_word_clobbered" else None,
                             drop_return=mutation == "return_word_missing"),
        "eax": eax,
        "ebx": 0 if mutation == "ebx_is_zero" else incoming["ebx"],
        "ecx": ecx,
        "edx": edx,
        "esi": 0x7A061C if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0 if mutation == "edi_is_zero" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": esp,
    }


OBSERVABLES = ("calls", "unit", "list", "below", "above", "eax", "ebx", "ecx",
               "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("list_null_ignored", "flag_bit_ignored", "flag_bit_inverted",
             "answer_is_zero", "key_unshifted", "key_uses_first_word",
             "ecx_is_first_word", "key_is_incoming_edx", "eax_left_on_skip",
             "ebx_is_zero", "edi_is_zero", "esi_not_kept", "ebp_not_restored",
             "esp_off_by_four", "esp_off_by_eight", "saved_ebp_word_missing",
             "return_word_missing", "argument_word_clobbered", "unit_written",
             "list_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("unit", "list", "below", "above"):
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
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[4]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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


if __name__ == "__main__":
    main()