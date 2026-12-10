# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004fb1c0 of game.exe 1.14d, the fixed-size memcpy call, against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python fixed_memcpy_3100.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004fb1c0

`FUN_004fb1c0` is 20 bytes. `DumpBytes 0x4fb1c0 0x4fb1e0 16` on 2026-12-09:

    68 00 31 00 00 68 68 ea 81 00 51 e8 f0 77 18 00 83 c4 0c c3 cc ...

so the body is `PUSH 0x3100`, `PUSH 0x81ea68`, `PUSH ECX`, `CALL 0x006829c0`,
`ADD ESP,0xc` and `RET`, then twelve `cc` bytes of padding up to 0x4fb1e0. The
callee 0x6829c0 is `memcpy` (game-functions.tsv), a cdecl function of three
stack words, and the three pushes hand it `ECX`, the fixed source 0x81ea68 and
the fixed length 0x3100; `ADD ESP,0xc` takes those three words back, so the
caller cleans and the bare `RET` leaves `ESP` 4 bytes above the entry `ESP`. The
destination is the only argument that varies, and it arrives in `ECX`.

`XrefsTo 0x4fb1c0` on 2026-12-09 lists one `UNCONDITIONAL_CALL`, at 0x475e5d in
`FUN_00475df0`, which sets `MOV ECX,0x7b5c10` first and so copies the 0x3100
bytes of 0x81ea68 over 0x7b5c10, the table `view_ramp_dwords` reads as
`0x7b5c10 + (byte << 8)` (view-ramp-tables.md). item-names.md reads 0x81ea68 as
the table `FUN_004fb1e0` fills with 49 shift tables of 256 bytes, and 0x3100 is
49 * 0x100.

The oracle hooks 0x6829c0, so what this claims is the call the thunk makes: the
three words and the registers memcpy is entered with, the return word and the
three words the pushes leave under the entry `ESP`, the `EAX` the callee hands
back, the destination
byte string the thunk itself leaves alone, the stack windows and `ESP`. The
copy itself belongs to `memcpy` and is out of scope here.
`--mutation-check` plants one defect at a time in the model: the call it would
aim elsewhere (`call_target_is_other`, `event_esp_delta_zero`,
`event_return_word_zero`), the words it would hand over differently
(`event_arg1_is_source`, `event_arg2_is_zero`, `event_arg3_off_by_one`,
`event_args_swapped`), a value it would drop (`eax_is_zero`, `dest_written`),
registers it would clobber (`ecx_is_zero`, `edx_is_zero`, `ebx_clobbered`,
`esi_clobbered`, `edi_clobbered`, `ebp_is_frame`), the stack
(`pushed_words_missing`, `below_written`, `above_written`) and an `ESP` off by
four or by the twelve the thunk cleans.

