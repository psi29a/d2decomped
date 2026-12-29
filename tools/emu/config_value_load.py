# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's config value load, FUN_00414de0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u config_value_load.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00414de0

gateway-ini.md:161 names this as the read entry point behind
`GetGatewayList("Configuration", ...)`, used in two phases: a size, then the data.
It is a guarded forwarder onto `FUN_00414b00` (`reg_load_value`, names.tsv).

Six stack words, cleaned with `RET 0x18`: subkey, value name, flags, data buffer,
buffer size and a size in/out pointer. The guard folds four terms into EAX with
`NEG`/`SBB` — subkey and value name both non-null, and the first byte of each
nonzero — and reports Storm error 0x57 through `FUN_0041c340` and answers 0 when
the mask comes out zero. Both strings are read before that branch, so a null
pointer is input the body does not survive. Past the guard the size pointer
defaults to the stack slot holding the subkey, and the registry helper gets the
address of the value name slot as its type out, the data buffer, the value name,
the subkey, the flags and the buffer size. Both callees are hooked here, so the
oracle checks their arguments, the answer, the `RET 0x18` stack and EBX, ESI, EDI
and EBP kept.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x414DE0
GUARD = 0x41C340                         # the debug helper the guard calls
LOAD = 0x414B00                          # FUN_00414b00, reg_load_value
GUARD_WORD = 0x57
FLAGS_IN, DATA_IN, SIZE_IN = 0x82, 0x2A0000, 0x82
LOAD_ANSWER = 1
STACK_ARGS = 6
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x61626364, 0x71727374, 0x41424344
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Case:
    """One load: the two strings, the three words and the answer reg_load_value gives."""

    def __init__(self, machine, subkey, name, flags, data, size, size_ptr, answer):
        self.subkey_text = machine.cstr(subkey) if subkey else ""
        self.name_text = machine.cstr(name) if name else ""
        self.subkey = subkey
        self.name = name
        self.flags = flags & 0xFFFFFFFF
        self.data = data & 0xFFFFFFFF
        self.size = size & 0xFFFFFFFF
        self.size_ptr = size_ptr & 0xFFFFFFFF
        self.answer = answer & 0xFFFFFFFF


class World:
    """The rig: the guard helper and the registry read, both recorders."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.answer = LOAD_ANSWER
        machine.hook(GUARD, self.guard, 1)
        machine.hook(LOAD, self.load, 3)

    def reset(self, case):
        self.calls = []
        self.answer = case.answer

    def guard(self, machine):
        self.calls.append(("GUARD", machine.arg(0)))
        return 0

    def load(self, machine):
        """The registry read: four registers and three stack words."""
        mu = machine.mu
        self.calls.append(("LOAD", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                           mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_ESI),
                           machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.answer


def entry_stack():
    """The ESP machine.call starts FUN_00414de0 at: a return word plus six stack args."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + STACK_ARGS)


def slots(sp):
    """The frame addresses the wrapper hands on: its own argument slots."""
    return sp + 4, sp + 8                 # &arg0 (the default size pointer) and &arg1


def model(case, claim=None, sp=0):
    """The recorded calls and the answer, from the case alone."""
    first, second = slots(sp)
    empty_subkey = case.subkey_text == ""
    empty_name = case.name_text == ""
    if claim == "empty_subkey_allowed":
        empty_subkey = False
    if claim == "empty_name_allowed":
        empty_name = False
    if claim == "guard_checks_size_pointer":
        empty_subkey = empty_subkey or case.size_ptr == 0
    if claim == "guard_checks_data":
        empty_name = empty_name or case.data == 0
    if empty_subkey or empty_name:
        if claim != "guard_call_dropped":
            calls = [("GUARD", GUARD_WORD if claim != "guard_word_wrong" else GUARD_WORD + 1)]
        else:
            calls = []
        return calls, 1 if claim == "guard_answers_one" else 0

    if claim == "size_pointer_dropped":
        size = 0
    elif claim == "size_pointer_buffer_size":
        size = case.size
    elif case.size_ptr:
        size = case.size_ptr
    elif claim == "size_pointer_default_wrong":
        size = second
    else:
        size = first
    ecx = first if claim == "type_out_address_wrong" else second
    edx = case.flags if claim == "data_forward_wrong" else case.data
    ebx = case.subkey if claim == "name_forward_wrong" else case.name
    subkey = 0 if claim == "subkey_not_forwarded" else case.subkey
    flags, buffer_size = case.flags, case.size
    if claim == "stack_words_swapped":
        flags, buffer_size = buffer_size, flags
    calls = [("LOAD", ecx, edx, ebx, size, subkey, flags, buffer_size)]
    if claim == "answer_zeroed":
        return calls, 0
    if claim == "answer_is_one":
        return calls, 1
    return calls, case.answer


