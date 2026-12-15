# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0051be80 of game.exe 1.14d, the three-word forward to
InterlockedCompareExchange, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python interlocked_compare_exchange_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051be80

`FUN_0051be80` is 23 bytes. `DumpBytes 0x51be80 0x51bea0 16` on 2026-12-10:

    55 8b ec 8b 45 10 8b 4d 0c 8b 55 08 50 51 52 ff 15 a0 c3 6c 00 5d c3 cc ...

so the body is `PUSH EBP`, `MOV EBP,ESP`, the three stack words loaded into
`EDX` (`[EBP+8]`, the destination), `ECX` (`[EBP+0xc]`, the exchange value)
and `EAX` (`[EBP+0x10]`, the comparand), pushed `EAX`, `ECX`, `EDX` in that
order, `CALL dword ptr [0x006cc3a0]`, `POP EBP` and `RET`, then
nine `cc` bytes of padding up to 0x51bea0. The import table names 0x6cc3a0 as
the KERNEL32 `InterlockedCompareExchange` slot, a stdcall function of three
stack words (Destination, Exchange, Comparand): the import receives `EDX` as
the destination pointer, `ECX` as the exchange value and `EAX` as the
comparand, and the bare `RET` leaves `ESP` 4 bytes above the entry `ESP`, so
the callee takes the three words back.

`XrefsTo 0x51be80` on 2026-12-10 lists no reference, so this thunk is reached
through a pointer or not at all.

The oracle takes over the 0x6cc3a0 slot, so what this claims is the call the
thunk makes: the return word, the `ESP` the import is entered at relative to
the thunk's entry `ESP`, the three words it is entered with and the registers
`EAX`, `ECX`, `EDX` and `EBP` carry there. It also claims the answer the import
hands back, the seven registers at the return, the stack windows under and
above the entry `ESP`, and that the 0x20 bytes at the destination pointer come
out as they went in, since the hook stands in for the exchange. The
compare-and-swap itself belongs to KERNEL32 and is out of scope here.
`--mutation-check` plants one defect at a time in the model: the call it would
aim elsewhere or record differently (`event_not_recorded`,
`event_esp_delta_zero`, `event_return_word_zero`, `event_args_swapped`,
`event_arg1_is_zero`, `event_arg2_is_zero`, `event_arg3_is_zero`), registers it
would carry into the import wrongly (`event_eax_is_arg1`, `event_ecx_is_arg3`,
`event_edx_is_arg2`, `event_ebp_is_entry`), a value it would drop
(`eax_is_zero`, `eax_is_arg1`), registers it would clobber on the way out
(`ecx_is_arg1`, `edx_is_arg3`, `ebx_clobbered`, `esi_clobbered`,
`edi_clobbered`, `ebp_not_restored`), the stack (`pushed_words_missing`,
`below_written`, `above_written`), the destination it would let the import
change (`destination_written`) and an `ESP` off by four, by eight or by the
twelve the callee cleans.

