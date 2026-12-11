# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0061b540 of game.exe 1.14d, a seven-byte tail jump, against a model written
from its disassembly.

Run: cd tools/emu && .venv/bin/python call_61b4f0_b.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0061b540

`FUN_0061b540` (`0x61b540..0x61b546`, 7 bytes, `DumpBytes 0x61b540 0x61b547 0x7`,
2026-12-09):

    0061b540  MOV EAX,ECX                    ; 8b c1
    0061b542  JMP 0x0061b4f0                 ; e9 a9 ff ff ff

The seven bytes carry no frame of their own: there is no `PUSH`, so `ESP` reaches
`0x61b4f0` where this function took it, the caller's return address at `[ESP]`,
and the seven registers as they came in except `EAX`, which the `MOV` set to the
incoming `ECX`. The 0x20 bytes under the entry `ESP` are the only place a frame
would show, and they stay as the caller left them. `0x61b4f0` reads
`[EAX+0x44]`, walks the four words at `[EAX+0xc]` and ends on a bare `RET` at
`0x61b52c`, so it takes no stack word and the hook pops none. `0x61b530` is the
same seven bytes and names.tsv already carries it as `call_61b4f0`; this row is
the second copy.

XrefsTo (2026-12-09) lists a computed call from `d2d_room_tile_ref_dec` at
`0x61b6da` and the data reference at `0x744398`, the hook table slot
`room_tile_ref_dec` names.

The observables of a case: the hook event (the `ESP` the jump left, the return
address it carried and `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP` as they
stand there), the 0x20-byte stack region under the entry `ESP`, the 4 bytes at and
above it (`RET_MAGIC`, which the callee pops but does not change), a heap buffer
nothing may touch, the seven registers, the `ESP` the bare `RET` leaves and
`EIP == emu.RET_MAGIC`. The fixed cases put the object in `ECX` on 0, on 1, on
both sign edges and on the target address, so a missing `MOV EAX,ECX`, a frame
that a callee answered something else, and a word written under the entry `ESP`,
all differ.

`--mutation-check` plants one defect at a time in the model: the jump
(`tail_jump_not_taken`), the `MOV` (`eax_is_incoming`, `eax_is_zero`,
`eax_is_target`), the registers and `ESP` (`ebp_not_restored`, `esi_not_kept`,
`ecx_is_zero`, `edx_is_zero`, `ebx_is_zero`, `edi_is_zero`, `esp_off_by_four`,
`esp_off_by_eight`), the stack words (`below_caller_written`,
`return_word_missing`) and the heap sentinel (`heap_written`).

`d2d` has no counterpart of this thunk (not compared).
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

FUNC = 0x61B540
NAME = "call_61b4f0_b"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("8bc1e9a9ffffff")
TARGET = 0x61B4F0                # the slot walker, bare RET at 0x61b52c
TARGET_STACK = 0
ARGC = 0
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the argument
ESP_AFTER_RET = SP_INIT               # the callee's RET 0x4 over the return word and its word
BELOW, FRAME = 0x20, 0x20             # the watched stack region under the entry ESP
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
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """(eax, ebx, ecx, edx, esi, edi, ebp, answer, seed): set the state, call
        the function, and return what it did and left behind."""
        (eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in,
         answer, seed) = case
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
    """(eax, ebx, ecx, edx, esi, edi, ebp, answer, seed): the object in ECX on 0,
    on 1, on both sign edges and on the target address, so a missing MOV EAX,ECX
    differs."""
    objects = [0, 1, MASK, 0x80000000, 0x7FFFFFFF, TARGET]
    return [(0x0B000000 + index, 0x0C000000 + index, object,
             0x60000000 + index, 0x40000000 + index, 0x10000000 + index,
             0x7FFE0000 + index, 0x50000000 + index * 16 + 3, index)
            for index, object in enumerate(objects)]


def random_case(rng):
    """A random register set and an answer that differs from it."""
    return (rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0x7FFE1234, rng.getrandbits(32)]),
            0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def frame_image(seed, mutation=None):
    """The stack under the entry ESP as the call should leave it: the seven bytes
    push nothing, so the pattern the caller left is still there."""
    data = bytearray(pattern(FRAME, seed & 0x7F))
    if mutation == "below_caller_written":
        data[0:4] = dword(MASK)
    return bytes(data)


def stack_image(args, clobber=None, drop_return=False):
    """The words at and above the entry ESP as the call should leave it: the
    return address the caller pushed and the argument word, which the callee pops
    and leaves as it came."""
    data = b"" if drop_return else dword(emu.RET_MAGIC)
    for index, value in enumerate(args):
        data += dword(0 if clobber == index else value)
    return data


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the answer is an input of the model, never a value read back from the hook."""
    (eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in, answer,
     seed) = case
    called = mutation != "tail_jump_not_taken"
    events = []
    if called:
        at_hook = eax_in if mutation == "eax_is_incoming" else ecx_in
        events.append(("tail", 0, emu.RET_MAGIC, at_hook, ebx_in,
                       ecx_in, edx_in, esi_in, edi_in, ebp_in))
    eax = eax_in if not called else answer
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_target":
        eax = TARGET
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8
    return {
        "events": tuple(events),
        "frame": frame_image(seed, mutation),
        "stack": b"" if mutation == "return_word_missing" else stack_image([]),
        "scratch": scratch,
        "eax": eax,
        "ebx": 0 if mutation == "ebx_is_zero" else ebx_in,
        "ecx": 0 if mutation == "ecx_is_zero" else ecx_in,
        "edx": 0 if mutation == "edx_is_zero" else edx_in,
        "esi": 0 if mutation == "esi_not_kept" else esi_in,
        "edi": 0 if mutation == "edi_is_zero" else edi_in,
        "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
        "esp": esp,
    }


OBSERVABLES = ("events", "frame", "stack", "scratch", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("tail_jump_not_taken", "eax_is_incoming", "eax_is_zero",
             "eax_is_target", "ebp_not_restored", "esi_not_kept", "ecx_is_zero",
             "edx_is_zero", "ebx_is_zero", "edi_is_zero", "esp_off_by_four",
             "esp_off_by_eight", "below_caller_written", "return_word_missing",
             "heap_written")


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


if __name__ == "__main__":
    main()