# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005173df of game.exe 1.14d, the sixteen-byte abort idiom
TerminateProcess(GetCurrentProcess(), -1), against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python abort_terminate_process.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005173df

`FUN_005173df` (`0x5173df..0x5173ee`, 16 bytes, Disasm 0x5173df..0x517400 on
2026-12-22):

    005173df  PUSH -0x1                   ; 6a ff
    005173e1  CALL dword ptr [0x6cc13c]   ; ff 15 3c c1 6c 00  GetCurrentProcess
    005173e7  PUSH EAX                    ; 50
    005173e8  CALL dword ptr [0x6cc274]   ; ff 15 74 c2 6c 00  TerminateProcess
    005173ee  RET                         ; c3

The two slots are import address table entries (the PE import directories name
them, confirmed via pefile; a fresh emu.Emu of this exe hands 0x6cc13c the stub
at 0x7f000070 for kernel32!GetCurrentProcess and 0x6cc274 the stub at
0x7f000550 for kernel32!TerminateProcess, measured on 2026-12-22): the thunk
pushes -1 as the word TerminateProcess's second parameter will read (GetCurrentProcess
takes no parameter and leaves it under the pushed handle), takes the pseudo
handle in EAX, pushes it and calls TerminateProcess(handle, -1). Both are
stdcall and pop their own words — two for TerminateProcess, none for
GetCurrentProcess — which is why the trailing RET lands on the caller's return
word with nothing left to clean. TerminateProcess does not normally return; the
model takes its answer as an input like the other hooks'.

XrefsTo (2026-12-22) lists three sites: 0x5178d6 in cookie_wrapper_5173df
(names.tsv — the cookie mismatch path calls this and then answers 1), 0x517403
in FUN_005173ef (a MessageBoxA wrapper over a stack string, no names.tsv row)
and 0x517488 in FUN_00517423 (no names.tsv row). Disassembled on 2026-12-22,
FUN_00517423 is an exception filter: it runs an optional callback at
[0x881834], formats a message with wsprintfA under the tag at 0x6debe8, shows
it with MessageBoxA over the caption pointer at [0x6cc848] and calls this abort
when the box answers 3 (IDABORT); any other answer returns whether the box
answered 4 (IDRETRY).

The observables of a case: the two hook events — the entry-`ESP` offsets at
each import (-8 for GetCurrentProcess, its call's return word under the pushed
-1; -12 for TerminateProcess, with the handle it receives and the exit-code word
it reads, -1), each import's carried return word (0x5173e7 and 0x5173ee) — a
heap buffer nothing may touch, the caller's return word at the entry `ESP`, and
the registers plus `ESP` and `EIP` on the way out. TerminateProcess has the
last word in EAX, so the function answers the case's answer.

The fixed cases put the handle on 0, the unsigned max, two heap-range values and
one more with distinct incoming registers; random cases add colliding values.

`--mutation-check` plants one defect at a time in the model: the calls
(`first_call_skipped`, `second_call_skipped`, `esp_off_by_four_at_first`,
`esp_off_by_four_at_second`, `ret_word_clobbered_at_first`,
`ret_word_clobbered_at_second`), their words (`pushed_word_is_zero`,
`handle_lost`, `exit_word_is_zero`), what it returns (`final_eax_is_one`) and
the registers and stack words it leaves (`ecx_not_kept`, `ebx_is_zero`,
`edx_is_zero`, `esi_not_kept`, `edi_is_zero`, `ebp_is_zero_final`,
`entry_word_missing`, `esp_off_by_four_after`, `heap_written`).

`d2d` has no counterpart of this idiom (not compared).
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

