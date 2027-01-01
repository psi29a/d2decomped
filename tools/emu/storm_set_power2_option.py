# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00416570 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python storm_set_power2_option.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00416570

`FUN_00416570` (`0x416570..0x416596`, 15 instructions) takes one stack argument
— the dword `V` at `[EBP+8]` — and `ret 0x4`.  It tests `V` with the classic
power-of-two mask and stores it when the mask is clear:

    ECX = (V - 1) & V          ; LEA ECX,[V-1]; AND ECX,EAX
    NEG ECX; SBB ECX,ECX; NEG ECX; DEC ECX; JNZ 0x41658f
    (V - 1) & V == 0, so V is 0 or a power of two:
0x41658f  [0x708348] = V; POP EBP; RET 0x4     ; EAX is still V
    otherwise:
0x416584  PUSH 0x57; CALL FUN_0041c340; POP EBP; RET 0x4

The mask is the whole test: `V == 0` passes it on its own (`(0-1) & 0` is 0) and
so does `0x80000000` (`0x7FFFFFFF & 0x80000000` is 0); nothing rejects the sign
bit and nothing rounds `V` down, so the value that reaches `0x708348` is the
argument untouched.  `FUN_0041c340` (Storm's set-last-error, RET 0x4) is the only
callee and is hooked, so the code 0x57 reaches no store and its answer is what
comes back in EAX on the rejected path.

The option global `0x708348` is the store; the global `0x7790f4` the real setter
would write and the dword at `0x70834c` next to the option are watched and keep
their value, as does the incoming stack word.  The observables of a case are the
hook events, the option global, the returned EAX, EIP and the ESP after the
`ret`, and those sentinels.  `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught.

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
FUNC = 0x416570
SET_LAST_ERROR = 0x41C340      # RET 0x4; stores its argument at 0x7790f4
ERROR_CODE = 0x57              # PUSH 0x57 at 0x416584
OPTION_GLOBAL = 0x708348       # the dword the accepted value is stored in
NEIGHBOUR_GLOBAL = 0x70834C    # the dword after it: nothing else is stored
ERROR_GLOBAL = 0x7790F4        # where the real setter would store the code
MASK = 0xFFFFFFFF
HIGH_BIT = 0x80000000
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8        # one stack argument plus the return address
ESP_AT_ERROR = ENTRY_ESP - 12  # inside the callee: frame, code, return address
KEYS = ("events", "option", "returned", "esp", "neighbour", "error_global",
        "slot")


class Rig:
    """One emulator with FUN_0041c340 hooked; each case re-rolls the value that
    hook answers with, the option's previous value and the sentinels."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answer = 0
        self.prior = 0
        self.neighbour = 0
        self.error_global = 0
        self.entry_esp = ENTRY_ESP
        self.machine.hook(SET_LAST_ERROR, self.set_last_error, 1)

    def set_last_error(self, machine):
        self.events.append(("error", machine.arg(0),
                            machine.mu.reg_read(UC_X86_REG_ESP) - self.entry_esp))
        return self.answer

    def run(self, value):
        """Call FUN_00416570 on the dword `value`; return what it did."""
        machine = self.machine
        self.events = []
        self.answer = self.rng.randrange(1, 1 << 32)
        self.prior = self.rng.randrange(1, 1 << 32)
        self.neighbour = self.rng.randrange(1, 1 << 32)
        self.error_global = self.rng.randrange(1, 1 << 32)
        machine.w32(OPTION_GLOBAL, self.prior)
        machine.w32(NEIGHBOUR_GLOBAL, self.neighbour)
        machine.w32(ERROR_GLOBAL, self.error_global)
        machine.call(FUNC, value, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "events": tuple(self.events),
            "option": machine.r32(OPTION_GLOBAL),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "neighbour": machine.r32(NEIGHBOUR_GLOBAL),
            "error_global": machine.r32(ERROR_GLOBAL),
            "slot": machine.r32(ENTRY_ESP + 4) == value,
        }


def fixed_values():
    """The readings that separate the cases: 0, the powers of two, the sign bit
    and the values around them."""
    return [
        0x00000000,                            # the mask is clear: accepted
        0x00000001, 0x00000002, 0x00000004, 0x00000008, 0x00000010,
        0x00000020, 0x00000100, 0x00001000, 0x00010000, 0x00020000,
        0x00040000, 0x00100000, 0x01000000, 0x10000000, 0x40000000,
        0x80000000,                            # only the sign bit: still accepted
        0x00000003, 0x00000005, 0x00000006, 0x00000007, 0x00000009,
        0x0000000F, 0x00000011, 0x1FFFFFFF, 0x3FFFFFFF, 0x7FFFFFFF,
        0x80000001, 0x80000002, 0xC0000000, 0xE0000001, 0xFFFFFFFF,
        0x40000001, 0x6FFFFFFF,                # one below a power of two
    ]


def random_case(rng):
    if rng.random() < 0.4:
        return 1 << rng.randrange(0, 32)
    if rng.random() < 0.3:
        return rng.randrange(1, 1 << 32) & ~(1 << rng.randrange(0, 32))
    return rng.randrange(0, 1 << 32)


def model(value, prior, answer, mutation=None):
    """What FUN_00416570 should do, from the disassembly only."""
    clear = (value - 1) & MASK & value == 0
    if mutation == "zero_rejected":
        clear = clear and value != 0                 # bug: 0 is not a power of two
    elif mutation == "test_is_or":
        clear = (value | (value - 1)) & MASK == 0    # bug: OR for the AND
    elif mutation == "mask_off_by_one":
        clear = value & ((value + 1) & MASK) == 0    # bug: V & (V+1)
    elif mutation == "signed_high_bit":
        clear = clear and not value & HIGH_BIT       # bug: the sign bit rejects
    accepted = clear
    if mutation == "store_never":
        accepted = False                             # bug: the store is dropped
    result = {"events": (), "option": prior, "returned": value,
              "esp": ENTRY_ESP + 8, "neighbour": None, "error_global": None,
              "slot": True}
    if accepted:
        result["option"] = value
        result["returned"] = 0 if mutation == "return_dropped" else value
    else:
        code = 0x56 if mutation == "wrong_error_code" else ERROR_CODE
        delta = -8 if mutation == "error_esp_up4" else ESP_AT_ERROR - ENTRY_ESP
        result["events"] = () if mutation == "no_error_call" else (("error", code, delta),)
        result["returned"] = 0 if mutation == "error_answer_dropped" else answer
        if mutation == "store_also_on_error":
            result["option"] = value                 # bug: stored on both paths
    if mutation == "cleanup_plain_ret":
        result["esp"] = ENTRY_ESP + 4                # bug: RET 0x0
    if mutation == "writes_neighbour":
        result["neighbour"] = value                  # bug: claims 0x70834c moved
    return result


MUTATIONS = (
    "zero_rejected", "test_is_or", "mask_off_by_one", "signed_high_bit",
    "store_never", "store_also_on_error", "wrong_error_code", "no_error_call",
    "error_esp_up4", "return_dropped", "error_answer_dropped",
    "cleanup_plain_ret", "writes_neighbour",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed values then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    values = fixed_values()
    while len(values) < count:
        values.append(random_case(rng))
    for number, value in enumerate(values):
        got = rig.run(value)
        want = model(value, rig.prior, rig.answer, mutation)
        for key in KEYS:
            if want[key] is None:
                want[key] = getattr(rig, key)
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} value=0x{value:08x} {key}: "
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
    print(f"ok: {max(args.count, len(fixed_values()))} cases for FUN_{FUNC:08x} "
          f"(storm_set_power2_option)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()