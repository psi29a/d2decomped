# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00406990 of game.exe 1.14d, the eight-byte forward to KERNEL32's
DeleteFileA, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python delete_file_a_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00406990

`FUN_00406990` (`0x406990..0x406998`, 8 bytes, Disasm 0x406990..0x4069a0 on
2026-12-22):

    00406990  PUSH ECX                       ; 51
    00406991  CALL dword ptr [0x006cc1a0]    ; ff 15 a0 c1 6c 00
    00406997  RET                            ; c3

so the body is `PUSH ECX`, `CALL dword ptr [0x006cc1a0]` and `RET`. The import
table names the slot at 0x6cc1a0 as the KERNEL32 `DeleteFileA` entry (pefile,
2026-12-22), a stdcall function taking one stack word: the pointer of the file
to delete. So this thunk hands the incoming `ECX` — a path or file name — to
`DeleteFileA` and answers with whatever that import gives back in `EAX`, its
one argument popped by the callee as stdcall does.

automap.md's Win32 wrapper family lists it: "`FUN_00406960` CreateFileA,
`FUN_00406990` DeleteFileA, `FUN_004069a0` CloseHandle, `FUN_004069b0` ReadFile...".

XrefsTo (2026-12-22) lists three call sites: `FUN_00433810` (tos_text_load,
per its names.tsv row — the per-language text file it deletes after reading) at
0x43398a, and `FUN_00457f40` twice at 0x4580c7 and 0x458188 (the automap index's
"Picking the file", which automap.md covers; it deletes candidate names while
walking save subdirectories).

The oracle takes over the 0x6cc1a0 slot, so its event records the call the
thunk makes: the return word its `CALL` pushes, the `ESP` the import is entered
at relative to the thunk's entry `ESP`, and the one word above that return
address (the pushed `ECX`); it does not record the registers at import entry.
It also checks the answer the import hands back comes out through the thunk's
bare `RET` into `EAX` and that the stack words do not change: below the entry
`ESP` only the word the `PUSH ECX` writes and the return address the `CALL`
wrote (its pop moves `ESP` back but leaves the memory), above it only the
`RET_MAGIC` the call itself placed. The final-register checks observe the
wrapper's own instructions with the synthetic handler returning every incoming
register unchanged; the real import may clobber volatile `ECX` and `EDX`, which
the wrapper does not save. The delete itself belongs to KERNEL32 and is out of
scope here.

The fixed cases put five distinct incoming register sets over a range of `ECX`
values: a heap pointer, zero, one, the sign edge 0x80000000 and the unsigned
max, so a forwarded word that came from another register, was constant or lost
its value differ.

`--mutation-check` plants one defect at a time in the model: the event it would
record wrongly (`event_not_recorded`, `event_esp_delta_zero`,
`event_esp_delta_off_by_four`, `event_return_word_zero`, `event_arg_is_zero`,
`event_arg_come_from_edx`, `event_arg_is_constant`), an answer it would drop or
swap (`eax_is_zero`, `eax_is_incoming`), a register it would clobber on the way
out (`ecx_clobbered`, `edx_clobbered`, `ebx_clobbered`, `esi_clobbered`,
`edi_clobbered`, `ebp_not_kept`), the stack (the pushed word `pushed_word_missing`,
`pushed_word_is_edx`, `below_written`, `above_written`) and an `ESP` off by four,
by eight or by the twelve the model's arithmetic would wrongly allow.

`d2d` has no counterpart of this forward (not compared).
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

FUNC = 0x00406990
NAME = "delete_file_a_forward"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
IMPORT_SLOT = 0x006CC1A0               # the IAT slot of KERNEL32 DeleteFileA
RETURN_SITE = 0x00406997               # the word the CALL pushes
SENTINEL = 0xDEEDBEEF                  # the EAX the import hands back
STOCK = ((FUNC, "51ff15a0c16c00c3", "body"),)
EVENT_DELTA = -8                       # PUSH ECX then the call's word
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x28                   # six words around the entry ESP plus slack
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4                # RET_MAGIC sits there at function entry
ESP_AFTER_RET = ENTRY_ESP + 4          # the thunk's RET pops that word
ARGC = 1
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(index):
    """The registers the thunk is entered with, one distinct value per register
    so a dropped or clobbered one shows."""
    low = index & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x20000000 + low, "edx": 0x60000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def name_of(index):
    """The lpFileName the incoming ECX points at, one value per case so a
    swapped or constant forwarded word shows."""
    return (emu.HEAP + 0x1000 + index, 0, 1, 0x80000000 & M32, M32)[index % 5]


