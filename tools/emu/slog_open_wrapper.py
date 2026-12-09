# SPDX-License-Identifier: GPL-3.0-or-later
"""The slog_open wrapper of game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python slog_open_wrapper.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00518b60

`FUN_00518b60` (thiscall, `ret 4`, 25 bytes 0x518b60..0x518b78) takes this in
ECX and one 32-bit word on the stack and forwards them to `slog_open`
(`FUN_0041fd40`, names.tsv: CreateFileA for writing, a new log id out, the
log record takes the handle, 1):

    00518b60  PUSH EBP                        ; 55
    00518b61  MOV EBP,ESP                     ; 8b ec
    00518b63  MOV EAX,[EBP + 0x8]             ; 8b 45 08      arg, the stack argument
    00518b66  PUSH ESI                        ; 56            the incoming ESI, saved
    00518b67  MOV ESI,ECX                     ; 8b f1         ESI = this
    00518b69  PUSH ESI                        ; 56            this
    00518b6a  PUSH 0x0                        ; 6a 00         the second word
    00518b6c  PUSH EAX                        ; 50            arg
    00518b6d  CALL 0x0041fd40                 ; e8 ce 71 f0 ff
    00518b72  MOV EAX,ESI                     ; 8b c6         the answer is this
    00518b74  POP ESI                         ; 5e
    00518b75  POP EBP                         ; 5d
    00518b76  RET 0x4                         ; c2 04 00

The callee receives three stack words — arg, 0 and this, the last pushed
first — and the wrapper's epilogue (`POP ESI; POP EBP; RET 0x4`) lands on
the two saved registers only when the callee cleans those three words, so
the oracle hooks the callee with nstack 3.  The callee's own EAX answer is
dropped: `MOV EAX,ESI` answers with this, ECX keeps this and the wrapper
writes no memory beyond the frame; the incoming ESI and EBP come back
through the two POPs.  `XrefsTo 0x518b60` on 2026-12-09 lists no reference,
so the consumers of the three words are unknown from the image.

The hook reads the call site (the return word at `[ESP]`), the three
argument words at `[ESP + 4]`, `[ESP + 8]` and `[ESP + 12]`, the two saved
words at `[ESP + 16]` and `[ESP + 20]` and the seven registers from the
emulated stack, records them as one event and returns the case's answer,
which the stub puts in `EAX` and the wrapper then drops.  It writes no
register of its own.

The observables of a case: the hook event (the callee, the return address,
the `ESP` at the call, the five frame words and the seven registers), the
seven registers after the return (this in `EAX` and `ECX`, the incoming
values in the other five), `ESP`, `EIP == emu.RET_MAGIC`, the 0x40 bytes
below and at the entry `ESP` (the frame — the return word, arg, the zero
word, this, the saved ESI and the saved EBP — and the caller's words above)
and a heap buffer the wrapper must not touch.

The fixed cases walk twelve (arg, this) pairs (0, 1, -1, the word edges, the
float patterns 1.0 and 2.0 and mixed byte patterns, this from 0 to a heap
address) with distinct registers and their own answers and seeds.  The
random cases draw any dwords.  `--mutation-check` plants one defect at a
time in the model and requires each of them to be caught.  No callee body
is run.  Checks game.exe only: d2d logs through `d2d::log`, with no
counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x518B60
NAME = "slog_open_wrapper"
CALLEE = 0x41FD40                    # slog_open: names.tsv, source-frontier.md
SITE = 0x518B72                      # the word the CALL of 0x518b6d pushes
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec8b4508568bf1566a0050e8ce71f0ff8bc65e5dc20400")
MASK = 0xFFFFFFFF
WINDOW = 0x40
SCRATCH = 0x80
CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8              # the return word plus the one argument
FRAME = ENTRY_ESP - 24               # the ESP the CALL leaves at the callee
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ARG_WORDS = (0x00000000, 0x00000001, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF,
             0x00800000, 0x3F800000, 0x40000000, 0xDEADBEEF, 0x12345678,
             0x55555555, 0x00000999)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(index, arg, this):
    """The registers the case hands the function: ESI apart from this and an
    EAX apart from the argument, one distinct value per register."""
    return {"eax": (arg ^ 0x5A5A5A5A ^ (index << 3)) & MASK,
            "ebx": 0x0C000000 + index, "ecx": this, "edx": 0x60000000 + index,
            "esi": (this ^ 0x3C3C3C3C ^ index) & MASK, "edi": 0x10000000 + index,
            "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve (arg, this) pairs from the boundary patterns, this from 0 to a
    heap address, each with its own answer, seed and registers."""
    cases = []
    for index, arg in enumerate(ARG_WORDS):
        this = (0x02A00000 + 0x1010 * index) & MASK if index % 4 == 3 else (arg + index) & MASK
        answer = (0x3F000000 + 0x10101 * index) & MASK
        incoming = incoming_of(index, arg, this)
        cases.append((arg, this, answer, incoming, index + 5))
    return cases


