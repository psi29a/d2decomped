# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005241a0 of game.exe 1.14d, the fixed-size memset call over the record
table at 0x882760, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python record_882760_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005241a0

`FUN_005241a0` is 21 bytes. `DumpBytes 0x5241a0 0x5241c0 16` on 2026-12-09:

    68 14 01 00 00 6a 00 68 60 27 88 00 e8 3f dd 15 00 83 c4 0c c3 cc ...

so the body is `PUSH 0x114`, `PUSH 0x0`, `PUSH 0x882760`, `CALL 0x00681ef0`,
`ADD ESP,0xc` and `RET`, then eleven `cc` bytes of padding up to 0x5241c0. The
callee 0x681ef0 is `memset` (game-functions.tsv), a cdecl function of three
stack words, and the three pushes hand it the fixed target 0x882760, the fill
byte 0 and the fixed length 0x114; `ADD ESP,0xc` takes those three words back,
so the caller cleans and the bare `RET` leaves `ESP` 4 bytes above the entry
`ESP`. Every argument is a constant, so the call has no input at all.

`XrefsTo 0x5241a0` on 2026-12-09 lists four `UNCONDITIONAL_CALL`s, at 0x522fd3
and 0x522fff in `FUN_00522e10`, at 0x522d09 in `FUN_00522c30` and at 0x523261 in
`FUN_00523060` — the same three functions unnamed-frontier.md lists as the
callers of `FUN_00524200` (`record_882760_take`), which scales an index by
0x5c onto 0x882760 for a record of five dwords, a cursor at +0x14, a counter at
+0x18 and a 0x40 byte buffer at +0x1c.

The oracle hooks 0x681ef0, so what this claims is the call the thunk makes: the
three words and the registers memset is entered with, the return word and the
three words the pushes leave under the entry `ESP`, the `EAX` the callee hands
back and the seven registers. It also checks that the 0x20 bytes at 0x882760
come out of the call as they went in, since the hook stands in for the clear.
The clear itself belongs to `memset` and is out of scope here.
`--mutation-check` plants one defect at a time in the model: the call it would
aim elsewhere (`call_target_is_other`, `event_esp_delta_zero`,
`event_return_word_zero`), the words it would hand over differently
(`event_target_is_zero`, `event_fill_is_one`, `event_length_off_by_one`,
`event_args_swapped`), a value it would drop (`eax_is_zero`, `table_written`),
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
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005241A0
NAME = "record_882760_clear"
CALLEE = 0x00681EF0                   # memset: game-functions.tsv 00681ef0
TARGET = 0x00882760                   # the record table: unnamed-frontier.md
FILL = 0x00000000                     # the fill byte
LENGTH = 0x00000114                   # the length
RETURN_SITE = 0x005241B1              # the word the CALL pushes
SENTINEL = 0x5EED0000                 # the EAX the hook hands back
STOCK = ((FUNC, "68140100006a006860278800e83fdd150083c40cc3", "body"),
         (FUNC + 21, "cc" * 11, "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x10
TABLE_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # one word on entry: the return address
ESP_AFTER_RET = ENTRY_ESP + 4
EVENT_DELTA = -16                     # three pushes, then the call's word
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
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x20000000 + low, "edx": 0x60000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, index): five entry states, the index only feeding the register
    values the call must carry through."""
    return ((0, 0), (1, 1), (2, 0xFFFF), (3, 0x8000), (4, 0x1234))


def random_case(rng):
    """A seed and an index of its own."""
    index = rng.getrandbits(16)
    return (index, index)


def event_of(incoming, mutation):
    """The record of the hooked memset, from the case inputs alone."""
    callee, site, delta = CALLEE, RETURN_SITE, EVENT_DELTA
    target, fill, length = TARGET, FILL, LENGTH
    if mutation == "call_target_is_other":
        callee = FUNC
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_return_word_zero":
        site = 0
    if mutation == "event_target_is_zero":
        target = 0
    if mutation == "event_fill_is_one":
        fill = 1
    if mutation == "event_length_off_by_one":
        length = LENGTH + 1
    if mutation == "event_args_swapped":
        (target, length) = (length, target)
    return (callee, site, delta, target, fill, length, incoming["edx"],
            incoming["eax"], incoming["ebx"], incoming["esi"],
            incoming["edi"], incoming["ebp"])


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    hand memset the three constants, then take the three words back."""
    (seed, index) = case
    incoming = incoming_of(index)
    registers = dict(incoming)
    registers["eax"] = 0 if mutation == "eax_is_zero" else SENTINEL
    for name, mutation_name in (("ecx", "ecx_is_zero"), ("edx", "edx_is_zero"),
                                ("ebx", "ebx_clobbered"), ("esi", "esi_clobbered"),
                                ("edi", "edi_clobbered")):
        if mutation == mutation_name:
            registers[name] = 0
    if mutation == "ebp_is_frame":
        registers["ebp"] = ENTRY_ESP - 16
    below = bytearray(dword(RETURN_SITE) + dword(TARGET) + dword(FILL)
                      + dword(LENGTH))
    if mutation == "pushed_words_missing":
        below = bytearray(pattern(STACK_WINDOW, seed))
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    if mutation == "esp_off_by_c":
        esp = ENTRY_ESP - 8
    return {"event": (event_of(incoming, mutation),), "esp": esp,
            "kept": not mutation == "table_written", "below": below,
            "above": above, **registers}


OBSERVABLES = ("event", "kept", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("call_target_is_other", "event_esp_delta_zero",
             "event_return_word_zero", "event_target_is_zero",
             "event_fill_is_one", "event_length_off_by_one",
             "event_args_swapped", "eax_is_zero", "table_written",
             "ecx_is_zero", "edx_is_zero", "ebx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_is_frame", "pushed_words_missing",
             "below_written", "above_written", "esp_off_by_four",
             "esp_off_by_c")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with memset hooked; each case refills the stack windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.hook(CALLEE, self.on_call, 0)
        self.events = ()

    def on_call(self, machine):
        """The hooked memset: record the words it is entered with and the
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
        """(seed, index): run the call and read back what it left."""
        (seed, index) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(index)
        self.events = ()
        before = bytes(mu.mem_read(TARGET, TABLE_WINDOW))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, regs=dict((name, incoming[name]) for name in REGISTERS),
                     limit=CALL_LIMIT)
        result = {"event": self.events, "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "kept": before == bytes(mu.mem_read(TARGET, TABLE_WINDOW)),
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
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())