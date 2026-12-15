# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x520550 Battle.net word store of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python bnet_word_882000_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00520550

`FUN_00520550` (38 bytes, 0x520550..0x520575) is a fastcall over ECX. It takes
the Battle.net critical section, stores ECX into the word at `0x882000`, lets the
section go and answers 1. Both imports sit in slots, so the oracle stores a
stand-in slot in each and records the record each call is handed.

    00520550  PUSH ESI
    00520551  PUSH 0x882004
    00520556  MOV ESI,ECX
    00520558  CALL dword ptr [0x006cc218]   ; EnterCriticalSection, ret pops 4
    0052055e  PUSH 0x882004
    00520563  MOV dword ptr [0x00882000],ESI
    00520569  CALL dword ptr [0x006cc214]   ; LeaveCriticalSection, ret pops 4
    0052056f  MOV EAX,0x1
    00520574  POP ESI
    00520575  RET

The record each call takes is `0x882004`, the section `bnqueue_init`
(`FUN_005201e0`) initialises through slot `0x6cc210` and `bnqueue_push`
(`FUN_00520210`) and `bnet_set_first_once` (`FUN_005204a0`) take as well
(names.tsv). The routine saves its input in ESI before EnterCriticalSection and does
not restore ECX after LeaveCriticalSection: the original ECX surviving is an
observation under the oracle's import stand-ins, which leave ECX alone, not a
postcondition of the routine. ESI comes back as it went in and the answer is
1. `XrefsTo 0x520550` on 2026-12-10 lists two
calls, `FUN_00520fe0` at `0x52106a` and `FUN_005212d0` at `0x521581`.
`DumpBytes 0x520550 0x520576 38` on 2026-12-10.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x520550
NAME = "bnet_word_882000_set"
ENTER_IMPORT = 0x6CC218                        # the import slot EnterCriticalSection sits in
LEAVE_IMPORT = 0x6CC214                        # the import slot LeaveCriticalSection sits in
LOCK_WORD = 0x882004                           # the record both imports take
TARGET = 0x882000                              # the word the entry stores ECX into
SEED_WORD = 0x5A5A5A5A                         # what the target starts as, so a write shows
WINDOW_BASE = 0x881FF0                         # the bytes around the target word
WINDOW_SIZE = 0x40                             # up to 0x882030
GUARD = emu.HEAP + 0x40000                     # a region the entry must not touch
GUARD_SIZE = 0x20
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                        # the return word only; ECX comes in a register
ESP_AFTER_RET = ENTRY_ESP + 4
WIN_BASE = ENTRY_ESP - 12                      # the two pushes and the deeper CALL word
WIN_SIZE = 12
LEAVE_RETURN = 0x52056F                        # the address the CALL at 0x520569 leaves
WIN_CALL_RETURN = 0x00                         # WIN_BASE, the word the CALL at 0x520569 pushed
WIN_ARGUMENT = 0x04                            # WIN_BASE + 0x4, the PUSH at 0x52055e
WIN_SAVED_ESI = 0x08                           # WIN_BASE + 0x8, the PUSH ESI at 0x520550
ABOVE_SIZE = 4                                 # the return word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Memory with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees; it reads ECX and keeps the rest."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def regs_of(case):
    """The registers of a case, with ECX holding the word to store."""
    regs = incoming_of(case[1])
    regs["ecx"] = case[0]
    return regs


def window_of(case):
    """The bytes around the target word, the target itself seeded apart."""
    _stored, seed = case[0], case[1]
    body = bytearray(pattern(WINDOW_SIZE, seed))
    body[TARGET - WINDOW_BASE:TARGET - WINDOW_BASE + 4] = dword(SEED_WORD)
    return bytes(body)


def guard_of(seed, written):
    body = bytearray(pattern(GUARD_SIZE, seed))
    if written:
        body[0] = 0
    return bytes(body)


def above_of(seed, written):
    """The return word the entry came in on."""
    above = bytearray(pattern(ABOVE_SIZE, seed))
    above[0:4] = dword(0 if written else emu.RET_MAGIC)
    return bytes(above)


