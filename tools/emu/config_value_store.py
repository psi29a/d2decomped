# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's config value store, FUN_00415000.

    cd tools/emu
    (ulimit -v 8000000; timeout 600 .venv/bin/python -u config_value_store.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00415000

The write half of the guarded config forwarders, next to FUN_00414de0
(`config_value_load`, names.tsv). `SaveAndUnload`, `d2d_bnftp_get_patch` and two
helpers of the patch list end in it; the patch list writes the value `Patches`
under the subkey `Patch`.

Five stack words, cleaned with `RET 0x14`: subkey, value name, flags, data and a
data size. The guard folds four terms into EAX with `NEG`/`SBB` — subkey and
value name both non-null and their first bytes nonzero — and reports Storm error
0x57 through `FUN_0041c340` and answers 0 when the mask comes out zero. Both
strings are read before that branch, so a null pointer is input the body does not
survive. Past the guard a null data pointer becomes the empty string at
0x6cc837, the flags pick the registry value type (`REG_BINARY` 3, or `REG_MULTI_SZ`
7 when flag 0x80 is set, from `((flags & 0x80) | 0x60) >> 5`), and
`FUN_00414c70` (`reg_set_value`, names.tsv) gets the subkey in ECX, the value
name in EDX, the flags in EBX and the type, data and size on the stack. Both
callees are hooked here, so the oracle checks their arguments, the answer, the
`RET 0x14` stack and EBX, ESI and EBP kept.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x415000
GUARD = 0x41C340                            # the debug helper the guard calls
STORE = 0x414C70                            # FUN_00414c70, reg_set_value
GUARD_WORD = 0x57
DEFAULT_DATA = 0x6CC837                     # the empty string a null data becomes
FLAG_MULTI = 0x80
TYPE_BINARY, TYPE_MULTI = 3, 7
STACK_ARGS = 5
KEPT = ((UC_X86_REG_EBX, 0x5150), (UC_X86_REG_ESI, 0x61626364),
        (UC_X86_REG_EBP, 0x41424344))
SET_ANSWER = 1
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Case:
    """One store: the two strings, the flags, the data and its size."""

    def __init__(self, machine, subkey, name, flags, data, size, answer):
        self.subkey_text = machine.cstr(subkey)
        self.name_text = machine.cstr(name)
        self.subkey = subkey
        self.name = name
        self.flags = flags & 0xFFFFFFFF
        self.data = data & 0xFFFFFFFF
        self.size = size & 0xFFFFFFFF
        self.answer = answer & 0xFFFFFFFF


class World:
    """The rig: the guard helper and the registry write, both recorders."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.answer = SET_ANSWER
        machine.hook(GUARD, self.guard, 1)
        machine.hook(STORE, self.store, 3)

    def reset(self, case):
        self.calls = []
        self.answer = case.answer

    def guard(self, machine):
        self.calls.append(("GUARD", machine.arg(0)))
        return 0

    def store(self, machine):
        """The registry write: three registers and three stack words."""
        mu = machine.mu
        self.calls.append(("STORE", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                           mu.reg_read(UC_X86_REG_EBX), machine.arg(0), machine.arg(1),
                           machine.arg(2)))
        return self.answer


def entry_stack():
    """The ESP machine.call starts FUN_00415000 at: a return word plus five words."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + STACK_ARGS)


def value_type(flags):
    """The registry value type the body computes: 7 with flag 0x80, else 3."""
    return ((flags & FLAG_MULTI) | (TYPE_BINARY << 5)) >> 5


def model(case, claim=None):
    """The recorded calls and the answer, from the case alone."""
    empty_subkey = case.subkey_text == ""
    empty_name = case.name_text == ""
    if claim == "empty_subkey_allowed":
        empty_subkey = False
    if claim == "empty_name_allowed":
        empty_name = False
    if claim == "guard_checks_flags":
        empty_subkey = empty_subkey or case.flags == 0
    if claim == "guard_checks_size":
        empty_name = empty_name or case.size == 0
    if empty_subkey or empty_name:
        if claim != "guard_call_dropped":
            word = GUARD_WORD + 1 if claim == "guard_word_wrong" else GUARD_WORD
            calls = [("GUARD", word)]
        else:
            calls = []
        return calls, 1 if claim == "guard_answers_one" else 0

    data = case.data
    if data == 0:
        if claim == "default_data_dropped":
            data = 0
        elif claim == "default_data_wrong":
            data = case.subkey
        else:
            data = DEFAULT_DATA
    elif claim == "data_forward_wrong":
        data = case.size
    size = case.size
    if claim == "size_forward_wrong":
        size = case.data
    kind = value_type(case.flags)
    if claim == "type_always_binary":
        kind = TYPE_BINARY
    elif claim == "type_bit_wrong":
        kind = ((case.flags & 0x40) | (TYPE_BINARY << 5)) >> 5
    elif claim == "type_shift_wrong":
        kind = ((case.flags & FLAG_MULTI) | (TYPE_BINARY << 5)) >> 4
    ecx = case.name if claim == "subkey_forward_wrong" else case.subkey
    edx = case.subkey if claim == "name_forward_wrong" else case.name
    ebx = case.data if claim == "flags_forward_wrong" else case.flags
    calls = [("STORE", ecx, edx, ebx, kind, data, size)]
    if claim == "answer_zeroed":
        return calls, 0
    if claim == "answer_is_one":
        return calls, 1
    return calls, case.answer


CLAIMS = (
    "empty_subkey_allowed",
    "empty_name_allowed",
    "guard_checks_flags",
    "guard_checks_size",
    "guard_call_dropped",
    "guard_word_wrong",
    "guard_answers_one",
    "default_data_dropped",
    "default_data_wrong",
    "data_forward_wrong",
    "size_forward_wrong",
    "type_always_binary",
    "type_bit_wrong",
    "type_shift_wrong",
    "subkey_forward_wrong",
    "name_forward_wrong",
    "flags_forward_wrong",
    "answer_zeroed",
    "answer_is_one",
)


def fixed_cases(machine):
    """Cases: both guard legs, the two value types and the forwarding."""
    sub = machine.put(b"Patch\0")
    val = machine.put(b"Patches\0")
    blank = machine.put(b"\0")
    data = machine.put(b"abc\0")
    return [
        Case(machine, sub, val, 0x82, data, 3, SET_ANSWER),
        Case(machine, sub, val, 0x102, data, 3, SET_ANSWER),
        Case(machine, sub, val, 0, data, 3, SET_ANSWER),
        Case(machine, sub, val, 0x42, data, 3, SET_ANSWER),
        Case(machine, sub, val, 0x82, 0, 3, SET_ANSWER),
        Case(machine, sub, val, 0x82, data, 0, SET_ANSWER),
        Case(machine, blank, val, 0x82, data, 3, 0),
        Case(machine, sub, blank, 0x82, data, 3, 0),
        Case(machine, blank, blank, 0x82, data, 3, 0),
        Case(machine, sub, val, 0x82, data, 3, 0),
        Case(machine, sub, val, 0x82, data, 3, 2),
        Case(machine, sub, val, 0x82, data, 0xFFFFFFFF, SET_ANSWER),
    ]


def random_cases(rng, machine, count):
    cases = []
    for _ in range(count):
        sub = rng.choice([machine.put(b"Patch\0"), machine.put(b"\0"),
                          machine.put(b"Configuration\0")])
        val = rng.choice([machine.put(b"Patches\0"), machine.put(b"\0"),
                          machine.put(b"Name\0")])
        cases.append(Case(machine, sub, val,
                          rng.choice([0, 0x80, 0x82, 0x102, 0x42, rng.getrandbits(8)]),
                          rng.choice([0, machine.put(b"abc\0"), rng.getrandbits(20)]),
                          rng.choice([0, 1, 3, rng.getrandbits(16)]),
                          rng.randrange(3)))
    return cases


def describe(case):
    return (f"subkey={case.subkey_text!r} name={case.name_text!r} flags={case.flags:#x} "
            f"data={case.data:#x} size={case.size:#x}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.reset(case)
    sp = entry_stack()
    calls, want_answer = model(case, claim)
    answer = machine.call(ADDR, case.subkey, case.name, case.flags, case.data, case.size,
                          limit=CALL_LIMIT,
                          regs={"ebx": KEPT[0][1], "esi": KEPT[1][1], "ebp": KEPT[2][1]})
    diffs = []
    if world.calls != calls:
        diffs.append(f"the calls were {world.calls}, the model wants {calls}")
    if answer != want_answer:
        diffs.append(f"the answer was {answer:#x}, the model wants {want_answer:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4 + 4 * STACK_ARGS:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4 + 4 * STACK_ARGS:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in KEPT:
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register {register:#x} moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_00415000 config_value_store")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_00415000.{claim}")
            print(f"caught FUN_00415000.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()