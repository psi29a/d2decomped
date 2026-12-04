# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00413510 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python str_find_char_pick.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00413510

`FUN_00413510` (`0x413510..0x41354d`, 26 instructions) takes three stack
arguments — the string `S` (`[EBP+8]`), the byte `c` (`[EBP+0xc]`) and the
selector `last` (`[EBP+0x10]`) — and `ret 0xc`:

    PUSH EBP; MOV EBP,ESP
    ECX = S; EAX = -S; SBB EAX,EAX; JNZ 0x41352b       ; the null test
    PUSH 0x57; CALL FUN_0041c340; XOR EAX,EAX; POP EBP; RET 0xc
    0x41352b: CMP dword ptr [EBP+0x10],0; JZ 0x41353f
    EAX = c; PUSH EAX; PUSH ECX; CALL FUN_004134d0; POP EBP; RET 0xc
    0x41353f: EDX = c; PUSH EDX; PUSH ECX; CALL FUN_00413490; POP EBP; RET 0xc

`FUN_00413490` is `str_find_char` (RET 0x8) and `FUN_004134d0` is its
last-match twin (RET 0x8).  Both take the stack pair (S, c) and are hooked
here; each answers a fresh nonzero random value per case that the model
propagates.  `FUN_0041c340` is Storm's set-last-error (RET 0x4); it is hooked
too, so its argument reaches no store and its answer is dropped by the
`XOR EAX,EAX`.

The function stores nothing itself: with the three callees hooked, the string
buffer, a second heap buffer, the three incoming stack words and the global
`0x7790f4` (where the real `FUN_0041c340` stores its argument) all keep their
value.  The observables of a case are the ordered hook events (which scanner
ran, the two stack words it received, the ESP it saw), the returned EAX, EIP
and the ESP after the `ret`, and those sentinels.  `--mutation-check` plants
one defect at a time in the model and requires each of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x413510
SCAN_FIRST = 0x413490          # str_find_char: RET 0x8 at 0x4134a8 and 0x4134c5
SCAN_LAST = 0x4134D0           # the last-match scan: RET 0x8 at 0x4134e8 and 0x41350b
SET_LAST_ERROR = 0x41C340      # RET 0x4 at 0x41353
ERROR_CODE = 0x57              # PUSH 0x57 at 0x41351e
ERROR_GLOBAL = 0x7790F4        # the dword FUN_0041c340 stores its argument in
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 16       # three stack arguments plus the return address
PATTERN = bytes((i * 7 + 3) & 0xFF for i in range(16))
KEYS = ("events", "returned", "esp", "string", "guard", "slots", "error_global")


