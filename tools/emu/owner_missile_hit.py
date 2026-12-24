# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's owner_missile_hit FUN_004ae3c0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python owner_missile_hit.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 004ae3c0

    004ae3c0  CALL 0x004639d0                ; the unit's owner, fastcall on ECX
    004ae3c5  TEST EAX,EAX
    004ae3c7  JZ 0x004ae3f8                  ; no owner: nothing happens
    004ae3c9  CMP dword ptr [EAX],0x3        ; the owner's own type word
    004ae3cc  JZ 0x004ae3ed                  ; a missile owner goes straight on
    004ae3ce  PUSH 0x161                     ; anything else is the internal-error path ...
    004ae3d3  CALL 0x00408090
    004ae3d8  PUSH EAX
    004ae3d9  PUSH 0x6cc837                  ; ... with line 0x161 and the empty string
    004ae3de  CALL 0x00408a60
    004ae3e3  ADD ESP,0xc
    004ae3e6  PUSH -0x1
    004ae3e8  CALL 0x00681e09                ; and the process ends there
    004ae3ed  PUSH 0x0                       ; one stack word, a zero
    004ae3ef  XOR EDX,EDX
    004ae3f1  MOV ECX,EAX                    ; the owner in ECX
    004ae3f3  CALL 0x004d2d70                ; the client's hit and explosion (missiles.md)
    004ae3f8  RET

(`Disasm 004AE3C0..004AE400`, 60 bytes, read on 2026-12-21; the entry ends at the `RET` of 0x4ae3f8
and `FUN_004ae400` starts there.) Fastcall ECX a unit, no argument of its own: it asks `FUN_004639d0`
for that unit's owner, returns without doing anything when the answer is null, and otherwise requires
the owner's first word to read 3 — a missile — raising the line-0x161 diagnostic on anything else. A
missile owner goes to `FUN_004d2d70(owner, 0)` behind one stack word; that callee ends `RET 0x4` at
0x4d304b and its siblings, so it pops the word itself.

Both callees are hooked: the owner getter with nothing to pop and the hit call with one stack word.
The line getter `FUN_00408090` runs for real (`MOV EAX,[ESP]; RET`, so it answers with its caller's own
return address) and the diagnostic `FUN_00408a60` is handed three words — the empty string, that return
address and the 0x161 the caller pushed — which its own `ADD ESP,0xc` then pops. The exit hook stops the
run at the call: game.exe ends the process there, so nothing after it runs, and the stack still carries
the word it was given (-1, sign-extended to 0xffffffff). ECX keeps the unit up to that point, since
`MOV ECX,EAX` comes after.

Callers: `XrefsTo 004ae3c0` lists 0x4af3ac inside `FUN_004af2e0` and 0x4af7f0 inside `FUN_004af6a0`;
collision.md:3145 already describes this shape, which is what the oracle checks.

The oracle plants an owner block of sentinels with a word in it and calls with a unit in ECX.
Observables: the log of what ran — the unit asked about, the diagnostic's line and string pointer, the
exit code, the hit call's three arguments — every byte of that owner block before and after, EAX (the
owner getter's answer when there was no hit call and the hooked callee's answer otherwise), ECX (the
owner by then), EDX, EBX/ESI/EDI/EBP/ESP/EIP. `--mutation-check` plants one defect at a time in the
model: `null_owner_not_stopping`, `type_test_dropped`, `type_test_inverted`, `diagnostic_line_wrong`,
`diagnostic_string_is_the_unit`, `exit_code_wrong`, `hit_call_skipped`, `hit_owner_argument_dropped`,
`hit_second_word_set`, `hit_stack_word_one`, `owner_block_touched`, `ecx_clobbered`, `edx_left_as_it_came`,
`ebx_clobbered`, `esi_clobbered`, `edi_clobbered` and `stack_imbalanced`.

