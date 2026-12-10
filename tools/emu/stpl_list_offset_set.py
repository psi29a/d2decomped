# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0060ec80 of game.exe 1.14d, the stpl.h list reset that stores a node-link
offset and empties the terminator, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_list_offset_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060ec80

`FUN_0060ec80` is 37 bytes. `DumpBytes 0x60ec80 0x60eca5 37` on 2026-12-10:

    0060ec80: 55 8b ec 56 57 8b 7d 08 8b f1 3b 3e 74 11 e8 8d fb ff ff 8d 46 04
    0060ec90: 89 00 f7 d0 89 3e 89 46 08 5f 5e 5d c2 04 00

    0060ec80  PUSH EBP
    0060ec81  MOV EBP,ESP
    0060ec83  PUSH ESI
    0060ec84  PUSH EDI
    0060ec85  MOV EDI,dword ptr [EBP + 0x8]     ; the offset
    0060ec88  MOV ESI,ECX                       ; the list
    0060ec8a  CMP EDI,dword ptr [ESI]
    0060ec8c  JZ 0x0060ec9f
    0060ec8e  CALL 0x0060e820                   ; stpl_list_unlink_all
    0060ec93  LEA EAX,[ESI + 0x4]
    0060ec96  MOV dword ptr [EAX],EAX
    0060ec98  NOT EAX
    0060ec9a  MOV dword ptr [ESI],EDI
    0060ec9c  MOV dword ptr [ESI + 0x8],EAX
    0060ec9f  POP EDI
    0060eca0  POP ESI
    0060eca1  POP EBP
    0060eca2  RET 0x4

So fastcall: `ECX` a list header and one stack word, the offset. When the offset
already equals the dword at the list's `+0` the body is skipped and the header
is left alone. Otherwise `FUN_0060e820` (`stpl_list_unlink_all`, h/stpl.h per
names.tsv, a plain `RET`) runs with `ECX` still the header, then the header is
reset: `+4` gets its own address, `+0` gets the offset and `+8` gets the
complement of that address. Those last two writes are the terminator shape
h-lists.md describes and `FUN_0060e370` (`stpl_list_init`) builds.

The Chat twin is `FUN_0060ef30`, already oracle-backed and documented in
chat-ignorelist.md as `FUN_0060ef30(list, offset)`: `DumpBytes 0x60ef30
0x60ef55 37` on 2026-12-10 shows the same 37 bytes with one difference, the
`CALL` targets `0x60ecb0` instead of `0x60e820`. `XrefsTo 0x60ec80` on
2026-12-10 lists no reference.

The oracle hooks `FUN_0060e820` and runs both arms. Observables: the hooked
call, the 0x20 bytes of the header, the registers at the return and the stack
windows under and above the entry `ESP`. `--mutation-check` plants one defect at
a time in the model: the test (`test_inverted`, `test_removed`,
`offset_field_wrong`), the writes (`callee_skipped`, `prev_link_not_set`,
`next_is_plain`, `next_is_complement_of_zero`, `prev_link_offset_wrong`), the
event (`event_not_recorded`, `event_esp_delta_zero`, `event_return_site_zero`,
`event_ecx_is_zero`, `event_edx_is_zero`), the registers
(`eax_is_incoming_when_taken`, `eax_set_when_skipped`, `esi_not_restored`,
`edi_not_restored`, `ebx_clobbered`, `ebp_not_restored`), the memory
(`list_window_written`, `below_written`, `above_written`,
`saved_registers_missing`) and an `ESP` off by four or by eight.

`d2d` has no counterpart of this reset (not compared).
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
FUNC = 0x0060EC80
NAME = "stpl_list_offset_set"
CALLEE = 0x0060E820                        # stpl_list_unlink_all (h/stpl.h)
RETURN_SITE = 0x0060EC93                   # the word the CALL pushes
LIST = emu.HEAP + 0xA000                   # the header ECX names
LIST_WINDOW = 0x20
PREV = 0x04                                # the terminator's previous-link word
NEXT = 0x08                                # the terminator's next-node word
STOCK = ((FUNC, "558bec56578b7d088bf13b3e7411e88dfbffff8d46048900f7d0893e894608"
                 "5f5e5dc20400", "body"),)
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # one stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 8              # the return word, then RET 0x4
EVENT_DELTA = -16                          # three saves, then the return word
INITIAL = 0x55660000                       # what the header starts holding
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the thunk is entered with; ECX is the header and the rest
    one distinct value each so a dropped one shows."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": LIST,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def offset_of(seed, same):
    """The offset word, and the dword the header's +0 already holds."""
    offset = 0x10 + (seed & 0x3F)
    return (offset, offset) if same else (offset, offset ^ 1)


