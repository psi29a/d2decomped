# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00413AC0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python str_to_int_signed.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00413ac0

`FUN_00413AC0` (`0x413ac0..0x413b2a`, 44 instructions) takes one stack argument
— the string `S` (`[EBP+8]`) — and `ret 0x4`.  A null `S` runs `PUSH 0x57` /
`CALL FUN_0041c340` / `XOR EAX,EAX` and returns 0; otherwise it reads through
`S`:

    ESI = (byte [S] == 0x2d)                       ; CMP byte ptr [EDX],0x2d / SETZ AL
    if ESI: EDX += 1                               ; the '-' is skipped
    EAX = MOVSX byte [EDX] - 0x30; if EAX >= 0xa unsigned -> EAX = 0
    ECX = MOVSX byte [EDX+1] - 0x30; EDX += 1; if ECX >= 0xa unsigned -> the result is EAX
    loop: EDX += 1; EAX = (EAX*5)*2 + ECX; ECX = MOVSX byte [EDX] - 0x30; while ECX < 0xa
    if ESI: EAX = -EAX                             ; TEST ESI,ESI / NEG EAX (mod 2^32)

So the value is the run of ASCII digits that starts after an optional `-`,
accumulated in 32-bit arithmetic and negated when that `-` was there; a first
character that is not a digit gives 0, and a second character that is not a
digit leaves the first digit's value.  `FUN_0041c340` (Storm's set-last-error,
RET 0x4) is the only callee and is hooked, so its argument reaches no store and
its answer is dropped by the `XOR EAX,EAX`.

The function stores nothing: the string buffer, a guard buffer, the incoming
stack word and the global `0x7790f4` keep their value.  The observables of a
case are the hook events (the code and the ESP the error callee saw), the
returned EAX, EIP and the ESP after the `ret`, and those sentinels.  A case
reads its string through three kinds of argument — the null word, a heap block
and a fixed stack slot — so the read is proved to go through the argument, and
the null cases still watch the buffer the string would have been in.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught.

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
FUNC = 0x413AC0
SET_LAST_ERROR = 0x41C340      # RET 0x4 at 0x41353
ERROR_CODE = 0x57              # PUSH 0x57 at 0x413ace
ERROR_GLOBAL = 0x7790F4        # the dword FUN_0041c340 stores its argument in
MINUS = 0x2D                   # CMP byte ptr [EDX],0x2d
DIGIT_BASE = 0x30              # SUB EAX,0x30
DIGIT_COUNT = 0xA              # CMP EAX,0xa / JNC
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8        # one stack argument plus the return address
STACK_SLOT = SP_INIT - 0x400   # a stack word the rig fills, away from the frame
TAIL = bytes((i * 7 + 3) & 0xFF for i in range(32))
KEYS = ("events", "returned", "esp", "string", "tail", "slot", "error_global")


