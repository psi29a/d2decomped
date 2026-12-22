# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's streaming-sample test FUN_00515c30 against a model written from
its disassembly.

Run: cd tools/emu && ./.venv/bin/python sample_streaming.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00515c30

    00515c30  TEST ECX,ECX                   ; fastcall ECX a sample
    00515c32  JNZ 0x00515c53
    00515c34  PUSH 0x37a                     ; its line, for a null sample
    00515c39  CALL 0x00408090                ; hands back a value it is pushed on
    00515c3e  PUSH EAX
    00515c3f  PUSH 0x6cc837                  ; the empty file name
    00515c44  CALL 0x00408a60                ; the unrecoverable internal error
    00515c49  ADD ESP,0xc                    ; the caller cleans all three words
    00515c4c  PUSH -0x1
    00515c4e  CALL 0x00681e09                ; exit(-1): game.exe does not pass this
    00515c53  XOR EAX,EAX
    00515c55  CMP dword ptr [ECX + 0x48],EAX
    00515c58  SETNZ AL                       ; 1 when that word is not zero, else 0
    00515c5b  RET

(`Disasm 00515C30..00515D20`, 240 bytes, read on 2026-12-21; the function ends at the
`RET` of 0x515c5b and 0x515c60 starts the next one.) It answers a boolean: EAX is 1 when
the dword at +0x48 of the sample is not zero and 0 when it is. A null sample raises the
internal error of line 0x37a and calls exit(-1); the compare then reads +0x48 through that
null, which game.exe never reaches because exit does not return. Nothing else is written.

`XrefsTo 00515c30` lists six sites in five functions: 0x4df8bc in `FUN_004df890`,
0x51484a in `FUN_00514840`, 0x514944 and 0x514974 in `FUN_00514930` and `FUN_00514960`,
and two in `FUN_00514990` at 0x5149c5 and 0x514a50. names.tsv:1902 said FUN_00514990 was
its only caller.

A case lays out a sample block pattern-filled with one word at +0x48 and a different one at
+0x4c, or passes null, and calls with it in ECX. The observables are the helper calls seen
(each with its arguments), EAX at the `RET`, ECX/EDX there, EBX/ESI/EDI/EBP, ESP, EIP ==
emu.RET_MAGIC and every byte of the block. The harness maps the first page so that the code
after a hooked exit() can run and be observed; game.exe never gets there.
`--mutation-check` plants one defect at a time in the model: `error_path_skipped`,
`line_number_up`, `site_not_passed_on`, `exit_value_zeroed`, `answers_the_field_value`,
`inverted`, `null_treated_as_streaming`, `wrong_field` and `ret_leaves_a_word`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_PROT_ALL
from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x515C30
ADDRESS_HELPER = 0x408090           # hands back a value for the error path to push
REPORT = 0x408A60                   # the unrecoverable internal error
TEXT = 0x6CC837                     # DAT_006cc837, the empty file name
FATAL_EXIT = 0x681E09               # exit(-1); hooked, so it hands a value back
LINE = 0x37A                        # the line this error path pushes
STREAM_OFF = 0x48                   # the word tested: not zero and the answer is 1
NEIGHBOUR_OFF = 0x4C                # the next word, never read here
BLOCK_SIZE = 0x60

MASK32 = 0xFFFFFFFF
ADDRESS_RETURN = 0x515C37           # what the site helper hands back
EXIT_RETURN = 0xF00DBEEF            # what the exit hook hands back
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """One sample: the word at +0x48 and a different one at +0x4c, or a null sample."""

    def __init__(self, stream=0, other=0, null=False):
        self.stream = stream & MASK32
        self.other = other & MASK32
        self.null = null

    def __repr__(self):
        if self.null:
            return "null"
        return f"[samp+0x48]={self.stream:#x}, [samp+0x4c]={self.other:#x}"


class Rig:
    """One emulator; the three error-path helpers are hooked and page 0 is mapped."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        # The code after a hooked exit() reads +0x48 through a null sample; mapping the
        # first page lets that run finish so its answer is observable too.
        self.machine.mu.mem_map(0x0, 0x1000, UC_PROT_ALL)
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
        """FUN_00681e09: exit(-1), which game.exe does not pass; hand a value back so the
        compare after it stays observable."""
        self.calls.append(("exit", self.stack_words(machine, 1)))
        return EXIT_RETURN

    def run(self, case):
        """Lay out a sample block and call FUN_00515c30 on it, or pass null."""
        machine = self.machine
        block = machine.alloc(BLOCK_SIZE + 16)
        filled = bytearray(fill(BLOCK_SIZE, 0x5B))
        filled[STREAM_OFF:STREAM_OFF + 4] = case.stream.to_bytes(4, "little")
        filled[NEIGHBOUR_OFF:NEIGHBOUR_OFF + 4] = case.other.to_bytes(4, "little")
        machine.mu.mem_write(block, bytes(filled))

        self.calls.clear()
        returned = machine.call(FUNC, ecx=0 if case.null else block, limit=1000)
        read = machine.mu.reg_read
        return {
            "sample": block,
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
    """What the test does: EAX is 1 when the sample's +0x48 is not zero and 0 when it is.
    A null sample raises at line LINE first and then answers 0, reading through the null."""
    if case.null:
        calls = () if mutation == "error_path_skipped" else (
            ("site", (LINE + 1 if mutation == "line_number_up" else LINE,)),
            ("report", (TEXT, 0 if mutation == "site_not_passed_on" else ADDRESS_RETURN)),
            ("exit", (0 if mutation == "exit_value_zeroed" else MASK32,)),
        )
        answer = {"null_treated_as_streaming": 1}.get(mutation, 0)
    else:
        calls = ()
        tested = case.other if mutation == "wrong_field" else case.stream
        if mutation == "answers_the_field_value":          # the word itself answers
            answer = tested
        elif mutation == "inverted":                       # the compare's sense flipped
            answer = 0 if tested else 1
        else:
            answer = 1 if tested else 0

    block = bytearray(fill(BLOCK_SIZE, 0x5B))
    block[STREAM_OFF:STREAM_OFF + 4] = case.stream.to_bytes(4, "little")
    block[NEIGHBOUR_OFF:NEIGHBOUR_OFF + 4] = case.other.to_bytes(4, "little")

    return {
        "sample": got["sample"],
        "calls": calls,
        "eax": answer,
        "ecx": 0 if case.null else got["sample"],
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
    "answers_the_field_value", "inverted", "null_treated_as_streaming", "wrong_field",
    "ret_leaves_a_word",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "block")


def fixed_cases():
    """Both answers over words that can pass for a count or an address, a block whose next
    word differs from the tested one, and a null sample."""
    return (
        Case(0, 1),
        Case(1, 0x1234),
        Case(2, 0x80000000),                              # not one, so the answer is 1
        Case(MASK32, 7),                                  # a word read as negative
        Case(0xFFFFFFFE, MASK32 - 1),
        Case(null=True),                                 # a null sample raises first
    )


def random_case(rng):
    stream = rng.choice((0, 1, 2, MASK32, 0x80000000, rng.getrandbits(32)))
    other = rng.choice((0, 1, rng.getrandbits(32)))
    if other == stream:
        other ^= 0x5A5A
    return Case(stream, other, null=rng.choice((False, False, False, True)))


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} sample_streaming")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()