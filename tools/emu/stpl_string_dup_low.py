# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0060dc70 of game.exe 1.14d, a thiscall that duplicates one stack word
through SStrDup and stores the answer at the object, against a model written
from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_string_dup_low.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060dc70

`FUN_0060dc70` is 24 bytes. `DumpBytes 0x60dc70 0x60dc90 16` on 2026-12-10:

    55 8b ec 8b 45 08 56 50 8b f1 e8 91 66 e0 ff 89 06 8b c6 5e 5d c2 04 00 ...

so the body is `PUSH EBP`, `MOV EBP,ESP`, the stack word loaded into `EAX`
(`[EBP+8]`), `PUSH ESI`, that word pushed, `MOV ESI,ECX` (the thiscall object),
`CALL 0x00414310`, `MOV [ESI],EAX`, `MOV EAX,ESI`, `POP ESI`, `POP EBP` and
`RET 0x4`, then eight `cc` bytes of padding up to 0x60dc90. The callee
0x414310 is the duplication entry the H module rows name SStrDup (names.tsv
0060dcb0, 0060dd00); it takes one stack word and `RET 0x4` takes the caller's
word back, so the answer is the only thing that crosses the call.

The twenty-four bytes at 0x60dd00 (`stpl_string_dup`) carry the same body at a
different address, and `XrefsTo 0x60dc70` on 2026-12-10 lists no reference, so
this instance is reached through a pointer or not at all.

The oracle hooks 0x414310, so what this claims is the call the thunk makes: the
return word, the `ESP` SStrDup is entered at relative to the thunk's entry
`ESP` and the source pointer it is entered with. It also claims the store
(`MOV [ESI],EAX` writes the answer at the object's first word and leaves the
rest of the object alone), the answer `ESI` carries back in `EAX`, the seven
registers at the return, the stack windows under and above the entry `ESP` and
the four the `RET 0x4` pops. The duplication itself belongs to SStrDup and is
out of scope here. `--mutation-check` plants one defect at a time in the
model: the call it would record differently (`event_not_recorded`,
`event_esp_delta_zero`, `event_return_word_zero`, `event_source_is_zero`,
`event_source_is_object`), the store (`store_not_made`, `stored_is_zero`,
`stored_is_source`, `object_tail_written`), a value it would drop
(`eax_is_zero`, `eax_is_source`, `eax_is_sentinel`), registers it would
clobber (`esi_not_restored`, `ebp_not_restored`, `ecx_clobbered`,
`edx_clobbered`, `ebx_clobbered`, `edi_clobbered`), the stack
(`pushed_words_missing`, `below_written`, `above_written`) and an `ESP` off by
four or by the four the `RET 0x4` pops.

