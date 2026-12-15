# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x51e370 patch-name setter of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python bnftp_store_patch_name.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051e370

`FUN_0051e370` (58 bytes, 0x51e370..0x51e3a9) takes no stack word: `ECX` is the
text to store and `EDX` its length, and it leaves with a bare `RET` answering 1.
It saves `ESI` and `EDI`, takes the critical section at `0x881f64` through the
import the pointer at `0x6cc218` holds, `EnterCriticalSection`, copies `EDX`
bytes from `ECX` into the patch name at `0x881d60` with `FUN_0041d2a0`, the
`storm_mem_copy` wrapper [names.tsv](../../docs/research/re/names.tsv) describes, zeroes the download
percent at `0x881c50` and releases the section through `0x6cc214`,
`LeaveCriticalSection`. [bnclient.md](../../docs/research/re/bnclient.md) "BnDownload.cpp: BNFTP and
patching" lists the three globals: `0x881c50` is the percent shown, and the
section `0x881f64` guards the patch name at `0x881d60`.

    0051e370  PUSH ESI                      ; the incoming ESI, saved
    0051e371  PUSH EDI                      ; the incoming EDI, saved
    0051e372  PUSH 0x881f64                 ; the critical section
    0051e377  MOV ESI,EDX                   ; the length
    0051e379  MOV EDI,ECX                   ; the text
    0051e37b  CALL dword ptr [0x006cc218]   ; EnterCriticalSection, stdcall
    0051e381  PUSH ESI                      ; the length, third argument
    0051e382  PUSH EDI                      ; the text, second argument
    0051e383  PUSH 0x881d60                 ; the patch name, first argument
    0051e388  CALL 0x0041d2a0               ; storm_mem_copy, ret 0xc
    0051e38d  PUSH 0x881f64
    0051e392  MOV dword ptr [0x00881c50],0x0
    0051e39c  CALL dword ptr [0x006cc214]   ; LeaveCriticalSection, stdcall
    0051e3a2  POP EDI                       ; back to the saved EDI
    0051e3a3  MOV EAX,0x1
    0051e3a8  POP ESI                       ; back to the saved ESI
    0051e3a9  RET

The first two pushes are the registers the epilogue pops, and the three calls
consume five words between them, so the frame balances: after
`EnterCriticalSection` pops its one argument `ESP` is back at the saved `EDI`
slot and the second group of three pushes reuses the freed words.

`XrefsTo 0x51e370` on 2026-12-10 lists three calls: `FUN_0051a9c0` at
`0x51aaf4`, `FUN_00520e50` at `0x520e9b` and `FUN_005212d0` at `0x5213eb`. The
copy wrapper and the two imports are replaced, so a run claims the three calls
in order with their arguments, the patch-name window the copy fills, the percent
word, `ESP`, the 0x20 bytes below and at the entry `ESP`, a heap buffer the
entry must not touch, and `EAX`, `EBX`, `EBP`, `ESI` and `EDI`. `ECX` and `EDX`
are left out: the real imports clobber them and the replaced ones cannot show
it. The fixed cases walk a short name, a zero length, a full window, an offset
source and two more lengths; the random cases draw a length at random.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

