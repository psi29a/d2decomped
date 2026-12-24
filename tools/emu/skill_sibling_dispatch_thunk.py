# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004d8650 of game.exe 1.14d, a five-byte tail jump, against a model written
from its disassembly.

Run: cd tools/emu && .venv/bin/python skill_sibling_dispatch_thunk.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004d8650

`FUN_004d8650` (`0x4d8650..0x4d8654`, 5 bytes, `DumpBytes 0x4d8650 0x4d8656 0x5`,
2026-12-21):

    004d8650  JMP 0x004d85c0                 ; e9 6b ff ff ff

The jump reaches `0x4d85c0`, the line-0x4f sibling of `unit_selected_skill_dispatch`
(names.tsv) that the same panel-side function also reaches, with
`ESP` where this function took it, the caller's return address at `[ESP]` and no
stack word of its own: the target is a fastcall over ECX/EDX and ends on a bare
RET, so nothing is consumed. `XrefsTo` (2026-12-21) lists one call site,
`0x4dc9bc` in `FUN_004dc7b0` (d2d ported), which sets ECX/EDX from its own
registers and calls the thunk instead of `0x4d85c0` directly.

The observables of a case: the hook event at the target (the ESP the jump left,
the return address it carried, and ECX/EDX/EBX/ESI/EDI/EBP as they stand
there), the 4-byte stack region at the entry ESP (`RET_MAGIC`, which the bare
RET pops), a heap buffer nothing may touch, then `EAX` (the target's answer),
the registers, the final `ESP` and `EIP == emu.RET_MAGIC`.

`--mutation-check` plants one defect at a time in the model: the jump
(`tail_jump_not_taken`), the answer (`eax_is_zero`, `eax_gets_ecx`), the ESP
(`esp_off_by_four`, `return_word_missing`), the registers (`ecx_zeroed`,
`edx_zeroed`, `esi_not_kept`, `edi_not_kept`) and the heap sentinel
(`heap_written`).

`d2d` has no counterpart of this thunk; it reaches the same dispatch directly
(not compared).
"""
import argparse
import hashlib
import itertools
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x4D8650
NAME = "skill_sibling_dispatch_thunk"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("e96bffffff")
TARGET = 0x4D85C0                # the line-0x4f sibling of unit_selected_skill_dispatch
TARGET_STACK = 0
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4           # emu.call pushes RET_MAGIC and no arguments
ESP_AFTER_RET = SP_INIT           # the target's bare RET pops the return word
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with the tail target hooked; each case re-rolls the answer
    and refills the stack region and the sentinel."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(TARGET, self.on_target, TARGET_STACK)
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_target(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("tail", esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_ESI),
                         mu.reg_read(UC_X86_REG_EDI), mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """Set the state, call the function and return what it did and left behind."""
        (ecx_in, edx_in, ebx_in, esi_in, edi_in, ebp_in, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = answer, ()
        machine.mu.mem_write(ENTRY_ESP - 0x20, pattern(0x20, seed & 0x7F))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"eax": 0x13579BDF, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """Register combinations on 0 and on the sign edges, so a zeroed or swapped
    register differs."""
    cases = []
    for index, bits in enumerate(itertools.product((0, 1), repeat=2)):
        cases.append((bits[0], MASK if bits[1] else 0, 0x0C000000 + index,
                      0x40000000 + index, 0x10000000 + index, 0x7FFE0000 + index,
                      0x50000000 + index * 16 + 3, index))
    cases.append((MASK, 0x80000000, 0x0E000000, 0x41000000, 0x11000000,
                  0xFFFFFFFF, 0x51000019, 0x40))
    return cases


def random_case(rng):
    """Random register words with a small one once out of five times."""
    def word():
        return rng.choice((0, 1)) if rng.randrange(5) == 0 else rng.getrandbits(32)
    return (word(), word(), word(), word(), word(),
            rng.choice([0x7FFE1234, word()]),
            0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the answer is an input of the model, not a value read back from the hook."""
    (ecx_in, edx_in, ebx_in, esi_in, edi_in, ebp_in, answer, seed) = case
    called = mutation != "tail_jump_not_taken"
    events = []
    if called:
        ecx = 0 if mutation == "ecx_zeroed" else ecx_in
        edx = 0 if mutation == "edx_zeroed" else edx_in
        esi = 0x7A061C if mutation == "esi_not_kept" else esi_in
        edi = 0 if mutation == "edi_not_kept" else edi_in
        events.append(("tail", 0, emu.RET_MAGIC, ecx, edx, ebx_in, esi, edi, ebp_in))
    eax = 0x13579BDF if not called else answer
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_gets_ecx":
        eax = ecx_in
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    stack = b"" if mutation == "return_word_missing" else dword(emu.RET_MAGIC)
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    return {
        "events": tuple(events),
        "stack": stack,
        "scratch": scratch,
        "eax": eax,
        "ebx": ebx_in,
        "ecx": ecx_in,
        "edx": edx_in,
        "esi": esi_in,
        "edi": edi_in,
        "ebp": ebp_in,
        "esp": esp,
    }


OBSERVABLES = ("events", "stack", "scratch", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("tail_jump_not_taken", "eax_is_zero", "eax_gets_ecx", "esp_off_by_four",
             "return_word_missing", "ecx_zeroed", "edx_zeroed", "esi_not_kept",
             "edi_not_kept", "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("stack", "scratch"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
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