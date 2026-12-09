# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0063a530 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python state_set_test_114.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0063a530

`FUN_0063a530` (`0x63a530..0x63a54b`, 28 bytes, `DumpBytes 0x63a530 0x63a54c 0x1c`,
2026-12-09):

    0063a530  PUSH EBP                       ; 55
    0063a531  MOV EBP,ESP                    ; 8b ec
    0063a533  MOV EAX,[0x00744304]           ; a1 04 43 74 00   the data tables
    0063a538  PUSH EBX                       ; 53
    0063a539  MOV EBX,[EAX+0x114]            ; 8b 98 14 01 00 00
    0063a53f  MOV EAX,[EBP+0x8]              ; 8b 45 08        the unit
    0063a542  CALL 0x0063a130                ; e8 e9 fb ff ff
    0063a547  POP EBX                        ; 5b
    0063a548  POP EBP                        ; 5d
    0063a549  RET 0x4                        ; c2 04 00

One stack word, a unit, and `RET 0x4`: the callee cleans it. `0x744304` holds the
data tables pointer that stats.md:22 and unnamed-frontier.md:344 read; the dword
at its +0x114 becomes `EBX` and the word becomes `EAX`, and `FUN_0063a130` — the
`state_words_intersect` of names.tsv, `EAX` the unit and `EBX` the set — runs on
them and ends on a bare `RET`, so the hook takes 0 stack words. This is the
member of the family unnamed-frontier.md:345 calls the state tests that sits
ahead of `state_set_test_b`: `FUN_0063a550` reads +0x118 and `FUN_0063a570`
(`state_set_test_b`) reads +0x11c, each with the same 28 bytes. The answer of the
call is what this function gives back in `EAX`.

XrefsTo (2026-12-09) lists no call site for `FUN_0063a530`.

