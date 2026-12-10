# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045bb30 of game.exe 1.14d, the base picker of the Archive-side 0x45b000
cluster, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python archive_arg_or_ecx4.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045bb30

`FUN_0045bb30` (`0x45bb30..0x45bb40`, 17 bytes, `DumpBytes 0x45bb30 0x45bb41
0x11`, 2026-12-08):

    0045bb30  PUSH EBP                          ; 55
    0045bb31  MOV EBP,ESP                       ; 8b ec
    0045bb33  MOV EAX,dword ptr [EBP + 0x8]     ; 8b 45 08      the first stack argument
    0045bb36  TEST EAX,EAX                      ; 85 c0
    0045bb38  JNZ 0x0045bb3d                    ; 75 03
    0045bb3a  LEA EAX,[ECX + 0x4]               ; 8d 41 04
    0045bb3d  POP EBP                           ; 5d
    0045bb3e  RET 0x4                           ; c2 04 00

One stack word, cleaned by the callee (`ret 4`), and a register in `ECX`. The
answer is the argument when it is not 0, else `ECX + 4` (which wraps at
`0xffffffff`). The frame stores the incoming `EBP` at the last word under the
entry ESP and `POP EBP` puts it back, so `EBP` returns as it went in; `ECX` is
read by the `LEA` and not written. No callee, and the dword is not dereferenced:
`FUN_0045bb50` (`archive_read_pos`, archive-small.md) is the function that reads
at the base this shape picks. The 17 bytes are identical to `FUN_00426ae0`
(`sevt_arg_or_ecx4`, sevt-cpp.md). XrefsTo (2026-12-08) lists no reference.

Watched memory is the 0x40 bytes below the entry ESP (whose last dword is the
saved `EBP`, on the incoming value and not on the sentinel), the 0x40 bytes at
and above it (the return word `emu.RET_MAGIC` and the argument word, both read
and not written), a heap buffer nothing may touch, the six registers, `ESP` after
the `ret 4` and `EIP == emu.RET_MAGIC`. The fixed cases take the argument on 0
and on 1 (both sides of the test, inclusive) with `ECX` on 0, 1, 0x7fffffff,
0x80000000 and 0xffffffff so the `ECX + 4` wrap shows, and on the sign edges
with a nonzero `ECX`.

