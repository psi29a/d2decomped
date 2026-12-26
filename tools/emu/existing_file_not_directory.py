# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00415940 of game.exe 1.14d, the sixteen-byte thunk that answers whether
a path is an existing file rather than a directory, against a model written
from its disassembly.

Run: cd tools/emu && .venv/bin/python existing_file_not_directory.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00415940

`FUN_00415940` (`0x415940..0x41594f`, 16 bytes, Disasm 0x415940..0x415970 on
2026-12-22):

    00415940  PUSH EAX                   ; 50
    00415941  CALL dword ptr [0x6cc1b0]  ; ff 15 b0 c1 6c 00
    00415947  SHR EAX,0x4                ; c1 e8 04
    0041594a  NOT EAX                    ; f7 d0
    0041594d  AND EAX,0x1                ; 83 e0 01
    0041594f  RET                        ; c3

`0x6cc1b0` is the import address table slot of kernel32!GetFileAttributesA
(the PE import directories name it; confirmed via pefile, and a fresh emu.Emu
of this exe hands that slot the stub at 0x7f000240), so the thunk pushes the
path in EAX, asks for its attributes and answers `~(attr >> 4) & 1`: one when
the attributes' bit 4 — FILE_ATTRIBUTE_DIRECTORY — is clear, zero otherwise. A
missing file returns INVALID_HANDLE_VALUE (0xFFFFFFFF), whose bit 4 is set, so
a path that does not exist also answers zero; storm-file.md already reads this
function as "GetFileAttributesA, not a directory" inside FUN_00415b00's row.
GetFileAttributesA is stdcall and pops its one word — emu's own stub returns
(0xFFFFFFFF, 1) the same way — which is why the thunk ends in a plain RET with
no stack adjustment.

XrefsTo (2026-12-22) lists four sites: three at 0x415b21, 0x415b62 and
0x415b7b in FUN_00415b00 (storm-file.md's row: "returns 1 if that is an
existing file", for the flag-2 and flag-1 paths; its callers are the archive
search FUN_00417f10 and FUN_0041bca0) and one at 0x41baea in
sfile_open_plain (FUN_0041ba60, names.tsv — Disasm 0x41bae0..0x41bb00 on
2026-12-22 shows it testing a stack path buffer through this thunk and branching
on the answer).

The observables of a case: the hook event at GetFileAttributesA — the `ESP`
offset from this function's entry `ESP`, which is -8 (the push plus the call's
own return word), the return word the call carries (0x415947) and the one
argument word ([ESP+4], the incoming EAX) — a heap buffer nothing may touch,
and the registers, `ESP` and `EIP` the function returns to. The fixed cases put
the attributes on 0, the directory bit alone, INVALID_HANDLE_VALUE and two more
values with distinct incoming registers; random cases add colliding values.

`--mutation-check` plants one defect at a time in the model: the call itself
(`attr_call_skipped`, `esp_at_target_off_by_four`, `ret_word_clobbered`,
`path_arg_is_zero`), the arithmetic on its answer (`bit_four_not_inverted`,
`shift_off_by_one`, `mask_dropped`, `answer_inverted`), what it returns
(`final_eax_is_always_one`), the registers it leaves (`ecx_not_kept`,
`ebx_is_zero`, `edx_is_zero`, `esi_not_kept`, `edi_is_zero`,
`ebp_is_zero_final`) and the stack and heap words (`entry_word_missing`,
`esp_off_by_four`, `heap_written`).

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