def list_of(seed, same):
    """The 0x20 bytes of the header as they go in."""
    (_, first) = offset_of(seed, same)
    block = bytearray(pattern(LIST_WINDOW, seed))
    block[0:4] = dword(first)
    block[PREV:PREV + 4] = dword(INITIAL + (seed & 0xFFFF))
    block[NEXT:NEXT + 4] = dword(0x77880000 + (seed & 0xFFFF))
    return bytes(block)


def taken(seed, same, mutation):
    """Whether the body runs for this case."""
    (offset, first) = offset_of(seed, same)
    equal = offset == first
    if mutation == "test_inverted":
        equal = not equal
    if mutation == "test_removed":
        equal = False
    return not equal


def reset_of(mutation):
    """The two words the reset writes at +4 and +8."""
    prev = LIST + PREV
    if mutation == "prev_link_offset_wrong":
        prev = LIST + NEXT
    if mutation == "next_is_complement_of_zero":
        return prev, ~0
    if mutation == "next_is_plain":
        return prev, prev
    return prev, (~prev) & M32


def event_of(seed, mutation):
    """The record of the hooked callee, from the case inputs alone."""
    site, delta = RETURN_SITE, EVENT_DELTA
    ecx, edx = LIST, incoming_of(seed)["edx"]
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_return_site_zero":
        site = 0
    if mutation == "event_ecx_is_zero":
        ecx = 0
    if mutation == "event_edx_is_zero":
        edx = 0
    return (site, delta, ecx, edx)


def list_after(seed, same, mutation):
    """The 0x20 bytes of the header after the run."""
    if mutation == "list_window_written":
        return pattern(LIST_WINDOW, seed)
    (offset, first) = offset_of(seed, same)
    block = bytearray(list_of(seed, same))
    if taken(seed, same, mutation):
        (prev, nxt) = reset_of(mutation)
        at = NEXT if mutation == "offset_field_wrong" else 0
        block[at:at + 4] = dword(offset)
        if mutation != "prev_link_not_set":
            block[PREV:PREV + 4] = dword(prev)
        if mutation != "offset_field_wrong":
            block[NEXT:NEXT + 4] = dword(nxt)
    return bytes(block)


def fixed_cases():
    """(seed, same): five entry states, two of them a header that already holds
    the offset."""
    return ((0, True), (1, False), (2, True), (3, False), (4, True))


def random_case(rng):
    """A seed and a header state of its own."""
    return (rng.getrandbits(24), rng.getrandbits(2) == 0)


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    store the offset and reset the terminator unless the header already holds
    it."""
    (seed, same) = case
    incoming = incoming_of(seed)
    registers = {name: incoming[name] for name in REGISTERS}
    runs = taken(seed, same, mutation)
    (_, nxt) = reset_of(mutation)
    if mutation == "eax_is_incoming_when_taken":
        registers["eax"] = incoming["eax"]
    elif mutation == "eax_set_when_skipped":
        registers["eax"] = nxt
    elif runs:
        registers["eax"] = nxt
    else:
        registers["eax"] = incoming["eax"]
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    if mutation == "edi_not_restored":
        registers["edi"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0
    events = ()
    if runs and mutation not in ("callee_skipped", "event_not_recorded"):
        events = (event_of(seed, mutation),)
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[20:24] = dword(incoming["edi"])
    below[24:28] = dword(incoming["esi"])
    below[28:32] = dword(incoming["ebp"])
    if taken(seed, same, mutation):
        below[16:20] = dword(RETURN_SITE)
    if mutation == "saved_registers_missing":
        below[20:32] = pattern(STACK_WINDOW, seed)[20:32]
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + dword(offset_of(seed, same)[0]) \
        + pattern(STACK_WINDOW, seed)[8:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 4
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP
    return {"events": events, "list": list_after(seed, same, mutation), "esp": esp,
            "below": below, "above": above, **registers}


OBSERVABLES = ("events", "list", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("test_inverted", "test_removed", "offset_field_wrong", "callee_skipped",
             "prev_link_not_set", "next_is_plain", "next_is_complement_of_zero",
             "prev_link_offset_wrong", "event_not_recorded", "event_esp_delta_zero",
             "event_return_site_zero", "event_ecx_is_zero", "event_edx_is_zero",
             "eax_is_incoming_when_taken", "eax_set_when_skipped", "esi_not_restored",
             "edi_not_restored", "ebx_clobbered", "ebp_not_restored",
             "list_window_written", "below_written", "above_written",
             "saved_registers_missing", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "list"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the unlink-all hooked; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.hook(CALLEE, self.on_unlink_all, 0)
        self.events = ()

    def on_unlink_all(self, machine):
        """The hooked unlink-all: record how it is entered with."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP,
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX)),)
        return 0

    def run(self, case):
        """(seed, same): run the thunk and read back what it left."""
        (seed, same) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.events = ()
        mu.mem_write(LIST, list_of(seed, same))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, offset_of(seed, same)[0], ecx=LIST, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"events": self.events,
                  "list": bytes(mu.mem_read(LIST, LIST_WINDOW)),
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