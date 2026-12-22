# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's scrollbar range getter FUN_00507ef0 (scrollbar_range)
against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python scrollbar_range.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00507ef0

    00507ef0  CMP dword ptr [ECX],0x5        ; fastcall ECX the control's kind word
    00507ef3  JZ 0x00507f11                  ; kind 5 (a scrollbar) goes straight to the read
    00507ef5  PUSH 0x4b                      ; its line, for any other kind
    00507ef7  CALL 0x00408090                ; hands back a value it is pushed on
    00507efc  PUSH EAX
    00507efd  PUSH 0x6cc837                  ; the empty file name
    00507f02  CALL 0x00408a60                ; the unrecoverable internal error
    00507f07  ADD ESP,0xc                    ; the caller cleans all three words
    00507f0a  PUSH -0x1
    00507f0c  CALL 0x00681e09                ; exit(-1): game.exe does not pass this
    00507f11  MOV EAX,dword ptr [ECX + 0x48]
    00507f14  RET

(`Disasm 00507EF0..00507FE0`, 37 bytes, read on 2026-12-21.) The only field it reads
is +0x48, the range of a kind-5 control (src-frontier.md:168 and names.tsv:1821 give
it as such; d2win-messages.md:214 has `FUN_004fa200` keeping the 0 that comes out of
it). The compare is on the whole dword at +0, so a kind whose low byte is 5 but is
not 5 raises like any other. A control of another kind reaches the internal error at
line 0x4b — FUN_00408a60 is called with the empty file name and the value
FUN_00408090 returned, and game.exe then calls exit(-1) and never returns; the hook
here hands a value back so the read after it can be seen too. The next function,
FUN_00507fa0 (names.tsv:1824), is this same error path at line 0x74 before it clamps
EDX and writes +0x4c.

`XrefsTo 00507ef0` lists two sites: 0x4fcbb2 in `FUN_004fc9b0` — the caller
src-frontier.md names — and 0x4fa3aa in `FUN_004fa340`.

A case lays out a control block filled with a pattern, its kind word and the range
field set from it, and calls with that block in ECX. The observables are the helper
calls seen (each with its arguments), EAX at this function's `RET`, ECX/EDX there,
EBX/ESI/EDI/EBP left as they came, ESP, EIP == emu.RET_MAGIC and every byte of the
block afterwards. `--mutation-check` plants one defect at a time in the model:
`error_path_skipped`, `line_number_up`, `site_not_passed_on`, `exit_value_zeroed`,
`kind_low_byte_matched`, `reads_the_other_field`, `answers_one`, `field_zeroed` and
`ret_leaves_a_word`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x507EF0
KIND = 5                            # the control kind this getter serves, CMP dword ptr [ECX],0x5
ADDRESS_HELPER = 0x408090           # hands back a value for the error path to push
REPORT = 0x408A60                   # the unrecoverable internal error
TEXT = 0x6CC837                     # DAT_006cc837, the empty file name
FATAL_EXIT = 0x681E09               # exit(-1); hooked, so it hands a value back
LINE = 0x4B                         # the line this error path pushes
KIND_OFF = 0x0                      # the control's kind word
RANGE_OFF = 0x48                    # the field this getter reads
OTHER_FIELD = 0x4C                  # the next one, FUN_00507fa0's
BLOCK_SIZE = 0x60
CALL_LIMIT = 1000

MASK32 = 0xFFFFFFFF
ADDRESS_RETURN = 0x507EF7           # what the site helper hands back
EXIT_RETURN = 0xF00DBEEF            # what the exit hook hands back
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """One control: its kind word and the range field it holds."""

    def __init__(self, kind=KIND, value=0):
        self.kind = kind & MASK32
        self.value = value & MASK32

    def __repr__(self):
        return f"kind={self.kind:#x}, range={self.value:#x}"


