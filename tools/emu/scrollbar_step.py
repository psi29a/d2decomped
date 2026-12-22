# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's scrollbar page-step setter FUN_005080c0 (scrollbar_set_step)
against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python scrollbar_step.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005080c0

    005080c0  CMP dword ptr [ECX],0x5        ; fastcall ECX a control, EDX the value
    005080c3  JZ 0x005080e4
    005080c5  PUSH 0xca                      ; its line, for any other kind
    005080ca  CALL 0x00408090                ; hands back a value it is pushed on
    005080cf  PUSH EAX
    005080d0  PUSH 0x6cc837                  ; the empty file name
    005080d5  CALL 0x00408a60                ; the unrecoverable internal error
    005080da  ADD ESP,0xc                    ; the caller cleans all three words
    005080dd  PUSH -0x1
    005080df  CALL 0x00681e09                ; exit(-1): game.exe does not pass this
    005080e4  MOV dword ptr [ECX + 0x50],EDX
    005080e7  RET

(`Disasm 005080C0..00508120`, 39 bytes, read on 2026-12-21.) The kind compare is on the
whole dword at +0, as in its siblings FUN_00507ef0 and FUN_00507fa0 (verified
tools/emu/scrollbar_range.py and scrollbar_pos.py); a control that is not kind 5 runs
the internal error at line 0xca and exits. The store is the page step at +0x50, which
src-frontier.md:174 and names.tsv:1827 name; nothing else in the control changes and
EAX is never written here, so a caller's EAX comes back as it went — unlike the setters
at 0x507f20 and 0x507f60, which answer 1.

`XrefsTo 005080c0` lists one site, 0x4fc925 in `FUN_004fc7a0`.

A case lays out a control block filled with a pattern and calls with it in ECX and one
value in EDX. The observables are the helper calls seen (each with its arguments), EAX
at this function's `RET`, ECX/EDX there, EBX/ESI/EDI/EBP, ESP, EIP == emu.RET_MAGIC and
every byte of the block afterwards, so both the stored word and every field left alone
show. `--mutation-check` plants one defect at a time in the model:
`error_path_skipped`, `line_number_up`, `site_not_passed_on`, `exit_value_zeroed`,
`kind_low_byte_matched`, `writes_the_range_field`, `stores_the_control_pointer`,
`value_lost` and `ret_leaves_a_word`.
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
FUNC = 0x5080C0
KIND = 5                            # the control kind this setter serves, CMP dword ptr [ECX],0x5
ADDRESS_HELPER = 0x408090           # hands back a value for the error path to push
REPORT = 0x408A60                   # the unrecoverable internal error
TEXT = 0x6CC837                     # DAT_006cc837, the empty file name
FATAL_EXIT = 0x681E09               # exit(-1); hooked, so it hands a value back
LINE = 0xCA                         # the line this error path pushes
KIND_OFF = 0x0                      # the control's kind word
STEP_OFF = 0x50                     # the field this setter writes
RANGE_OFF = 0x48                    # its siblings' fields, next to it
BLOCK_SIZE = 0x60

MASK32 = 0xFFFFFFFF
ADDRESS_RETURN = 0x5080CF           # what the site helper hands back
EXIT_RETURN = 0xF00DBEEF            # what the exit hook hands back
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts
INCOMING_EAX = 0xABCD               # a caller's EAX, which this function keeps


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """One control: its kind word and the page step to store."""

    def __init__(self, kind=KIND, value=0):
        self.kind = kind & MASK32
        self.value = value & MASK32

    def __repr__(self):
        return f"kind={self.kind:#x}, step={self.value:#x}"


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
        the store after it stays visible."""
        self.calls.append(("exit", self.stack_words(machine, 1)))
        return EXIT_RETURN

    def run(self, case):
        """Lay out a control block and call FUN_005080c0 on it."""
        machine = self.machine
        block = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(block, bytes(fill(BLOCK_SIZE, 0x5B)))
        machine.w32(block + KIND_OFF, case.kind)

        self.calls.clear()
        returned = machine.call(FUNC, ecx=block, edx=case.value, regs={"eax": INCOMING_EAX},
                                limit=1000)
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
    """What the setter does: EDX into control +0x50 for a kind-5 control, after the
    internal error of line LINE for any other kind. EAX keeps what came in."""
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

    block = bytearray(fill(BLOCK_SIZE, 0x5B))
    block[KIND_OFF:KIND_OFF + 4] = case.kind.to_bytes(4, "little")
    stored = case.value
    where = STEP_OFF
    if mutation == "writes_the_range_field":             # +0x48, its siblings' field
        where = RANGE_OFF
    elif mutation == "stores_the_control_pointer":       # ECX instead of EDX
        stored = got["control"]
    elif mutation == "value_lost":                       # a port that stores nothing
        stored = 0
    block[where:where + 4] = stored.to_bytes(4, "little")

    return {
        "control": got["control"],
        "calls": calls,
        # EAX is never written on the way out: it keeps a caller's value, or the exit's.
        "eax": EXIT_RETURN if calls else INCOMING_EAX,
        "ecx": got["control"],
        "edx": case.value,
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
    "kind_low_byte_matched", "writes_the_range_field", "stores_the_control_pointer",
    "value_lost", "ret_leaves_a_word",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "block")


def fixed_cases():
    """Each kind of page step on a scrollbar, then the kinds that raise beside it (one
    whose low byte is 5) and a negative kind."""
    return (
        Case(KIND, 0),
        Case(KIND, 1),
        Case(KIND, 0x7FFFFFFF),
        Case(KIND, MASK32),                              # a negative step
        Case(0x105, 0x10),                               # the low byte of another kind is 5
        Case(0, 0x10),                                   # a list control
        Case(MASK32, 3),                                 # a negative kind
    )


def random_case(rng):
    kind = rng.choice((KIND, KIND, 0, 1, 6, 0x105, rng.getrandbits(32)))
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} scrollbar_step")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()