CLAIMS = (
    "empty_subkey_allowed",
    "empty_name_allowed",
    "guard_checks_size_pointer",
    "guard_checks_data",
    "guard_call_dropped",
    "guard_word_wrong",
    "guard_answers_one",
    "size_pointer_dropped",
    "size_pointer_default_wrong",
    "size_pointer_buffer_size",
    "type_out_address_wrong",
    "data_forward_wrong",
    "name_forward_wrong",
    "subkey_not_forwarded",
    "stack_words_swapped",
    "answer_zeroed",
    "answer_is_one",
)


def fixed_cases(machine):
    """(name, Case): both guard legs, then the forwarding."""
    sub = machine.put(b"Configuration\0")
    val = machine.put(b"GatewayList\0")
    blank = machine.put(b"\0")
    return [
        ("both_set", Case(machine, sub, val, FLAGS_IN, DATA_IN, SIZE_IN, 0x2B0000, LOAD_ANSWER)),
        ("size_pointer_set", Case(machine, sub, val, FLAGS_IN, DATA_IN, 0, 0x2B0000, LOAD_ANSWER)),
        ("empty_subkey", Case(machine, blank, val, FLAGS_IN, DATA_IN, SIZE_IN, 0, 0)),
        ("empty_name", Case(machine, sub, blank, FLAGS_IN, DATA_IN, SIZE_IN, 0, 0)),
        ("both_empty", Case(machine, blank, blank, FLAGS_IN, DATA_IN, SIZE_IN, 0, 0)),
        ("size_pointer_null", Case(machine, sub, val, FLAGS_IN, DATA_IN, SIZE_IN, 0, LOAD_ANSWER)),
        ("flags_zero", Case(machine, sub, val, 0, DATA_IN, SIZE_IN, 0x2B0000, LOAD_ANSWER)),
        ("buffer_zero", Case(machine, sub, val, FLAGS_IN, DATA_IN, 0, 0x2B0000, 0)),
        ("data_null", Case(machine, sub, val, FLAGS_IN, 0, SIZE_IN, 0x2B0000, LOAD_ANSWER)),
        ("load_answers_zero", Case(machine, sub, val, FLAGS_IN, DATA_IN, SIZE_IN, 0, 0)),
        ("load_answers_two", Case(machine, sub, val, FLAGS_IN, DATA_IN, SIZE_IN, 0, 2)),
        ("name_equals_subkey", Case(machine, sub, sub, FLAGS_IN, DATA_IN, SIZE_IN, 0, LOAD_ANSWER)),
    ]


def random_cases(rng, machine, count):
    cases = []
    for _ in range(count):
        sub = rng.choice([machine.put(b"Configuration\0"), machine.put(b"\0"),
                          machine.put(b"GatewayList\0")])
        val = rng.choice([machine.put(b"GatewayList\0"), machine.put(b"\0"),
                          machine.put(b"Name\0")])
        cases.append(("random", Case(machine, sub, val, rng.getrandbits(8),
                                     rng.getrandbits(20), rng.choice([0, 0x82, 0x100]),
                                     rng.choice([0, 0x2B0000]), rng.randrange(3))))
    return cases


def describe(case):
    return (f"subkey={case.subkey_text!r} name={case.name_text!r} flags={case.flags:#x} "
            f"data={case.data:#x} size={case.size:#x} size_ptr={case.size_ptr:#x}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.reset(case)
    sp = entry_stack()
    calls, want_answer = model(case, claim, sp)
    answer = machine.call(ADDR, case.subkey, case.name, case.flags, case.data, case.size,
                          case.size_ptr, limit=CALL_LIMIT,
                          regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN})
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
    for register, want_value in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN),
                                 (UC_X86_REG_EDI, EDI_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the config value load of game.exe")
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
    cases = fixed_cases(machine)
    cases += random_cases(rng, machine, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_00414de0 config_value_load")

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
            print(f"caught FUN_00414de0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
