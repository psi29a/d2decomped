# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0043dd00 (message ID chosen by index, resolved and copied wide) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python indexed_message_copy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043dd00

`FUN_0043dd00` (0x43dd00..0x43ddc7) takes two registers and no stack argument: EAX an index and
ESI a destination buffer. It picks a message ID, resolves it through the string getter and
tail-copies the result into that buffer:

    0043dd00 CMP EAX,6 / 0043dd03 JA default        ; unsigned, so every word above 6 takes the fallback arm
    0043dd09 JMP [EAX*4 + 0x43dda8]                  ; a read-only dword table inside .text

    index   ID        arm      how the arm reaches the getter
    0       0x0fab    0x43dd10  MOV ECX,imm / CALL GETTER
    1       0x0faa    0x43dd23  same shape
    2       0x0fa9    0x43dd36
    3       0x0fa8    0x43dd49
    4       0x0fa7    0x43dd5c
    5       0x2771    0x43dd6f
    6       0x2772    0x43dd82
    > 6     0x1507    0x43dd95  the fallback arm the ja at 0x43dd03 lands on

Every arm finishes identically: `MOV EDX,EAX` keeps the getter's return value, `MOV ECX,ESI`
restores the destination and `JMP wide_copy` (0x5267e0, names.tsv "wide_copy": ECX dst, EDX src)
copies the resolved text as u16 units up to and including its terminator. No global is read or
written, which keeps the function deterministic on its two register inputs.

`XrefsTo 0x43dd00` found one call site, `0x43dfb8` inside the unnamed FUN_0043ddd0 (measured
2026-12-09): that caller reads an index byte at `record + 0x1ee` of DAT_0077bbd8, the frontend
record [record_realm_gate.md](record-realm-gate.md) names, and passes a stack local as the
destination. `d2d` has no counterpart of this dispatch yet.

The stand-ins copy nothing: they record which ID reached the getter and what each arm passed on, so
the observations are the table order, the fallback rule and the argument wiring. The getter hands
back a distinct fake pointer per ID, so "forwarded the raw ID as the text" and "copied from the
destination instead of the resolved text" both show up as a different source value. Observables per
case are that trace plus EIP, which must be the harness return marker because the function ends in
a tail jump rather than a RET. Five planted bugs are checked: two neighbouring entries swapped, the
out-of-range arm reading entry 0's ID, the raw ID forwarded as the text, the source taken from the
destination, and the table read one entry too far. Fixed cases hold each index 0..6 plus 7, 8 and
255, so every mutant is caught at --count 1 as well as on the default run.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43DD00

GETTER = 0x524A30                  # string getter: message ID in ECX (controls.md)
WIDE_COPY = 0x5267E0               # wide_copy in names.tsv: ECX dst, EDX src
IN_RANGE = 7                       # the table holds seven entries; `cmp eax,6` decides

IDS = (0xFAB, 0xFAA, 0xFA9, 0xFA8, 0xFA7, 0x2771, 0x2772)
FALLBACK_ID = 0x1507               # the ID of the arm any index above 6 takes
DST_SIZE = 64                      # watched destination; nothing writes it because wide_copy is a stand-in


def text_pointers():
    """One distinct fake text pointer per message ID, so a wrong source value is visible."""
    return {msg_id: 0x5A000000 + n * 0x40 for n, msg_id in enumerate(IDS)}


class CaseFailure(Exception):
    pass


class Rig:
    """Runs one index with the getter and wide_copy replaced by recording stand-ins."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.texts = text_pointers()
        self.trace = []
        self.dst = self.machine.alloc(DST_SIZE)
        self.machine.hook(GETTER, self.on_getter, 0)
        self.machine.hook(WIDE_COPY, self.on_wide_copy, 0)

    def on_getter(self, e):
        msg_id = e.mu.reg_read(UC_X86_REG_ECX)
        self.trace.append(("resolve", f"{msg_id:#x}"))
        return self.texts.get(msg_id, 0x5FFFFFFF)       # an ID outside the table would land here

    def on_wide_copy(self, e):
        dst = e.mu.reg_read(UC_X86_REG_ECX)
        src = e.mu.reg_read(UC_X86_REG_EDX)
        self.trace.append(("wide_copy", dst - self.dst, f"{src:#x}"))

    def run(self, index):
        mu = self.machine.mu
        self.trace = []
        pattern = bytes([0xCD]) * DST_SIZE          # the stand-ins copy nothing, so this must survive
        mu.mem_write(self.dst, pattern)
        self.machine.call(FUNC, regs={"EAX": index & 0xFFFFFFFF, "ESI": self.dst}, limit=200000)
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"index {index}: did not return (EIP {mu.reg_read(UC_X86_REG_EIP):#x})")
        intact = mu.mem_read(self.dst, DST_SIZE) == pattern
        return tuple(self.trace), intact


def expected(index, dst, mutation=None):
    """What the run should look like: one resolve plus one wide_copy, both built from the case."""
    if index >= IN_RANGE:
        msg_id = FALLBACK_ID if mutation != "fallback_reads_entry_zero" else IDS[0]
    else:
        order = list(IDS)
        if mutation == "entries_swapped":                  # two neighbouring entries trade places
            order[0], order[1] = order[1], order[0]
        elif mutation == "table_read_one_entry_far":       # the walk starts one entry later
            order = order[1:] + [FALLBACK_ID]
        msg_id = order[index]

    src = text_pointers().get(msg_id, 0x5FFFFFFF)
    if mutation == "raw_id_forwarded":                     # the getter's value is discarded
        src = msg_id
    elif mutation == "source_is_destination":              # dst forwarded in place of the text
        src = dst
    return (("resolve", f"{msg_id:#x}"), ("wide_copy", 0, f"{src:#x}"))


def check_case(rig, index, mutation=None):
    got, intact = rig.run(index)
    want = expected(index, rig.dst, mutation)
    problems = []
    if got != want:
        problems.append(f"trace {got} != {want}")
    if not intact:
        problems.append("the destination buffer was modified by the stand-ins")
    if problems:
        raise CaseFailure(f"index {index}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261209)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))

    fixed = list(range(IN_RANGE)) + [7, 8, 255]      # each arm, the first out-of-range value and the top byte
    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        fixed.append(rng.randrange(0, 256))

    for index in fixed:
        check_case(rig, index)
    print(f"ok: {len(fixed)} cases for FUN_{FUNC:08x} indexed_message_copy")

    if args.mutation_check:
        mutants = [
            ("swaps the first two table entries", "entries_swapped", 0),
            ("reads entry 0's ID for out-of-range indices", "fallback_reads_entry_zero", 7),
            ("forwards the raw message ID as the text", "raw_id_forwarded", 3),
            ("copies from the destination buffer itself", "source_is_destination", 5),
            ("walks the table one entry too far", "table_read_one_entry_far", 6),
        ]
        for name, mutation, index in mutants:
            try:
                check_case(rig, index, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught on index {index!r}")
        print("mutants ok")


if __name__ == "__main__":
    main()
