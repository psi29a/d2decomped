# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00449e10 of game.exe 1.14d, the fifteen-byte stdcall-to-fastcall adapter
around the CHARLOGON sender at 0x44a380, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python charlogon_send_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00449e10

`FUN_00449e10` (`0x449e10..0x449e1e`, 15 bytes, `PUSH EBP; MOV EBP,ESP;
MOV ECX,[EBP+8]; CALL 0x44a380; POP EBP; RET 4`, then one `cc` up to 0x449e20
where the next function starts, Disasm 0x449e10..0x449e30 on 2026-12-22):

    00449e10  PUSH EBP                       ; 55
    00449e11  MOV EBP,ESP                    ; 8b ec
    00449e13  MOV ECX,dword ptr [EBP + 0x8]  ; 8b 4d 08
    00449e16  CALL 0x0044a380                ; e8 65 05 00 00
    00449e1b  POP EBP                        ; 5d
    00449e1c  RET 0x4                        ; c2 04 00

mcp-connect.md:143 already reads it as "(a; ret 4): FUN_0044a380 (ECX a), the
0x07 CHARLOGON sender". The callee builds its packet with a 0x400-byte frame of
its own (Disasm 0x44a380..0x44a3b0 on 2026-12-22) and takes its argument in ECX;
this wrapper saves EBP as the frame pointer, moves the one stdcall stack word
into ECX, hands it over and gives back whatever the sender answers in EAX after
`POP EBP` and `RET 4`, which pops both this function's words.

XrefsTo (2026-12-22) lists two call sites, both pushing a record's +0xbd field:
0x434bb9 in FUN_00434a00 (frontend_char_enter, names.tsv; DAT_007795d4+0xbd) and
0x441b46 in FUN_00441a90 ([0x77bbd8]+0xbd), neither of them carrying a names.tsv
row for the caller itself.

The observables of a case: the hook event (the `ESP` offset from this function's
entry `ESP` when the sender is entered — `-8`, the saved `EBP` word at
`[entry ESP-4]` below it, the return word `0x449e1b`, the caller's return word
and the argument word above, and `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP`
as they stand there — `EBP` being the frame pointer then, not its incoming
value), the 0x20-byte stack region under the entry `ESP`, the 8 bytes at and
above the entry `ESP` (`RET_MAGIC` and the argument word, which nothing
rewrites), a heap buffer nothing may touch, `EAX`, `EBX`, `ECX`, `EDX`, `ESI`,
`EDI`, `EBP`, and the `ESP` and `EIP` the function returns to. The fixed cases
put the argument on 0, 1, the unsigned max, 2 and the sign edge among other
values, with the incoming registers distinct from it, so the moved argument, the
saved frame pointer and the restored one each differ; random cases add colliding
values.

`--mutation-check` plants one defect at a time in the model: the call
(`call_not_made`), what it carries or sees (`target_esp_off_by_four`,
`return_word_is_the_target`, `saved_ebp_missing`, `saved_ebp_is_zero`,
`saved_ebp_is_argument`, `target_ebp_not_frame_pointer`, `target_ecx_is_zero`,
`target_ecx_is_incoming`, `target_eax_clobbered`), the words (`argument_word_
clobbered`), the answer (`eax_is_zero`, `eax_is_argument`), the registers and
`ESP` it leaves (`esi_not_kept`, `edi_is_zero`, `edx_is_zero`, `ebx_is_zero`,
`ebp_is_zero_final`, `esp_off_by_four`, `esp_off_by_eight`) and the heap sentinel
(`heap_written`).

`d2d` has no realm client (mcp-connect.md), so no counterpart is compared.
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

FUNC = 0x449E10
NAME = "charlogon_send_forward"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec8b4d08e8650500005dc20400")
TARGET = 0x44A380                # the CHARLOGON sender: fastcall ECX, own frame
RETURN_SITE = 0x449E1B           # the return word the CALL pushes
ARGC = 1
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the word
ESP_AFTER_RET = ENTRY_ESP + 4 * (1 + ARGC)        # the caller's word and this one's go back
BELOW, FRAME = 0x20, 0x20         # the watched stack region under the entry ESP
OFF_RETURN = FRAME - 8            # where CALL leaves its return word, and stays
OFF_EBP = FRAME - 4               # where PUSH EBP leaves the saved frame pointer
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with the sender hooked; each case re-rolls the answer and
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
                         machine.arg(0), machine.arg(1), machine.arg(2),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """Set the state, call the function with its one stack word, and return
        what it did and left behind."""
        (arg, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in,
         answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = answer, ()
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, seed & 0x7F))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, arg, ecx=ecx_in, edx=edx_in,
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
    """The argument on the edges among other values, with incoming registers
    distinct from it and from each other, so the moved argument, the saved frame
    pointer and the restored one each differ under at least one mutant."""
    cases = [
        (0x0B000001, 0x0C000002, 0x20000003, 0x60000004, 0x40000005, 0x10000006,
         0x7FFE0007, 0x51000008, 0x50000003, 0),
        (0x0D000009, 0x0E00000A, 0x2100000B, 0x6100000C, 0x4100000D, 0x1100000E,
         0xFFFFFFFF, 0x5200000F, 0x51000013, 1),
        (0, 0, 0, 0, 0, 0, 0, 0, 0x52000017, 2),                  # zero registers
        (0x23000019, 0x0F00000F, 0x12000018, 0x23000019,          # arg == incoming ECX
         0x6500001B, 0x4200001C, 0x1300001D, 0x80000000, 0x5300001E, 3),
        (MASK, 0x1F00001E, 0x2400001F, 0x64000020, 0x43000021,    # arg on the edges
         0x14000022, 0x7FFF0023, 0x55000024, 0x56000025, 4),
        (2, 0x25000025, 0x26000026, 0x65000027, 0x44000028,       # arg at 2
         0x15000029, 0x7FFF002A, 0x5700002B, 0x5800002C, 5),
    ]
    return cases