d2d has no counterpart of this leaf compared here (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AE3C0                     # owner_missile_hit: fastcall ECX a unit, no stack words
OWNER_GETTER = 0x4639D0             # the unit's owner; nothing to pop
HIT_CALL = 0x4D2D70                 # the client's hit and explosion; one stack word it pops
DIAGNOSTIC = 0x408A60               # two words its caller pops
EXIT = 0x681E09                     # ends the process in game.exe
LINE_GETTER = 0x408090              # runs for real: MOV EAX,[ESP]; RET
MISSILE_TYPE_WORD = 3               # the owner's type word this function requires
DIAGNOSTIC_LINE = 0x161
STRING_ADDRESS = 0x6CC837           # the empty string this diagnostic names

# The registers a caller leaves behind. Nothing here saves any of them.
INCOMING_UNIT = 0xD00D5A
INCOMING_EBX = 0x0B1EBAAD
INCOMING_EDX = 0xBEEFBAAD
INCOMING_ESI = 0x5A5A00
INCOMING_EDI = 0x17EB00D1
INCOMING_EBP = 0x7FFE0000
HIT_ANSWER = 0xABCD1234             # what a hooked FUN_004d2d70 leaves in EAX
EXIT_ANSWER = 0xEAFACE01            # and what the exit hook stands in with
DIAGNOSTIC_SITE = 0x4AE3D8          # where the diagnostic is told the call comes from
EXIT_RETURNS_TO = 0x4AE3ED         # the instruction after that exit call, where the run stops

MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
CLOBBERED = 0xC1ABE7                # what a defect claims these registers hold at the end


def mask(value):
    return value & MASK32


class Case:
    """The unit in ECX, what the owner getter answers and that owner's first word."""

    def __init__(self, unit=INCOMING_UNIT, has_owner=True, type_word=MISSILE_TYPE_WORD,
                 hit_answer=HIT_ANSWER):
        self.unit = mask(unit)
        self.has_owner = has_owner
        self.type_word = mask(type_word)
        self.hit_answer = mask(hit_answer)

    def __repr__(self):
        owner = "no owner" if not self.has_owner else f"type {self.type_word:#x}"
        return f"unit={self.unit:#x} {owner}"


class Rig:
    """One emulator; the owner getter, the hit call and the exit are hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        self.owner = 0
        self.hit_answer = HIT_ANSWER
        machine = self.machine
        # Nothing to pop for the getter or the exit, and one word for the hit call.
        machine.hook(OWNER_GETTER, lambda current: self.on_owner(current), 0)
        machine.hook(HIT_CALL, lambda current: self.on_hit(current), 1)
        machine.hook(DIAGNOSTIC, lambda current: self.on_diagnostic(current), 0)
        machine.hook(EXIT, lambda current: self.on_exit(current), 0)

    def on_owner(self, machine):
        self.events += (("owner_of", machine.mu.reg_read(UC_X86_REG_ECX)),)
        return self.answered_owner

    def on_hit(self, machine):
        self.events += (("hit", machine.mu.reg_read(UC_X86_REG_ECX), machine.mu.reg_read(UC_X86_REG_EDX),
                         machine.arg(0)),)
        return self.hit_answer

    def on_diagnostic(self, machine):
        # Its three words: the name, where the call comes from and the line the caller pushed.
        self.events += (("diagnostic", machine.arg(0), machine.arg(1), machine.arg(2)),)
        return 0

    def on_exit(self, machine):
        self.events += (("exit", mask(machine.arg(0))),)
        machine.mu.emu_stop()                 # game.exe ends the process here
        return EXIT_ANSWER

    def run(self, case):
        """Plant an owner block and call with the unit in ECX."""
        machine = self.machine
        self.events = ()
        self.owner = machine.alloc(OWNER_SIZE)
        self.answered_owner = 0 if not case.has_owner else self.owner
        self.hit_answer = case.hit_answer
        before = owner_block(case)
        machine.mu.mem_write(self.owner, before)

        eax = machine.call(FUNC, ecx=case.unit, edx=INCOMING_EDX, limit=CALL_LIMIT,
                           regs={"ebx": INCOMING_EBX, "esi": INCOMING_ESI, "edi": INCOMING_EDI,
                                 "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "events": self.events,
            "owner": self.owner,
            "before": before,
            "after": bytes(machine.read(self.owner, OWNER_SIZE)),
            "eax": eax,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


# No stack words of its own and none it leaves behind: the stack ends where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000
# Where the stack stands at the exit call: its own word, and that of the call still on it.
EXIT_SP = ENTRY_SP - 8
RET_MAGIC_EIP = emu.RET_MAGIC
OWNER_SIZE = 64                     # an owner block with slack past the word it is read for


def owner_block(case):
    """Sentinels over the whole owner block, with that first word planted."""
    data = bytearray((0x5B + 0x1F * offset) & 0xFF for offset in range(OWNER_SIZE))
    data[0:4] = (case.type_word if case.has_owner else 0).to_bytes(4, "little")
    return bytes(data)


def outcome(case, got, mutation=None):
    """What it does: the owner asked about and then either the diagnostic with its exit — where game.exe
    ends the process — or the hit call on that owner."""
    has_owner = case.has_owner or mutation == "null_owner_not_stopping"
    events = (("owner_of", case.unit),)
    block = owner_block(case)
    if not has_owner:
        return {
            "events": events,
            "before": block,
            "after": block,
            "eax": CLOBBERED if mutation == "owner_answer_clobbered" else 0,
            "ecx": CLOBBERED if mutation == "ecx_clobbered" else case.unit,
            "edx": INCOMING_EDX,
            "ebx": INCOMING_EBX, "esi": INCOMING_ESI, "edi": INCOMING_EDI, "ebp": INCOMING_EBP,
            "esp": ENTRY_SP,
            "eip": RET_MAGIC_EIP,
        }

    # A null owner continuing past the guard has no owner block to read: its
    # planted type word is zero, so it takes the diagnostic path.
    owner_type_word = case.type_word if case.has_owner else 0
    missile_owner = owner_type_word == MISSILE_TYPE_WORD
    if mutation == "type_test_dropped":
        missile_owner = True
    elif mutation == "type_test_inverted":
        missile_owner = owner_type_word != MISSILE_TYPE_WORD

    data = bytearray(block)
    if mutation == "owner_block_touched":                # and one that writes past the block's word
        data[4:8] = (0x7A).to_bytes(4, "little")

    if not missile_owner:
        line = DIAGNOSTIC_LINE + 1 if mutation == "diagnostic_line_wrong" else DIAGNOSTIC_LINE
        site = case.unit if mutation == "diagnostic_string_is_the_unit" else DIAGNOSTIC_SITE
        named = case.unit if mutation == "diagnostic_name_is_the_unit" else STRING_ADDRESS
        code = 0 if mutation == "exit_code_wrong" else mask(-1)     # PUSH -0x1 sign-extends
        # The run ends here, at the exit call: the stack still carries the word it was given.
        return {
            "events": events + (("diagnostic", mask(named), mask(site), mask(line)), ("exit", code)),
            "before": block,
            "after": bytes(data),
            "eax": EXIT_ANSWER,
            # MOV ECX,EAX comes after this call, so the unit is still in ECX here.
            "ecx": CLOBBERED if mutation == "ecx_clobbered" else case.unit,
            "edx": INCOMING_EDX,
            "ebx": INCOMING_EBX, "esi": INCOMING_ESI, "edi": INCOMING_EDI, "ebp": INCOMING_EBP,
            "esp": EXIT_SP + (4 if mutation == "stack_imbalanced" else 0),
            "eip": EXIT_RETURNS_TO,
        }

    owner = 0 if mutation == "hit_owner_argument_dropped" else got["owner"]
    second = 1 if mutation == "hit_second_word_set" else 0
    events += (("hit", mask(owner), second, 1 if mutation == "hit_stack_word_one" else 0),)
    return {
        "events": events if mutation != "hit_call_skipped" else events[:1],
        "before": block,
        "after": bytes(data),
        "eax": CLOBBERED if mutation == "owner_answer_clobbered" else case.hit_answer,
        "ecx": CLOBBERED if mutation == "ecx_clobbered" else got["owner"],
        "edx": INCOMING_EDX if mutation == "edx_left_as_it_came" else 0,
        "ebx": CLOBBERED if mutation == "ebx_clobbered" else INCOMING_EBX,
        "esi": CLOBBERED if mutation == "esi_clobbered" else INCOMING_ESI,
        "edi": CLOBBERED if mutation == "edi_clobbered" else INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
        "eip": RET_MAGIC_EIP,
    }


MUTATIONS = (
    "null_owner_not_stopping", "type_test_dropped", "type_test_inverted", "diagnostic_line_wrong",
    "diagnostic_string_is_the_unit", "hit_call_skipped", "hit_owner_argument_dropped",
    "hit_second_word_set", "hit_stack_word_one", "owner_block_touched", "diagnostic_name_is_the_unit",
    "exit_code_wrong",
    "owner_answer_clobbered", "ecx_clobbered", "edx_left_as_it_came", "ebx_clobbered",
    "esi_clobbered", "edi_clobbered", "stack_imbalanced",
)

KEYS = ("events", "before", "after", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")


def model(case, got, mutation=None):
    """The expected observables for that unit and that owner."""
    want = outcome(case, got, mutation)
    return {key: want[key] for key in KEYS}


def differs(got, want):
    """A one-line report of the first observable that is not what the model expects."""
    for key, expected_value in want.items():
        found = got.get(key)
        if isinstance(expected_value, bytes):
            length = min(len(found or b""), len(expected_value))
            position = next((offset for offset in range(length)
                             if found[offset] != expected_value[offset]), -1)
            if position < 0 and len(found or b"") != len(expected_value):
                position = length
            if position >= 0:
                return f"{key} differs at byte {position:#x}"
        elif found != expected_value:
            return f"{key}: got={found!r} want={expected_value!r}"
    return None


def fixed_cases():
    """A missile owner, an owner of another type, no owner at all, a unit value that reads as
    negative and a hit answer equal to what came in."""
    return (
        Case(INCOMING_UNIT, True, MISSILE_TYPE_WORD),     # the owner is a missile
        Case(INCOMING_UNIT, True, 0x1),                   # and another type of unit
        Case(INCOMING_UNIT, False),                       # no owner at all
        Case(MASK32, True, MISSILE_TYPE_WORD),            # a unit whose value reads negative
        Case(0x5A5A00, True, 2, hit_answer=INCOMING_EBX),  # and an answer equal to what came in
        Case(INCOMING_UNIT, True, MASK32),                # a type word of all ones
    )


def random_case(rng):
    """An owner that is there nearly always and a type word drawn from the values near 3."""
    has_owner = rng.random() > 0.15
    return Case(rng.choice((INCOMING_UNIT, MASK32, rng.getrandbits(32))), has_owner,
                rng.choice((0, 1, 2, 3, 4, 5, MASK32, rng.getrandbits(32))),
                hit_answer=rng.getrandbits(32))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        difference = differs(got, model(case, got, mutation))
        if difference:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} {difference}"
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} owner_missile_hit")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()