The observables of a case: the hook event (the `EAX` and `EBX` the call carried),
the data tables block as the case left it, which the function only reads, the
0x10-byte stack region under the entry ESP, which holds the saved `EBP` and the
saved `EBX` the frame leaves and, on the called path, the return address the
`CALL` leaves at `ENTRY_ESP-0xc`, the 8 bytes at and above the entry ESP
(`RET_MAGIC` and the argument word), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`,
`EBP`, the ESP the `RET 0x4` leaves and `EIP == emu.RET_MAGIC`. The fixed cases
put the unit on 0, on 1 and on both sign edges, so a wrong table offset, a set
taken from elsewhere, a lost unit word and a callee that answered something else
all differ.

`--mutation-check` plants one defect at a time in the model: the table read
(`offset_is_118`, `offset_is_110`, `set_is_the_tables_base`, `set_is_zero`), the
call (`call_not_made`, `unit_is_zero`, `answer_is_zero`, `answer_is_the_unit`),
the registers and ESP (`ebx_not_restored`, `esi_not_kept`, `edi_is_zero`,
`ebp_not_restored`, `esp_off_by_four`), the stack words (`saved_ebp_word_missing`,
`saved_ebx_word_missing`, `call_return_word_missing`, `argument_word_clobbered`)
and the tables block (`tables_written`).

`d2d` has no counterpart of this wrapper (not compared).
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

FUNC = 0x63A530
NAME = "state_set_test_114"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CALLEE = 0x63A130                          # state_words_intersect, bare RET at 0x63a13e
TABLES_SLOT = 0x744304                     # the data tables pointer
SET_FIELD = 0x114                          # the set this member of the family reads
STOCK_AT, STOCK = FUNC, "558beca104437400"
SET_AT, SET_BYTES = FUNC + 0x08, "538b9814010000"
TAIL_AT, TAIL = FUNC + 0x17, "5b5dc20400"
RETURN_ADDRESS = FUNC + 0x17               # the word the CALL at 0x63a542 leaves
ARGC = 1
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
BLOCK, WINDOW = 0x140, 0x10
SAVED_EBP, SAVED_EBX, RETWORD = 0x0C, 0x08, 0x04
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the argument
ESP_AFTER_RET = SP_INIT                   # RET 0x4 pops the return word and the argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(unit, set_word, answer, seed): the unit on 0, on 1 and on both sign
    edges, so a lost or shifted unit word differs."""
    return [(0, 0x00000000, 0x5A5A5A5A, 0),
            (1, 0xFFFFFFFF, 0x5B5B5B5B, 1),
            (0x7FFFFFFF, 0x00000001, 0x5C5C5C5C, 2),
            (0x80000000, 0x80000000, 0x5D5D5D5D, 3),
            (MASK, 0x0000FFFF, 0x5E5E5E5E, 4)]


def random_case(rng):
    """A random unit word and a random set word, the set carrying bit 31 a third
    of the time since the intersect reads it as a bit mask."""
    set_word = rng.getrandbits(32)
    if rng.randrange(3) == 0:
        set_word |= 0x80000000
    return (rng.getrandbits(32), set_word, 0x40000000 + rng.getrandbits(24),
            rng.getrandbits(8))


class Rig:
    """One emulator with the intersect hooked; each case refills the data tables
    block and the stack region under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_AT, STOCK, "head"), (SET_AT, SET_BYTES, "set"),
                                (TAIL_AT, TAIL, "tail")):
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = ()
        self.answer = 0
        machine.hook(CALLEE, self.on_callee, 0)
        self.tables = machine.alloc(BLOCK)
        machine.w32(TABLES_SLOT, self.tables)

    def on_callee(self, machine):
        """Record the unit and the set the call carried."""
        self.seen += (("intersect", machine.mu.reg_read(UC_X86_REG_EAX),
                       machine.mu.reg_read(UC_X86_REG_EBX)),)
        return self.answer

    def run(self, case):
        """(unit, set_word, answer, seed): fill the data tables block, call the
        function and read back what it did and left behind."""
        (unit, set_word, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen, self.answer = (), answer
        mu.mem_write(self.tables, pattern(BLOCK, seed))
        machine.w32(self.tables + SET_FIELD, set_word)
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        incoming = incoming_of(seed)
        machine.call(FUNC, unit, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={name: incoming[name] for name in ("eax", "ebx", "esi",
                                                              "edi", "ebp")},
                     limit=CALL_LIMIT)
        result = {"calls": self.seen,
                  "tables": bytes(mu.mem_read(self.tables, BLOCK)),
                  "frame": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC))),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def field_word(seed, field):
    """The dword the data tables block holds at a field."""
    return struct.unpack("<I", pattern(BLOCK, seed)[field:field + 4])[0]


def tables_image(seed, set_word, clobber=False):
    """The data tables block as the case leaves it: the pattern with the set word
    at the field this member of the family reads, which the function only reads."""
    data = bytearray(pattern(BLOCK, seed))
    data[SET_FIELD:SET_FIELD + 4] = b"\x00" * 4 if clobber else dword(set_word)
    return bytes(data)


def frame_image(seed, incoming, called, mutation=None):
    """The stack under the entry ESP as the call should leave it: the pattern with
    the saved EBP and the saved EBX the frame writes and, on the called path, the
    return address the CALL leaves."""
    data = bytearray(pattern(WINDOW, seed))
    if called and mutation != "call_return_word_missing":
        data[RETWORD:RETWORD + 4] = dword(RETURN_ADDRESS)
    if mutation != "saved_ebp_word_missing":
        data[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "saved_ebx_word_missing":
        data[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
    return bytes(data)


def above_image(unit, clobber=False):
    """The words at and above the entry ESP: the return address the caller pushed
    and the argument word, which the callee pops and leaves as it came."""
    return dword(emu.RET_MAGIC) + dword(0 if clobber else unit)


def model(case, mutation=None, tables=0):
    """What the function should do, from the disassembly and the case inputs only:
    the answer of the callee is an input of the model, never read back from the
    hook."""
    (unit, set_word, answer, seed) = case
    incoming = incoming_of(seed)
    carried_set = set_word
    if mutation == "offset_is_118":
        carried_set = field_word(seed, SET_FIELD + 4)
    elif mutation == "offset_is_110":
        carried_set = field_word(seed, SET_FIELD - 4)
    elif mutation == "set_is_the_tables_base":
        carried_set = tables
    elif mutation == "set_is_zero":
        carried_set = 0
    called = mutation != "call_not_made"
    calls = ()
    if called:
        calls = (("intersect", 0 if mutation == "unit_is_zero" else unit, carried_set),)
    eax = answer if called else 0
    if mutation == "answer_is_zero":
        eax = 0
    elif mutation == "answer_is_the_unit":
        eax = unit
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    return {
        "calls": calls,
        "tables": tables_image(seed, set_word, clobber=mutation == "tables_written"),
        "frame": frame_image(seed, incoming, called, mutation),
        "above": above_image(unit, clobber=mutation == "argument_word_clobbered"),
        "eax": eax,
        "ebx": 0 if mutation == "ebx_not_restored" else incoming["ebx"],
        "ecx": incoming["ecx"],
        "edx": incoming["edx"],
        "esi": 0x7A061C if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0 if mutation == "edi_is_zero" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": esp,
    }


OBSERVABLES = ("calls", "tables", "frame", "above", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("offset_is_118", "offset_is_110", "set_is_the_tables_base",
             "set_is_zero", "call_not_made", "unit_is_zero", "answer_is_zero",
             "answer_is_the_unit", "ebx_not_restored", "esi_not_kept",
             "edi_is_zero", "ebp_not_restored", "esp_off_by_four",
             "saved_ebp_word_missing", "saved_ebx_word_missing",
             "call_return_word_missing", "argument_word_clobbered",
             "tables_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("tables", "frame", "above"):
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
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation, tables=rig.tables)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[3]:02x} {key}: "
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