`d2d` has no counterpart of this call (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FB1C0
NAME = "fixed_memcpy_3100"
CALLEE = 0x006829C0                   # memcpy: game-functions.tsv 006829c0
SOURCE = 0x0081EA68                   # the fixed second argument
LENGTH = 0x3100                       # the fixed third argument
RETURN_SITE = 0x004FB1D0              # the word the CALL pushes
SENTINEL = 0x5EED0000                 # the EAX the hook hands back
STOCK = ((FUNC, "68003100006868ea810051e8f077180083c40cc3", "body"),
         (FUNC + 20, "cc" * 12, "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x10
DEST_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # one word on entry: the return address
ESP_AFTER_RET = ENTRY_ESP + 4
HOOK_ESP = ENTRY_ESP - 16             # three pushes, then the call's word
EVENT_DELTA = -16
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(index):
    """The registers the call is entered with, one distinct value per register
    so a dropped one shows."""
    low = index & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0,
            "edx": 0x60000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, destination, index): destinations that differ in their low byte
    and in which end of the word they sit at."""
    return ((0, None, 0), (1, None, 1), (2, None, 2), (3, None, 3),
            (4, None, 4))       # None is the rig's own buffer, the one it reads back


def resolve(rig, raw):
    """(seed, destination, index) with a fixed None destination bound to the
    buffer the rig fills and reads back."""
    (seed, destination, index) = raw
    return (seed, rig.dest if destination is None else destination, index)


def random_case(rng):
    """A seed, a destination of its own and its index."""
    index = rng.getrandbits(16)
    return (index, rng.getrandbits(32) & ~0xF, index)


def event_of(destination, incoming, mutation):
    """The record of the hooked memcpy, from the case inputs alone."""
    callee, site, delta = CALLEE, RETURN_SITE, EVENT_DELTA
    first, second, third = destination, SOURCE, LENGTH
    if mutation == "call_target_is_other":
        callee = FUNC
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_return_word_zero":
        site = 0
    if mutation == "event_arg1_is_source":
        first = SOURCE
    if mutation == "event_arg2_is_zero":
        second = 0
    if mutation == "event_arg3_off_by_one":
        third = LENGTH + 1
    if mutation == "event_args_swapped":
        (first, second) = (second, first)
    return (callee, site, delta, first, second, third, incoming["edx"],
            incoming["eax"], incoming["ebx"], incoming["esi"],
            incoming["edi"], incoming["ebp"])


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    hand memcpy the destination, the fixed source and the fixed length, then
    take the three words back."""
    (seed, destination, index) = case
    incoming = incoming_of(index)
    registers = dict(incoming)
    registers["eax"] = 0 if mutation == "eax_is_zero" else SENTINEL
    registers["ecx"] = destination
    if mutation == "ecx_is_zero":
        registers["ecx"] = 0
    if mutation == "edx_is_zero":
        registers["edx"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebp_is_frame":
        registers["ebp"] = ENTRY_ESP - 16
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[0:16] = dword(RETURN_SITE) + dword(destination) + dword(SOURCE) \
        + dword(LENGTH)
    if mutation == "pushed_words_missing":
        below = bytearray(pattern(STACK_WINDOW, seed))
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    dest = pattern(DEST_WINDOW, seed)
    if mutation == "dest_written":
        dest = dword(0) + dest[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    if mutation == "esp_off_by_c":
        esp = ENTRY_ESP - 8
    return {"event": (event_of(destination, incoming, mutation),), "dest": dest,
            "esp": esp, "below": below, "above": above, **registers}


OBSERVABLES = ("event", "dest", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("call_target_is_other", "event_esp_delta_zero",
             "event_return_word_zero", "event_arg1_is_source",
             "event_arg2_is_zero", "event_arg3_off_by_one", "event_args_swapped",
             "eax_is_zero", "dest_written", "ecx_is_zero", "edx_is_zero",
             "ebx_clobbered", "esi_clobbered", "edi_clobbered", "ebp_is_frame",
             "pushed_words_missing", "below_written", "above_written",
             "esp_off_by_four", "esp_off_by_c")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("dest", "below", "above"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with memcpy hooked; each case refills the destination and
    the stack windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.dest = machine.alloc(DEST_WINDOW)
        machine.hook(CALLEE, self.on_call, 0)
        self.events = ()

    def on_call(self, machine):
        """The hooked memcpy: record the words it is entered with and the
        registers, then hand the sentinel back in EAX."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((CALLEE, machine.r32(esp), esp - ENTRY_ESP,
                         machine.r32(esp + 4), machine.r32(esp + 8),
                         machine.r32(esp + 12), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return SENTINEL

    def run(self, case):
        """(seed, destination, index): run the call and read back what it left."""
        (seed, destination, index) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(index)
        self.events = ()
        mu.mem_write(self.dest, pattern(DEST_WINDOW, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, ecx=destination,
                     regs={"eax": incoming["eax"], "ebx": incoming["ebx"],
                           "edx": incoming["edx"], "esi": incoming["esi"],
                           "edi": incoming["edi"], "ebp": incoming["ebp"]},
                     limit=CALL_LIMIT)
        result = {"event": self.events, "dest": bytes(mu.mem_read(self.dest,
                                                                  DEST_WINDOW)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())