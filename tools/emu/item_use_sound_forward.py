# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004c1e20 of game.exe 1.14d, the ten-byte call wrapper around the item
use-sound function at 0x4c17f0, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python item_use_sound_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004c1e20

`FUN_004c1e20` (`0x4c1e20..0x4c1e2a`, 10 bytes, `PUSH ESI; MOV ESI,ECX;
CALL 0x4c17f0; POP ESI; RET`, then twelve `cc` up to 0x4c1e30 where the next
function starts, Disasm 0x4c1e20..0x4c1e40 on 2026-12-22):

    004c1e20  PUSH ESI                       ; 56
    004c1e21  MOV ESI,ECX                    ; 8b f1
    004c1e23  CALL 0x004c17f0                ; e8 c8 f9 ff ff
    004c1e28  POP ESI                        ; 5e
    004c1e29  RET                            ; c3

The callee `0x4c17f0` is the use-sound path unit-sounds.md names ("FUN_004c17f0
(use, via FUN_004c1e20): the base's sound, then UniqueItems (quality 7 …) or
SetItems (quality 5 …) instead"); it has no names.tsv row. Its body reads the
pointer at `[ESI+4]`, and its two exits are plain `RET`s at 0x4c1860 and
0x4c18a7 (Disasm 0x4c17f0..0x4c18b0 on 2026-12-22), so it is a fastcall with no
stack words that answers the sound id in `EAX`. This wrapper saves the caller's
`ESI`, moves the `ECX` argument into `ESI` to fit that convention, hands the
pointer over and gives back the answer with `ESI` restored from the saved word.

XrefsTo (2026-12-22) lists two call sites: 0x487908 in FUN_00487740 and
0x498bdc in FUN_00498a90, neither carrying a names.tsv row; unit-sounds.md calls
those the item-taken-from-a-grid and from-the-belt paths. Both sites feed the
answer back through `MOV ECX,EAX` with `EDX` zeroed into FUN_004b9a00.

The observables of a case: the hook event (the `ESP` offset from this function's
entry `ESP` when the target is entered — `-8`, the pushed `ESI` word at
`[entry ESP-4]` below it, the return word `0x4c1e28` and nothing above it —
together with `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP` as they stand
there), the 0x20-byte stack region under the entry `ESP` holding the saved
`ESI`, the 4 bytes at the entry `ESP` (the caller's return word, which nothing
touches), a heap buffer nothing may touch, `EAX`, `EBX`, `ECX`, `EDX`, `ESI`,
`EDI`, `EBP`, and the `ESP` and `EIP` the function returns to. The fixed cases
cover distinct incoming register sets, a case with the registers set to zero and
a case with `ESI` equal to `ECX`, so the moved argument, the saved word and the
restored word each differ; random cases add sign edges and colliding values.

`--mutation-check` plants one defect at a time in the model: the call
(`call_not_made`), what it carries or sees (`target_esp_minus_sixteen`,
`return_word_is_the_target`, `saved_esi_missing`, `saved_esi_is_zero`,
`saved_esi_is_unit`, `target_esi_is_incoming`, `target_ecx_is_zero`,
`target_eax_clobbered`), the answer (`eax_is_zero`, `eax_is_unit_argument`), the
registers and `ESP` it leaves (`esi_not_restored`, `esi_is_zero`,
`ebx_is_zero`, `edi_is_zero`, `edx_is_zero`, `ebp_is_zero_final`,
`esp_off_by_four`, `esp_off_by_eight`) and the stack words
(`return_word_clobbered`, `heap_written`).

`d2d` has the two callers' own code but no counterpart of this wrapper: the
ports do not go through 0x4c1e20 (not compared).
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

FUNC = 0x4C1E20
NAME = "item_use_sound_forward"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("568bf1e8c8f9ffff5ec3")
TARGET = 0x4C17F0                # the use-sound function: fastcall ESI, RET exits
RETURN_SITE = 0x4C1E28           # the return word the CALL pushes
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes only the return word
ESP_AFTER_RET = SP_INIT           # the wrapper's own RET pops that word
BELOW, FRAME = 0x20, 0x20         # the watched stack region under the entry ESP
OFF_RETURN = FRAME - 8            # where CALL leaves its return word, and stays
OFF_SAVED = FRAME - 4             # where PUSH ESI leaves the saved ESI word
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with the target hooked; each case re-rolls the answer and
    refills the stack region and the sentinel."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(TARGET, self.on_target, 0)
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_target(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("call", esp - ENTRY_ESP, machine.r32(esp),
                         machine.arg(0),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """Set the state, call the function with no stack arguments, and return
        what it did and left behind."""
        (eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = answer, ()
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, seed & 0x7F))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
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
    """Distinct incoming register sets, then edges: the registers set to zero and
    a case with ESI equal to ECX, so the moved argument, the pushed word and the
    restored word each differ under at least one mutant."""
    cases = [
        (0x0B000001, 0x0C000002, 0x20000003, 0x60000004, 0x40000005, 0x10000006,
         0x7FFE0007, 0x50000003, 0),
        (0x0D000009, 0x0E00000A, 0x2100000B, 0x6100000C, 0x4100000D, 0x1100000E,
         0xFFFFFFFF, 0x51000013, 1),
        (0, 0, 0, 0, 0, 0, 0, 0x52000017, 2),                 # zero registers
        (0x0F00000F, 0x12000018, 0x23000019, 0x6200001A,      # ESI == ECX edge
         0x23000019, 0x1300001B, 0x80000000, 0x5300001C, 3),
    ]
    return cases


def random_case(rng):
    """Random registers; once out of six times a small value on the three that
    matter (ESI, ECX and EBP), and an answer that differs from them."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    return (rng.getrandbits(32), rng.getrandbits(32), reg(), reg(), reg(),
            reg(), reg(), 0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def frame_image(seed, esi_in, keep=True):
    """The stack under the entry ESP as the call should leave it: the pattern,
    with the CALL's return word at its second-to-last word (nothing rewrites it)
    and the ESI word PUSH writes at its last word, which POP restores but leaves
    in place."""
    data = bytearray(pattern(FRAME, seed & 0x7F))
    data[OFF_RETURN:OFF_RETURN + 4] = dword(RETURN_SITE)
    if keep:
        data[OFF_SAVED:OFF_SAVED + 4] = dword(esi_in)
    return bytes(data)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the answer is an input of the model, never read back from the hook."""
    (eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in, answer, seed) = case
    called = mutation != "call_not_made"
    events = []
    if called:
        words_saved = {
            "saved_esi_is_zero": 0,
            "saved_esi_is_unit": ecx_in,
        }.get(mutation, esi_in)
        target_esi = esi_in if mutation == "target_esi_is_incoming" else ecx_in
        events.append(("call", -8, RETURN_SITE, words_saved,
                       0 if mutation == "target_eax_clobbered" else eax_in,
                       ebx_in,
                       0 if mutation == "target_ecx_is_zero" else ecx_in,
                       edx_in, target_esi, edi_in, ebp_in))
        if mutation == "return_word_is_the_target":
            events[-1] = ("call", -8, TARGET, words_saved,
                          0 if mutation == "target_eax_clobbered" else eax_in,
                          ebx_in,
                          0 if mutation == "target_ecx_is_zero" else ecx_in,
                          edx_in, target_esi, edi_in, ebp_in)
        elif mutation == "target_esp_minus_sixteen":
            events[-1] = ("call", -16, RETURN_SITE, words_saved,
                          0 if mutation == "target_eax_clobbered" else eax_in,
                          ebx_in,
                          0 if mutation == "target_ecx_is_zero" else ecx_in,
                          edx_in, target_esi, edi_in, ebp_in)
    eax = answer
    if not called:
        eax = eax_in
    elif mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_unit_argument":
        eax = ecx_in
    esi = ecx_in if mutation == "esi_not_restored" else esi_in
    if mutation == "esi_is_zero":
        esi = 0
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    edi = 0 if mutation == "edi_is_zero" else edi_in
    edx = 0 if mutation == "edx_is_zero" else edx_in
    ebp = 0 if mutation == "ebp_is_zero_final" else ebp_in
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    stack = dword(emu.RET_MAGIC)
    if mutation == "return_word_clobbered":
        stack = dword(0)
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8
    return {
        "events": tuple(events),
        "frame": frame_image(seed, esi_in, keep=mutation != "saved_esi_missing"),
        "stack": stack,
        "scratch": scratch,
        "eax": eax,
        "ebx": ebx,
        "ecx": ecx_in,
        "edx": edx,
        "esi": esi,
        "edi": edi,
        "ebp": ebp,
        "esp": esp,
    }


OBSERVABLES = ("events", "frame", "stack", "scratch", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("call_not_made", "target_esp_minus_sixteen", "return_word_is_the_target",
             "saved_esi_missing", "saved_esi_is_zero", "saved_esi_is_unit",
             "target_esi_is_incoming", "target_ecx_is_zero", "target_eax_clobbered",
             "eax_is_zero", "eax_is_unit_argument", "esi_not_restored",
             "esi_is_zero", "ebx_is_zero", "edi_is_zero", "edx_is_zero",
             "ebp_is_zero_final", "esp_off_by_four", "esp_off_by_eight",
             "return_word_clobbered", "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "stack", "scratch"):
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