class Rig:
    """One emulator with the three callees hooked; each case re-rolls the
    nonzero values those hooks answer with."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        self.error_global = 0
        self.entry_esp = ENTRY_ESP
        machine = self.machine
        machine.hook(SCAN_FIRST, self.scanner("first"), 2)
        machine.hook(SCAN_LAST, self.scanner("last"), 2)
        machine.hook(SET_LAST_ERROR, self.set_last_error, 1)

    def scanner(self, name):
        def handler(machine):
            self.events.append((name, machine.arg(0), machine.arg(1),
                                machine.mu.reg_read(UC_X86_REG_ESP) - self.entry_esp))
            return self.answers[name]
        return handler

    def set_last_error(self, machine):
        self.events.append(("error", machine.arg(0),
                            machine.mu.reg_read(UC_X86_REG_ESP) - self.entry_esp))
        return self.answers["error"]

    def run(self, string, char, last):
        """Call FUN_00413510; return what it did and left behind."""
        machine = self.machine
        self.events = []
        self.answers = {name: self.rng.randrange(1, 1 << 32)
                        for name in ("first", "last", "error")}
        self.error_global = self.rng.randrange(1, 1 << 32)
        machine.w32(ERROR_GLOBAL, self.error_global)
        buffer = machine.alloc(16)
        guard = machine.alloc(16)
        machine.mu.mem_write(buffer, PATTERN)
        machine.mu.mem_write(guard, PATTERN)
        slots = tuple(ENTRY_ESP + 4 * i for i in (1, 2, 3))
        machine.call(FUNC, string, char, last, ecx=0x13579BDF, edx=0x2468ACE0,
                     limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "events": tuple(self.events),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "string": bytes(machine.read(buffer, 16)) == PATTERN,
            "guard": bytes(machine.read(guard, 16)) == PATTERN,
            "slots": tuple(machine.r32(slot) for slot in slots),
            "error_global": machine.r32(ERROR_GLOBAL),
        }


def fixed_cases():
    """(string, char, last): both sides of the null test, both selector arms
    with `c` zero and nonzero, and the extreme words."""
    return [
        (0, 0x5C, 0),                       # the null string, the selector either way
        (0, 0, 1),
        (1, 0, 0),                          # the smallest non-zero string
        (1, 0x5C, 1),
        (0x13579BDF, 0, 0),                 # selector 0 with c 0: the first scan
        (0x13579BDF, 0, 1),                 # selector 1 with c 0: the last scan
        (0x7FFFFFFF, 0x5C, 0x7FFFFFFF),
        (0x80000000, 0x2D, 0x80000000),
        (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF),
    ]


def random_case(rng):
    string = rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.randrange(1, 1 << 32)])
    char = rng.choice([0, 0x2D, 0x30, 0x5C, rng.getrandbits(32)])
    last = rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.getrandbits(32)])
    return (string, char, last)


def model(case, answers, mutation=None):
    """What FUN_00413510 should do, from the disassembly only.  The expected
    values come from the inputs and the hook answers, never from the log."""
    string, char, last = case
    null = string == 0
    if mutation == "error_on_nonzero":
        null = not null                                   # bug: the null test inverted
    if null:
        code = 0x56 if mutation == "wrong_error_code" else ERROR_CODE
        delta = -8 if mutation == "error_esp_up4" else -12
        events = () if mutation == "no_error_call" else (("error", code, delta),)
        returned = answers["error"] if mutation == "return_error_answer" else 0
        result = {"events": events, "returned": returned, "esp": ENTRY_ESP + 16}
    else:
        use_last = last != 0
        if mutation == "selector_inverted":
            use_last = not use_last                       # bug: the arms exchanged
        elif mutation == "selector_is_char":
            use_last = char != 0                          # bug: the second word selects
        elif mutation == "always_first":
            use_last = False                              # bug: the last arm is dropped
        elif mutation == "always_last":
            use_last = True                               # bug: the first arm is dropped
        name = "last" if use_last else "first"
        # c is pushed first and S second, so the callee reads S at arg(0), c at arg(1).
        first_word, second_word = string, char
        if mutation == "args_swapped":
            first_word, second_word = char, string        # bug: the two words exchanged
        result = {
            "events": ((name, first_word, second_word, -16),),
            "returned": 0 if mutation == "return_zero" else answers[name],
            "esp": ENTRY_ESP + (8 if mutation == "cleanup_0x8" else
                                12 if mutation == "frame_not_popped" else 16),
        }
    # None means "unchanged": the run's own value, set fresh per case.
    result.update({"string": True, "guard": True, "slots": (string, char, last),
                   "error_global": None})
    if mutation == "writes_string":
        result["string"] = False                          # bug: claims the string changed
    elif mutation == "writes_guard":
        result["guard"] = False                           # bug: claims the guard buffer changed
    elif mutation == "writes_slot":
        result["slots"] = (0, char, last)                 # bug: claims a store through [EBP+8]
    elif mutation == "writes_error_global":
        result["error_global"] = ERROR_CODE               # bug: claims the store happened here
    return result


MUTATIONS = (
    "error_on_nonzero", "no_error_call", "wrong_error_code", "return_error_answer",
    "error_esp_up4", "selector_inverted", "selector_is_char", "always_first",
    "always_last", "args_swapped", "return_zero", "cleanup_0x8", "frame_not_popped",
    "writes_string", "writes_guard", "writes_slot", "writes_error_global",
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
        if want["error_global"] is None:
            want["error_global"] = rig.error_global
        for key in KEYS:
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (str_find_char_pick)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()