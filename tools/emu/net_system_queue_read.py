# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0052a8b0 of game.exe 1.14d, the nineteen-byte thunk that reads the system
net queue through FUN_0052b820 with a fixed lock and queue head in registers,
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python net_system_queue_read.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0052a8b0

`FUN_0052a8b0` (`0x52a8b0..0x52a8c3`, 19 bytes, Disasm 0x52a8b0..0x52a8e0 on
2026-12-22):

    0052a8b0  PUSH EBP                       ; 55
    0052a8b1  MOV EBP,ESP                    ; 8b ec
    0052a8b3  MOV EDX,0x882cdc               ; ba dc 2c 88 00
    0052a8b8  MOV ECX,0x882ce8               ; b9 e8 2c 88 00
    0052a8bd  POP EBP                        ; 5d
    0052a8be  JMP 0x0052b820                 ; e9 5d 0f 00 00

then `cc` padding up to 0x52a8d0. net-join.md:109 reads "FUN_0052a8b0 reads the
system queue and FUN_0052a890 the game queue. Both go through FUN_0052b820":
the sibling thunk at 0x52a890 (Disasm on 2026-12-22, the same five instructions)
takes EDX = DAT_0x882ce4, the game queue; this one takes DAT_0x882cdc, which
net-join.md:105 names as the system queue that ids of 0xAF and above go to, and
ECX = DAT_0x882ce8, the critical section net-join.md:42 lists. The tail jump
carries the caller's return word and any stack words with it; each RET in
FUN_0052b820 (Disasm 0x52b820..0x52bd90 on 2026-12-22) reads `RET 0x4`, so the
reader pops one stack word itself — net_drain (names.tsv) passes a 0x200
capacity word and an output buffer at its call of 0x44c6fd. The thunk restores
the incoming EBP with POP and touches nothing else.

XrefsTo (2026-12-22) lists four sites: 0x431ca5 in FUN_00431c90 and 0x44bb41 in
FUN_0044bad0, neither named in names.tsv so described by address, then 0x44c6fd
in net_drain (names.tsv — "Reads packets until none (FUN_0052a8b0, 0x200 bytes,
then FUN_0045c850)") and 0x44bd4d in net_watchdog_check (names.tsv).

The observables of a case: the hook event at FUN_0052b820 — the `ESP` offset
from this function's entry `ESP`, which is 0 (the thunk leaves it where the call
put it), that return word, EDX and ECX at the jump, and the stack word above
them — EAX on the way out (the case's answer from the hooked reader), the other
registers with EDX and ECX held at the two constants, a heap buffer nothing may
touch, the caller's return word at the entry `ESP`, and `ESP` and `EIP`.

The fixed cases give each stack word apart from zero and answers apart from the
incoming EAX, so the answer defect differs under at least one case; random cases
add colliding values. The incoming ECX and EDX differ from the constants in
every fixed case, so the two MOVs show in both the event and the registers.

`--mutation-check` plants one defect at a time in the model: the jump
(`target_not_called`, `esp_off_by_four_at_target`, `ret_word_clobbered`), the
two constants (`system_queue_wrong`, `lock_word_wrong`), the stack word
(`arg_word_is_zero`), the answer (`final_eax_is_zero`, `answer_is_incoming_eax`)
and what it leaves (`ebx_is_zero`, `esi_not_kept`, `edi_is_zero`,
`ebp_is_zero_final`, `entry_word_missing`, `esp_off_by_four_after`,
`heap_written`).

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

FUNC = 0x52A8B0
NAME = "net_system_queue_read"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558becbadc2c8800b9e82c88005de95d0f0000")
TARGET = 0x52B820                # the queue reader; pops one stack word
SYSTEM_QUEUE = 0x882CDC          # DAT_0x882cdc, net-join.md:105
GAME_QUEUE = 0x882CE4            # DAT_0x882ce4, the sibling thunk's head
LOCK = 0x882CE8                  # DAT_0x882ce8, net-join.md:42's critical section
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8            # return word there, the stack word above it
ESP_AFTER_RET = ENTRY_ESP + 8      # the reader's RET 4 pops the caller's word
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with FUN_0052b820 hooked; each case re-rolls the stack word
    and the answer, calls the thunk with one stack argument and refills the
    sentinel."""

    def __init__(self, exe, mutation=None):
        self.machine = machine = emu.Emu(exe)
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(TARGET, self.on_target, 1)    # the reader pops its stack word
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_target(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("read", esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_ECX),
                         machine.r32(esp + 4)),)
        return self.answer

    def run(self, case):
        """Set the state, call the thunk with one stack argument, and return
        what it did and left behind."""
        (arg_in, answer_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in,
         ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = answer_in, ()
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, arg_in, ecx=ecx_in, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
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
    """Stack words apart from zero and answers apart from the incoming EAX,
    with ECX and EDX inputs away from the two constants, so each defect differs
    under at least one case."""
    cases = [
        (0x12345678, 0x9ABCDEF0, 0x11000002, 0x12000003, 0x61000004,
         0x41000005, 0x0B000006, 0x13000007, 0x21000008, 0),
        (0x00000000, 0x1A0000FF, 0x0C00000A, 0x2200000B, 0x6200000C,
         0x4200000D, 0x1400000E, 0xFFFFFFFF, 0x5100000F, 1),
        (0x7FFFFFFF, 0x00000001, 0x15000010, 0x23000011, 0x882CE8,
         0x43000013, 0x16000014, 0x80000000, 0x52000015, 2),   # ECX input at the lock
    ]
    return cases


def random_case(rng):
    """A random stack word, answer and incoming registers; once out of six times
    a small value where it matters."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    return (rng.getrandbits(32), 0x40000000 + rng.getrandbits(24), reg(),
            reg(), reg(), reg(), reg(), reg(), reg(), rng.getrandbits(8))


