# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041bef0 of game.exe 1.14d, the nine-byte forward to KERNEL32's
GetModuleHandleA(NULL), against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python get_module_handle_null_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041bef0

`FUN_0041bef0` (`0x41bef0..0x41bf00`, 9 bytes, Disasm 0x41bef0..0x41bf00 on
2026-12-22):

    0041bef0  PUSH 0x0                       ; 6a 00
    0041bef2  CALL dword ptr [0x006cc198]    ; ff 15 98 c1 6c 00
    0041bef8  RET                            ; c3

so the body is `PUSH 0x0`, `CALL dword ptr [0x006cc198]` and `RET`, followed by
ten `cc` padding bytes from 0x41bef9. The import table names the slot at
0x6cc198 as the KERNEL32 `GetModuleHandleA` entry
(pefile, 2026-12-22), a stdcall function taking one stack word: a module name
or 0 for the running executable itself. So this thunk asks for the game's own
module handle with no argument but the zero it pushes, and hands whatever that
import gives back in `EAX` — the image base, which is where storm-cmd.md and
storm_signature_verify.py already describe it. The zero the body pushes is the
observable of the call: it is the only word the thunk contributes.

XrefsTo (2026-12-22) lists six call sites over four caller functions:
`FUN_004172f0` (storm_verify_signature, per its names.tsv row) three times at
0x417543, 0x417552 and 0x417578, `FUN_006c3e10` (the Storm command error
reporter storm-cmd.md covers, which loads its strings with LoadStringA from
this handle) at 0x6c3e79, `FUN_0041c0f0` (`storm_msg_table_register`) and the
unnamed `FUN_0041c170` at 0x41c126 and 0x41c181.

The oracle takes over the 0x6cc198 slot, so its event records the call the
thunk makes: the return word its `CALL` pushes, the `ESP` the import is entered
at relative to the thunk's entry `ESP`, and the one word above that return
address (the pushed zero); it does not record the registers at import entry.
It also checks the answer the import hands back comes out through the thunk's
bare `RET` into `EAX` — here the game's own image base, what emu.py's built-in
handler returns for this import — and that the stack words do not change: below
the entry `ESP` only the zero the `PUSH 0x0` writes and the return address the
`CALL` wrote (its pop moves `ESP` back but leaves the memory), above it only the
`RET_MAGIC` the call itself placed. The final-register checks observe the
wrapper's own instructions with the synthetic handler returning every incoming
register unchanged; the real import may clobber volatile `ECX` and `EDX`, which
the wrapper does not save. The lookup itself belongs to KERNEL32 and is out of
scope here.

The fixed cases put five distinct incoming register sets over one argument
value, so a forwarded word that came from another register or a constant the
body did not push differ; the pushed word itself is checked against 0.

`--mutation-check` plants one defect at a time in the model: the event it would
record wrongly (`event_not_recorded`, `event_esp_delta_zero`,
`event_esp_delta_off_by_four`, `event_return_word_zero`, `event_arg_is_ecx`,
`event_arg_is_one`, `event_arg_is_incoming_eax`), an answer it would drop or
swap (`eax_is_zero`, `eax_is_incoming`), a register it would clobber on the way
out (`ecx_clobbered`, `edx_clobbered`, `ebx_clobbered`, `esi_clobbered`,
`edi_clobbered`, `ebp_not_kept`), the stack (the pushed zero missing or replaced
by ECX — `pushed_word_missing`, `pushed_word_is_ecx` — and windows written
around it, `below_written`, `above_written`) and an `ESP` off by four or by
eight.

`d2d` has no counterpart of this forward (not compared): the port's source tree
holds no GetModuleHandle call site.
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

FUNC = 0x0041BEF0
NAME = "get_module_handle_null_forward"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
IMPORT_SLOT = 0x006CC198               # the IAT slot of KERNEL32 GetModuleHandleA
RETURN_SITE = 0x0041BEF8               # the word the CALL pushes
PUSHED = 0                             # PUSH 0x0: the one word the body contributes
STOCK = ((FUNC, "6a00ff1598c16c00c3", "body"),)
EVENT_DELTA = -8                       # PUSH 0x0 then the call's word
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


def fixed_cases():
    """(seed, index): five entry states; the index only feeds the register
    values, the pushed word being a constant zero."""
    return ((1, 0), (2, 1), (3, 0xFFFF), (4, 0x8000), (5, 0x1234))


def random_case(rng):
    """A seed and an index of its own."""
    index = rng.getrandbits(16)
    return (index, index)


def event_of(incoming, machine_base, mutation):
    """The record of the hooked import, from the case inputs alone."""
    site, delta, arg1 = RETURN_SITE, EVENT_DELTA, PUSHED
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_esp_delta_off_by_four":
        delta = -4
    if mutation == "event_return_word_zero":
        site = 0
    if mutation == "event_arg_is_ecx":
        arg1 = incoming["ecx"]
    if mutation == "event_arg_is_one":
        arg1 = 1
    if mutation == "event_arg_is_incoming_eax":
        arg1 = incoming["eax"]
    return (site, delta, arg1)


def model(case, machine_base, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    push 0x0, hand GetModuleHandleA it, then answer with its EAX."""
    (seed, index) = case
    incoming = incoming_of(index)
    registers = dict(incoming)
    registers["eax"] = machine_base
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
        events = (event_of(incoming, machine_base, mutation),)
    # The CALL leaves its return address word at [ESP-8] when the import runs;
    # popping it in the stub does not clear memory, so both words stay below.
    pushed = incoming["ecx"] if mutation == "pushed_word_is_ecx" else PUSHED
    tail = dword(RETURN_SITE) + dword(pushed)
    if mutation == "pushed_word_missing":
        below = bytearray(pattern(STACK_WINDOW, seed))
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
             "event_return_word_zero", "event_arg_is_ecx", "event_arg_is_one",
             "event_arg_is_incoming_eax", "eax_is_zero", "eax_is_incoming",
             "ecx_clobbered", "edx_clobbered", "ebx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_not_kept", "pushed_word_missing", "pushed_word_is_ecx",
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
        if slot not in machine.slots or machine.slots[slot][0] != "GetModuleHandleA":
            raise SystemExit(f"the slot at {IMPORT_SLOT:08x} is not GetModuleHandleA")
        self.base = machine.base                    # the image base the import answers
        machine.slots[slot] = ("GetModuleHandleA", self.on_get_module_handle)
        self.slot = slot
        self.events = ()

    def on_get_module_handle(self, machine):
        """The hooked import: record the return word, ESP offset and argument it is entered with,
        then hand the image base back in EAX, as emu.py's built-in handler does."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP, machine.r32(esp + 4)),)
        return self.base, ARGC

    def run(self, case):
        """(seed, index): run the thunk and read back what it left."""
        (seed, index) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(index)
        self.events = ()
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, limit=CALL_LIMIT,
                     regs=dict((register, incoming[register]) for register in REGISTERS))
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
        want = model(case, rig.base, mutation)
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