def random_case(rng):
    """Random arg, this, answer and registers."""
    arg = rng.choice(ARG_WORDS) if rng.randrange(4) == 0 else rng.getrandbits(32)
    this = rng.getrandbits(32)
    answer = rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["ecx"] = this
    incoming["esi"] = (this ^ rng.getrandbits(32)) & MASK
    incoming["eax"] = (arg ^ rng.getrandbits(32)) & MASK
    return (arg, this, answer, incoming, rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the answer is an input of the model and the wrapper drops it, never
    a value read back from the hook."""
    (arg, this, answer, incoming, seed) = case
    event = [CALLEE, SITE, FRAME - ENTRY_ESP, arg, 0, this, incoming["esi"],
             incoming["ebp"], this, incoming["edx"], arg, incoming["ebx"],
             this, incoming["edi"], ENTRY_ESP - 4]
    if mutation == "event_site_off_by_one":
        event[1] = SITE + 1
    elif mutation == "event_esp_delta_zero":
        event[2] = 0
    elif mutation == "event_esp_delta_off_by_four":
        event[2] = FRAME - ENTRY_ESP + 4
    elif mutation == "event_argument_is_zero":
        event[3] = 0
    elif mutation == "event_second_word_is_this":
        event[4] = this
    elif mutation == "event_third_word_is_zero":
        event[5] = 0
    elif mutation == "event_third_word_is_saved_esi":
        event[5] = incoming["esi"]
    elif mutation == "event_saved_esi_is_zero":
        event[6] = 0
    elif mutation == "event_ecx_is_zero":
        event[8] = 0
    elif mutation == "event_edx_is_zero":
        event[9] = 0
    elif mutation == "event_eax_is_zero":
        event[10] = 0
    elif mutation == "event_eax_is_incoming":
        event[10] = incoming["eax"]
    elif mutation == "event_esi_is_incoming":
        event[12] = incoming["esi"]
    elif mutation == "event_ebp_is_incoming":
        event[14] = incoming["ebp"]
    events = () if mutation == "event_not_recorded" else (tuple(event),)

    kept = dict(incoming)
    kept["eax"] = this
    kept["ecx"] = this
    if mutation == "eax_is_answer":
        kept["eax"] = answer
    elif mutation == "eax_is_argument":
        kept["eax"] = arg
    elif mutation == "eax_keeps_incoming":
        kept["eax"] = incoming["eax"]
    elif mutation == "esi_is_this":
        kept["esi"] = this
    elif mutation == "ecx_clobbered":
        kept["ecx"] = 0
    elif mutation == "edx_not_kept":
        kept["edx"] = 0
    elif mutation == "ebx_not_kept":
        kept["ebx"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebp_not_kept":
        kept["ebp"] = 0

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 24:WINDOW - 20] = dword(SITE)        # the word the CALL pushed
    below[WINDOW - 20:WINDOW - 16] = dword(arg)         # the PUSH EAX word
    below[WINDOW - 16:WINDOW - 12] = dword(0)           # the PUSH 0 word
    below[WINDOW - 12:WINDOW - 8] = dword(this)         # the PUSH ESI (this) word
    below[WINDOW - 8:WINDOW - 4] = dword(incoming["esi"])
    below[WINDOW - 4:WINDOW] = dword(incoming["ebp"])   # the PUSH EBP word
    clean = pattern(WINDOW, seed)
    if mutation == "below_site_missing":
        below[WINDOW - 24:WINDOW - 20] = clean[WINDOW - 24:WINDOW - 20]
    elif mutation == "below_arg_missing":
        below[WINDOW - 20:WINDOW - 16] = clean[WINDOW - 20:WINDOW - 16]
    elif mutation == "below_zero_word_missing":
        below[WINDOW - 16:WINDOW - 12] = clean[WINDOW - 16:WINDOW - 12]
    elif mutation == "below_this_missing":
        below[WINDOW - 12:WINDOW - 8] = clean[WINDOW - 12:WINDOW - 8]
    elif mutation == "below_esi_missing":
        below[WINDOW - 8:WINDOW - 4] = clean[WINDOW - 8:WINDOW - 4]
    elif mutation == "below_ebp_missing":
        below[WINDOW - 4:WINDOW] = clean[WINDOW - 4:WINDOW]
    elif mutation == "below_written":
        below[WINDOW - 28:WINDOW - 24] = dword(answer)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(arg)
    if mutation == "above_caller_written":
        above[8:12] = dword(answer)

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ENTRY_ESP + 8        # the RET 0x4 pops the return word and the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"events": events, "below": bytes(below), "above": bytes(above),
              "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "below", "above", "scratch", "esp") + REGISTERS

MUTATIONS = ("event_not_recorded", "event_site_off_by_one", "event_esp_delta_zero",
             "event_esp_delta_off_by_four", "event_argument_is_zero",
             "event_second_word_is_this", "event_third_word_is_zero",
             "event_third_word_is_saved_esi", "event_saved_esi_is_zero",
             "event_ecx_is_zero", "event_edx_is_zero", "event_eax_is_zero",
             "event_eax_is_incoming", "event_esi_is_incoming",
             "event_ebp_is_incoming", "eax_is_answer", "eax_is_argument",
             "eax_keeps_incoming", "esi_is_this", "ecx_clobbered",
             "edx_not_kept", "ebx_not_kept", "esi_not_kept", "edi_not_kept",
             "ebp_not_kept", "below_site_missing", "below_arg_missing",
             "below_zero_word_missing", "below_this_missing",
             "below_esi_missing", "below_ebp_missing", "below_written",
             "above_caller_written", "heap_written", "esp_off_by_four",
             "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "scratch"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with slog_open hooked; each case re-rolls the argument,
    this, the answer and the sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.current = None
        self.events = ()
        machine.hook(CALLEE, lambda emu_obj: self.on_call(emu_obj), 3)
        self.scratch = machine.alloc(SCRATCH)

    def on_call(self, machine):
        """The hooked callee: record the call site, the three argument words,
        the two saved words and the registers, then answer with the case's
        answer (the wrapper drops it)."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        words = (machine.r32(esp + 4), machine.r32(esp + 8), machine.r32(esp + 12),
                 machine.r32(esp + 16), machine.r32(esp + 20))
        self.events += ((CALLEE, machine.r32(esp), esp - ENTRY_ESP) + words +
                         tuple(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
                               for name in ("ecx", "edx", "eax", "ebx", "esi", "edi", "ebp")),)
        (_, _, answer, _, _) = self.current
        return answer        # the hook leaves the registers alone

    def run(self, case):
        """(arg, this, answer, incoming, seed): set the state, call the
        function with this in ECX, and return what it did and left behind."""
        (arg, _, _, _, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.current = case
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, arg, limit=CALL_LIMIT, regs=dict(case[3]))
        result = {"events": self.events,
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "scratch": bytes(mu.mem_read(self.scratch, SCRATCH)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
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
        if got["esp"] != ENTRY_ESP + 8:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 8:08x}")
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()