class Rig:
    """One emulator; the three error-path helpers are hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        # Both callees leave their arguments for ADD ESP,0xc to clean, so neither pops:
        # exit's PUSH -1 is the one word it consumes on its way out.
        self.machine.hook(ADDRESS_HELPER, self.on_site, 0)
        self.machine.hook(REPORT, self.on_report, 0)
        self.machine.hook(FATAL_EXIT, self.on_exit, 1)

    def stack_words(self, machine, count):
        """The words a hooked callee was handed."""
        base = machine.mu.reg_read(UC_X86_REG_ESP) + 4
        return tuple(machine.r32(base + 4 * index) for index in range(count))

    def on_site(self, machine):
        """FUN_00408090: the error path's line goes in, a value comes back."""
        self.calls.append(("site", self.stack_words(machine, 1)))
        return ADDRESS_RETURN

    def on_report(self, machine):
        """FUN_00408a60: the empty file name first, then what FUN_00408090 returned."""
        self.calls.append(("report", self.stack_words(machine, 2)))
        return 0

    def on_exit(self, machine):
        """FUN_00681e09: exit(-1), which game.exe does not pass; hand a value back so
        the read after it stays visible."""
        self.calls.append(("exit", self.stack_words(machine, 1)))
        return EXIT_RETURN

    def run(self, case):
        """Lay out a control block and call FUN_00507ef0 on it, reporting the helper
        calls seen and what the run left behind."""
        machine = self.machine
        block = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(block, bytes(fill(BLOCK_SIZE, 0x5B)))
        machine.w32(block + KIND_OFF, case.kind)
        machine.w32(block + RANGE_OFF, case.value)

        self.calls.clear()
        returned = machine.call(FUNC, ecx=block, limit=CALL_LIMIT)
        read = machine.mu.reg_read
        return {
            "control": block,
            "calls": tuple(self.calls),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "block": bytes(machine.read(block, BLOCK_SIZE)),
        }


def model(case, got, mutation=None):
    """What FUN_00507ef0 answers: the range word at control +0x48, after the internal
    error of line LINE for a kind that is not 5."""
    if mutation == "error_path_skipped":                 # the kind compare dropped
        calls = ()
    elif case.kind == KIND or (mutation == "kind_low_byte_matched" and case.kind & 0xFF == KIND):
        calls = ()
    else:
        calls = (
            ("site", (LINE + 1 if mutation == "line_number_up" else LINE,)),
            ("report", (TEXT, 0 if mutation == "site_not_passed_on" else ADDRESS_RETURN)),
            ("exit", (0 if mutation == "exit_value_zeroed" else MASK32,)),
        )

    answer = case.value
    if mutation == "reads_the_other_field":               # +0x4c, the next field along
        answer = int.from_bytes(got["block"][OTHER_FIELD:OTHER_FIELD + 4], "little")
    elif mutation == "answers_one":
        answer = 1

    block = bytearray(fill(BLOCK_SIZE, 0x5B))
    block[KIND_OFF:KIND_OFF + 4] = case.kind.to_bytes(4, "little")
    field = 0 if mutation == "field_zeroed" else case.value   # a port that clears what it reads
    block[RANGE_OFF:RANGE_OFF + 4] = field.to_bytes(4, "little")

    return {
        "control": got["control"],
        "calls": calls,
        "eax": answer & MASK32,
        "ecx": got["control"],                           # nothing here touches ECX but the reads
        "edx": 0,
        "ebx": 0,
        "esi": 0,
        "edi": 0,
        "ebp": 0,
        "esp": SP_TOP + (4 if mutation == "ret_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
        "block": bytes(block),
    }


MUTATIONS = (
    "error_path_skipped", "line_number_up", "site_not_passed_on", "exit_value_zeroed",
    "kind_low_byte_matched", "reads_the_other_field", "answers_one", "field_zeroed",
    "ret_leaves_a_word",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "block")


def fixed_cases():
    """A scrollbar with each kind of range value, the kinds that raise beside it (one
    of them whose low byte is 5) and a control whose next field differs from its own."""
    return (
        Case(KIND, 0),
        Case(KIND, 1),
        Case(KIND, 0x7FFFFFFF),
        Case(KIND, MASK32),                              # a negative range
        Case(0x105, 0x10),                               # the low byte of another kind is 5
        Case(0, 0x10),                                   # a list control
        Case(1, 0x10),
        Case(MASK32, 0x10),                              # a negative kind
    )


def random_case(rng):
    kind = rng.choice((KIND, KIND, 0, 1, 5, 6, 0x105, 0x10005, rng.getrandbits(32)))
    value = rng.choice((0, 1, 0x7FFFFFFF, MASK32, rng.getrandbits(32)))
    return Case(kind, value)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} scrollbar_range")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()