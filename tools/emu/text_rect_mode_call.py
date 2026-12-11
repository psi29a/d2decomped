# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00501a60 of game.exe 1.14d, a 29-byte forwarder that builds six stack
words out of ECX, EAX, EDX and three stack arguments and calls the rect-mode
renderer FUN_004f6300, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python text_rect_mode_call.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00501a60

`FUN_00501a60` is 29 bytes. `DumpBytes 0x501a60 0x501a80 16` on 2026-12-10:

    00501a60: 55 8b ec 52 8b 55 10 52 8b 55 08 50 2b 45 0c 03 d1 52 50 51 e8 87
    00501a76: 48 ff ff 5d c2 0c 00 cc cc cc

    00501a60  PUSH EBP
    00501a61  MOV EBP,ESP
    00501a63  PUSH EDX                       ; the EDX it was entered with
    00501a64  MOV EDX,dword ptr [EBP + 0x10]
    00501a67  PUSH EDX                       ; stack argument 3
    00501a68  MOV EDX,dword ptr [EBP + 0x8]
    00501a6b  PUSH EAX                       ; the EAX it was entered with
    00501a6c  SUB EAX,dword ptr [EBP + 0xc]
    00501a6f  ADD EDX,ECX
    00501a71  PUSH EDX                       ; stack argument 1 + ECX
    00501a72  PUSH EAX                       ; EAX - stack argument 2
    00501a73  PUSH ECX                       ; ECX
    00501a74  CALL 0x004f6300
    00501a79  POP EBP
    00501a7a  RET 0xc

So a function of three stack arguments that also takes ECX, EAX and EDX as
registers, with a callee-cleaned stack: its own `RET 0xc` removes the three
incoming words, so the caller leaves them in place. The callee is `FUN_004f6300` (`renderer_rect_mode`,
video-drivers.md slot `+0xb8`, "a rectangle in a draw mode"), which `DumpBytes
0x4f6300 0x4f6340 16` on 2026-12-10 shows ending in `RET 0x18`, so it pops the
six words itself and reads them at `[EBP+8]`, `[EBP+0xc]`, `[EBP+0x10]`,
`[EBP+0x14]`, `[EBP+0x18]` and `[EBP+0x1c]`. In push order that makes the six
words `ECX`, `EAX - arg2`, `arg1 + ECX`, `EAX`, `arg3` and `EDX`. Its own test
is `arg1 >= arg2` and `arg4 >= arg3`, so the two computed words are the bounds
of that interval. `XrefsTo 0x501a60` on 2026-12-10 lists no reference.

`EDX` is not put back: at the return it still holds `arg1 + ECX`. The oracle
hooks `FUN_004f6300` itself and records the six words and the registers it is
entered with; what the renderer draws is out of scope here.

Observables: the record of the hooked callee (including the frame pointer `MOV EBP,ESP`
builds), the answer, the registers at the
return, the stack windows under and above the entry `ESP`.
`--mutation-check` plants one defect at a time in the model: the words
(`arg_one_is_zero`, `arg_two_is_incoming_eax`,
`arg_three_not_added`, `arg_four_is_computed`, `arg_five_is_arg_two`,
`arg_six_is_zero`, `arg_order_swapped`), the record
(`event_not_recorded`, `event_esp_delta_zero`, `event_return_word_zero`), the
answer and the registers (`eax_is_zero`, `edx_restored`, `ebp_not_restored`,
`esi_clobbered`, `edi_clobbered`, `ebx_clobbered`, `ecx_clobbered`), memory it
would write (`pushed_words_missing`, `below_written`, `above_written`) and an
`ESP` off by four or by eight.

