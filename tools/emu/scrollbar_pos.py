# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's scrollbar position getter FUN_00507fa0 (scrollbar_pos)
against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python scrollbar_pos.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00507fa0

    00507fa0  CMP dword ptr [ECX],0x5        ; fastcall ECX the control's kind word
    00507fa3  JZ 0x00507fc1                  ; kind 5 (a scrollbar) goes straight to the read
    00507fa5  PUSH 0x74                      ; its line, for any other kind
    00507fa7  CALL 0x00408090                ; hands back a value it is pushed on
    00507fac  PUSH EAX
    00507fad  PUSH 0x6cc837                  ; the empty file name
    00507fb2  CALL 0x00408a60                ; the unrecoverable internal error
    00507fb7  ADD ESP,0xc                    ; the caller cleans all three words
    00507fba  PUSH -0x1
    00507fbc  CALL 0x00681e09                ; exit(-1): game.exe does not pass this
    00507fc1  MOV EAX,dword ptr [ECX + 0x4c]
    00507fc4  RET

(`Disasm 00507FA0..00507FE0`, 37 bytes, read on 2026-12-21.) This is the getter this
file's sibling FUN_00507ef0 (tools/emu/scrollbar_range.py) uses for the range, with
the line 0x74 instead of 0x4b and +0x4c — the position — in place of +0x48. It reads
one field and clamps nothing: the setter FUN_00507f60 (names.tsv:1823) is what clamps
a position to the range at +0x48 before storing it, so an out-of-range value here can
only come from a control whose fields were written another way. The kind compare is on
the whole dword at +0, as in its sibling.

`XrefsTo 00507fa0` lists three sites: 0x4fcbbc and 0x4fcbe5 both in `FUN_004fc9b0`,
and 0x4fc655 in `FUN_004fc620` (the nudge path char_select_scrollbar_nudge.py:26
calls). A kind that is not 5 reaches the internal error and exit(-1), which game.exe
never passes; the hook here hands a value back so the read after it can be seen too.

A case lays out a control block filled with a pattern, its kind word and the position
field set from it, and calls with that block in ECX. The observables are the helper
calls seen (each with its arguments), EAX at this function's `RET`, ECX/EDX there,
EBX/ESI/EDI/EBP left as they came, ESP, EIP == emu.RET_MAGIC and every byte of the
block afterwards. `--mutation-check` plants one defect at a time in the model:
`error_path_skipped`, `line_number_up`, `site_not_passed_on`, `exit_value_zeroed`,
`kind_low_byte_matched`, `reads_the_range`, `answers_one`, `field_zeroed` and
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
FUNC = 0x507FA0
KIND = 5                            # the control kind this getter serves, CMP dword ptr [ECX],0x5
ADDRESS_HELPER = 0x408090           # hands back a value for the error path to push
REPORT = 0x408A60                   # the unrecoverable internal error
TEXT = 0x6CC837                     # DAT_006cc837, the empty file name
FATAL_EXIT = 0x681E09               # exit(-1); hooked, so it hands a value back
LINE = 0x74                         # the line this error path pushes
KIND_OFF = 0x0                      # the control's kind word
POS_OFF = 0x4C                      # the field this getter reads
RANGE_OFF = 0x48                    # the one before it, FUN_00507ef0's
BLOCK_SIZE = 0x60
CALL_LIMIT = 1000

MASK32 = 0xFFFFFFFF
ADDRESS_RETURN = 0x507FAD           # what the site helper hands back
EXIT_RETURN = 0xF00DBEEF            # what the exit hook hands back
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """One control: its kind word and the position field it holds."""

    def __init__(self, kind=KIND, value=0):
        self.kind = kind & MASK32
        self.value = value & MASK32

    def __repr__(self):
        return f"kind={self.kind:#x}, pos={self.value:#x}"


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
        """Lay out a control block and call FUN_00507fa0 on it, reporting the helper
        calls seen and what the run left behind."""
        machine = self.machine
        block = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(block, bytes(fill(BLOCK_SIZE, 0x5B)))
        machine.w32(block + KIND_OFF, case.kind)
        machine.w32(block + POS_OFF, case.value)
        machine.w32(block + RANGE_OFF, (case.value ^ 0x5A5A5A5A) & MASK32)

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
    """What FUN_00507fa0 answers: the position word at control +0x4c, after the
    internal error of line LINE for a kind that is not 5."""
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
    if mutation == "reads_the_range":                    # +0x48, the range getter's field
        answer = int.from_bytes(got["block"][RANGE_OFF:RANGE_OFF + 4], "little")
    elif mutation == "answers_one":
        answer = 1

    block = bytearray(fill(BLOCK_SIZE, 0x5B))
    block[KIND_OFF:KIND_OFF + 4] = case.kind.to_bytes(4, "little")
    field = 0 if mutation == "field_zeroed" else case.value   # a port that clears what it reads
    block[POS_OFF:POS_OFF + 4] = field.to_bytes(4, "little")
    block[RANGE_OFF:RANGE_OFF + 4] = ((case.value ^ 0x5A5A5A5A) & MASK32).to_bytes(4, "little")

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
    "kind_low_byte_matched", "reads_the_range", "answers_one", "field_zeroed",
    "ret_leaves_a_word",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "block")


def fixed_cases():
    """A scrollbar with each kind of position value, the kinds that raise beside it (one
    of them whose low byte is 5) and a range that differs from the position."""
    return (
        Case(KIND, 0),
        Case(KIND, 1),
        Case(KIND, 0x7FFFFFFF),
        Case(KIND, MASK32),                              # a negative position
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} scrollbar_pos")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()