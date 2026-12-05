# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041d370 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sha1_buffer_hash.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041d370

`FUN_0041d370` is the SHA-1 wrapper at `0x41d370` (62 bytes, 17 instructions):

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x64
    EAX = [0x749de0]; XOR EAX,EBP; MOV [EBP-0x4],EAX
    LEA ECX,[EBP-0x64]; CALL FUN_00425d90            ; sha1_init(this)
    MOV EAX,[EBP+0x8]; PUSH EAX; PUSH ESI
    LEA ECX,[EBP-0x64]; CALL FUN_00425dd0            ; sha1_update(this, ESI, the word)
    PUSH EDI; LEA ECX,[EBP-0x64]; CALL FUN_00425f00  ; sha1_final(this, EDI)
    MOV ECX,[EBP-0x4]; XOR ECX,EBP; CALL FUN_00681a48; MOV ESP,EBP; POP EBP; RET 0x4

The two buffer words come from `ESI` and `EDI`, which this function does not set:
its one caller (`FUN_0041d590`, `0x41d5e1`) leaves `ESI` = `[EBP-0xc]` and
`EDI` = `ESP` before the call, and the disassembly pushes them as the callees'
stack words.  The function has no branch; the cases enumerate the dword extremes
(0, 1, 0x7fffffff, 0x80000000, 0xffffffff) for its stack word and for both
registers, then random ones.

Every case runs game.exe's own code with the four callees hooked; no callee is
simulated.  Each hook answers a fresh random value per case and the model has to
propagate it: the value the cookie check answers is what the function returns.
The observables of a case are the ordered events of the hooks (the `this`
pointer, the stack words and `ECX` each callee receives), the returned `EAX`,
`EIP == RET_MAGIC`, the `ESP` the `RET 0x4` leaves, the restored `EBP`, `ESI`
and `EDI`, the 0x60 context bytes below the cookie, the return addresses the three
calls leave below the context and the untouched dword under them, the saved-`EBP`
slot, the cookie dword, the caller's word and `DAT_00749de0` itself.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.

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
FUNC = 0x41D370
SHA1_INIT = 0x425D90         # sha1_init (names.tsv): thiscall, RET at 0x425dc0
SHA1_UPDATE = 0x425DD0       # sha1_update (names.tsv): thiscall, RET 0x8 at 0x425e72
SHA1_FINAL = 0x425F00        # sha1_final (names.tsv): thiscall, RET 0x4 at 0x425fd0
COOKIE_CHECK = 0x681A48      # __security_check_cookie: its word comes in ECX
COOKIE_SLOT = 0x749DE0       # DAT_00749de0
COOKIE_VALUE = 0xBB40E64E    # the image value of DAT_00749de0 in game.exe 1.14d
FRAME = 0x64                 # SUB ESP,0x64: the context starts at EBP-0x64
CONTEXT = 0x60               # the context bytes below the cookie dword
UPDATE_CALL_NEXT = 0x41D395  # the return address the CALL at 0x41d390 leaves at [EBP-0x70]
FINAL_CALL_NEXT = 0x41D39E   # the return address the CALL at 0x41d399 leaves at [EBP-0x6c]
COOKIE_CALL_NEXT = 0x41D3A8  # the return address the CALL at 0x41d3a3 leaves at [EBP-0x68]
PREFILL = 0x400              # stack bytes given a pattern before the call
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts

PATTERN = bytes((i * 11 + 5) & 0xFF for i in range(PREFILL))   # the stack bytes below the call


