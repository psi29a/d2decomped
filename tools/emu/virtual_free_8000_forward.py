# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005179a4 of game.exe 1.14d, the fifteen-byte thunk that releases a block
through kernel32!VirtualFree, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python virtual_free_8000_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005179a4

`FUN_005179a4` (`0x5179a4..0x5179b3`, 15 bytes, Disasm 0x5179a4..0x5179b8 on
2026-12-22):

    005179a4  PUSH 0x8000                ; 68 00 80 00 00
    005179a9  PUSH 0x0                   ; 6a 00
    005179ab  PUSH ECX                   ; 51
    005179ac  CALL dword ptr [0x6cc220]  ; ff 15 20 c2 6c 00
    005179b2  RET                        ; c3

`0x6cc220` is the import address table slot of kernel32!VirtualFree (the PE
import directories name it; confirmed via pefile), so the thunk is
VirtualFree(ECX, 0, 0x8000): the handle in ECX, a zero size and the free type
0x8000. VirtualFree is stdcall, so the callee pops its three words — which is
why neither this thunk nor its callers add to ESP after the call (Disasm
0x475f55..0x475fb1 in view_blocks_free shows five bare `CALL 0x5179a4` sites,
and Disasm 0x6051f0..0x605201 shows the second caller's guarded call followed
by its own `RET 0x4`; both read on 2026-12-22).

XrefsTo (2026-12-22) lists six sites: five at 0x475f55, 0x475f64, 0x475f73,
0x475f82 and 0x475f91 in view_blocks_free (FUN_00475ef0, names.tsv — its row
calls these "the 0x8000-size release" on DAT_007b953c and each non-zero handle)
and one at 0x6051fa in FUN_006051f0, a small wrapper that calls the thunk only
when its stack argument is non-zero and then answers `RET 0x4`; the wrapper has
no names.tsv row.

