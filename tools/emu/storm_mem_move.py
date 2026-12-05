# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041d2e0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python storm_mem_move.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041d2e0

`FUN_0041d2e0` is the copy forwarder at `0x41d2e0` (27 bytes, 13 instructions):

    PUSH EBP; MOV EBP,ESP
    MOV EAX,[EBP+0x10]; MOV ECX,[EBP+0xc]; MOV EDX,[EBP+0x8]
    PUSH EAX; PUSH ECX; PUSH EDX
    CALL FUN_00683840                ; the three words, in order
    ADD ESP,0xc; POP EBP; RET 0xc    ; the callee's words and the caller's

The function has no branch, so there is no arm to straddle: the cases enumerate
the dword extremes (0, 1, 0x7fffffff, 0x80000000, 0xffffffff) for each of the
three words and one mark per position, then random words.

Every case runs game.exe's own code with `FUN_00683840` hooked (cdecl: the
caller cleans its pushes with `ADD ESP,0xc`); the hook answers a fresh random
value per case and the model has to propagate it: that value is what the
function returns.  The observables of a case are the hook event (the three words
and `EDX`, `ECX`, `EAX` as the callee receives them), the returned `EAX`,
`EIP == RET_MAGIC`, the `ESP` the `RET 0xc` leaves, the restored `EBP`, `ESI`
and `EDI`, the saved-`EBP` slot and the three caller words.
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
                               UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41D2E0
COPY = 0x683840               # the CRT copy: cdecl, a plain RET (0x6839ca and others)
ARG_WORDS = 3                 # [EBP+0x8] .. [EBP+0x10]
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts


class Rig:
    """One emulator with the copy hooked; each case re-rolls the value it answers."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answer = 0
        self.machine.hook(COPY, self.copy, 0)        # the caller cleans ADD ESP,0xc

    def copy(self, machine):
        mu = machine.mu
        self.events.append((
            "copy",
            machine.arg(0), machine.arg(1), machine.arg(2),
            mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_ECX),
            mu.reg_read(UC_X86_REG_EAX),
            mu.reg_read(UC_X86_REG_EBP),
        ))
        return self.answer

    def run(self, args, entry_esi, entry_edi):
        """Call FUN_0041d2e0 with its three words; return what it did and left
        behind."""
        machine = self.machine
        self.events = []
        self.answer = self.rng.getrandbits(32)
        fatal = False
        try:
            machine.call(FUNC, *args, regs={"esi": entry_esi, "edi": entry_edi},
                         limit=CALL_LIMIT)
        except RuntimeError:
            fatal = True
        entry_esp = SP_INIT - 4 * (ARG_WORDS + 1)     # where emu.call leaves RET_MAGIC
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
            "ebp_slot": machine.r32(entry_esp - 4),
            "args": tuple(machine.r32(entry_esp + 4 + 4 * i) for i in range(ARG_WORDS)),
            "fatal": fatal,
        }


def fixed_cases():
    """Three words each: the zero word, the smallest non-zero, the extremes of a
    signed and an unsigned dword, and one case per position carrying a mark."""
    mark = 0x5A5A5A5A
    cases = [
        (0, 0, 0),                                                 # every word zero
        (1, 0, 0),                                                 # the smallest non-zero
        (0, 1, 2),                                                 # the words in order
        (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF),
        (0x80000000, 0x80000000, 0x80000000),                      # the top bit set
        (0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF),                      # the largest positive
        (0x00000001, 0x00000002, 0x00000003),
    ]
    for position in range(ARG_WORDS):
        cases.append(tuple(mark if i == position else 0 for i in range(ARG_WORDS)))
    return cases


def random_case(rng):
    args = tuple(rng.choice([0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                             rng.getrandbits(32)]) for _ in range(ARG_WORDS))
    entry_esi = rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                            rng.getrandbits(32)])
    entry_edi = rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                            rng.getrandbits(32)])
    return (args, entry_esi, entry_edi)


def model(case, answers, mutation=None):
    """What FUN_0041d2e0 should do, from the disassembly only.  The expected
    value comes from the inputs and the hook answer, never from the hook log."""
    args, entry_esi, entry_edi = case
    entry_esp = SP_INIT - 4 * (ARG_WORDS + 1)     # where emu.call leaves RET_MAGIC
    words = {"args_reversed": (args[2], args[1], args[0]),
             "dst_src_swapped": (args[1], args[0], args[2]),
             "third_word_zero": (args[0], args[1], 0),
             "first_word_zero": (0, args[1], args[2])}.get(mutation, args)
    events = [("copy", *words,
               words[0] if mutation != "edx_takes_third" else words[2],
               words[1],
               words[2] if mutation != "eax_takes_first" else words[0],
               entry_esp - 4)]
    if mutation == "sibling_copy_also":
        events.append(("copy", *words, words[0], words[1], words[2], entry_esp - 4))
    return {
        "events": tuple(events),
        "returned": {"return_zero": 0,
                     "return_first_word": args[0],
                     "return_frame": entry_esp - 4}.get(mutation, answers),
        "eip": emu.RET_MAGIC,
        "esp": {"esp_no_ret_cleanup": entry_esp + 4,
                "frame_not_popped": entry_esp + 0xC,
                "esp_one_word_extra": entry_esp + 0x14}.get(mutation, entry_esp + 0x10),
        "ebp": 0x12345678 if mutation == "ebp_clobbered" else 0,
        "esi": 0 if mutation == "esi_clobbered" else entry_esi,
        "edi": 0 if mutation == "edi_clobbered" else entry_edi,
        "ebx": 0,
        "ebp_slot": 1 if mutation == "ebp_slot_written" else 0,
        "args": tuple(0 if mutation == "arg_word_written" else word for word in args),
        "fatal": False,
    }


MUTATIONS = (
    "args_reversed", "dst_src_swapped", "third_word_zero", "first_word_zero",
    "edx_takes_third", "eax_takes_first", "sibling_copy_also", "return_zero",
    "return_first_word", "return_frame", "esp_no_ret_cleanup", "frame_not_popped",
    "esp_one_word_extra", "ebp_clobbered", "esi_clobbered", "edi_clobbered",
    "ebp_slot_written", "arg_word_written",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = [(case, 0x11111111 if index % 2 else 0, 0x22222222 if index % 3 else 0)
             for index, case in enumerate(fixed_cases())]
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, rig.answer, mutation)
        for key in ("events", "returned", "eip", "esp", "ebp", "esi", "edi", "ebx",
                    "ebp_slot", "args", "fatal"):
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