class Rig:
    """One emulator with the four callees hooked; each case re-rolls the values
    those hooks answer with."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        machine = self.machine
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

    def run(self, word, entry_esi, entry_edi):
        """Call FUN_0041d370 with its one stack word and the two register words;
        return what it did and left behind."""
        machine = self.machine
        self.events = []
        self.answers = {name: self.rng.getrandbits(32)
                        for name in ("init", "update", "final", "cookie")}
        base = SP_INIT - PREFILL
        machine.mu.mem_write(base, PATTERN)
        fatal = False
        try:
            machine.call(FUNC, word, regs={"esi": entry_esi, "edi": entry_edi},
                         limit=CALL_LIMIT)
        except RuntimeError:
            fatal = True
        entry_esp = SP_INIT - 4 * 2                  # where emu.call leaves RET_MAGIC
        ebp = entry_esp - 4
        mu = machine.mu
        return {
            "events": tuple(self.events),
            "returned": None if fatal else mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "context": bytes(machine.read(ebp - FRAME, CONTEXT))
            == PATTERN[ebp - FRAME - base:ebp - FRAME - base + CONTEXT],
            "cookie_slot": machine.r32(ebp - 4),
            "ebp_slot": machine.r32(entry_esp - 4),
            "leftover": tuple(machine.r32(ebp - FRAME - 4 * i) for i in range(1, 5)),
            "word": machine.r32(entry_esp + 4),
            "cookie_dword": machine.r32(COOKIE_SLOT),
            "fatal": fatal,
        }


def fixed_cases():
    """The stack word's extremes, then each register word's extremes with the
    stack word zero, then a few mixed marks."""
    words = (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    marks = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    cases = [(word, 0x12345678, 0x87654321) for word in words]
    cases += [(0, mark, 0x87654321) for mark in marks]
    cases += [(0, 0x12345678, mark) for mark in marks]
    cases += [(0, 0, 0), (1, 1, 1), (0x5A5A5A5A, 0xA5A5A5A5, 0x13579BDF)]
    return cases


def random_case(rng):
    word = rng.choice([0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                       rng.getrandbits(32)])
    esi = rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.getrandbits(32)])
    edi = rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.getrandbits(32)])
    return (word, esi, edi)


def model(case, answers, mutation=None):
    """What FUN_0041d370 should do, from the disassembly only.  The expected
    values come from the inputs and the hook answers, never from the hook log."""
    word, entry_esi, entry_edi = case
    entry_esp = SP_INIT - 4 * 2                  # where emu.call leaves RET_MAGIC
    ebp = entry_esp - 4                          # PUSH EBP; MOV EBP,ESP
    base = SP_INIT - PREFILL
    context = ebp - FRAME
    if mutation == "context_off_by_four":
        context = ebp - FRAME + 4                       # bug: EBP-0x60
    this = context
    update_words = (entry_esi, word)               # PUSH EAX (the word); PUSH ESI
    final_word = entry_edi                          # PUSH EDI
    if mutation == "update_words_swapped":
        update_words = (word, entry_esi)               # bug: the two exchanged
    elif mutation == "update_buffer_is_zero":
        update_words = (0, word)                       # bug: ESI dropped
    elif mutation == "update_count_is_buffer":
        update_words = (entry_esi, entry_esi)          # bug: the word taken from ESI
    elif mutation == "final_word_is_zero":
        final_word = 0                                # bug: EDI dropped
    elif mutation == "final_word_is_buffer":
        final_word = entry_esi                        # bug: ESI, not EDI
    untouched = int.from_bytes(PATTERN[context - 0x10 - base:context - 0xC - base], "little")
    cookie = COOKIE_VALUE                         # [EBP-0x4] ^ EBP, the cookie xorred back
    if mutation == "cookie_not_recomputed":
        cookie = 0                                    # bug: the raw cookie dword
    events = [
        ("init", this),
        ("update", this, *update_words),
        ("final", this, final_word),
        ("cookie", cookie),
    ]
    if mutation == "final_before_update":
        events = [events[0], events[2], events[1], events[3]]
    return {
        "events": tuple(events),
        "returned": {"return_zero": 0,
                     "return_init_value": answers["init"],
                     "return_update_value": answers["update"]}.get(mutation, answers["cookie"]),
        "eip": emu.RET_MAGIC,
        "esp": {"esp_no_ret_cleanup": entry_esp + 4,
                "frame_not_popped": entry_esp}.get(mutation, entry_esp + 8),
        "ebp": 0x12345678 if mutation == "ebp_clobbered" else 0,
        "esi": 0 if mutation == "esi_clobbered" else entry_esi,
        "edi": 0 if mutation == "edi_clobbered" else entry_edi,
        "ebx": 0,
        "edx": 0x425F00 if mutation == "edx_from_final" else 0,
        "context": not mutation == "context_written",
        "cookie_slot": 0 if mutation == "cookie_slot_zero" else COOKIE_VALUE ^ ebp,
        "ebp_slot": 1 if mutation == "ebp_slot_written" else 0,
        "leftover": {"leftover_cleared": (0, 0, 0, 0),
                     "leftover_first_is_esi": (entry_esi, FINAL_CALL_NEXT,
                                               UPDATE_CALL_NEXT, untouched),
                     "leftover_last_is_zero": (COOKIE_CALL_NEXT, FINAL_CALL_NEXT,
                                               UPDATE_CALL_NEXT, 0),
                     "leftover_update_call_next": (COOKIE_CALL_NEXT, FINAL_CALL_NEXT,
                                                   FINAL_CALL_NEXT, untouched)}.get(
                         mutation, (COOKIE_CALL_NEXT, FINAL_CALL_NEXT,
                                    UPDATE_CALL_NEXT, untouched)),
        "word": 0 if mutation == "word_written" else word,
        "cookie_dword": COOKIE_VALUE,
        "fatal": False,
    }


MUTATIONS = (
    "context_off_by_four", "update_words_swapped", "update_buffer_is_zero",
    "update_count_is_buffer", "final_word_is_zero", "final_word_is_buffer",
    "final_before_update", "cookie_not_recomputed", "return_zero",
    "return_init_value", "return_update_value", "esp_no_ret_cleanup",
    "frame_not_popped", "ebp_clobbered", "esi_clobbered", "edi_clobbered",
    "edx_from_final", "context_written", "cookie_slot_zero", "ebp_slot_written",
    "leftover_cleared", "leftover_first_is_esi", "leftover_last_is_zero",
    "leftover_update_call_next",
    "word_written",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, rig.answers, mutation)
        for key in ("events", "returned", "eip", "esp", "ebp", "esi", "edi", "ebx",
                    "edx", "context", "cookie_slot", "ebp_slot", "leftover", "word",
                    "cookie_dword", "fatal"):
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
    parser.add_argument("--count", type=int, default=1000)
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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()