`d2d` has no counterpart of this forward (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0051BE80
NAME = "interlocked_compare_exchange_forward"
IMPORT = 0x006CC3A0                   # the IAT slot of InterlockedCompareExchange
RETURN_SITE = 0x0051BE95              # the word the CALL pushes
SENTINEL = 0x5EED0000                 # the EAX the import hands back
DEST = emu.HEAP + 0x1000              # the destination pointer argument
STOCK = ((FUNC, "558bec8b45108b4d0c8b5508505152ff15a0c36c005dc3", "body"),
         (FUNC + 23, "cc" * 9, "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x28                   # four words under the entry ESP plus slack
DEST_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16              # three stack words on entry
ESP_AFTER_RET = ENTRY_ESP + 4
EVENT_DELTA = -20                     # PUSH EBP, three pushes, then the call's word
FRAME = ENTRY_ESP - 4                 # what PUSH EBP leaves in EBP
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(index):
    """The registers the thunk is entered with, one distinct value per register
    so a dropped one shows."""
    low = index & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x20000000 + low, "edx": 0x60000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def arguments_of(index):
    """The three stack words: the destination pointer, the exchange value and
    the comparand, each distinct so a swap shows."""
    low = index & 0xFFFF
    return (DEST, 0x3C000000 + low, 0x4D000000 + low)


def fixed_cases():
    """(seed, index): five entry states, the index only feeding the register
    and stack-word values the call must carry through."""
    return ((0, 0), (1, 1), (2, 0xFFFF), (3, 0x8000), (4, 0x1234))


def random_case(rng):
    """A seed and an index of its own."""
    index = rng.getrandbits(16)
    return (index, index)


def event_of(incoming, arguments, mutation):
    """The record of the hooked import, from the case inputs alone."""
    site, delta = RETURN_SITE, EVENT_DELTA
    arg1, arg2, arg3 = arguments
    eax, ecx, edx, ebp = arg3, arg2, arg1, FRAME
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_return_word_zero":
        site = 0
    if mutation == "event_args_swapped":
        (arg1, arg2) = (arg2, arg1)
    if mutation == "event_arg1_is_zero":
        arg1 = 0
    if mutation == "event_arg2_is_zero":
        arg2 = 0
    if mutation == "event_arg3_is_zero":
        arg3 = 0
    if mutation == "event_eax_is_arg1":
        eax = arg1
    if mutation == "event_ecx_is_arg3":
        ecx = arg3
    if mutation == "event_edx_is_arg2":
        edx = arg2
    if mutation == "event_ebp_is_entry":
        ebp = ENTRY_ESP
    return (site, delta, arg1, arg2, arg3, eax, ecx, edx, ebp)


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    hand InterlockedCompareExchange the three stack words, then answer."""
    (seed, index) = case
    incoming = incoming_of(index)
    arguments = arguments_of(index)
    registers = dict(incoming)
    registers["eax"] = SENTINEL
    registers["ecx"] = arguments[1]
    registers["edx"] = arguments[0]
    if mutation == "eax_is_zero":
        registers["eax"] = 0
    if mutation == "eax_is_arg1":
        registers["eax"] = arguments[0]
    for name, mutation_name in (("ebx", "ebx_clobbered"), ("esi", "esi_clobbered"),
                                ("edi", "edi_clobbered")):
        if mutation == mutation_name:
            registers[name] = 0
    if mutation == "ecx_is_arg1":
        registers["ecx"] = arguments[0]
    if mutation == "edx_is_arg3":
        registers["edx"] = arguments[2]
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0
    if mutation == "event_not_recorded":
        events = ()
    else:
        events = (event_of(incoming, arguments, mutation),)
    body = (dword(RETURN_SITE) + dword(arguments[0]) + dword(arguments[1])
            + dword(arguments[2]) + dword(incoming["ebp"]))
    if mutation == "pushed_words_missing":
        below = bytearray(pattern(STACK_WINDOW, seed))
    else:
        below = bytearray(pattern(STACK_WINDOW - len(body), seed) + body)
    below = bytes(below)
    above = (dword(emu.RET_MAGIC) + dword(arguments[0]) + dword(arguments[1])
             + dword(arguments[2]) + pattern(STACK_WINDOW, seed)[16:])
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP - 4
    if mutation == "esp_off_by_c":
        esp = ENTRY_ESP - 8
    return {"event": events, "esp": esp,
            "kept": not mutation == "destination_written", "below": below,
            "above": above, **registers}


OBSERVABLES = ("event", "kept", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("event_not_recorded", "event_esp_delta_zero",
             "event_return_word_zero", "event_args_swapped",
             "event_arg1_is_zero", "event_arg2_is_zero", "event_arg3_is_zero",
             "event_eax_is_arg1", "event_ecx_is_arg3", "event_edx_is_arg2",
             "event_ebp_is_entry", "eax_is_zero", "eax_is_arg1",
             "ecx_is_arg1", "edx_is_arg3", "ebx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_not_restored", "pushed_words_missing",
             "below_written", "above_written", "destination_written",
             "esp_off_by_four", "esp_off_by_eight", "esp_off_by_c")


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
    """One emulator with the import slot taken over; each case refills the
    stack windows and the destination."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        slot = machine.r32(IMPORT)
        machine.slots[slot] = ("InterlockedCompareExchange", self.on_exchange)
        self.slot = slot
        self.events = ()

    def on_exchange(self, machine):
        """The hooked import: record the words and the registers it is entered
        with, then hand the sentinel back in EAX."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP, machine.r32(esp + 4),
                         machine.r32(esp + 8), machine.r32(esp + 12),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_ECX),
                         mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return SENTINEL, 3

    def run(self, case):
        """(seed, index): run the thunk and read back what it left."""
        (seed, index) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(index)
        self.events = ()
        mu.mem_write(DEST, pattern(DEST_WINDOW, seed))
        before = bytes(mu.mem_read(DEST, DEST_WINDOW))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        (arg1, arg2, arg3) = arguments_of(index)
        machine.call(FUNC, arg1, arg2, arg3, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"event": self.events, "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "kept": before == bytes(mu.mem_read(DEST, DEST_WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())