def fixed_cases():
    """(seed, index): five entry states over the ECX edge values; the index
    only feeds the register and argument values the call must carry through."""
    return ((1, 0), (2, 1), (3, 2), (4, 3), (5, 4))


def random_case(rng):
    """A seed and an index of its own."""
    index = rng.getrandbits(16)
    return (index, index)


def event_of(name, mutation):
    """The record of the hooked import, from the case inputs alone."""
    site, delta, arg1 = RETURN_SITE, EVENT_DELTA, name
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_esp_delta_off_by_four":
        delta = -4
    if mutation == "event_return_word_zero":
        site = 0
    if mutation == "event_arg_is_zero":
        arg1 = 0
    if mutation == "event_arg_come_from_edx":
        arg1 = 0x6000DEAD
    if mutation == "event_arg_is_constant":
        arg1 = 0xFACEFEED
    return (site, delta, arg1)


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    hand DeleteFileA the pushed ECX, then answer with its EAX."""
    (seed, index) = case
    incoming = incoming_of(index)
    name = name_of(index)
    registers = dict(incoming)
    registers["ecx"] = name
    registers["eax"] = SENTINEL
    for register, mutation_name in (("ebx", "ebx_clobbered"), ("edx", "edx_clobbered"),
                                     ("esi", "esi_clobbered"), ("edi", "edi_clobbered")):
        if mutation == mutation_name:
            registers[register] = 0
    if mutation == "ecx_clobbered":
        registers["ecx"] = 0
    if mutation == "ebp_not_kept":
        registers["ebp"] = ENTRY_ESP - 4
    if mutation == "eax_is_zero":
        registers["eax"] = 0
    if mutation == "eax_is_incoming":
        registers["eax"] = incoming["eax"]
    if mutation == "event_not_recorded":
        events = ()
    else:
        events = (event_of(name, mutation),)
    # The CALL leaves its return address word at [ESP-8] when the import runs;
    # popping it in the stub does not clear memory, so both words stay below.
    tail = dword(RETURN_SITE) + dword(name)
    if mutation == "pushed_word_missing":
        below = bytearray(pattern(STACK_WINDOW, seed))
    elif mutation == "pushed_word_is_edx":
        below = bytearray(pattern(STACK_WINDOW - 8, seed) + dword(RETURN_SITE)
                          + dword(incoming["edx"]))
    else:
        below = bytearray(pattern(STACK_WINDOW - 8, seed) + tail)
    below = bytes(below)
    above = (dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:])
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    elif mutation == "esp_off_by_eight":
        esp = ENTRY_ESP - 4
    return {"event": events, "esp": esp, "below": below, "above": above, **registers}


OBSERVABLES = ("event", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("event_not_recorded", "event_esp_delta_zero", "event_esp_delta_off_by_four",
             "event_return_word_zero", "event_arg_is_zero", "event_arg_come_from_edx",
             "event_arg_is_constant", "eax_is_zero", "eax_is_incoming",
             "ecx_clobbered", "edx_clobbered", "ebx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_not_kept", "pushed_word_missing", "pushed_word_is_edx",
             "below_written", "above_written", "esp_off_by_four", "esp_off_by_eight")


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
    stack windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        slot = machine.r32(IMPORT_SLOT)
        if slot not in machine.slots or machine.slots[slot][0] != "DeleteFileA":
            raise SystemExit(f"the slot at {IMPORT_SLOT:08x} is not DeleteFileA")
        machine.slots[slot] = ("DeleteFileA", self.on_delete_file)
        self.slot = slot
        self.events = ()

    def on_delete_file(self, machine):
        """The hooked import: record the return word, ESP offset and argument it is entered with,
        then hand the sentinel back in EAX."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP, machine.r32(esp + 4)),)
        return SENTINEL, ARGC

    def run(self, case):
        """(seed, index): run the thunk and read back what it left."""
        (seed, index) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(index)
        name = name_of(index)
        self.events = ()
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        entered = dict(incoming)
        entered["ecx"] = name
        machine.call(FUNC, limit=CALL_LIMIT,
                     regs=dict((register, entered[register]) for register in REGISTERS))
        result = {"event": self.events, "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((register, mu.reg_read(getattr(x86_const,
                                                         "UC_X86_REG_" + register.upper())))
                           for register in REGISTERS))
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