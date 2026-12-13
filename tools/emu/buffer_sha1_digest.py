# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0051dc80 of game.exe 1.14d, a SHA-1 digest of one buffer, against a
model written from its disassembly.

Run: cd tools/emu && .venv/bin/python buffer_sha1_digest.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051dc80

`FUN_0051dc80` is 70 bytes (0x51dc80..0x51dcc6), `Disasm` on 2026-12-10:

    0051dc80  PUSH EBP
    0051dc81  MOV EBP,ESP
    0051dc83  SUB ESP,0x64
    0051dc86  MOV EAX,dword ptr [0x00749de0]
    0051dc8b  XOR EAX,EBP
    0051dc8d  MOV dword ptr [EBP + -0x4],EAX
    0051dc90  PUSH ESI
    0051dc91  MOV ESI,ECX
    0051dc93  PUSH EDI
    0051dc94  LEA ECX,[EBP + -0x64]
    0051dc97  MOV EDI,EDX
    0051dc99  CALL 0x00425d90                ; sha1_init(this)
    0051dc9e  MOV EAX,dword ptr [EBP + 0x8]
    0051dca1  PUSH EAX
    0051dca2  PUSH EDI
    0051dca3  LEA ECX,[EBP + -0x64]
    0051dca6  CALL 0x00425dd0                ; sha1_update(this, EDI, the word)
    0051dcab  PUSH ESI
    0051dcac  LEA ECX,[EBP + -0x64]
    0051dcaf  CALL 0x00425f00                ; sha1_final(this, ESI)
    0051dcb4  MOV ECX,dword ptr [EBP + -0x4]
    0051dcb7  POP EDI
    0051dcb8  XOR ECX,EBP
    0051dcba  POP ESI
    0051dcbb  CALL 0x00681a48                ; __security_check_cookie
    0051dcc0  MOV ESP,EBP
    0051dcc2  POP EBP
    0051dcc3  RET 0x4

Fastcall with one stack word: `ECX` is the digest buffer `sha1_final` fills,
`EDX` the input buffer, and the stack word the byte count. The frame is the
0x60-byte SHA-1 context at `[EBP-0x64]` plus the cookie `DAT_00749de0 ^ EBP`
at `[EBP-0x4]`. `XrefsTo 0x51dc80` on 2026-12-10 lists the one call at
`0x51e028` in `FUN_0051dfc0`, which pushes 0x1a as the count and leaves the two
buffers in `ECX` and `EDX`.

Every case runs game.exe's own code with the four callees hooked; no callee is
simulated. Each hook answers a fresh random value per case and the model has to
propagate it: the value the cookie check answers is what the function returns.
The observables of a case are the ordered events of the hooks (the `this`
pointer, the stack words and `ECX` each callee receives), the returned `EAX`,
`EIP == RET_MAGIC`, the `ESP` the `RET 0x4` leaves, the restored `EBP`, `ESI`
and `EDI`, the 0x60 context bytes below the cookie, the return addresses the
three calls leave below the context, the saved-`EBP` slot, the `ESI` and `EDI` words the two `PUSH`es give back, the cookie dword, the caller's word and `DAT_00749de0`
itself. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0051DC80
NAME = "buffer_sha1_digest"
STOCK = ("558bec83ec64a1e09d740033c58945fc568bf1578d4d9c8bfa"
         "e8f280f0ff8b450850578d4d9ce82581f0ff568d4d9ce84c82f0"
         "ff8b4dfc5f33cd5ee8883d16008be55dc20400")
SHA1_INIT = 0x425D90         # sha1_init (names.tsv): thiscall, RET at 0x425dc0
SHA1_UPDATE = 0x425DD0       # sha1_update (names.tsv): thiscall, RET 0x8 at 0x425e72
SHA1_FINAL = 0x425F00        # sha1_final (names.tsv): thiscall, RET 0x4 at 0x425fd0
COOKIE_CHECK = 0x681A48      # __security_check_cookie: its word comes in ECX
COOKIE_SLOT = 0x749DE0       # DAT_00749de0
COOKIE_VALUE = 0xBB40E64E    # the image value of DAT_00749de0 in game.exe 1.14d
FRAME = 0x64                 # SUB ESP,0x64: the context starts at EBP-0x64
CONTEXT = 0x60               # the context bytes below the cookie dword
INIT_CALL_NEXT = 0x51DC9E    # the return address the CALL at 0x51dc99 leaves
UPDATE_CALL_NEXT = 0x51DCAB  # the return address the CALL at 0x51dca6 leaves
FINAL_CALL_NEXT = 0x51DCB4   # the return address the CALL at 0x51dcaf leaves
COOKIE_CALL_NEXT = 0x51DCC0  # the return address the CALL at 0x51dcbb leaves
PREFILL = 0x400              # stack bytes given a pattern before the call
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8                          # RET_MAGIC plus the one word
ENTRY_EBP = ENTRY_ESP - 4                        # PUSH EBP; MOV EBP,ESP

