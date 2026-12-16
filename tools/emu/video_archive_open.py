# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's video-archive open, FUN_004fad10.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u video_archive_open.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004fad10

The body asks `FUN_00406d20` (`get_74c82c`) first and zeroes the callback word it
passes on when that answers nonzero, then picks the archive by its one stack word:
a nonzero word opens `d2Xvideo.mpq` and keeps the block at `0x7d562c`, a zero word
opens `d2video.mpq` and keeps it at `0x7d5614`. `mpq-archives.md:111` lists this
function among the game-data archive opens; the callee is
`archive_open_with_retry` (`FUN_00517332`, archive-open-with-retry.md).

Both callees are hooked here, so the oracle checks the open's arguments, the word
left in each global, the answer, the `RET 0x4` stack and ESI, EDI and EBP kept.
`DAT_0074c82c` is written directly, so the real `get_74c82c` runs.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FAD10
GET_FLAG = 0x406D20                     # FUN_00406d20, get_74c82c
OPEN = 0x517332                         # FUN_00517332, archive_open_with_retry
FLAG_WORD = 0x74C82C                    # DAT_0074c82c
X_NAME, PLAIN_NAME = 0x6DC788, 0x6D4C78  # "d2Xvideo.mpq" and "d2video.mpq"
HANDLE_X, HANDLE_PLAIN = 0x7D562C, 0x7D5614
PRIORITY = 1000
CALLBACK_IN, NAME_IN = 0x431A00, 0
ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x61626364, 0x41424344
STACK_ARGS = 1
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Case:
    """One open: the stack word, the callback and name registers, and the answers."""

    def __init__(self, flag, callback, name, flag_word, answer, prior_x=0, prior_plain=0):
        self.flag = flag & 0xFFFFFFFF
        self.callback = callback & 0xFFFFFFFF
        self.name = name & 0xFFFFFFFF
        self.flag_word = flag_word & 0xFFFFFFFF
        self.answer = answer & 0xFFFFFFFF
        self.prior_x = prior_x & 0xFFFFFFFF
        self.prior_plain = prior_plain & 0xFFFFFFFF


class World:
    """The rig: get_74c82c's word and the two callees."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.answer = 0
        machine.hook(OPEN, self.open_archive, 2)

    def reset(self, case):
        self.calls = []
        self.answer = case.answer
        self.machine.w32(FLAG_WORD, case.flag_word)
        self.machine.w32(HANDLE_X, case.prior_x)
        self.machine.w32(HANDLE_PLAIN, case.prior_plain)

    def open_archive(self, machine):
        """One open: the name in ECX, the forwarded EDX and two stack words."""
        mu = machine.mu
        self.calls.append((mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                           machine.arg(0), machine.arg(1)))
        return self.answer


def entry_stack():
    """The ESP machine.call starts FUN_004fad10 at: a return word plus one stack arg."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + STACK_ARGS)


def model(case, claim=None):
    """The open's arguments, the two globals and the answer, from the case alone."""
    callback = 0 if case.flag_word else case.callback      # get_74c82c nonzero zeroes it
    if claim == "callback_dropped":
        callback = 0
    elif claim == "callback_kept_with_the_flag":
        callback = case.callback
    if claim == "x_name_used_for_both":
        store = HANDLE_X
    elif claim == "plain_name_used_for_both":
        store = HANDLE_PLAIN
    elif case.flag:
        store = HANDLE_X if claim != "flag_test_inverted" else HANDLE_PLAIN
    else:
        store = HANDLE_PLAIN if claim != "flag_test_inverted" else HANDLE_X

    name = X_NAME if store == HANDLE_X else PLAIN_NAME
    if claim == "name_address_swapped":
        name = PLAIN_NAME if name == X_NAME else X_NAME
    forwarded = 0 if claim == "edx_forward_dropped" else case.name
    priority = PRIORITY - 1 if claim == "priority_wrong" else PRIORITY
    calls = [(name, forwarded, callback, priority)]

    globals_after = {HANDLE_X: case.prior_x, HANDLE_PLAIN: case.prior_plain}
    if claim != "handle_not_stored":
        address = HANDLE_X if claim == "handle_stored_at_the_wrong_address" else store
        globals_after[address] = case.answer

    if case.answer:
        answer = 0 if claim == "success_answers_zero" else 1
    else:
        answer = 1 if claim == "failure_answers_one" else 0
    if claim == "answer_is_the_handle":
        answer = globals_after[store]
    return calls, globals_after, answer


CLAIMS = (
    "flag_test_inverted",
    "x_name_used_for_both",
    "plain_name_used_for_both",
    "name_address_swapped",
    "handle_not_stored",
    "handle_stored_at_the_wrong_address",
    "success_answers_zero",
    "failure_answers_one",
    "callback_dropped",
    "callback_kept_with_the_flag",
    "priority_wrong",
    "edx_forward_dropped",
    "answer_is_the_handle",
)


def fixed_cases():
    """(name, Case): both archive names, both answers and the flag word."""
    return [
        ("x_opened", Case(1, CALLBACK_IN, NAME_IN, 0, 0x200000)),
        ("plain_opened", Case(0, CALLBACK_IN, NAME_IN, 0, 0x200000)),
        ("x_open_failed", Case(1, CALLBACK_IN, NAME_IN, 0, 0, prior_x=0xCAFE, prior_plain=0xBEEF)),
        ("plain_open_failed", Case(0, CALLBACK_IN, NAME_IN, 0, 0, prior_x=0xCAFE, prior_plain=0xBEEF)),
        ("flag_word_set_plain", Case(0, CALLBACK_IN, NAME_IN, 1, 0x200000)),
        ("flag_word_set_x", Case(1, CALLBACK_IN, NAME_IN, 1, 0x200000)),
        ("no_callback", Case(1, 0, NAME_IN, 0, 0x200000)),
        ("no_name", Case(0, CALLBACK_IN, 0, 0, 0x200000)),
        ("name_set", Case(0, CALLBACK_IN, 0x6D4C80, 0, 0x200000)),
        ("flag_two", Case(2, CALLBACK_IN, NAME_IN, 0, 0x200000)),
        ("flag_high_word", Case(0x80000000, CALLBACK_IN, NAME_IN, 0, 0x200000)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        cases.append(("random", Case(rng.getrandbits(32), rng.choice([0, CALLBACK_IN, 0x431A00]),
                                     rng.choice([0, NAME_IN, 0x6D4C80]),
                                     rng.randrange(2), rng.choice([0, 0x200000, 0x310000]))))
    return cases


def describe(case):
    return (f"flag={case.flag:#x} callback={case.callback:#x} name={case.name:#x} "
            f"flag_word={case.flag_word:#x} answer={case.answer:#x}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.reset(case)
    sp = entry_stack()
    calls, globals_after, want_answer = model(case, claim)
    answer = machine.call(ADDR, case.flag, ecx=case.callback, edx=case.name, limit=CALL_LIMIT,
                          regs={"esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN})
    diffs = []
    if world.calls != calls:
        diffs.append(f"the open got {world.calls}, the model wants {calls}")
    for address, want in globals_after.items():
        left = machine.r32(address)
        if left != want:
            diffs.append(f"[{address:#x}] left at {left:#x}, the model wants {want:#x}")
    if answer != want_answer:
        diffs.append(f"the answer was {answer:#x}, the model wants {want_answer:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4 + 4 * STACK_ARGS:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4 + 4 * STACK_ARGS:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in ((UC_X86_REG_ESI, ESI_IN), (UC_X86_REG_EDI, EDI_IN),
                                 (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the video-archive open of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_004fad10 video_archive_open")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_004fad10.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
