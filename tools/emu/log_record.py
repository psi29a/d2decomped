# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00410700 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python log_record.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00410700

`FUN_00410700` is the log-record wrapper at `0x410700`:

    PUSH EBP; MOV EBP,ESP
    MOV EAX,[EBP+0x8]; TEST EAX,EAX; JNZ 0x410729
    PUSH 0x162; CALL FUN_00408090; PUSH EAX; PUSH 0x6cc837; CALL FUN_00408a60
    ADD ESP,0xc; PUSH -0x1; CALL FUN_00681e09
    0x410729: LEA ECX,[EBP+0xc]; PUSH ECX; PUSH EAX; PUSH 0x0; XOR EDX,EDX
    MOV ECX,0x6cc837; CALL FUN_00410340; POP EBP; RET

Every case runs game.exe's own code with the four callees hooked; no callee is
simulated.  Each hook answers a fresh random value per case and the model has
to propagate it.  The hook of `FUN_00681e09` raises `Fatal`, because the real
function exits the process and never returns to `0x410729`.

The observables of a case are the ordered events of the four hooks (with the
registers and stack words the callee receives), whether the function returned
and with which EAX, the ESP after the `ret`, the dword the third stack word
points at, and two sentinels: a heap buffer and the caller's second stack word
(the slot `[EBP+0xc]` names).  `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x410700
LOG_OBJECT = 0x6CC837          # ECX of the log call and the diagnostic's first word
LINE_ID = 0x162                # PUSH 0x162 before FUN_00408090
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts


class Fatal(Exception):
    """Raised by the hooked FUN_00681e09: the real function exits."""


class Rig:
    """One emulator with the four callees hooked; each case re-rolls the
    values those hooks answer with."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        machine = self.machine
        machine.hook(0x408090, self.assert_caller, 0)     # the caller cleans its pushes
        machine.hook(0x408A60, self.diagnostic, 0)
        machine.hook(0x681E09, self.exit_fatal, 0)
        machine.hook(0x410340, self.log_record, 3)        # RET 0xc at 0x410539

    def assert_caller(self, machine):
        self.events.append(("caller", machine.arg(0)))
        return self.answers["caller"]

    def diagnostic(self, machine):
        self.events.append(("diagnostic", machine.arg(0), machine.arg(1)))
        return self.answers["diagnostic"]

    def exit_fatal(self, machine):
        self.events.append(("exit", machine.arg(0)))
        raise Fatal()

    def log_record(self, machine):
        mu = machine.mu
        self.events.append((
            "log",
            mu.reg_read(UC_X86_REG_ECX),
            mu.reg_read(UC_X86_REG_EDX),
            mu.reg_read(UC_X86_REG_EAX),
            machine.arg(0), machine.arg(1), machine.arg(2),
            machine.r32(machine.arg(2)),
        ))
        return self.answers["log"]

    def run(self, arg1, extra, entry_eax, entry_ecx, entry_edx):
        """Call FUN_00410700; return what it did and left behind.  `extra` are
        the words the caller pushes after arg1 (the varargs the `LEA` names)."""
        machine = self.machine
        self.events = []
        self.answers = {
            "caller": self.rng.getrandbits(32),
            "diagnostic": self.rng.getrandbits(32),
            "log": self.rng.getrandbits(32),
        }
        # The slot [EBP+0xc] names: the caller's second word when there is one,
        # else a sentinel written above the pushed arguments.
        slot = SP_INIT - 4 * len(extra)
        slot_value = extra[0] if extra else 0x5A5A5A5A
        machine.w32(slot, slot_value)
        buffer = machine.alloc(16)
        pattern = bytes((i * 7 + 3) & 0xFF for i in range(16))
        machine.mu.mem_write(buffer, pattern)
        fatal = False
        try:
            machine.call(FUNC, arg1, *extra, ecx=entry_ecx, edx=entry_edx,
                         regs={"eax": entry_eax}, limit=CALL_LIMIT)
        except Fatal:
            fatal = True
        return {
            "events": tuple(self.events),
            "returned": None if fatal else machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "slot": machine.r32(slot),
            "buffer": bytes(machine.read(buffer, 16)) == pattern,
            "slot_value": slot_value,
        }


def fixed_cases():
    """(arg1, extra, entry eax, entry ecx, entry edx).  Both sides of the zero
    test, the extreme words, and three vararg counts."""
    return [
        (0, (0x11111111,), 0x22222222, 0x33333333, 0x44444444),   # the internal error
        (0, (), 0xDEADBEEF, 0, 0),
        (1, (0x77777777,), 0, 0x1234, 0x5678),                     # the smallest non-zero
        (1, (), 0, 0, 0),
        (0x7FFFFFFF, (1, 2, 3), 0x99999999, 0, 0),                 # three varargs
        (0x80000000, (0x80000000,), 0, 0, 0),                      # the top bit set
        (0xFFFFFFFF, (0xFFFFFFFF,), 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF),
        (0x5A5A5A5A, (0x5A5A5A5A, 0x13579BDF), 0, 0, 0),
    ]


def random_case(rng):
    arg1 = rng.choice([0, 1, rng.getrandbits(32)])
    extra = tuple(rng.getrandbits(32) for _ in range(rng.randint(0, 3)))
    return (arg1, extra, rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32))


def model(case, answers, mutation=None):
    """What FUN_00410700 should do, from the disassembly only.  The expected
    values are built from the inputs and the hook answers, never from the log."""
    arg1, extra, entry_eax, entry_ecx, entry_edx = case
    entry_esp = SP_INIT - 4 * (len(extra) + 2)      # where emu.call leaves RET_MAGIC
    if arg1 == 0:
        # TEST EAX,EAX; JNZ 0x410729 falls through: the internal error, then exit.
        line, first, status = LINE_ID, LOG_OBJECT, 0xFFFFFFFF
        if mutation == "wrong_line_id":
            line = 0x12B                             # bug: log_printf's line id
        elif mutation == "diagnostic_swapped":
            first = answers["caller"]                # bug: the two words exchanged
        elif mutation == "exit_code_zero":
            status = 0                               # bug: exit(0) instead of exit(-1)
        events = [] if mutation == "no_fatal_on_zero" else [
            ("caller", line),
            ("diagnostic", first, answers["caller"]),
            ("exit", status),
        ]
        return {
            "events": tuple(events),
            "returned": None,
            # ESP where the exit hook fires: EBP frame plus the line push and the call.
            "esp": entry_esp - 12,
            "slot": extra[0] if extra else 0x5A5A5A5A,
            "buffer": True,
        }
    if mutation == "fatal_on_nonzero":
        return {                                     # bug: the non-zero arm takes the error
            "events": (("caller", LINE_ID), ("diagnostic", LOG_OBJECT, answers["caller"]),
                       ("exit", 0xFFFFFFFF)),
            "returned": None,
            "esp": entry_esp - 12,
            "slot": extra[0] if extra else 0x5A5A5A5A, "buffer": True,
        }
    # The log call: ECX the log object, EDX 0, EAX arg1, stack 0 / arg1 / &[EBP+0xc].
    ecx = LOG_OBJECT
    edx = 0
    value = arg1
    first_word = 0
    varargs = entry_esp + 8
    if mutation == "edx_from_printf":
        edx = 1                                      # bug: log_printf passes 1
    elif mutation == "first_stack_one":
        first_word = 1                               # bug: log_printf passes 1
    elif mutation == "va_offset_0x10":
        varargs = entry_esp + 0xC                    # bug: log_printf_to's offset
    elif mutation == "value_is_entry_eax":
        value = entry_eax                            # bug: the entry EAX, not arg1
    slot_value = extra[0] if extra else 0x5A5A5A5A
    slot = slot_value
    buffer = True
    esp = entry_esp + 4
    returned = answers["log"]
    if mutation == "writes_va_slot":
        slot = 0                                     # bug: claims a write through the pointer
    elif mutation == "writes_heap":
        buffer = False                               # bug: claims the buffer changed
    elif mutation == "frame_not_popped":
        esp = entry_esp                              # bug: the callee's RET 0xc ignored
    elif mutation == "return_zero":
        returned = 0                                 # bug: EAX at the ret is 0
    return {
        "events": (("log", ecx, edx, value, first_word, value, varargs, slot_value),),
        "returned": returned,
        "esp": esp,
        "slot": slot,
        "buffer": buffer,
    }


MUTATIONS = (
    "fatal_on_nonzero", "no_fatal_on_zero", "wrong_line_id", "diagnostic_swapped",
    "exit_code_zero", "edx_from_printf", "first_stack_one", "va_offset_0x10",
    "value_is_entry_eax", "return_zero", "writes_va_slot", "writes_heap",
    "frame_not_popped",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, rig.answers, mutation)
        for key in ("events", "returned", "esp", "slot", "buffer"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if want["returned"] is not None and got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if want["returned"] is None and got["eip"] == emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} returned although the model exits"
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()