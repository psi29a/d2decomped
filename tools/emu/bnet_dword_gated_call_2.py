# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0051c9e0 of game.exe 1.14d, the Battle.net helper that reads one global
dword through the compare-exchange import and passes it on, against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python bnet_dword_gated_call_2.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051c9e0

`FUN_0051c9e0` is 43 bytes. `DumpBytes 0x51c9e0 0x51ca0c 44` on 2026-12-10:

    0051c9e0: 56 57 6a 00 6a 00 68 f0 1b 88 00 8b f2 8b f9 ff 15
    0051c9f0: a0 c3 6c 00 85 c0 74 0d 56 8b d7 8b c8 e8 1d 15 ef
    0051ca00: ff 5f 5e c3 5f 33 c0 5e c3

    0051c9e0  PUSH ESI
    0051c9e1  PUSH EDI
    0051c9e2  PUSH 0x0
    0051c9e4  PUSH 0x0
    0051c9e6  PUSH 0x881bf0
    0051c9eb  MOV ESI,EDX
    0051c9ed  MOV EDI,ECX
    0051c9ef  CALL dword ptr [0x006cc3a0]     ; InterlockedCompareExchange
    0051c9f5  TEST EAX,EAX
    0051c9f7  JZ 0x0051ca06
    0051c9f9  PUSH ESI
    0051c9fa  MOV EDX,EDI
    0051c9fc  MOV ECX,EAX
    0051c9fe  CALL 0x0040df20
    0051ca03  POP EDI
    0051ca04  POP ESI
    0051ca05  RET
    0051ca06  POP EDI
    0051ca07  XOR EAX,EAX
    0051ca09  POP ESI
    0051ca0a  RET

`ECX` and `EDX` are the inputs and the function takes no stack word, so the
epilogue is a bare `RET`. The import at `[0x6cc3a0]` is the kernel32
`InterlockedCompareExchange` (the IAT entry the PE parser maps to the stub at
`emu.STUB + 16 * 160`), called with the buffer `0x881bf0` and two zero words:
it returns the dword the buffer holds and writes the exchanger 0 only when the
comparer 0 already matches, which leaves the buffer as it was. A nonzero answer
goes on as `ECX` to `FUN_0040df20` with the incoming `ECX` in `EDX` and the
incoming `EDX` as its one stack word; that callee ends on `RET 0x4` at
`0x40df57`, so it reads and cleans the word. The zero answer returns 0 and
touches nothing.

The three pushed words are gone by the time the epilogue runs, which the code
itself shows: the zero arm's `POP EDI; POP ESI; RET` only lands on the two
saves when the import has popped its twelve. The oracle therefore answers the
import with three words popped, and answers `FUN_0040df20` with one.

`XrefsTo 0x51c9e0` on 2026-12-10 lists one caller, the `CALL` at `0x521c72`
inside `FUN_00521bf0` (no names.tsv row), which passes `ECX` and `EDX` and
cleans nothing. The twin is `FUN_0051c9b0` (`bnet_dword_gated_call`,
src-bnet-dword-store.md): the same 43 bytes with that one `CALL` targeting
`0x40dee0` instead of `0x40df20`. That doc reads the same block of neighbours
around the buffer `0x881bf0` and the stored dword `0x881c04`.

The oracle hooks the import and `FUN_0040df20` and runs both arms.
Observables: the two call records, the 0x20 bytes around the buffer, the
registers at the return and the stack windows under and above the entry `ESP`.
`--mutation-check` plants one defect at a time in the model: the arms
(`null_path_taken`, `helper_called_when_zero`), the records
(`icex_event_missing`, `helper_event_missing`, `icex_esp_delta_zero`,
`icex_site_zero`, `icex_args_zeroed`, `icex_ecx_is_zero`, `icex_edx_is_zero`,
`helper_esp_delta_zero`, `helper_site_zero`, `helper_ecx_is_incoming`,
`helper_edx_is_incoming_edx`, `helper_word_is_zero`), the results
(`helper_answer_dropped`, `eax_is_incoming_when_null`, `ecx_is_incoming`,
`edx_is_incoming`), the registers (`esi_not_restored`, `edi_not_restored`,
`ebx_clobbered`), the memory (`buffer_cleared`, `buffer_window_written`,
`below_written`, `above_written`, `saved_registers_missing`,
`return_site_word_missing`) and an `ESP` off by four or by eight.

