# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041d1e0 of game.exe 1.14d, the eighteen-byte Storm handle check wrapper
that forwards its tag to FUN_0041d010 with a second word of zero and passes the
callee's EAX through, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python storm_handle_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041d1e0

`FUN_0041d1e0` (`0x41d1e0..0x41d1f1`, 18 bytes, Disasm 0x41d1e0..0x41d210 on
2026-12-22):

    0041d1e0  PUSH EBP                       ; 55
    0041d1e1  MOV EBP,ESP                    ; 8b ec
    0041d1e3  MOV EAX,dword ptr [EBP + 0x8]  ; 8b 45 08   the tag argument
    0041d1e6  PUSH 0x0                       ; 6a 00
    0041d1e8  PUSH EAX                       ; 50
    0041d1e9  CALL 0x0041d010                ; e8 22 fe ff ff
    0041d1ee  POP EBP                        ; 5d
    0041d1ef  RET 0x4                        ; c2 04 00

then `cc` padding up to 0x41d200. The callee FUN_0041d010 pops its two word
arguments itself — the wrapper has no cleanup after the call, and source-frontier.md:53
describes it as the function that reports a "handle never released" error through
the tag, only with the Internal/Debug Memory option. The wrapper passes the
callee's EAX through untouched (no test of it), restores the incoming EBP with
POP and RET 4 pops its own tag word, so the caller cleans one word and the
function leaves the answer in EAX.

The two tags XrefsTo shows at the call sites (read through pefile on
2026-12-22): slog_destroy pushes 0x6cff44 ("HSLOG"), and FUN_00412240 pushes
0x6cecfc ("HSHEAP").

XrefsTo (2026-12-22) lists two sites: 0x420251 in slog_destroy (FUN_00420220,
names.tsv — the source-frontier.md:53 row reads "reported to Storm's handle
check `FUN_0041d1e0("HSLOG")` (`0x42024c`; through `FUN_0041d010` a "handle
never released" error, only with the `Internal`/`Debug Memory` option)") and
0x4122aa in FUN_00412240, which has no names.tsv row.

The observables of a case: the hook event at FUN_0041d010 — the `ESP` offset
from this function's entry `ESP`, which is -16 (the two pushes plus the call's
own return word), that return word (0x41d1ee) and the two argument words (the
tag, then zero) — EAX on the way out (the case's answer passed through), the
other six incoming registers and the restored EBP, a heap buffer nothing may
touch, the caller's return word at the entry `ESP`, and `ESP` and `EIP`.

The fixed cases give each tag with an answer that differs from the incoming
EAX and from zero, so the pass-through differs under at least one mutant;
random cases add colliding values.

`--mutation-check` plants one defect at a time in the model: the call
(`target_not_called`, `esp_off_by_four_at_target`, `ret_word_clobbered`,
`argument_order_swapped`, `second_arg_is_one`), the answer (`final_eax_is_zero`)
and the registers it leaves (`ebx_is_zero`, `ecx_not_kept`, `edx_is_zero`,
`esi_not_kept`, `edi_is_zero`, `ebp_is_zero_final`) plus the stack and heap
words (`entry_word_missing`, `esp_off_by_four_after`, `heap_written`).

`d2d` has no counterpart of this wrapper (not compared).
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

FUNC = 0x41D1E0
NAME = "storm_handle_check"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec8b45086a0050e822feffff5dc20400")
TARGET = 0x41D010                # the handle check; pops its two word args
ENTRY_ESP_OFF = 8                # emu.call writes the arg, then only the return word
RET_WORD = FUNC + 0xE            # the call's return word: the POP EBP at 0x41d1ee
HSLOG = 0x6CFF44                 # slog_destroy's tag
HSHEAP = 0x6CECFC                # FUN_00412240's tag
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - ENTRY_ESP_OFF   # return word there, the tag above it
ESP_AFTER_RET = ENTRY_ESP + 8      # RET 4 pops the caller's word and adds its four
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with FUN_0041d010 hooked; each case re-rolls the tag and
    the answer, calls the wrapper with one stack word and refills the sentinel."""

    def __init__(self, exe, mutation=None):
        self.machine = machine = emu.Emu(exe)
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(TARGET, self.on_target, 2)    # the check pops its two word args
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_target(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("check", esp - ENTRY_ESP, machine.r32(esp),
                         machine.r32(esp + 4), machine.r32(esp + 8)),)
        return self.answer

    def run(self, case):
        """Set the state, call the wrapper with one stack argument, and return
        what it did and left behind."""
        (tag_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in,
         answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = answer, ()
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, tag_in, ecx=ecx_in, edx=edx_in,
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
    """Both tags, each with an answer apart from the incoming EAX and from
    zero, so the pass-through differs under at least one mutant."""
    cases = [
        (HSLOG, 0x11000002, 0x12000003, 0x61000004, 0x41000005, 0x0B000006,
         0x13000007, 0x21000008, 0x0AB1DEAD, 0),   # the slog_destroy tag
        (HSHEAP, 0x0C00000A, 0x2200000B, 0x6200000C, 0x4200000D, 0x1400000E,
         0xFFFFFFFF, 0x5100000F, 0x1A0000FF, 1),  # the FUN_00412240 tag
        (0x7A061C, 0x15000010, 0x23000011, 0x63000012, 0x43000013, 0x16000014,
         0x80000000, 0x52000015, 0x00000001, 2),  # another tag, a one answer
    ]
    return cases


def random_case(rng):
    """A random tag and random incoming registers; once out of six times a
    small value where it matters, and an answer that differs."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    return (rng.getrandbits(32), reg(), reg(), reg(), reg(), reg(), reg(),
            reg(), 0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def model(case, mutation=None):
    """What the wrapper should do, from the disassembly and the case inputs
    only: forward the tag with a zero second word, pass the answer through."""
    (tag_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in,
     answer, seed) = case
    events = []
    if mutation != "target_not_called":
        esp_at_target = -16
        if mutation == "esp_off_by_four_at_target":
            esp_at_target = -12
        ret_word = RET_WORD
        if mutation == "ret_word_clobbered":
            ret_word = 0
        words = (tag_in, 0)
        if mutation == "argument_order_swapped":
            words = (0, tag_in)
        elif mutation == "second_arg_is_one":
            words = (tag_in, 1)
        events.append(("check", esp_at_target, ret_word, *words))
    eax = answer
    if not events:
        eax = eax_in
    elif mutation == "final_eax_is_zero":
        eax = 0
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    ecx = 0 if mutation == "ecx_not_kept" else ecx_in
    edx = 0 if mutation == "edx_is_zero" else edx_in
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
             "ret_word_clobbered", "argument_order_swapped", "second_arg_is_one",
             "final_eax_is_zero", "ebx_is_zero", "ecx_not_kept", "edx_is_zero",
             "esi_not_kept", "edi_is_zero", "ebp_is_zero_final",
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