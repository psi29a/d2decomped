# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004013a0 of game.exe 1.14d, the seventeen-byte IsDebuggerPresent
normaliser, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python is_debugger_present.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004013a0

`FUN_004013a0` (`0x4013a0..0x4013b1`, 17 bytes, Disasm 0x4013a0..0x4013d0 on
2026-12-22):

    004013a0  CALL dword ptr [0x6cc284]   ; ff 15 84 c2 6c 00  IsDebuggerPresent
    004013a6  SUB EAX,0x1                 ; 83 e8 01
    004013a9  NEG EAX                     ; f7 d8
    004013ab  SBB EAX,EAX                 ; 1b c0
    004013ad  ADD EAX,0x1                 ; 83 c0 01
    004013b0  RET                         ; c3

then fifteen `cc` bytes at 0x4013b1..0x4013bf before 0x4013c0. The slot at `0x6cc284` is the import address
table entry of kernel32!IsDebuggerPresent (the PE import directories name it,
confirmed via pefile; a fresh emu.Emu of this exe hands that slot the stub at
0x7f000590, measured on 2026-12-22, and no default answer — emu has no
w_IsDebuggerPresent). The arithmetic normalises the BOOL: SUB/NEG/SBB/ADD sets
EAX to one when the import answers exactly 1 and zero for any other word, so
the function answers whether a debugger is present as a strict 0/1.

win32.tsv already names this function IsDebuggerPresent, and two rows read it:
runtime-support.md:178 ("FUN_004013a0 (IsDebuggerPresent() == 1, win32.tsv)
skips") and error_class_report's names.tsv row ("IsDebuggerPresent
(FUN_004013a0) skips the report"). XrefsTo (2026-12-22) lists one site:
0x408997 in error_class_report (FUN_00408900, names.tsv), which Disasm at
0x408980..0x4089a0 on 2026-12-22 shows testing the answer with TEST AL,AL /
JNZ into the skip at 0x408a05.

The observables of a case: the hook event at IsDebuggerPresent — the `ESP`
offset from this function's entry `ESP`, which is -4 (the call's own return
word), and that return word (0x4013a6) — the import's answer, a heap buffer
nothing may touch, the caller's return word at the entry `ESP`, and the
registers plus `ESP` and `EIP` on the way out. The import has the last word in
EAX either way, so the function answers its normalisation.

The fixed cases put the answer on 1, 0 and three other words with distinct
incoming registers; random cases add colliding values and edge words.

`--mutation-check` plants one defect at a time in the model: the call
(`import_skipped`, `esp_off_by_four`, `ret_word_clobbered`), the normalisation
(`answer_is_raw`, `equality_against_zero`, `final_eax_is_one`) and the
registers, stack and heap words it leaves (`ecx_not_kept`, `ebx_is_zero`,
`edx_is_zero`, `esi_not_kept`, `edi_is_zero`, `ebp_is_zero_final`,
`entry_word_missing`, `esp_off_by_four_after`, `heap_written`).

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

FUNC = 0x4013A0
NAME = "is_debugger_present"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("ff1584c26c0083e801f7d81bc083c001c3")
SLOT = 0x6CC284                  # the kernel32!IsDebuggerPresent IAT entry
IAT_WORD = 0x7F000590            # emu's stub address for that import (measured)
RET_WORD = FUNC + 0x6            # the call's return word: the SUB at 0x4013a6
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes only the return word
ESP_AFTER_RET = ENTRY_ESP + 4      # IsDebuggerPresent pops nothing, RET pops the caller's
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with IsDebuggerPresent's stub slot answering each case."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        if machine.r32(SLOT) != IAT_WORD:
            raise SystemExit(f"the slot at {SLOT:#x} no longer holds IsDebuggerPresent's stub")
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.answer = 0
        self.events = ()
        # take over the import's stub slot: emu calls slots[addr] at every stub hit
        machine.slots[IAT_WORD] = ("hook_isdebuggerpresent", self.on_import)

    def on_import(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("import", esp - ENTRY_ESP, machine.r32(esp)),)
        return self.answer, 0             # no parameter: it pops nothing

    def run(self, case):
        """Set the state, call the function with no stack arguments, and return
        what it did and left behind."""
        (ret_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = ret_in, ()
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
    """The import's answer on 1, 0 and three other words with distinct incoming
    registers, so the normalisation differs under at least one mutant."""
    cases = [
        (1, 0x11000002, 0x12000003, 0x61000004, 0x41000005, 0x0B000006,
         0x13000007, 0x21000008, 0),            # the debugger-present answer
        (0, 0x0C000009, 0x2200000A, 0x6200000B, 0x4200000C, 0x1400000D,
         0xFFFFFFFF, 0x5100000E, 1),            # the absent answer
        (2, 0x1500000F, 0x23000010, 0x63000011, 0x43000012, 0x16000013,
         0x80000000, 0x52000014, 2),            # another nonzero word
        (MASK, 0x0D000015, 0x24000016, 0x64000017, 0x44000018, 0x17000019,
         0x7FFE001A, 0x5300001B, 3),            # the unsigned max
        (0x7FFFFFFF, 0x2500001C, 0x6500001D, 0x4500001E, 0x2600001F, 0x0E000020,
         0x54000021, 0x55000022, 4),            # the sign edge
    ]
    return cases


def random_case(rng):
    """A random import answer and random incoming registers; once out of six
    times an edge word where the normalisation matters."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    ret = rng.getrandbits(32)
    if rng.randrange(6) == 0:
        ret = rng.choice((0, 1, 2, MASK))
    return (ret, reg(), reg(), reg(), reg(), reg(), reg(), reg(),
            rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: one when the import answers exactly 1, zero otherwise."""
    (ret_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in, seed) = case
    events = []
    if mutation != "import_skipped":
        esp_at_import = -4
        if mutation == "esp_off_by_four":
            esp_at_import = 0
        ret_word = RET_WORD
        if mutation == "ret_word_clobbered":
            ret_word = 0
        events.append(("import", esp_at_import, ret_word))
    answer = int(ret_in == 1)
    if mutation == "answer_is_raw":
        answer = ret_in
    elif mutation == "equality_against_zero":
        answer = int(ret_in == 0)
    elif mutation == "final_eax_is_one":
        answer = 1
    if not events:
        answer = eax_in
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
        "eax": answer,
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

MUTATIONS = ("import_skipped", "esp_off_by_four", "ret_word_clobbered",
             "answer_is_raw", "equality_against_zero", "final_eax_is_one",
             "ecx_not_kept", "ebx_is_zero", "edx_is_zero", "esi_not_kept",
             "edi_is_zero", "ebp_is_zero_final", "entry_word_missing",
             "esp_off_by_four_after", "heap_written")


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