`d2d` has no counterpart of this forwarder (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP,
                               UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00501A60
NAME = "text_rect_mode_call"
CALLEE = 0x004F6300                        # renderer_rect_mode, RET 0x18
RETURN_SITE = 0x00501A79                   # the word the CALL pushes
SENTINEL = 0x5EED0000                      # the EAX the hook hands back
STOCK = ((FUNC, "558bec528b5510528b5508502b450c03d1525051e88748ffff"
                 "5dc20c00", "body"),
         (FUNC + 29, "cc" * 3, "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16                   # three stack words on entry
ESP_AFTER_RET = ENTRY_ESP + 16             # RET 0xc
EVENT_DELTA = -32                          # six pushes plus the word
ARG_WORDS = 6
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed, first, second, third):
    """The registers and the stack words the thunk is entered with, one distinct
    value each so a dropped one shows."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low,
            "arg1": first, "arg2": second, "arg3": third}


def fixed_cases():
    """(seed, arg1, arg2, arg3): five entry states."""
    return ((0, 0x10, 0x20, 0x30), (1, 0, 1, 2), (2, 0xFFFFFFFF, 0, 7),
            (3, 0x80000000, 0x7FFFFFFF, 0x1234), (4, 0x11, 0x22, 0x33))


def random_case(rng):
    """A seed and three stack words of its own."""
    return (rng.getrandbits(24), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32))


def words_of(incoming, mutation):
    """The six words the callee reads, in the order it reads them."""
    eax, ecx, edx = incoming["eax"], incoming["ecx"], incoming["edx"]
    first, second, third = incoming["arg1"], incoming["arg2"], incoming["arg3"]
    words = [ecx, (eax - second) & M32, (first + ecx) & M32, eax, third, edx]
    if mutation == "arg_one_is_zero":
        words[0] = 0
    if mutation == "arg_two_is_incoming_eax":
        words[1] = eax
    if mutation == "arg_three_not_added":
        words[2] = first
    if mutation == "arg_four_is_computed":
        words[3] = (eax - second) & M32
    if mutation == "arg_five_is_arg_two":
        words[4] = second
    if mutation == "arg_six_is_zero":
        words[5] = 0
    if mutation == "arg_order_swapped":
        words = list(reversed(words))
    return words


def event_of(incoming, mutation):
    """The record of the hooked callee, from the case inputs alone."""
    site, delta = RETURN_SITE, EVENT_DELTA
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_return_word_zero":
        site = 0
    eax = (incoming["eax"] - incoming["arg2"]) & M32
    # MOV EBP,ESP: the callee is entered with the frame, not the incoming EBP.
    return (site, delta, tuple(words_of(incoming, mutation)), eax,
            (incoming["arg1"] + incoming["ecx"]) & M32, ENTRY_ESP - 4)


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    push the six words and call the renderer."""
    (seed, first, second, third) = case
    incoming = incoming_of(seed, first, second, third)
    registers = dict(incoming)
    registers["eax"] = SENTINEL
    registers["edx"] = (first + incoming["ecx"]) & M32
    for name, mutation_name in (("ebp", "ebp_not_restored"), ("esi", "esi_clobbered"),
                                ("edi", "edi_clobbered"), ("ebx", "ebx_clobbered"),
                                ("ecx", "ecx_clobbered")):
        if mutation == mutation_name:
            registers[name] = 0
    if mutation == "edx_restored":
        registers["edx"] = incoming["edx"]
    if mutation == "eax_is_zero":
        registers["eax"] = 0
    events = ()
    if mutation != "event_not_recorded":
        events = (event_of(incoming, mutation),)
    below = bytearray(pattern(STACK_WINDOW, seed))
    pushed = ([dword(RETURN_SITE)] + [dword(word) for word in words_of(incoming, mutation)]
              + [dword(incoming["ebp"])])
    for index, word in enumerate(pushed):
        below[index * 4:index * 4 + 4] = word
    if mutation == "pushed_words_missing":
        below = bytearray(pattern(STACK_WINDOW, seed))
    below = bytes(below)
    above = (dword(emu.RET_MAGIC) + dword(incoming["arg1"]) + dword(incoming["arg2"])
             + dword(incoming["arg3"]) + pattern(STACK_WINDOW, seed)[16:])
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 12
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP + 8
    return {"event": events, "esp": esp, "below": below, "above": above, **registers}


OBSERVABLES = ("event", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("arg_one_is_zero", "arg_two_is_incoming_eax",
             "arg_three_not_added", "arg_four_is_computed", "arg_five_is_arg_two",
             "arg_six_is_zero", "arg_order_swapped", "event_not_recorded",
             "event_esp_delta_zero", "event_return_word_zero", "eax_is_zero",
             "edx_restored", "ebp_not_restored", "esi_clobbered", "edi_clobbered",
             "ebx_clobbered", "ecx_clobbered", "pushed_words_missing",
             "below_written", "above_written", "esp_off_by_four",
             "esp_off_by_eight")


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
    """One emulator with the renderer hooked; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.hook(CALLEE, self.on_call, ARG_WORDS)
        self.events = ()

    def on_call(self, machine):
        """The hooked renderer: record the six words and the registers it is
        entered with, then hand the sentinel back in EAX."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        words = tuple(machine.r32(esp + 4 + 4 * i) for i in range(ARG_WORDS))
        self.events += ((machine.r32(esp), esp - ENTRY_ESP, words,
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return SENTINEL

    def run(self, case):
        """(seed, arg1, arg2, arg3): run the thunk and read back what it left."""
        (seed, first, second, third) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed, first, second, third)
        self.events = ()
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, first, second, third, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"event": self.events, "esp": mu.reg_read(UC_X86_REG_ESP),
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