def model(case, mutation=None):
    """What the entry leaves behind: the two imports it calls, the word it
    stores, the registers and the three words it pushed."""
    stored, seed = case[0], case[1]
    tag = mutation
    incoming = regs_of(case)
    answer = 1
    if tag == "answer_is_zero":
        answer = 0
    elif tag == "answer_is_the_stored_word":
        answer = stored

    registers = dict(incoming)
    registers["eax"] = answer
    if tag == "esi_is_not_restored":
        registers["esi"] = stored
    if tag == "ecx_is_cleared":
        registers["ecx"] = 0
    if tag == "edx_is_cleared":
        registers["edx"] = 0
    if tag == "ebp_is_the_frame":
        registers["ebp"] = ENTRY_ESP - 4

    window = bytearray(window_of(case))
    if tag == "word_is_not_stored":
        pass
    elif tag == "word_is_cleared":
        window[TARGET - WINDOW_BASE:TARGET - WINDOW_BASE + 4] = dword(0)
    elif tag == "word_offset_is_wrong":
        window[TARGET - WINDOW_BASE + 4:TARGET - WINDOW_BASE + 8] = dword(stored)
    else:
        window[TARGET - WINDOW_BASE:TARGET - WINDOW_BASE + 4] = dword(stored)
    if tag == "window_is_rewritten":
        window[0:4] = dword(0)

    calls = []
    if tag != "enter_call_missing":
        site = LOCK_WORD + 4 if tag == "enter_record_is_plus_four" else LOCK_WORD
        calls.append(("enter", (site,)))
    if tag != "leave_call_missing":
        site = 0 if tag == "leave_record_is_zero" else LOCK_WORD
        calls.append(("leave", (site,)))

    win = bytearray(pattern(WIN_SIZE, seed))
    if tag != "call_return_missing":
        site = LEAVE_RETURN + 1 if tag == "call_return_is_plus_one" else LEAVE_RETURN
        win[WIN_CALL_RETURN:WIN_CALL_RETURN + 4] = dword(site)
    if tag != "argument_missing":
        win[WIN_ARGUMENT:WIN_ARGUMENT + 4] = dword(LOCK_WORD)
    if tag != "saved_esi_missing":
        win[WIN_SAVED_ESI:WIN_SAVED_ESI + 4] = dword(incoming["esi"])

    esp = ESP_AFTER_RET
    if tag == "esp_is_the_entry":
        esp = ENTRY_ESP
    elif tag == "esp_is_above_the_return_word":
        esp = ENTRY_ESP + 8
    elif tag == "esp_is_inside_the_window":
        esp = ENTRY_ESP - 12

    return {"calls": tuple(calls), "ended": "return", "registers": registers,
            "esp": esp, "win": bytes(win), "window": bytes(window),
            "guard": guard_of(seed, tag == "guard_is_written"),
            "above": above_of(seed, tag == "return_word_written")}


MUTATIONS = ("word_is_not_stored", "word_is_cleared", "word_offset_is_wrong",
             "window_is_rewritten", "enter_call_missing", "leave_call_missing",
             "enter_record_is_plus_four", "leave_record_is_zero",
             "answer_is_zero", "answer_is_the_stored_word", "esi_is_not_restored",
             "ecx_is_cleared", "edx_is_cleared", "ebp_is_the_frame",
             "call_return_missing", "call_return_is_plus_one",
             "argument_missing",
             "saved_esi_missing", "guard_is_written", "return_word_written",
             "esp_is_the_entry", "esp_is_above_the_return_word",
             "esp_is_inside_the_window")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}"
        return "registers differ but no field does"
    if key == "calls":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return f"record {index}: got={got[index]!r} want={want[index]!r}"
        return f"got={len(got)} records want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


STOCK = bytes.fromhex("".join((
    "56",                                     # PUSH ESI
    "6804208800",                             # PUSH 0x882004
    "8bf1",                                   # MOV ESI,ECX
    "ff1518c26c00",                           # CALL dword ptr [0x006cc218]
    "6804208800",                             # PUSH 0x882004
    "893500208800",                           # MOV dword ptr [0x00882000],ESI
    "ff1514c26c00",                           # CALL dword ptr [0x006cc214]
    "b801000000",                             # MOV EAX,0x1
    "5e",                                     # POP ESI
    "c3",                                     # RET
)))
assert len(STOCK) == 0x520576 - FUNC, f"STOCK is {len(STOCK)} bytes"


class Rig:
    """One emulator running the entry with the two import slots holding
    stand-ins and the bytes around the target word the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        stands = (emu.STUB + 16 * (len(machine.slots) + 1),
                  emu.STUB + 16 * (len(machine.slots) + 2))
        machine.slots[stands[0]] = ("EnterCriticalSection", self.on_enter)
        machine.slots[stands[1]] = ("LeaveCriticalSection", self.on_leave)
        machine.w32(ENTER_IMPORT, stands[0])
        machine.w32(LEAVE_IMPORT, stands[1])

    def on_enter(self, current):
        """EnterCriticalSection: the record on the stack."""
        self.calls.append(("enter", (current.arg(0),)))
        return (0, 1)

    def on_leave(self, current):
        """LeaveCriticalSection: the same record on the stack."""
        self.calls.append(("leave", (current.arg(0),)))
        return (0, 1)

    def run(self, case):
        """(the word to store, the seed)."""
        machine = self.machine
        mu = machine.mu
        self.calls = []
        mu.mem_write(WINDOW_BASE, window_of(case))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, case[1]))
        mu.mem_write(WIN_BASE, pattern(WIN_SIZE, case[1]))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE_SIZE, case[1]))
        machine.call(FUNC, limit=CALL_LIMIT, regs=regs_of(case))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "win": bytes(mu.mem_read(WIN_BASE, WIN_SIZE)),
                "window": bytes(mu.mem_read(WINDOW_BASE, WINDOW_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE_SIZE))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    fixed = fixed_cases()
    cases = [case + (mutation,) for case in fixed]
    cases.extend(case + (mutation,) for case in
                 (random_case(rng) for _ in range(max(0, count - len(fixed)))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} stored=0x{case[0]:08x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if got["ended"] == "return" and eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Five words to store: a pointer-shaped one, a small one, a large one,
    zero and one with every bit set but the top."""
    return [(0x00882020, 3), (0x00000001, 5), (0x7FFE0000, 7), (0x00000000, 11),
            (0xDEADBEEF, 13)]


def random_case(rng):
    """A word to store and a seed."""
    return (rng.choice((rng.getrandbits(32), rng.getrandbits(24), 0,
                        rng.getrandbits(16))), rng.getrandbits(24))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()