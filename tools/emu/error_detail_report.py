# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041cfb0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python error_detail_report.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041cfb0

`FUN_0041cfb0` is the error-report wrapper at `0x41cfb0` (90 bytes, 35 instructions):

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x404
    EAX = [0x749de0]; XOR EAX,EBP; MOV [EBP-0x4],EAX
    MOV ECX,[EBP+0x1c]; PUSH ESI; MOV ESI,[EBP+0xc]
    LEA EAX,[EBP+0x20]; PUSH EAX; PUSH ECX; LEA EDX,[EBP-0x404]; PUSH EDX
    CALL FUN_00682da1                       ; (buffer, the 6th word, the 7th word)
    ... ADD ESP,0xc, then six pushes: the 1st..3rd words, the buffer, the 4th, the 5th
    CALL FUN_0041caf0                       ; the error reporter, RET 0x18
    MOV ECX,[EBP-0x4]; XOR ECX,EBP; POP ESI; CALL FUN_00681a48; MOV ESP,EBP; POP EBP; RET

Every case runs game.exe's own code with the three callees hooked; no callee is
simulated.  Each hook answers a fresh random value per case and the model has to
propagate it: the value the cookie check answers is what the function returns.

The observables of a case are the ordered events of the three hooks (with the
registers and the stack words each callee receives, and the first dword of the
buffer the reporter is handed), whether the function returned and with which EAX,
the EIP and the ESP after the `ret`, the restored `ESI`, and the memory the frame
leaves behind: the 0x400 buffer bytes keep their pattern, the dword the
`CALL FUN_00681a48` leaves at `[EBP-0x408]`, the saved-`EBP` slot, the cookie
dword and the seven caller words.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41CFB0
FORMAT = 0x682DA1            # the detail formatter: three stack words, cdecl
REPORT = 0x41CAF0            # the error reporter: six stack words, RET 0x18 (0x41cb2f)
COOKIE_CHECK = 0x681A48      # __security_check_cookie: one stack word, cdecl
COOKIE_CALL_NEXT = 0x41D006  # the return address the CALL at 0x41d001 leaves at [EBP-0x408]
COOKIE_SLOT = 0x749DE0       # DAT_00749de0
COOKIE_VALUE = 0xBB40E64E    # the image value of DAT_00749de0 in game.exe 1.14d
FRAME = 0x404                # SUB ESP,0x404: the buffer starts at EBP-0x404
BUFFER = 0x400               # the frame bytes below the cookie dword
PREFILL = 0x900              # stack bytes given a pattern before the call
ARG_WORDS = 7                # [EBP+0x8] .. [EBP+0x20]
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts


PATTERN = bytes((i * 7 + 3) & 0xFF for i in range(PREFILL))   # the stack bytes below the call