The observables of a case: the hook event at VirtualFree — the `ESP` offset
from this function's entry `ESP`, which is -16 (three pushes plus the call's
own return word), the return word the call carries (0x5179b2, the thunk's RET),
the three argument words ([ESP+4] = the incoming ECX, [ESP+8] = 0, [ESP+12] =
0x8000) — the IAT word at 0x6cc220 after the call (still the stub address emu
gave VirtualFree), the four bytes at the entry `ESP` (the caller's return word,
untouched), a heap buffer nothing may touch, and the registers plus the `ESP`
and `EIP` the function returns to. The hook answers with the case's answer and
pops three words, the way emu's own w_VirtualFree stub does.

The fixed cases put the handle on 0, the unsigned max, a heap-range address and
two more values with distinct incoming registers; random cases add colliding
values and an answer that differs.

`--mutation-check` plants one defect at a time in the model: the call itself
(`free_not_called`, `esp_at_target_off_by_four`, `carried_word_is_zero`), its
three words (`handle_arg_is_zero`, `size_arg_is_one`, `type_arg_is_decommit`),
what it returns (`final_eax_is_zero`), the registers it leaves (`ecx_not_kept`,
`ebx_is_zero`, `edx_is_zero`, `esi_not_kept`, `edi_is_zero`,
`ebp_is_zero_final`), what the IAT holds afterwards (`final_slot_is_zero`) and
the stack and heap words (`entry_word_missing`, `esp_off_by_four`,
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

FUNC = 0x5179A4
NAME = "virtual_free_8000_forward"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("68008000006a0051ff1520c26c00c3")
SLOT = 0x6CC220                  # the kernel32!VirtualFree IAT entry
IAT_WORD = 0x7F000400            # emu's stub address for that import (measured)
RET_WORD = FUNC + 0xE            # the call's return word: the thunk's RET
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes only the return word
ESP_AFTER_RET = ENTRY_ESP + 4      # VirtualFree pops its three words, RET pops the caller's
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with VirtualFree's stub slot answering each case; the hook
    records the three words and pops them, as the import does."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        if machine.r32(SLOT) != IAT_WORD:
            raise SystemExit(f"the slot at {SLOT:#x} no longer holds VirtualFree's stub")
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.answer = 0
        self.events = ()
        # take over the import's stub slot: emu calls slots[addr] at every stub hit
        machine.slots[IAT_WORD] = ("hook_virtualfree", self.on_free)

    def on_free(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("free", esp - ENTRY_ESP, machine.r32(esp),
                         machine.r32(esp + 4), machine.r32(esp + 8),
                         machine.r32(esp + 12)),)
        return self.answer, 3           # VirtualFree is stdcall with three words

    def run(self, case):
        """Set the state, call the function with no stack arguments, and return
        what it did and left behind."""
        (eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = answer, ()
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "slot": machine.r32(SLOT),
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
    """The handle on the edges with distinct incoming registers, so a wrong word
    differs under at least one mutant."""
    cases = [
        (0x11000002, 0x12000003, 0x21000004, 0x61000005, 0x41000006, 0x0B000007,
         0x13000008, 0x50000009, 0),
        (0x0C00000A, 0x2200000B, 0, 0x6200000C, 0x4200000D, 0x1400000E,
         0xFFFFFFFF, 0x5100000F, 1),                  # null handle
        (0x15000010, 0x23000011, MASK, 0x63000012,
         0x43000013, 0x16000014, 0x80000000, 0x52000015, 2),   # handle on the edges
        (0x007FFFEE, 0x24000016, 0x20000000, 0x64000017, 0x44000018,
         0x17000019, 0x7FFE001A, 0x5300001B, 3),              # heap-range handle
        (0x2500001C, 0x6500001D, 0x0F00001E, 0x4500001F, 0x26000020,
         0x7FFFFFFF, 0x54000021, 0x55000022, 4),              # sign edge handle
    ]
    return cases


def random_case(rng):
    """A random handle and random incoming registers; once out of six times a
    small value where it matters, and an answer that differs."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    return (reg(), reg(), reg(), reg(), reg(), reg(), reg(),
            0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the answer is an input of the model, never read back from the hook."""
    (eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in, answer, seed) = case
    events = []
    if mutation != "free_not_called":
        esp_at_target = -16
        if mutation == "esp_at_target_off_by_four":
            esp_at_target = -20
        ret_word = RET_WORD
        if mutation == "carried_word_is_zero":
            ret_word = 0
        handle = ecx_in
        if mutation == "handle_arg_is_zero":
            handle = 0
        size = 0
        if mutation == "size_arg_is_one":
            size = 1
        freetype = 0x8000
        if mutation == "type_arg_is_decommit":
            freetype = 0x4000
        events.append(("free", esp_at_target, ret_word, handle, size, freetype))
    eax = answer
    if not events:
        eax = eax_in
    elif mutation == "final_eax_is_zero":
        eax = 0
    ecx = ecx_in
    if mutation == "ecx_not_kept":
        ecx = 0
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    edx = 0 if mutation == "edx_is_zero" else edx_in
    esi = 0x7A061C if mutation == "esi_not_kept" else esi_in
    edi = 0 if mutation == "edi_is_zero" else edi_in
    ebp = 0 if mutation == "ebp_is_zero_final" else ebp_in
    slot = IAT_WORD
    if mutation == "final_slot_is_zero":
        slot = 0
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
        "slot": slot,
        "stack": stack,
        "scratch": scratch,
        "eax": eax,
        "ebx": ebx,
        "ecx": ecx,
        "edx": edx,
        "esi": esi,
        "edi": edi,
        "ebp": ebp,
        "esp": esp,
    }


OBSERVABLES = ("events", "slot", "stack", "scratch", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("free_not_called", "esp_at_target_off_by_four", "carried_word_is_zero",
             "handle_arg_is_zero", "size_arg_is_one", "type_arg_is_decommit",
             "final_eax_is_zero", "ecx_not_kept", "ebx_is_zero", "edx_is_zero",
             "esi_not_kept", "edi_is_zero", "ebp_is_zero_final",
             "final_slot_is_zero", "entry_word_missing", "esp_off_by_four",
             "heap_written")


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