FUNC = 0x415940
NAME = "existing_file_not_directory"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("50ff15b0c16c00c1e804f7d083e001c3")
SLOT = 0x6CC1B0                  # the kernel32!GetFileAttributesA IAT entry
IAT_WORD = 0x7F000240            # emu's stub address for that import (measured)
RET_WORD = FUNC + 0x7            # the call's return word: the SHR at 0x415947
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes only the return word
ESP_AFTER_RET = ENTRY_ESP + 4      # GetFileAttributesA pops its word, RET pops the caller's
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with GetFileAttributesA's stub slot answering each case;
    the hook records the path word and pops it, as the import does."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        if machine.r32(SLOT) != IAT_WORD:
            raise SystemExit(f"the slot at {SLOT:#x} no longer holds GetFileAttributesA's stub")
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.answer = 0xFFFFFFFF          # the attributes word of the case
        self.events = ()
        # take over the import's stub slot: emu calls slots[addr] at every stub hit
        machine.slots[IAT_WORD] = ("hook_getfileattributesa", self.on_attributes)

    def on_attributes(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("attr", esp - ENTRY_ESP, machine.r32(esp),
                         machine.r32(esp + 4)),)
        return self.answer, 1             # stdcall: the import pops its path word

    def run(self, case):
        """Set the state, call the function with no stack arguments, and return
        what it did and left behind."""
        (attr_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in,
         seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = attr_in, ()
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
    """The attributes on the edges with distinct incoming registers, so the
    bit-4 test differs under at least one mutant."""
    cases = [
        (0x00000080, 0x21000004, 0x12000003, 0x61000005, 0x41000006, 0x0B000007,
         0x13000008, 0x50000009, 0),       # a plain file: bit 4 clear
        (0x00000010, 0x2200000A, 0x1400000B, 0x6200000C, 0x4200000D, 0x0C00000E,
         0xFFFFFFFF, 0x5100000F, 1),      # a directory: bit 4 set
        (MASK, 0x23000010, 0x15000011, 0x63000012, 0x43000013, 0x0D000014,
         0x80000000, 0x52000015, 2),      # INVALID_HANDLE_VALUE: missing path
        (0, 0x24000016, 0x16000017, 0x64000018, 0x44000019, 0x0E00001A,
         0x7FFE001B, 0x5300001C, 3),      # all attributes clear
        (0x00000F20, 0x2500001D, 0x1700001E, 0x6500001F, 0x45000020, 0x0F000021,
         0x7FFFFFFF, 0x54000022, 4),      # directory bit among others
    ]
    return cases


def random_case(rng):
    """A random attributes word and random incoming registers; once out of six
    times an edge value where the bit-4 test matters."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    attr = rng.getrandbits(32)
    if rng.randrange(6) == 0:
        attr = rng.choice((0, 0x10, MASK, 0x1F, 0x80000010))
    return (attr, reg(), reg(), reg(), reg(), reg(), reg(), reg(),
            rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the answer is ~(attributes >> 4) & 1, one for a path that exists and
    is not a directory."""
    (attr_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in, seed) = case
    events = []
    if mutation != "attr_call_skipped":
        esp_at_target = -8
        if mutation == "esp_at_target_off_by_four":
            esp_at_target = -4
        ret_word = RET_WORD
        if mutation == "ret_word_clobbered":
            ret_word = 0
        path = eax_in
        if mutation == "path_arg_is_zero":
            path = 0
        events.append(("attr", esp_at_target, ret_word, path))
    answer = (~(attr_in >> 4)) & 1
    if mutation == "bit_four_not_inverted":
        answer = (attr_in >> 4) & 1
    elif mutation == "shift_off_by_one":
        answer = (attr_in >> 5) & 1
    elif mutation == "mask_dropped":
        answer = ~attr_in & 1
    elif mutation == "answer_inverted":
        answer = answer ^ 1
    elif mutation == "final_eax_is_always_one":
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
    if mutation == "esp_off_by_four":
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

MUTATIONS = ("attr_call_skipped", "esp_at_target_off_by_four",
             "ret_word_clobbered", "path_arg_is_zero", "bit_four_not_inverted",
             "shift_off_by_one", "mask_dropped", "answer_inverted",
             "final_eax_is_always_one", "ecx_not_kept", "ebx_is_zero",
             "edx_is_zero", "esi_not_kept", "edi_is_zero", "ebp_is_zero_final",
             "entry_word_missing", "esp_off_by_four", "heap_written")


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