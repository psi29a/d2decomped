# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005201e0 of game.exe 1.14d, the message queue's reset: three globals
zeroed and the section at 0x882004 re-initialized, against a model written from
its disassembly.

Run: cd tools/emu && .venv/bin/python bnqueue_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005201e0

`FUN_005201e0` is 29 bytes. `DumpBytes 0x5201e0 0x520200 16` on 2026-12-10:

    005201e0: 33 c0 68 04 20 88 00 a3 20 20 88 00 a3 24 20 88 00 a3 1c 20 88 00
    005201f6: ff 15 10 c2 6c 00 c3 cc cc cc

    005201e0  XOR EAX,EAX
    005201e2  PUSH 0x882004
    005201e7  MOV [0x00882020],EAX
    005201ec  MOV [0x00882024],EAX
    005201f1  MOV [0x0088201c],EAX
    005201f6  CALL dword ptr [0x006cc210]     ; InitializeCriticalSection
    005201fc  RET

So the queue's head (`0x882020`), tail (`0x882024`) and the dword at `0x88201c`
go to zero, then `InitializeCriticalSection` runs on `0x882004`. bnclient.md
"BnMessQueue.cpp: the message queue" names the same three addresses: head
`0x882020`, tail `0x882024`, guarded by `0x882004`; `0x88201c` is the dword
`FUN_005204a0` (`bnet_set_first_once`) stores when unset. `XrefsTo 0x5201e0` on
2026-12-10 lists one call, `00518c00`, an unconditional call at the entry of
`FUN_00518c00`.

The stub for the import also reads the three globals, so the record shows
whether stock zeroes them before the section is initialized. `EAX` at the return
is whatever the import hands back, since the function keeps it.

Observables: the record of the hooked import with the three globals as they are
when it runs, the answer, the registers at the return, the 0x40 bytes at
`0x882000` and the stack windows under and above the entry `ESP`.
`--mutation-check` plants one defect at a time in the model: the stores
(`head_not_cleared`, `tail_not_cleared`, `field_1c_not_cleared`,
`stores_after_call`, `globals_written`), the argument
(`argument_is_head`, `argument_offset_is_eight`), the record
(`event_not_recorded`, `event_esp_delta_zero`, `event_return_word_zero`), the
answer and the registers (`eax_is_zero`, `eax_is_incoming`, `ebx_clobbered`,
`ecx_clobbered`, `edx_clobbered`, `esi_clobbered`, `edi_clobbered`,
`ebp_is_zero`), the stack (`below_written`, `above_written`) and an `ESP` off by
four or by eight.

`d2d` has no counterpart of this reset (not compared): d2d has no message queue.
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
FUNC = 0x005201E0
NAME = "bnqueue_init"
SLOT = "InitializeCriticalSection"
LOCK = 0x00882004                          # the section the message queue is guarded by
FIELD_1C = 0x0088201C                      # the dword bnet_set_first_once stores in
HEAD = 0x00882020                          # the queue head
TAIL = 0x00882024                          # the queue tail
RETURN_SITE = 0x005201FC                   # the word the CALL pushes
SENTINEL = 0x5EED0000                      # the EAX the stub hands back
WINDOW = 0x00882000
WINDOW_SIZE = 0x40
STOCK = ((FUNC, "33c06804208800a320208800a324208800a31c208800ff1510c26c00c3",
          "body"),
         (FUNC + 29, "cc" * 3, "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # no stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 4
EVENT_DELTA = -8                           # the argument, then the word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CLEARED = (FIELD_1C, HEAD, TAIL)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the thunk is entered with, one distinct value each so a
    dropped one shows."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def memory_of(seed):
    """The 0x40 bytes at 0x882000 as they go in."""
    return pattern(WINDOW_SIZE, seed)


def cleared_of(seed, mutation):
    """The window after the run: the three globals zeroed, the rest untouched."""
    block = bytearray(memory_of(seed))
    if mutation == "head_not_cleared":
        targets = (FIELD_1C, TAIL)
    elif mutation == "tail_not_cleared":
        targets = (FIELD_1C, HEAD)
    elif mutation == "field_1c_not_cleared":
        targets = (HEAD, TAIL)
    elif mutation == "globals_written":
        return memory_of(seed)
    else:
        targets = CLEARED
    for address in targets:
        at = address - WINDOW
        block[at:at + 4] = dword(0)
    return bytes(block)


def seen_of(seed, mutation):
    """The three globals as the stub reads them when it runs."""
    if mutation == "stores_after_call":
        return tuple(int.from_bytes(memory_of(seed)[a - WINDOW:a - WINDOW + 4], "little")
                     for a in CLEARED)
    return (0, 0, 0)


def fixed_cases():
    """Four seeds: the entry states the model is checked on."""
    return ((0,), (1,), (7,), (0xABCD,))


def random_case(rng):
    """A seed of its own."""
    return (rng.getrandbits(24),)


def event_of(seed, mutation):
    """The record of the hooked import, from the case input alone."""
    site, delta, argument = RETURN_SITE, EVENT_DELTA, LOCK
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_return_word_zero":
        site = 0
    if mutation == "argument_is_head":
        argument = HEAD
    if mutation == "argument_offset_is_eight":
        argument = LOCK + 8
    return (SLOT, argument, delta, site, seen_of(seed, mutation))


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case input only:
    zero the three globals, then initialize the section."""
    (seed,) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers["eax"] = SENTINEL
    for name, mutation_name in (("ebx", "ebx_clobbered"), ("ecx", "ecx_clobbered"),
                                ("edx", "edx_clobbered"), ("esi", "esi_clobbered"),
                                ("edi", "edi_clobbered"), ("ebp", "ebp_is_zero")):
        if mutation == mutation_name:
            registers[name] = 0
    if mutation == "eax_is_zero":
        registers["eax"] = 0
    if mutation == "eax_is_incoming":
        registers["eax"] = incoming["eax"]
    events = () if mutation == "event_not_recorded" else (event_of(seed, mutation),)
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[28:32] = dword(LOCK)
    below[24:28] = dword(RETURN_SITE)
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP - 4
    return {"event": events, "esp": esp, "globals": cleared_of(seed, mutation),
            "below": below, "above": above, **registers}


OBSERVABLES = ("event", "esp", "globals", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("head_not_cleared", "tail_not_cleared", "field_1c_not_cleared",
             "stores_after_call", "globals_written", "argument_is_head",
             "argument_offset_is_eight", "event_not_recorded",
             "event_esp_delta_zero", "event_return_word_zero", "eax_is_zero",
             "eax_is_incoming", "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_is_zero", "below_written",
             "above_written", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "globals"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the section import replaced; each case refills the
    windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        for slot, (name, _) in list(machine.slots.items()):
            if name == SLOT:
                machine.slots[slot] = (name, self.on_init)
        self.events = ()

    def on_init(self, machine):
        """The section stand-in: record it and the three globals as they are."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        seen = tuple(machine.r32(address) for address in CLEARED)
        self.events += ((SLOT, machine.arg(0), esp - ENTRY_ESP, machine.r32(esp),
                         seen),)
        return SENTINEL, 1

    def run(self, case):
        """One seed: run the thunk and read back what it left."""
        (seed,) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.events = ()
        mu.mem_write(WINDOW, memory_of(seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"event": self.events, "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "globals": bytes(mu.mem_read(WINDOW, WINDOW_SIZE)),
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