FUNC = 0x5173DF
NAME = "abort_terminate_process"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("6affff153cc16c0050ff1574c26c00c3")
GCP_SLOT = 0x6CC13C              # the kernel32!GetCurrentProcess IAT entry
TP_SLOT = 0x6CC274               # the kernel32!TerminateProcess IAT entry
GCP_STUB = 0x7F000070            # emu's stub address for it (measured)
TP_STUB = 0x7F000550             # emu's stub address for it (measured)
RET_WORD_FIRST = FUNC + 0x8      # the first call's return word: the PUSH EAX
RET_WORD_SECOND = FUNC + 0xF     # the second call's return word: the RET
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes only the return word
ESP_AFTER_RET = ENTRY_ESP + 4      # both imports pop their words, RET pops the caller's
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with both imports' stub slots answering each case; the
    first hands out the case's handle, the second answers and pops two words."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        if machine.r32(GCP_SLOT) != GCP_STUB or machine.r32(TP_SLOT) != TP_STUB:
            raise SystemExit("the import slots no longer hold the stub addresses this oracle measured")
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.handle = 0
        self.answer = 0
        self.events = ()
        # take over both import stub slots: emu calls slots[addr] at every hit
        machine.slots[GCP_STUB] = ("hook_getcurrentprocess", self.on_current_process)
        machine.slots[TP_STUB] = ("hook_terminateprocess", self.on_terminate_process)

    def on_current_process(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("getcurrentprocess", esp - ENTRY_ESP, machine.r32(esp),
                         machine.r32(esp + 4)),)
        return self.handle, 0            # no parameter: it pops nothing

    def on_terminate_process(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("terminateprocess", esp - ENTRY_ESP, machine.r32(esp),
                         machine.r32(esp + 4), machine.r32(esp + 8)),)
        return self.answer, 2            # stdcall: it pops handle and exit code

    def run(self, case):
        """Set the state, call the function with no stack arguments, and return
        what it did and left behind."""
        (handle_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in,
         answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.handle, self.answer, self.events = handle_in, answer, ()
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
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
    """The handle on the edges with distinct incoming registers, so a lost or
    wrong handle differs under at least one mutant."""
    cases = [
        (0x0000FFFF, 0x11000002, 0x12000003, 0x61000004, 0x41000005, 0x0B000006,
         0x13000007, 0x21000008, 0x50000009, 0),
        (MASK, 0x1400000A, 0x2200000B, 0x6200000C, 0x4200000D, 0x0C00000E,
         0x1500000F, 0xFFFFFFFF, 0x51000010, 1),
        (0, 0x16000011, 0x23000012, 0x63000013, 0x43000014, 0x0D000015,
         0x17000016, 0x80000000, 0x52000017, 2),      # null handle
        (0x20000000, 0x18000018, 0x24000019, 0x6400001A, 0x4400001B, 0x0E00001C,
         0x1900001D, 0x7FFE001E, 0x5300001F, 3),      # heap-range handle
        (0x7FFFFFFF, 0x1A000020, 0x25000021, 0x65000022, 0x45000023, 0x0F000024,
         0x1B000025, 0x54000026, 0x55000027, 4),      # sign edge handle
    ]
    return cases


def random_case(rng):
    """A random handle and random incoming registers; once out of six times an
    edge value where it matters, and an answer that differs."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    handle = rng.getrandbits(32)
    if rng.randrange(6) == 0:
        handle = rng.choice((0, 1, MASK, 0x7FFFFFFF))
    return (handle, reg(), reg(), reg(), reg(), reg(), reg(), reg(),
            0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the handle flows to TerminateProcess as its first parameter and -1 as
    its second; TerminateProcess has the last word in EAX."""
    (handle_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in,
     answer, seed) = case
    events = []
    if mutation != "first_call_skipped":
        esp_at_first = -8
        if mutation == "esp_off_by_four_at_first":
            esp_at_first = -4
        ret_word = RET_WORD_FIRST
        if mutation == "ret_word_clobbered_at_first":
            ret_word = 0
        pushed = MASK
        if mutation == "pushed_word_is_zero":
            pushed = 0
        events.append(("getcurrentprocess", esp_at_first, ret_word, pushed))
    if mutation not in ("first_call_skipped", "second_call_skipped"):
        handle = handle_in
        if mutation == "handle_lost":
            handle = 0
        esp_at_second = -12
        if mutation == "esp_off_by_four_at_second":
            esp_at_second = -8
        ret_word = RET_WORD_SECOND
        if mutation == "ret_word_clobbered_at_second":
            ret_word = 0
        exit_word = MASK
        if mutation == "exit_word_is_zero":
            exit_word = 0
        events.append(("terminateprocess", esp_at_second, ret_word, handle,
                       exit_word))
    eax = answer
    if not events:
        eax = eax_in
    elif mutation == "final_eax_is_one":
        eax = 1
    ecx = ecx_in
    if mutation == "ecx_not_kept":
        ecx = 0
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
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

MUTATIONS = ("first_call_skipped", "second_call_skipped",
             "esp_off_by_four_at_first", "esp_off_by_four_at_second",
             "ret_word_clobbered_at_first", "ret_word_clobbered_at_second",
             "pushed_word_is_zero", "handle_lost", "exit_word_is_zero",
             "final_eax_is_one", "ecx_not_kept", "ebx_is_zero", "edx_is_zero",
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