class Rig:
    """One emulator with the three callees hooked; each case re-rolls the values
    those hooks answer with."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        machine = self.machine
        machine.hook(FORMAT, self.format_detail, 0)      # the caller cleans ADD ESP,0xc
        machine.hook(REPORT, self.report, 6)             # RET 0x18 at 0x41cb2f, 0x41cf9b
        machine.hook(COOKIE_CHECK, self.check_cookie, 0)

    def format_detail(self, machine):
        mu = machine.mu
        self.events.append((
            "format",
            machine.arg(0), machine.arg(1), machine.arg(2),
            mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
        ))
        return self.answers["format"]

    def report(self, machine):
        mu = machine.mu
        self.events.append((
            "report",
            *(machine.arg(i) for i in range(6)),
            mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_ECX),
            mu.reg_read(UC_X86_REG_EDX),
            machine.r32(machine.arg(3)),
        ))
        return self.answers["report"]

    def check_cookie(self, machine):
        self.events.append(("cookie", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.answers["cookie"]

    def run(self, args, entry_esi):
        """Call FUN_0041cfb0 with its `ARG_WORDS` words; return what it did and
        left behind.  The stack below the arguments keeps a pattern."""
        machine = self.machine
        self.events = []
        self.answers = {
            "format": self.rng.getrandbits(32),
            "report": self.rng.getrandbits(32),
            "cookie": self.rng.getrandbits(32),
        }
        base = SP_INIT - PREFILL
        machine.mu.mem_write(base, PATTERN)
        fatal = False
        try:
            machine.call(FUNC, *args, regs={"esi": entry_esi}, limit=CALL_LIMIT)
        except RuntimeError:
            fatal = True
        entry_esp = SP_INIT - 4 * (ARG_WORDS + 1)     # where emu.call leaves RET_MAGIC
        ebp = entry_esp - 4
        return {
            "events": tuple(self.events),
            "returned": None if fatal else machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "buffer": bytes(machine.read(ebp - FRAME, BUFFER))
            == PATTERN[ebp - FRAME - base:ebp - FRAME - base + BUFFER],
            "bottom_slot": machine.r32(ebp - FRAME - 4),
            "ebp_slot": machine.r32(entry_esp - 4),
            "cookie_slot": machine.r32(ebp - 4),
            "args": tuple(machine.r32(entry_esp + 4 + 4 * i) for i in range(ARG_WORDS)),
            "cookie_dword": machine.r32(COOKIE_SLOT),
            "fatal": fatal,
        }


def fixed_cases():
    """Seven words each: the zero word, the smallest non-zero, the extremes of a
    signed and an unsigned dword, and one case per position carrying a mark."""
    mark = 0x5A5A5A5A
    cases = [
        (0, 0, 0, 0, 0, 0, 0),                                     # every word zero
        (1, 0, 0, 0, 0, 0, 0),                                     # the smallest non-zero
        (0, 1, 2, 3, 4, 5, 6),                                     # the words in order
        (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF,
         0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF),
        (0x80000000, 0x80000000, 0x80000000, 0x80000000,
         0x80000000, 0x80000000, 0x80000000),                      # the top bit set
        (0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF,
         0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF),                      # the largest positive
        (0x11111111, 0x22222222, 0x33333333, 0x44444444,
         0x55555555, 0x66666666, 0x77777777),
    ]
    for position in range(ARG_WORDS):
        cases.append(tuple(mark if i == position else 0 for i in range(ARG_WORDS)))
    return cases


def random_case(rng):
    args = tuple(rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                             rng.getrandbits(32)]) for _ in range(ARG_WORDS))
    entry_esi = rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                            rng.getrandbits(32)])
    return (args, entry_esi)


def model(case, answers, mutation=None):
    """What FUN_0041cfb0 should do, from the disassembly only.  The expected
    values come from the inputs and the hook answers, never from the hook log."""
    args, entry_esi = case
    entry_esp = SP_INIT - 4 * (ARG_WORDS + 1)     # where emu.call leaves RET_MAGIC
    ebp = entry_esp - 4                           # PUSH EBP; MOV EBP,ESP
    buffer = ebp - FRAME
    base = SP_INIT - PREFILL
    offset = buffer - base
    words = ebp + 0x20                            # LEA EAX,[EBP+0x20]: an address, not a word
    format_args = (buffer, args[5], words)        # PUSH EAX; PUSH ECX; PUSH EDX
    report_args = (args[0], args[1], args[2], buffer, args[3], args[4])
    cookie = COOKIE_VALUE                         # [EBP-0x4] ^ EBP, the cookie xorred back
    if mutation == "format_arg_order":
        format_args = (buffer, args[6], args[5])           # bug: the last two exchanged
    elif mutation == "format_takes_a5":
        format_args = (buffer, args[4], words)             # bug: the 5th word, not the 6th
    elif mutation == "format_buffer_at_frame_base":
        format_args = (ebp, args[5], words)                # bug: EBP instead of EBP-0x404
    elif mutation == "format_words_is_a_value":
        format_args = (buffer, args[5], args[6])           # bug: the word, not its address
    elif mutation == "report_drops_first":
        report_args = (args[1], args[2], args[3], buffer, args[4], args[5])
    elif mutation == "report_last_is_a6":
        report_args = (*report_args[:5], args[5])          # bug: the formatter's size word
    elif mutation == "report_detail_at_frame_base":
        report_args = (*report_args[:3], ebp, args[3], args[4])
    elif mutation == "cookie_not_recomputed":
        cookie = 0                                        # bug: the raw cookie dword
    detail = int.from_bytes(PATTERN[report_args[3] - base:report_args[3] - base + 4], "little")
    events = [
        ("format", *format_args, args[5], buffer),
        ("report", *report_args, args[2], args[0], buffer, detail),
        ("cookie", cookie),
    ]
    if mutation == "report_before_format":
        events = [events[1], events[0], events[2]]        # bug: the two calls exchanged
    return {
        "events": tuple(events),
        "returned": {"return_zero": 0,
                     "return_format_value": answers["format"],
                     "return_report_value": answers["report"]}.get(mutation, answers["cookie"]),
        "eip": emu.RET_MAGIC,
        "esp": {"esp_args_cleaned": entry_esp + 4 * ARG_WORDS,
                "frame_not_popped": entry_esp}.get(mutation, entry_esp + 4),
        "esi": 0 if mutation == "esi_clobbered" else entry_esi,
        "buffer": not (mutation == "buffer_written"),
        "bottom_slot": {"bottom_slot_zero": 0,
                        "bottom_slot_is_esi": entry_esi}.get(mutation, COOKIE_CALL_NEXT),
        "ebp_slot": 1 if mutation == "ebp_slot_written" else 0,
        "cookie_slot": 0 if mutation == "cookie_slot_zero" else COOKIE_VALUE ^ ebp,
        "args": tuple(0 if mutation == "arg_word_written" else word for word in args),
        "cookie_dword": COOKIE_VALUE,
        "fatal": False,
    }


MUTATIONS = (
    "format_arg_order", "format_takes_a5", "format_buffer_at_frame_base",
    "report_drops_first", "report_last_is_a6", "report_detail_at_frame_base",
    "report_before_format", "cookie_not_recomputed", "return_zero",
    "return_format_value", "return_report_value", "format_words_is_a_value",
    "esp_args_cleaned", "frame_not_popped", "esi_clobbered", "bottom_slot_zero", "bottom_slot_is_esi",
    "ebp_slot_written", "cookie_slot_zero", "buffer_written", "arg_word_written",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = [(case, 0x12345678 if index % 2 else 0) for index, case in enumerate(fixed_cases())]
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, rig.answers, mutation)
        for key in ("events", "returned", "eip", "esp", "esi", "buffer", "ebp_slot",
                    "bottom_slot", "cookie_slot", "args", "cookie_dword", "fatal"):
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