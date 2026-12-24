# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00647530 of game.exe 1.14d, the nine-byte tail jump to skill_item_grant_set,
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python skill_item_grant_set_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00647530

`FUN_00647530` (`0x647530..0x647539`, 9 bytes, `PUSH EBP; MOV EBP,ESP; POP EBP;
JMP 0x647320`, then seven `cc` up to 0x647540 where the next function starts,
Disasm 0x647530..0x647540 on 2026-12-22):

    00647530  PUSH EBP                       ; 55
    00647531  MOV EBP,ESP                    ; 8b ec
    00647533  POP EBP                        ; 5d
    00647534  JMP 0x00647320                 ; e9 e7 fd ff ff

The three frame instructions cancel: `EBP` is pushed and read back, so the
`JMP` reaches `0x647320` with `ESP` where this function took it, the caller's
return word at `[ESP]` and its words above. `0x647320` is skill_item_grant_set
(per its names.tsv row): `(unit, owner, skill, level, value, remove)`, six stack
words — each of its five exits is `RET 0x18` (at 0x647419, 0x647449, 0x6474cd,
0x64750a and 0x647514; Disasm on 2026-12-22), so the callee takes the six words
this function was given back, and the hook takes 6 stack words. Nothing else
happens here: no word is written except the saved `EBP` the frame leaves at
`[entry ESP-4]` when it pushes it,
and the answer of that jump target is what this function gives back in `EAX`,
the tail jump leaving it no frame of its own.

XrefsTo (2026-12-22) lists four call sites over two callers, both ported:
`d2d_skills_item_grants_skill` (`FUN_0055b800`) at 0x55bd4c and 0x55bd65, and
`d2d_player_stat_change_hook` (`FUN_004609f0`) at 0x460b37 and 0x460b4e.

The observables of a case: the hook event (the `ESP` the jump left, the return
word it carried, the six words above it, and `EAX`, `EBX`, `ECX`, `EDX`, `ESI`,
`EDI`, `EBP` as they stand there), the 0x20-byte stack region under the entry
`ESP` with the saved `EBP` the frame leaves, the 28 bytes at and above the entry
`ESP` (`RET_MAGIC` and the six argument words, which the callee pops but does
not change), a heap buffer nothing may touch, `EAX`, `EBX`, `ECX`, `EDX`,
`ESI`, `EDI`, `EBP`, the `ESP` the target's `RET 0x18` leaves and
`EIP == emu.RET_MAGIC`. The fixed cases put the six argument words on 0 and on 1
in all sixty-four combinations and then two cases on the sign edges, so a
swapped, zeroed or off-by-one-slot argument word, a frame that keeps `EBP` and
a target that answered something else differ.

`--mutation-check` plants one defect at a time in the model: the jump
(`tail_jump_not_taken`, `ebp_is_frame_pointer`), the words it would carry into
the target wrongly (`argument_order_swapped`, `argument_is_zero`,
`argument_slot_off_by_four`), the answer (`eax_is_zero`,
`eax_is_first_argument`), the registers and `ESP` (`ebp_not_restored`,
`esi_not_kept`, `ecx_is_first_argument`, `edx_is_zero`, `ebx_is_zero`,
`edi_is_zero`, `esp_off_by_four`, `esp_off_by_sixteen`), the stack words
(`saved_ebp_word_missing`, `return_word_missing`, `argument_word_clobbered`) and
the heap sentinel (`heap_written`).

`d2d` has the ported callers but no counterpart of this jump: the port calls
skill_item_grant_set's own function, not through a thunk (not compared).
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