def random_case(rng):
    """A random argument word and random incoming registers; once out of six
    times a small value where it matters, and an answer that differs."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    return (rng.choice((0, 1)) if rng.randrange(6) == 0 else rng.getrandbits(32),
            reg(), reg(), reg(), reg(), reg(), reg(), reg(),
            0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def frame_image(seed, ebp_in, keep=True):
    """The stack under the entry ESP as the call should leave it: the pattern,
    with the CALL's return word at its second-to-last word (nothing rewrites it)
    and the EBP word PUSH writes at its last word, which POP restores but leaves
    in place."""
    data = bytearray(pattern(FRAME, seed & 0x7F))
    data[OFF_RETURN:OFF_RETURN + 4] = dword(RETURN_SITE)
    if keep:
        data[OFF_EBP:OFF_EBP + 4] = dword(ebp_in)
    return bytes(data)


def stack_image(arg, clobber=None):
    """The words at and above the entry ESP as the call should leave them: the
    caller's return word and the argument word, which nothing rewrites."""
    data = dword(emu.RET_MAGIC) + dword(arg)
    if clobber is not None:
        data = data[:4] + dword(clobber)
    return data


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the answer is an input of the model, never read back from the hook."""
    (arg, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in, answer,
     seed) = case
    called = mutation != "call_not_made"
    events = []
    if called:
        saved_ebp = {
            "saved_ebp_is_zero": 0,
            "saved_ebp_is_argument": arg,
        }.get(mutation, ebp_in)
        frame_ebp = ebp_in if mutation == "target_ebp_not_frame_pointer" else ENTRY_ESP - 4
        target_ecx = {
            "target_ecx_is_zero": 0,
            "target_ecx_is_incoming": ecx_in,
        }.get(mutation, arg)
        events.append(("call", -8, RETURN_SITE, saved_ebp, emu.RET_MAGIC, arg,
                       0 if mutation == "target_eax_clobbered" else eax_in,
                       ebx_in, target_ecx, edx_in, esi_in, edi_in, frame_ebp))
        if mutation == "return_word_is_the_target":
            events[-1] = ("call", -8, TARGET, saved_ebp, emu.RET_MAGIC, arg,
                          0 if mutation == "target_eax_clobbered" else eax_in,
                          ebx_in, target_ecx, edx_in, esi_in, edi_in, frame_ebp)
        elif mutation == "target_esp_off_by_four":
            events[-1] = ("call", -4, RETURN_SITE, saved_ebp, emu.RET_MAGIC, arg,
                          0 if mutation == "target_eax_clobbered" else eax_in,
                          ebx_in, target_ecx, edx_in, esi_in, edi_in, frame_ebp)
    eax = answer
    if not called:
        eax = eax_in
    elif mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_argument":
        eax = arg
    ecx = ecx_in if mutation == "target_ecx_is_incoming" else arg
    esi = 0x7A061C if mutation == "esi_not_kept" else esi_in
    edi = 0 if mutation == "edi_is_zero" else edi_in
    edx = 0 if mutation == "edx_is_zero" else edx_in
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    ebp = 0 if mutation == "ebp_is_zero_final" else ebp_in
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    stack = stack_image(arg, clobber=0 if mutation == "argument_word_clobbered" else None)
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8
    return {
        "events": tuple(events),
        "frame": frame_image(seed, ebp_in, keep=mutation != "saved_ebp_missing"),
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


OBSERVABLES = ("events", "frame", "stack", "scratch", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("call_not_made", "target_esp_off_by_four", "return_word_is_the_target",
             "saved_ebp_missing", "saved_ebp_is_zero", "saved_ebp_is_argument",
             "target_ebp_not_frame_pointer", "target_ecx_is_zero",
             "target_ecx_is_incoming", "target_eax_clobbered",
             "argument_word_clobbered", "eax_is_zero", "eax_is_argument",
             "esi_not_kept", "edi_is_zero", "edx_is_zero", "ebx_is_zero",
             "ebp_is_zero_final", "esp_off_by_four", "esp_off_by_eight",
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