FUNC = 0x51E370
NAME = "bnftp_store_patch_name"
SECTION = 0x881F64                         # the critical section that guards it
PATCH_NAME = 0x881D60                      # the buffer the copy fills
PERCENT = 0x881C50                         # the download percent, zeroed here
ENTER_SLOT = 0x6CC218                      # the import pointer, EnterCriticalSection
LEAVE_SLOT = 0x6CC214                      # the import pointer, LeaveCriticalSection
COPY = 0x41D2A0                            # storm_mem_copy, ret 0xc
COPY_RETURN = 0x0051E38D                   # the address the copy CALL pushes
LEAVE_RETURN = 0x0051E3A2                  # the address the leave CALL pushes
RESULT = 0x00000001                        # the answer the entry gives
SEED_WORD = 0x00000065                     # what the percent holds before the run
SRC = emu.HEAP + 0x50000                   # the text ECX names
GUARD = emu.HEAP + 0x60000                 # a buffer the entry must not touch
NAME_WINDOW = 0x40                         # how much of the patch name to claim
SRC_SIZE = 0x40
MAX_LENGTH = 0x20
GUARD_SIZE = 0x40
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("5657"               # PUSH ESI, PUSH EDI
                      "68641f8800"         # PUSH 0x881f64
                      "8bf28bf9"           # MOV ESI,EDX, MOV EDI,ECX
                      "ff1518c26c00"       # CALL dword ptr [0x6cc218]
                      "5657"               # PUSH ESI, PUSH EDI
                      "68601d8800"         # PUSH 0x881d60
                      "e813efefff"         # CALL FUN_0041d2a0
                      "68641f8800"         # PUSH 0x881f64
                      "c705501c8800"       # MOV dword ptr [0x881c50],
                      "00000000"           #   the zero word
                      "ff1514c26c00"       # CALL dword ptr [0x6cc214]
                      "5f"                 # POP EDI
                      "b801000000"         # MOV EAX,0x1
                      "5e"                 # POP ESI
                      "c3")                # RET
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # the return word only
ESP_AFTER_RET = ENTRY_ESP + 4              # the bare RET pops it
SAVED_ESI = 28                             # ENTRY_ESP - 0x4
SAVED_EDI = 24                             # ENTRY_ESP - 0x8
SECTION_WORD = 20                          # ENTRY_ESP - 0xc, the leave's section
LEAVE_WORD = 16                            # ENTRY_ESP - 0x10, the leave's return
DST_WORD = 12                              # ENTRY_ESP - 0x14, the copy's first arg
COPY_WORD = 8                              # ENTRY_ESP - 0x18, the copy's return
REGISTERS = ("eax", "ebx", "ebp", "esi", "edi")


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees; ECX and EDX are overwritten by
    entry_registers."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def entry_registers(source, length):
    """The two arguments the convention puts in registers."""
    return {"ecx": source, "edx": length}


def fixed_cases():
    """Six shapes: a short name, a zero length, a full window, an offset source,
    a middle length and one more byte."""
    return [(SRC, 0x09, 1), (SRC, 0x00, 2), (SRC, MAX_LENGTH, 3),
            (SRC + 0x10, 0x01, 4), (SRC, 0x0C, 5), (SRC + 0x10, 0x11, 6)]


def random_case(rng):
    """A length (often at an end of the range) and a seed."""
    length = rng.choice((0, 1, MAX_LENGTH, rng.randrange(0, MAX_LENGTH + 1)))
    return (SRC, length, rng.getrandbits(24))


def copy_plan(case, mutation):
    """(dst, src, size) the copy call carries, after the planted defect."""
    (source, length, _seed) = case
    dst, src, size = PATCH_NAME, source, length
    if mutation == "copy_dst_is_one_off":
        dst = PATCH_NAME + 4
    elif mutation == "copy_dst_is_the_guard":
        dst = GUARD
    if mutation == "copy_src_is_one_off":
        src = source + 4
    elif mutation == "copy_src_is_the_guard":
        src = GUARD
    if mutation == "copy_size_is_one_short":
        size -= 1
    elif mutation == "copy_size_is_one_long":
        size += 1
    elif mutation == "copy_size_is_the_word_count":
        size = 3
    return dst, src, size


def call_list(case, mutation):
    """The three calls in the order the entry makes them, as the model claims."""
    dst, src, size = copy_plan(case, mutation)
    calls = []
    if mutation != "enter_not_called":
        section = SECTION + 4 if mutation == "enter_word_is_not_section" \
            else SECTION
        calls.append(("enter", (section,)))
    if mutation != "copy_not_called":
        calls.append(("copy", (dst, src, size)))
    if mutation != "leave_not_called":
        section = SECTION + 4 if mutation == "leave_word_is_not_section" \
            else SECTION
        calls.append(("leave", (section,)))
    if mutation == "copy_runs_after_the_leave" and len(calls) == 3:
        calls = (calls[0], calls[2], calls[1])
    return tuple(calls)


def moved_bytes(src, size, text, guard):
    """The bytes the copy reads, the way the rig's handler reads them."""
    if size <= 0:
        return b""
    if src == GUARD:
        return guard[0:size]
    return text[src - SRC:src - SRC + size]