`--mutation-check` plants one defect at a time in the model: the answer
(`eax_is_zero`, `eax_is_incoming`, `eax_is_return_word`, `eax_is_ecx`,
`eax_is_ecx_plus_8`, `test_inverted`, `always_arg`, `always_ecx4`), the memory
(`heap_written`, `argument_clobbered`, `saved_ebp_missing`, `below_written`), the
registers (`ebp_not_kept`, `esi_not_kept`, `edi_not_kept`, `ebx_is_zero`,
`ecx_is_zero`, `edx_is_zero`) and the ESP (`esp_off_by_four`,
`frame_not_popped`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x45BB30
NAME = "archive_arg_or_ecx4"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec8b450885c075038d41045dc20400")
WINDOW = 0x40                    # the watched stack region below, and at, the entry ESP
SCRATCH = 0x80
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8           # the return word and the one stack word emu.call pushes
ESP_AFTER_RET = ENTRY_ESP + 8     # the callee's ret 4 over the return word and the argument
ARGUMENT_INDEX = 1                # the argument word in the region at and above the entry ESP
# (argument, ecx): 0 and 1 on both sides of the test, the ECX values whose +4
# wraps, and the sign edges of the argument
FIXED = (
    (0, 0), (0, 1), (0, 0xFFFFFFFF), (0, 0x7FFFFFFF), (0, 0x80000000),
    (1, 0), (1, 0xFFFFFFFF), (0xFFFFFFFF, 0), (0x80000000, 0x11),
    (0x7FFFFFFF, 0x12), (0x12345678, 0x13),
)
REGISTERS = ("eax", "ebx", "edx", "esi", "edi", "ebp")   # ECX goes in as the call argument


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator; each case re-rolls the frame, the incoming registers and the
    sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)

    def run(self, case):
        """(argument, ecx, incoming): set the state, call the function with the
        one stack word, and return what it did and left behind."""
        (argument, ecx, incoming) = case
        machine = self.machine
        mu = machine.mu
        machine.mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, incoming["seed"]))
        machine.mu.mem_write(ENTRY_ESP, pattern(WINDOW, (incoming["seed"] + 1) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - 4, dword(incoming["ebp"]))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, incoming["seed"] & 0x7F))
        machine.call(FUNC, argument, ecx=ecx, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        return {
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "below": bytes(machine.read(ENTRY_ESP - WINDOW, WINDOW)),
            "above": bytes(machine.read(ENTRY_ESP, WINDOW)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def incoming_of(argument, ecx, index, seed):
    """The registers the case hands the function: an EAX that differs from both
    answers, a nonzero EBP for the saved word, one distinct value per register."""
    return {"eax": (argument ^ 0x5A5A5A5A) & MASK, "ebx": 0x0C000000 + index,
            "edx": 0x60000000 + index, "esi": 0x40000000 + index,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index, "seed": seed}


def fixed_cases():
    """(argument, ecx, incoming): the enumerated domain, each with its own seed so
    the sentinel patterns differ from case to case."""
    return [(argument, ecx, incoming_of(argument, ecx, index, index + 3))
            for index, (argument, ecx) in enumerate(FIXED)]


def random_case(rng):
    """A random argument and ECX: a nonzero argument four times out of five, 0 now
    and then, and the ECX values whose +4 wraps often enough to show."""
    if rng.randrange(5) == 0:
        argument = 0
    elif rng.randrange(4) == 0:
        argument = rng.choice((1, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF))
    else:
        argument = rng.getrandbits(32)
    ecx = rng.choice((0, 1, 0xFFFFFFFF, 0x7FFFFFFF, 0x80000000)) if rng.randrange(
        3) == 0 else rng.getrandbits(32)
    index = rng.getrandbits(8)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["ebp"] = (incoming["ebp"] | 1) & MASK      # the saved word stays nonzero
    incoming["eax"] = rng.getrandbits(32)
    incoming["seed"] = index
    return (argument, ecx, incoming)


def answer_of(argument, ecx):
    """The disassembly's answer, from the case inputs only: the argument when it is
    not 0, else ECX + 4 wrapping."""
    return argument if argument != 0 else (ecx + 4) & MASK


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only;
    a mutation is a defect planted in this expectation."""
    (argument, ecx, incoming) = case
    eax = answer_of(argument, ecx)
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_incoming":
        eax = incoming["eax"]
    elif mutation == "eax_is_return_word":
        eax = emu.RET_MAGIC
    elif mutation == "eax_is_ecx":
        eax = ecx
    elif mutation == "eax_is_ecx_plus_8":
        eax = (ecx + 8) & MASK
    elif mutation == "test_inverted":
        eax = (ecx + 4) & MASK if argument != 0 else argument
    elif mutation == "always_arg":
        eax = argument
    elif mutation == "always_ecx4":
        eax = (ecx + 4) & MASK
    below = bytearray(pattern(WINDOW, incoming["seed"]))
    below[WINDOW - 4:WINDOW] = dword(incoming["ebp"])       # PUSH EBP
    if mutation == "saved_ebp_missing":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, incoming["seed"])[WINDOW - 4:WINDOW]
    elif mutation == "below_written":
        below[WINDOW - 8:WINDOW - 4] = dword(eax)
    above = bytearray(pattern(WINDOW, (incoming["seed"] + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)                       # the return word
    above[ARGUMENT_INDEX * 4:ARGUMENT_INDEX * 4 + 4] = dword(argument)
    if mutation == "argument_clobbered":
        above[ARGUMENT_INDEX * 4:ARGUMENT_INDEX * 4 + 4] = dword(0)
    scratch = pattern(SCRATCH, incoming["seed"] & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    kept = dict(ebx=incoming["ebx"], ecx=ecx, edx=incoming["edx"],
                esi=incoming["esi"], edi=incoming["edi"], ebp=incoming["ebp"])
    if mutation == "ebp_not_kept":
        kept["ebp"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0x7A061C
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebx_is_zero":
        kept["ebx"] = 0
    elif mutation == "ecx_is_zero":
        kept["ecx"] = 0
    elif mutation == "edx_is_zero":
        kept["edx"] = 0
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET - 4                 # a plain RET over the return word only
    elif mutation == "frame_not_popped":
        esp = ESP_AFTER_RET + 4                 # the POP EBP never ran
    return {
        "eax": eax,
        "ebx": kept["ebx"],
        "ecx": kept["ecx"],
        "edx": kept["edx"],
        "esi": kept["esi"],
        "edi": kept["edi"],
        "ebp": kept["ebp"],
        "below": bytes(below),
        "above": bytes(above),
        "scratch": scratch,
        "esp": esp,
    }


OBSERVABLES = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "below", "above",
               "scratch", "esp")

MUTATIONS = ("eax_is_zero", "eax_is_incoming", "eax_is_return_word", "eax_is_ecx",
             "eax_is_ecx_plus_8", "test_inverted", "always_arg", "always_ecx4",
             "heap_written", "argument_clobbered", "saved_ebp_missing",
             "below_written", "ebp_not_kept", "esi_not_kept", "edi_not_kept",
             "ebx_is_zero", "ecx_is_zero", "edx_is_zero", "esp_off_by_four",
             "frame_not_popped")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "scratch"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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


if __name__ == "__main__":
    main()