FUNC = 0x647530
NAME = "skill_item_grant_set_forward"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec5de9e7fdffff")
TARGET = 0x647320                # skill_item_grant_set, RET 0x18 at 0x64750a
TARGET_STACK = 6
ARGC = 6
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the arguments
ESP_AFTER_RET = SP_INIT           # the target's RET 0x18 pops the return word and its six
BELOW, FRAME = 0x20, 0x20        # the watched stack region under the entry ESP
OFF_EBP = FRAME - 4               # where the frame's PUSH EBP leaves the entry EBP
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
                         machine.arg(0), machine.arg(1), machine.arg(2),
                         machine.arg(3), machine.arg(4), machine.arg(5),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """(args, eax, ebx, ecx, edx, esi, edi, ebp, answer, seed): set the state,
        call the function with the six argument words, and return what it did and
        left behind."""
        (args, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in,
         answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = answer, ()
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, seed & 0x7F))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, *args, ecx=ecx_in, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "stack": bytes(machine.read(ENTRY_ESP, 4 * (1 + ARGC))),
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
    """(args, eax, ebx, ecx, edx, esi, edi, ebp, answer, seed): the six argument
    words on 0 and on 1 in all sixty-four combinations, then two cases on the sign
    edges, so a swapped or zeroed argument word differs."""
    small = [tuple(bits) for bits in itertools.product((0, 1), repeat=ARGC)]
    cases = [(list(args), 0x0B000000 + index, 0x0C000000 + index, 0x20000000 + index,
              0x60000000 + index, 0x40000000 + index, 0x10000000 + index,
              0x7FFE0000 + index, 0x50000000 + index * 16 + 3, index)
             for index, args in enumerate(small)]
    cases.append(([0, 1, 0x7FFFFFFF, 0x80000000, MASK, 2],
                  0x0D000000, 0x0E000000, 0x21000000,
                  0x61000000, 0x41000000, 0x11000000, 0xFFFFFFFF, 0x51000019, 0x40))
    cases.append(([MASK, 0, MASK, 1, 3, MASK],
                  0x0F000000, 0x12000000, 0x22000000,
                  0x62000000, 0x42000000, 0x13000000, 0x80000000, 0x52000021, 0x41))
    return cases


def random_case(rng):
    """Six random argument words, one of them 0 or 1 once out of five times so
    the small values keep showing up, and an answer that differs from them."""
    args = [rng.choice((0, 1)) if rng.randrange(5) == 0 else rng.getrandbits(32)
            for _ in range(ARGC)]
    return (args, rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0x7FFE1234, rng.getrandbits(32)]),
            0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def frame_image(seed, ebp_in, keep=True):
    """The stack under the entry ESP as the call should leave it: the pattern,
    with the entry EBP the frame pushes at its last word."""
    data = bytearray(pattern(FRAME, seed & 0x7F))
    if keep:
        data[OFF_EBP:OFF_EBP + 4] = dword(ebp_in)
    return bytes(data)


def stack_image(args, clobber=None, drop_return=False):
    """The words at and above the entry ESP as the call should leave it: the
    return word and the six argument words, which the callee pops and leaves as
    they came."""
    data = b"" if drop_return else dword(emu.RET_MAGIC)
    for index, value in enumerate(args):
        data += dword(0 if clobber == index else value)
    return data


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the answer is an input of the model, never a value read back from the hook."""
    (args, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in, answer,
     seed) = case
    called = mutation != "tail_jump_not_taken"
    events = []
    if called:
        first, second = args[0], args[1]
        if mutation == "argument_order_swapped":
            first, second = second, first
        elif mutation == "argument_is_zero":
            first = 0
        words = (first, second, args[2], args[3], args[4], args[5])
        if mutation == "argument_slot_off_by_four":
            words = (emu.RET_MAGIC, first, second, args[2], args[3], args[4])
        ebp = ENTRY_ESP - 4 if mutation == "ebp_is_frame_pointer" else ebp_in
        events.append(("tail", 0, emu.RET_MAGIC, *words,
                       eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp))
    eax = eax_in if not called else answer
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_first_argument":
        eax = args[0]
    ecx = args[0] if mutation == "ecx_is_first_argument" else ecx_in
    edx = 0 if mutation == "edx_is_zero" else edx_in
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    edi = 0 if mutation == "edi_is_zero" else edi_in
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_sixteen":
        esp -= 16
    return {
        "events": tuple(events),
        "frame": frame_image(seed, ebp_in, keep=mutation != "saved_ebp_word_missing"),
        "stack": stack_image(args, clobber=0 if mutation == "argument_word_clobbered" else None,
                             drop_return=mutation == "return_word_missing"),
        "scratch": scratch,
        "eax": eax,
        "ebx": ebx,
        "ecx": ecx,
        "edx": edx,
        "esi": 0x7A061C if mutation == "esi_not_kept" else esi_in,
        "edi": edi,
        "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
        "esp": esp,
    }


OBSERVABLES = ("events", "frame", "stack", "scratch", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("tail_jump_not_taken", "ebp_is_frame_pointer", "argument_order_swapped",
             "argument_is_zero", "argument_slot_off_by_four", "eax_is_zero",
             "eax_is_first_argument", "ebp_not_restored", "esi_not_kept",
             "ecx_is_first_argument", "edx_is_zero", "ebx_is_zero", "edi_is_zero",
             "esp_off_by_four", "esp_off_by_sixteen", "saved_ebp_word_missing",
             "return_word_missing", "argument_word_clobbered", "heap_written")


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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())