`d2d` has no counterpart of this gate (not compared).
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
FUNC = 0x0051c9e0
NAME = "bnet_dword_gated_call_2"
SLOT = 0x006CC3A0                         # the IAT entry for the import below
ICEX = "InterlockedCompareExchange"
ICEX_STUB = emu.STUB + 16 * 160           # the stub that entry holds
ICEX_SITE = 0x0051c9f5                    # the word the CALL at 0x51c9ef pushes
HELPER = 0x0040DF20                       # fastcall ECX/EDX plus one stack word
HELPER_SITE = 0x0051ca03                  # the word the CALL at 0x51c9fe pushes
BUFFER = 0x00881BF0                       # the dword the import reads
BUFFER_WINDOW = 0x20
STOCK = ((FUNC, "56576a006a0068f01b88008bf28bf9ff15a0c36c0085c0740d568bd78bc8"
                 "e81d15efff5f5ec35f33c05ec3", "body"),)
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                   # no stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 4             # the return word, then a bare RET
ICEX_DELTA = -24                          # two saves, three words, the return word
HELPER_DELTA = -16                        # two saves, one word, the return word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the thunk is entered with; ECX and EDX are the two inputs
    and the rest one distinct value each so a dropped one shows."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def buffer_of(seed, initial):
    """The 0x20 bytes around the buffer as they go in."""
    block = bytearray(pattern(BUFFER_WINDOW, seed))
    block[0:4] = dword(initial)
    return bytes(block)


def gated(seed, initial, mutation):
    """Whether the helper runs for this case: the import answer nonzero."""
    taken = initial != 0
    if mutation == "null_path_taken":
        taken = not taken
    if mutation == "helper_called_when_zero":
        taken = True
    return taken


def icex_event(seed, mutation):
    """The record of the import call, from the case inputs alone."""
    site, delta = ICEX_SITE, ICEX_DELTA
    target, ecx, edx = BUFFER, incoming_of(seed)["ecx"], incoming_of(seed)["edx"]
    if mutation == "icex_esp_delta_zero":
        delta = 0
    if mutation == "icex_site_zero":
        site = 0
    if mutation == "icex_args_zeroed":
        target = 0
    if mutation == "icex_ecx_is_zero":
        ecx = 0
    if mutation == "icex_edx_is_zero":
        edx = 0
    return (site, delta, target, 0, 0, ecx, edx)


def helper_event(seed, initial, mutation):
    """The record of the helper call: the import answer, the incoming ECX and
    the incoming EDX as its word."""
    incoming = incoming_of(seed)
    site, delta = HELPER_SITE, HELPER_DELTA
    ecx, edx, word = initial, incoming["ecx"], incoming["edx"]
    if mutation == "helper_esp_delta_zero":
        delta = 0
    if mutation == "helper_site_zero":
        site = 0
    if mutation == "helper_ecx_is_incoming":
        ecx = incoming["ecx"]
    if mutation == "helper_edx_is_incoming_edx":
        edx = incoming["edx"]
    if mutation == "helper_word_is_zero":
        word = 0
    return (site, delta, ecx, edx, word)


def buffer_after(seed, initial, mutation):
    """The 0x20 bytes around the buffer after the run: the import writes the
    exchanger 0 only over a comparer 0, which leaves the word as it was."""
    if mutation == "buffer_window_written":
        return pattern(BUFFER_WINDOW, seed)
    block = bytearray(buffer_of(seed, initial))
    if mutation == "buffer_cleared":
        block[0:4] = dword(0)
    return bytes(block)