class Rig:
    """One emulator with FUN_0041c340 hooked; each case re-rolls the value that
    hook answers with and the value of the error global."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answer = 0
        self.error_global = 0
        self.entry_esp = ENTRY_ESP
        self.machine.hook(SET_LAST_ERROR, self.set_last_error, 1)

    def set_last_error(self, machine):
        self.events.append(("error", machine.arg(0),
                            machine.mu.reg_read(UC_X86_REG_ESP) - self.entry_esp))
        return self.answer

    def run(self, data, kind):
        """Call FUN_00413ac0 on the string `data`; return what it did."""
        machine = self.machine
        self.events = []
        self.answer = self.rng.randrange(1, 1 << 32)
        self.error_global = self.rng.randrange(1, 1 << 32)
        machine.w32(ERROR_GLOBAL, self.error_global)
        body = bytes(data) + b"\0" + TAIL
        if kind == "stack":
            address = STACK_SLOT
        else:
            address = machine.alloc(len(body))
        machine.mu.mem_write(address, body)
        watched = machine.read(address, len(body))
        guard = machine.alloc(len(TAIL))
        machine.mu.mem_write(guard, TAIL)
        slot = 0 if kind == "null" else address
        machine.call(FUNC, slot, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "events": tuple(self.events),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "string": machine.read(address, len(body)) == watched,
            "tail": bytes(machine.read(guard, len(TAIL))) == TAIL,
            "slot": machine.r32(ENTRY_ESP + 4) == slot,
            "error_global": machine.r32(ERROR_GLOBAL),
        }


def digit(byte, base=DIGIT_BASE, unsigned=True):
    """MOVSX of the byte, minus `base`, compared with 0xa: unsigned, a digit is
    base..base+9; signed, a negative difference also passes."""
    value = (byte if byte < 0x80 else byte - 0x100) - base
    return value if (0 <= value < DIGIT_COUNT if unsigned else value < DIGIT_COUNT) else None


def fixed_cases():
    """(data, kind): both sides of the null test, of the '-' test, of each of
    the three digit tests, and of the 32-bit wrap."""
    return [
        (b"", "null"),                            # the null word: Storm's last error
        (b"5", "null"),
        (b"", "heap"),                            # the empty string: no character at all
        (b"-", "heap"),                           # the sign with nothing after it
        (b"0", "heap"),                           # one digit, then the NUL
        (b"9", "heap"),
        (b"5x", "heap"),                          # the second character is not a digit
        (b"-5x", "heap"),
        (b"/5", "heap"),                          # 0x2f: one above '.'
        (b".5", "heap"),                          # 0x2e: one below '-'
        (b"0/9", "heap"),                         # 0x2f between two digits
        (b"9:8", "heap"),                         # 0x3a: one above '9'
        (b"\x2f", "heap"),
        (b"\x3a", "heap"),
        (b"\0", "heap"),                          # the NUL: 0 - 0x30 wraps
        (b"\x80", "heap"),                        # MOVSX makes the difference negative
        (b"\xff", "heap"),
        (b"\x7f", "heap"),
        (b"--5", "heap"),                         # the sign twice
        (b"12", "heap"),                          # the two-digit path
        (b"1234567890", "heap"),
        (b"4294967296", "heap"),                  # 2^32: the accumulation wraps to 0
        (b"4294967297", "heap"),
        (b"2147483648", "heap"),                  # 0x80000000
        (b"2147483649", "heap"),                  # just past it
        (b"-4294967297", "heap"),                 # the negation of a wrapped value
        (b"12345678901234567890123", "heap"),     # a long run, several wraps
        (b"5", "stack"),                          # the same readings from a stack slot
        (b"-7", "stack"),
        (b"", "stack"),
    ]


def random_case(rng):
    alphabet = b"0123456789-/:.+ \x00\x2f\x3a\x7f\x80\xff"
    data = bytes(rng.choice(alphabet) for _ in range(rng.randint(0, 14)))
    if rng.random() < 0.3:
        data = b"-" + data
    if rng.random() < 0.1:
        data += bytes(rng.choice(b"0123456789") for _ in range(rng.randint(10, 20)))
    return (data, rng.choice(["heap", "heap", "stack", "null"]))


def model(case, answer, mutation=None):
    """What FUN_00413ac0 should do, from the disassembly only."""
    data, kind = case
    null = kind == "null"
    if mutation == "error_on_nonnull":
        null = not null                                   # bug: the null test inverted
    # None means "unchanged": the run's own value, set fresh per case.
    result = {"events": (), "string": True, "tail": True, "slot": True,
              "error_global": None, "esp": ENTRY_ESP + 8}
    if null:
        code = 0x56 if mutation == "wrong_error_code" else ERROR_CODE
        delta = -8 if mutation == "error_esp_up4" else -12
        result["events"] = () if mutation == "no_error_call" else (("error", code, delta),)
        result["returned"] = answer if mutation == "return_error_answer" else 0
        if mutation == "cleanup_0x0":
            result["esp"] = ENTRY_ESP + 4                 # bug: a plain RET, no ADD ESP,4
    else:
        base = 0x2F if mutation == "digit_base_0x2f" else DIGIT_BASE
        unsigned = mutation != "digit_test_signed"
        chars = list(bytes(data)) + [0, 0]
        signed = chars[0] == MINUS
        if mutation == "sign_never":
            signed = False                                # bug: the NEG is dropped
        elif mutation == "sign_inverted":
            signed = not signed                           # bug: TEST/NEG the wrong flag
        elif mutation == "sign_from_second":
            signed = chars[1] == MINUS                    # bug: the wrong byte tested
        index = 0 if (mutation == "sign_not_skipped" or not signed) else 1
        first = digit(chars[index], base, unsigned)
        if first is None:
            value = MASK if mutation == "not_digit_is_minus_one" else 0
        else:
            value = first
            second = digit(chars[index + 1], base, unsigned)
            if second is None:
                if mutation == "second_digit_dropped":
                    value = 0                             # bug: keeps nothing at all
            else:
                value = (value * 10 + second) & MASK
                position = index + 2
                while position < len(chars):
                    more = digit(chars[position], base, unsigned)
                    if more is None:
                        break
                    value = value * 10 + more
                    if mutation != "no_wrap":
                        value &= MASK
                    position += 1
        if signed:
            value = (-value) & MASK
        result["returned"] = value
        if mutation == "cleanup_0x8":
            result["esp"] = ENTRY_ESP + 12                # bug: RET 0x8
    if mutation == "writes_string":
        result["string"] = False                          # bug: claims the string changed
    elif mutation == "writes_tail":
        result["tail"] = False                            # bug: claims the guard buffer changed
    elif mutation == "writes_slot":
        result["slot"] = False                            # bug: claims a store through [EBP+8]
    elif mutation == "writes_error_global":
        result["error_global"] = ERROR_CODE               # bug: claims the store happened here
    return result


MUTATIONS = (
    "error_on_nonnull", "no_error_call", "wrong_error_code", "return_error_answer",
    "error_esp_up4", "cleanup_0x0", "cleanup_0x8",
    "sign_never", "sign_inverted", "sign_from_second", "sign_not_skipped",
    "not_digit_is_minus_one", "second_digit_dropped", "no_wrap", "digit_base_0x2f",
    "digit_test_signed", "writes_string", "writes_tail", "writes_slot",
    "writes_error_global",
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
        want = model(case, rig.answer, mutation)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (str_to_int_signed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()