`d2d` has no counterpart of this instance (not compared).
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
FUNC = 0x0060DC70
NAME = "stpl_string_dup_low"
CALLEE = 0x00414310                   # SStrDup: names.tsv 0060dcb0, 0060dd00
RETURN_SITE = 0x0060DC7F              # the word the CALL pushes
SENTINEL = 0x5EED0000                 # the pointer SStrDup hands back
OBJECT = emu.HEAP + 0x2000            # the thiscall object (ECX)
SOURCE = emu.HEAP + 0x3000            # the stack word handed to SStrDup
STOCK = ((FUNC, "558bec8b450856508bf1e89166e0ff89068bc65e5dc20400", "body"),
         (FUNC + 24, "cc" * 8, "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
OBJECT_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8               # one stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 8         # the RET 0x4 pops it
EVENT_DELTA = -16                     # PUSH EBP, PUSH ESI, PUSH EAX, the call's word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(index):
    """The registers the thunk is entered with; ECX is the object, the rest one
    distinct value each so a dropped one shows."""
    low = index & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": OBJECT,
            "edx": 0x60000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, index): five entry states, the index only feeding the register
    values the call must carry through."""
    return ((0, 0), (1, 1), (2, 0xFFFF), (3, 0x8000), (4, 0x1234))


def random_case(rng):
    """A seed and an index of its own."""
    index = rng.getrandbits(16)
    return (index, index)


def event_of(mutation):
    """The record of the hooked SStrDup, from the case inputs alone."""
    site, delta, source = RETURN_SITE, EVENT_DELTA, SOURCE
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_return_word_zero":
        site = 0
    if mutation == "event_source_is_zero":
        source = 0
    if mutation == "event_source_is_object":
        source = OBJECT
    return (site, delta, source)


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    hand SStrDup the stack word, store the answer at the object, answer ESI."""
    (seed, index) = case
    incoming = incoming_of(index)
    registers = dict(incoming)
    registers["eax"] = OBJECT
    if mutation == "eax_is_zero":
        registers["eax"] = 0
    if mutation == "eax_is_source":
        registers["eax"] = SOURCE
    if mutation == "eax_is_sentinel":
        registers["eax"] = SENTINEL
    for name, mutation_name in (("esi", "esi_not_restored"), ("ebp", "ebp_not_restored"),
                                ("ecx", "ecx_clobbered"), ("edx", "edx_clobbered"),
                                ("ebx", "ebx_clobbered"), ("edi", "edi_clobbered")):
        if mutation == mutation_name:
            registers[name] = 0
    events = () if mutation == "event_not_recorded" else (event_of(mutation),)
    below = (dword(RETURN_SITE) + dword(SOURCE) + dword(incoming["esi"])
             + dword(incoming["ebp"]))
    if mutation == "pushed_words_missing":
        below = bytearray(pattern(STACK_WINDOW, seed))
    else:
        below = bytearray(pattern(STACK_WINDOW - len(below), seed) + below)
    below = bytes(below)
    above = (dword(emu.RET_MAGIC) + dword(SOURCE)
             + pattern(STACK_WINDOW, seed)[8:])
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    object_memory = dword(SENTINEL) + pattern(OBJECT_WINDOW, seed)[4:]
    if mutation == "store_not_made":
        object_memory = pattern(OBJECT_WINDOW, seed)
    if mutation == "stored_is_zero":
        object_memory = dword(0) + pattern(OBJECT_WINDOW, seed)[4:]
    if mutation == "stored_is_source":
        object_memory = dword(OBJECT) + pattern(OBJECT_WINDOW, seed)[4:]
    if mutation == "object_tail_written":
        object_memory = dword(SENTINEL) + dword(0)
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 4
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP
    return {"event": events, "esp": esp, "object": bytes(object_memory),
            "below": below, "above": above, **registers}


OBSERVABLES = ("event", "esp", "object", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("event_not_recorded", "event_esp_delta_zero",
             "event_return_word_zero", "event_source_is_zero",
             "event_source_is_object", "store_not_made", "stored_is_zero",
             "stored_is_source", "object_tail_written", "eax_is_zero",
             "eax_is_source", "eax_is_sentinel", "esi_not_restored",
             "ebp_not_restored", "ecx_clobbered", "edx_clobbered",
             "ebx_clobbered", "edi_clobbered", "pushed_words_missing",
             "below_written", "above_written", "esp_off_by_four",
             "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "object"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with SStrDup hooked; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.hook(CALLEE, self.on_duplicate, 1)
        self.events = ()

    def on_duplicate(self, machine):
        """The hooked SStrDup: record the words and the ESP it is entered with,
        then hand the sentinel back in EAX."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP, machine.r32(esp + 4)),)
        return SENTINEL

    def run(self, case):
        """(seed, index): run the thunk and read back what it left."""
        (seed, index) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(index)
        self.events = ()
        mu.mem_write(OBJECT, pattern(OBJECT_WINDOW, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, SOURCE, ecx=OBJECT, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"event": self.events, "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "object": bytes(mu.mem_read(OBJECT, OBJECT_WINDOW)),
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