def registers_of(seed, initial, answer, mutation):
    """The seven registers at the return."""
    incoming = incoming_of(seed)
    registers = {name: incoming[name] for name in REGISTERS}
    if gated(seed, initial, mutation):
        if mutation == "helper_answer_dropped":
            registers["eax"] = 0
        else:
            registers["eax"] = answer
        if mutation == "ecx_is_incoming":
            registers["ecx"] = incoming["ecx"]
        else:
            registers["ecx"] = initial
        if mutation == "edx_is_incoming":
            registers["edx"] = incoming["edx"]
        else:
            registers["edx"] = incoming["ecx"]
    else:
        if mutation == "eax_is_incoming_when_null":
            registers["eax"] = incoming["eax"]
        else:
            registers["eax"] = 0
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    if mutation == "edi_not_restored":
        registers["edi"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    return registers


def windows_of(seed, initial, mutation):
    """The 0x20 bytes under and above the entry ESP: the two saves, the three
    words the import is called with, the word the helper is called with and the
    two return words the CPU leaves."""
    incoming = incoming_of(seed)
    runs = gated(seed, initial, mutation)
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[8:12] = dword(ICEX_SITE)
    below[12:16] = dword(BUFFER)
    below[16:20] = dword(HELPER_SITE if runs else 0)
    below[20:24] = dword(incoming["edx"] if runs else 0)
    below[24:28] = dword(incoming["edi"])
    below[28:32] = dword(incoming["esi"])
    if mutation == "return_site_word_missing":
        below[8:12] = pattern(STACK_WINDOW, seed)[8:12]
    if mutation == "saved_registers_missing":
        below[24:32] = pattern(STACK_WINDOW, seed)[24:32]
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    return (below, above)


def fixed_cases():
    """(seed, the dword the buffer holds, the answer the helper gives): five
    entry states, the buffer zero in three of them."""
    return ((0, 0, 0), (1, 0x2A, 0x11110000), (2, 0, 0x22220000),
            (3, 1, 0x33330000), (4, 0x80000000, 0))


def random_case(rng):
    """A seed, a buffer word that is zero a third of the time and an answer."""
    initial = 0 if rng.getrandbits(2) == 0 else rng.getrandbits(32) | 1
    return (rng.getrandbits(24), initial, rng.getrandbits(32))


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    read the buffer through the import and pass a nonzero answer on."""
    (seed, initial, answer) = case
    registers = registers_of(seed, initial, answer, mutation)
    (below, above) = windows_of(seed, initial, mutation)
    events = (icex_event(seed, mutation),)
    if gated(seed, initial, mutation):
        if mutation != "helper_event_missing":
            events += (helper_event(seed, initial, mutation),)
    if mutation == "icex_event_missing":
        events = ()
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP - 4
    return {"events": events, "buffer": buffer_after(seed, initial, mutation),
            "esp": esp, "below": below, "above": above, **registers}


OBSERVABLES = ("events", "buffer", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("null_path_taken", "helper_called_when_zero", "icex_event_missing",
             "helper_event_missing", "icex_esp_delta_zero", "icex_site_zero",
             "icex_args_zeroed", "icex_ecx_is_zero", "icex_edx_is_zero",
             "helper_esp_delta_zero", "helper_site_zero", "helper_ecx_is_incoming",
             "helper_edx_is_incoming_edx", "helper_word_is_zero",
             "helper_answer_dropped", "eax_is_incoming_when_null",
             "ecx_is_incoming", "edx_is_incoming", "esi_not_restored",
             "edi_not_restored", "ebx_clobbered", "buffer_cleared",
             "buffer_window_written", "below_written", "above_written",
             "saved_registers_missing", "return_site_word_missing",
             "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "buffer"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        return f"got={len(got)} records want={len(want)}; got={got!r}"[:200]
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the import and the helper replaced; each case refills
    the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        if machine.r32(SLOT) != ICEX_STUB:
            raise SystemExit(f"the entry at 0x{SLOT:08x} does not hold the stub "
                             f"0x{ICEX_STUB:08x}")
        for slot, (name, _) in list(machine.slots.items()):
            if name == ICEX:
                machine.slots[slot] = (name, self.on_compare_exchange)
        machine.hook(HELPER, self.on_helper, 1)
        self.events = ()
        self.answer = 0

    def on_compare_exchange(self, machine):
        """The import stand-in: the exchange on the word the caller names, then
        the record of how it is entered with."""
        mu = machine.mu
        target = machine.arg(0)
        old = machine.r32(target)
        if old == machine.arg(2):
            machine.w32(target, machine.arg(1))
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP, target, machine.arg(1),
                         machine.arg(2), mu.reg_read(UC_X86_REG_ECX),
                         mu.reg_read(UC_X86_REG_EDX)),)
        return old, 3

    def on_helper(self, machine):
        """The helper stand-in: the record of how it is entered with, then the
        answer this case gives."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP,
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         machine.arg(0)),)
        return self.answer

    def run(self, case):
        """(seed, initial, answer): run the thunk and read back what it left."""
        (seed, initial, answer) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.events = ()
        self.answer = answer
        mu.mem_write(BUFFER, buffer_of(seed, initial))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"events": self.events,
                  "buffer": bytes(mu.mem_read(BUFFER, BUFFER_WINDOW)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} {key}: "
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