def model(case, mutation=None):
    """What the entry should leave: the calls, the registers, ESP, the two stack
    windows, the patch-name window, the percent and the guard."""
    (source, length, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers.update(entry_registers(source, length))
    registers["eax"] = RESULT
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]

    calls = call_list(case, mutation)
    dst, src, size = copy_plan(case, mutation)
    text = pattern(SRC_SIZE, seed)
    names = bytearray(pattern(NAME_WINDOW, seed))
    if mutation != "copy_not_performed" and len(calls) == 3:
        moved = moved_bytes(src, size, text, guard)
        if dst == PATCH_NAME:
            names[0:len(moved)] = moved
        elif dst == PATCH_NAME + 4:
            names[4:4 + len(moved)] = moved

    percent = 0x00000000
    if mutation == "percent_not_zeroed":
        percent = SEED_WORD
    elif mutation == "percent_is_minus_one":
        percent = MASK
    if mutation == "result_is_zero":
        registers["eax"] = 0
    elif mutation == "result_is_the_length":
        registers["eax"] = length
    for name in ("ebx", "ebp", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    if mutation == "edi_not_restored":
        registers["edi"] = 0

    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_edi_missing":
        below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    if mutation != "section_word_missing":
        below[SECTION_WORD:SECTION_WORD + 4] = dword(SECTION)
    leave_word = LEAVE_RETURN + 5 if mutation == "leave_word_is_five_off" \
        else LEAVE_RETURN
    if mutation != "leave_return_missing":
        below[LEAVE_WORD:LEAVE_WORD + 4] = dword(leave_word)
    if mutation != "dst_word_missing":
        below[DST_WORD:DST_WORD + 4] = dword(PATCH_NAME)
    copy_word = COPY_RETURN + 5 if mutation == "copy_word_is_five_off" \
        else COPY_RETURN
    if mutation != "copy_return_missing":
        below[COPY_WORD:COPY_WORD + 4] = dword(copy_word)
    if mutation == "below_written":
        below[0:4] = dword(0)

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_written":
        above[0:4] = dword(0)

    esp = ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET
    bundle = {"calls": calls,
              "registers": dict((name, registers[name]) for name in REGISTERS),
              "esp": esp, "below": bytes(below), "above": bytes(above),
              "names": bytes(names), "guard": guard, "percent": percent}
    return bundle


MUTATIONS = ("enter_not_called", "enter_word_is_not_section", "leave_not_called",
             "leave_word_is_not_section", "copy_not_called",
             "copy_runs_after_the_leave", "copy_dst_is_one_off",
             "copy_dst_is_the_guard", "copy_src_is_one_off",
             "copy_src_is_the_guard", "copy_size_is_one_short",
             "copy_size_is_one_long", "copy_size_is_the_word_count",
             "copy_not_performed", "percent_not_zeroed", "percent_is_minus_one",
             "result_is_zero", "result_is_the_length", "ebx_clobbered",
             "ebp_clobbered", "esi_clobbered", "edi_clobbered",
             "esi_not_restored", "edi_not_restored", "saved_esi_missing",
             "saved_edi_missing", "section_word_missing",
             "leave_return_missing", "leave_word_is_five_off",
             "dst_word_missing", "copy_return_missing", "copy_word_is_five_off",
             "esp_off_by_four", "below_written", "above_written",
             "guard_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "calls":
        return f"got={got!r} want={want!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator with the copy wrapper and the two imports replaced."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        machine.hook(COPY, self.on_copy, 3)
        for slot, handler in ((ENTER_SLOT, self.on_enter), (LEAVE_SLOT,
                                                           self.on_leave)):
            stub = machine.r32(slot)
            machine.slots[stub] = (machine.slots[stub][0],
                                   lambda _e, h=handler: (h(_e), 1))

    def on_enter(self, current):
        """EnterCriticalSection: the section it takes."""
        self.calls.append(("enter", (current.arg(0),)))
        return 0

    def on_leave(self, current):
        """LeaveCriticalSection: the section it releases."""
        self.calls.append(("leave", (current.arg(0),)))
        return 0

    def on_copy(self, current):
        """storm_mem_copy: the three words, then the copy itself."""
        dst, src, size = (current.arg(index) for index in range(3))
        self.calls.append(("copy", (dst, src, size)))
        if size:
            current.mu.mem_write(dst, bytes(current.mu.mem_read(src, size)))
        return 0

    def run(self, case):
        """(the text, the length, the seed): run and read."""
        machine = self.machine
        mu = machine.mu
        (source, length, seed) = case
        registers = dict(incoming_of(seed))
        registers.update(entry_registers(source, length))
        mu.mem_write(SRC, pattern(SRC_SIZE, seed))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(PATCH_NAME, pattern(NAME_WINDOW, seed))
        machine.w32(PERCENT, SEED_WORD)
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        self.calls = []
        machine.call(FUNC, limit=CALL_LIMIT, regs=registers)
        return {"calls": tuple(self.calls),
                "registers": dict(
                    (name, mu.reg_read(getattr(x86_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "names": bytes(mu.mem_read(PATCH_NAME, NAME_WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "percent": machine.r32(PERCENT)}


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[2]:08x} "
                        f"source=0x{case[0]:08x} length=0x{case[1]:02x} "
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
            if not message:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {message}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()