def model(case, mutation=None):
    """What the thunk should do, from the disassembly and the case inputs only:
    jump to the reader with the two constants and one stack word."""
    (arg_in, answer_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in,
     ebp_in, seed) = case
    events = []
    if mutation != "target_not_called":
        esp_at_target = 0
        if mutation == "esp_off_by_four_at_target":
            esp_at_target = -4
        ret_word = emu.RET_MAGIC
        if mutation == "ret_word_clobbered":
            ret_word = 0
        queue, lock = SYSTEM_QUEUE, LOCK
        if mutation == "system_queue_wrong":
            queue = GAME_QUEUE
        elif mutation == "lock_word_wrong":
            lock = 0x882CD8
        arg = arg_in
        if mutation == "arg_word_is_zero":
            arg = 0
        events.append(("read", esp_at_target, ret_word, queue, lock, arg))
    eax = answer_in
    if not events:
        eax = eax_in
    elif mutation == "final_eax_is_zero":
        eax = 0
    elif mutation == "answer_is_incoming_eax":
        eax = eax_in
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    ecx = LOCK                      # the MOVs ran whether or not the jump did
    edx = SYSTEM_QUEUE
    esi = 0x7A061C if mutation == "esi_not_kept" else esi_in
    edi = 0 if mutation == "edi_is_zero" else edi_in
    ebp = 0 if mutation == "ebp_is_zero_final" else ebp_in
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    stack = dword(emu.RET_MAGIC)
    if mutation == "entry_word_missing":
        stack = b""
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four_after":
        esp -= 4
    return {
        "events": tuple(events),
        "scratch": scratch,
        "stack": stack,
        "eax": eax,
        "ebx": ebx,
        "ecx": ecx,
        "edx": edx,
        "esi": esi,
        "edi": edi,
        "ebp": ebp,
        "esp": esp,
    }


OBSERVABLES = ("events", "scratch", "stack", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("target_not_called", "esp_off_by_four_at_target",
             "ret_word_clobbered", "system_queue_wrong", "lock_word_wrong",
             "arg_word_is_zero", "final_eax_is_zero", "answer_is_incoming_eax",
             "ebx_is_zero", "esi_not_kept", "edi_is_zero", "ebp_is_zero_final",
             "entry_word_missing", "esp_off_by_four_after", "heap_written")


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