PATTERN = bytes((i * 13 + 7) & 0xFF for i in range(PREFILL))   # stack bytes below

MUTATIONS = (
    "context_off_by_four", "update_words_swapped", "update_buffer_is_zero",
    "update_count_is_buffer", "final_word_is_zero", "final_word_is_count",
    "final_before_update", "init_missing", "cookie_not_recomputed",
    "return_zero", "return_init_value", "return_update_value",
    "esp_no_ret_cleanup", "frame_not_popped", "ebp_clobbered", "esi_clobbered",
    "edi_clobbered", "edx_clobbered", "context_written", "cookie_slot_zero",
    "ebp_slot_written", "leftover_cleared", "leftover_digest_slot_is_count",
    "leftover_last_is_zero", "leftover_update_call_next", "word_written",
)


def saved_registers(count):
    """The ESI and EDX words the entry has to give back: PUSH ESI / PUSH EDI at
    the top and POP EDI / POP ESI at the foot."""
    low = count & 0xFFFF
    return (0x5E5E0000 + low, 0x6F6F0000 + low)


def fixed_cases():
    """The count's extremes, then each buffer word's extremes with the count
    zero, then a few mixed marks."""
    counts = (0, 1, 0x1A, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    marks = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    cases = [(count, 0x12345678, 0x87654321) for count in counts]
    cases += [(0, mark, 0x87654321) for mark in marks]
    cases += [(0, 0x12345678, mark) for mark in marks]
    cases += [(0, 0, 0), (1, 1, 1), (0x5A5A5A5A, 0xA5A5A5A5, 0x13579BDF)]
    return cases


def random_case(rng):
    count = rng.choice([0, 1, 0x1A, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                        rng.getrandbits(32)])
    digest = rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                         rng.getrandbits(32)])
    source = rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                         rng.getrandbits(32)])
    return (count, digest, source)


def model(case, answers, mutation=None):
    """What FUN_0051dc80 should do, from the disassembly only. The expected
    values come from the inputs and the hook answers, never from the hook log."""
    count, entry_ecx, entry_edx = case
    entry_esi, entry_edi = saved_registers(count)
    context = ENTRY_EBP - FRAME
    if mutation == "context_off_by_four":
        context = ENTRY_EBP - FRAME + 4               # bug: EBP-0x60
    this = context
    update_words = (entry_edx, count)                 # PUSH EAX (the count); PUSH EDI
    final_word = entry_ecx                            # PUSH ESI
    if mutation == "update_words_swapped":
        update_words = (count, entry_edx)             # bug: the two exchanged
    elif mutation == "update_buffer_is_zero":
        update_words = (0, count)                     # bug: EDI dropped
    elif mutation == "update_count_is_buffer":
        update_words = (entry_edx, entry_edx)         # bug: the count from EDX
    elif mutation == "final_word_is_zero":
        final_word = 0                                # bug: ECX dropped
    elif mutation == "final_word_is_count":
        final_word = count                            # bug: the count, not the buffer
    cookie = COOKIE_VALUE                             # [EBP-0x4] xorred back by EBP
    if mutation == "cookie_not_recomputed":
        cookie = 0                                    # bug: the raw cookie dword
    events = [("init", this),
              ("update", this, *update_words),
              ("final", this, final_word),
              ("cookie", cookie)]
    if mutation == "final_before_update":
        events = [events[0], events[2], events[1], events[3]]
    elif mutation == "init_missing":
        events = events[1:]
    return {
        "events": tuple(events),
        "returned": {"return_zero": 0,
                     "return_init_value": answers["init"],
                     "return_update_value": answers["update"]}.get(
                         mutation, answers["cookie"]),
        "eip": emu.RET_MAGIC,
        "esp": {"esp_no_ret_cleanup": ENTRY_ESP + 4,
                "frame_not_popped": ENTRY_ESP}.get(mutation, ENTRY_ESP + 8),
        "ebp": 0x12345678 if mutation == "ebp_clobbered" else 0,
        "esi": 0 if mutation == "esi_clobbered" else entry_esi,
        "edi": 0 if mutation == "edi_clobbered" else entry_edi,
        "ebx": 0,
        "edx": {"edx_clobbered": 0}.get(mutation, entry_edx),
        "context": not mutation == "context_written",
        "cookie_slot": 0 if mutation == "cookie_slot_zero" else COOKIE_VALUE ^ ENTRY_EBP,
        "ebp_slot": 1 if mutation == "ebp_slot_written" else 0,
        "leftover": {"leftover_cleared": (0, 0, 0, 0, 0),
                     "leftover_digest_slot_is_count": (COOKIE_CALL_NEXT, entry_edi,
                                                       count, FINAL_CALL_NEXT,
                                                       UPDATE_CALL_NEXT),
                     "leftover_last_is_zero": (COOKIE_CALL_NEXT, entry_edi,
                                               entry_ecx, FINAL_CALL_NEXT, 0),
                     "leftover_update_call_next": (COOKIE_CALL_NEXT, entry_edi,
                                                   entry_ecx, FINAL_CALL_NEXT,
                                                   FINAL_CALL_NEXT)}.get(
                         mutation, (COOKIE_CALL_NEXT, entry_edi, entry_ecx,
                                    FINAL_CALL_NEXT, UPDATE_CALL_NEXT)),
        "word": 0 if mutation == "word_written" else count,
        "cookie_dword": COOKIE_VALUE,
        "fatal": False,
    }


class Rig:
    """One emulator with the four callees hooked; each case re-rolls the values
    those hooks answer with."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        want = bytes.fromhex(STOCK)
        if bytes(machine.read(FUNC, len(want))) != want:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} body "
                             f"bytes the oracle rebuilds")
        self.events = []
        self.answers = {}
        self.rng = random.Random(1)
        machine.hook(SHA1_INIT, self.init, 0)         # RET at 0x425dc0
        machine.hook(SHA1_UPDATE, self.update, 2)     # RET 0x8 at 0x425e72
        machine.hook(SHA1_FINAL, self.final, 1)       # RET 0x4 at 0x425fd0
        machine.hook(COOKIE_CHECK, self.check_cookie, 0)

    def init(self, machine):
        self.events.append(("init", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.answers["init"]

    def update(self, machine):
        self.events.append(("update", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.arg(0), machine.arg(1)))
        return self.answers["update"]

    def final(self, machine):
        self.events.append(("final", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.arg(0)))
        return self.answers["final"]

    def check_cookie(self, machine):
        self.events.append(("cookie", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.answers["cookie"]

    def run(self, case):
        """Call FUN_0051dc80 with its one stack word and the two buffer words;
        return what it did and left behind."""
        (count, entry_ecx, entry_edx) = case
        machine = self.machine
        self.events = []
        self.rng.seed((count * 0x100000001b3) ^ (entry_ecx * 0xC9B7A3)
                      ^ entry_edx ^ 0x5EED)
        self.answers = {name: self.rng.getrandbits(32)
                        for name in ("init", "update", "final", "cookie")}
        base = SP_INIT - PREFILL
        machine.mu.mem_write(base, PATTERN)
        fatal = False
        try:
            entry_esi, entry_edi = saved_registers(count)
            machine.call(FUNC, count, ecx=entry_ecx, edx=entry_edx,
                         regs={"esi": entry_esi, "edi": entry_edi},
                         limit=CALL_LIMIT)
        except RuntimeError:
            fatal = True
        mu = machine.mu
        return {"events": tuple(self.events),
                "returned": None if fatal else mu.reg_read(UC_X86_REG_EAX),
                "eip": mu.reg_read(UC_X86_REG_EIP),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "ebp": mu.reg_read(UC_X86_REG_EBP),
                "esi": mu.reg_read(UC_X86_REG_ESI),
                "edi": mu.reg_read(UC_X86_REG_EDI),
                "ebx": mu.reg_read(UC_X86_REG_EBX),
                "edx": mu.reg_read(UC_X86_REG_EDX),
                "context": bytes(machine.read(ENTRY_EBP - FRAME, CONTEXT))
                == PATTERN[ENTRY_EBP - FRAME - base:ENTRY_EBP - FRAME - base + CONTEXT],
                "cookie_slot": machine.r32(ENTRY_EBP - 4),
                "ebp_slot": machine.r32(ENTRY_ESP - 4),
                "leftover": tuple(machine.r32(ENTRY_EBP - FRAME - 4 * i)
                                  for i in range(1, 6)),
                "word": machine.r32(ENTRY_ESP + 4),
                "cookie_dword": machine.r32(COOKIE_SLOT),
                "fatal": fatal}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.answers, mutation)
        for key in ("events", "returned", "eip", "esp", "ebp", "esi", "edi",
                    "ebx", "edx", "context", "cookie_slot", "ebp_slot",
                    "leftover", "word", "cookie_dword", "fatal"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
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
    ran = max(args.count, fixed)              # check() always runs the fixed cases
    print(f"ok: {ran} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())