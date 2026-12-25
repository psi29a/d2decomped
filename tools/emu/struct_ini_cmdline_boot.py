# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4059a0 struct boot of game.exe 1.14d — zero, ini load, allocation, command-line apply — against a model.

Run: cd tools/emu && .venv/bin/python struct_ini_cmdline_boot.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004059A0

`FUN_004059a0` (0x4059a0..0x4059cb) takes ECX a struct and EDX the command-line object, measured at the
disassembly:

    PUSH ESI / PUSH EDI                ; the saved registers
    ESI = ECX / EDI = EDX
    PUSH 0x3cd / PUSH 0 / PUSH ESI     ; memset(struct, 0, 0x3cd) through FUN_00681ef0; the caller
          CALL FUN_00681ef0            ; drops the three words with ADD ESP,0xc
    PUSH ESI / CALL FUN_00405450       ; the ini load into the struct; the callee pops its word
    CALL FUN_006114e0                  ; no arguments: an SEH-guarded allocation (chat-ignorelist.md)
    PUSH ESI / MOV ECX,EDI             ; the command line applied to EDI's object, one stack word
          CALL FUN_004058a0            ; a stdcall thiscall; the callee pops its word
    POP EDI / POP ESI / RET            ; the apply's answer is the function's answer

switches.md line 54 reads it ("zeros the struct, loads D2.ini, calls FUN_6114e0 (no arguments; not traced),
then applies the command line"); d2d cites no line. Its caller per game-calls.tsv is `FUN_004064c0`.

## The oracle

Each callee is hooked. The memset thunk performs its zero fill into a pattern-filled block so the effect is
observable; the ini load, the allocation and the apply log an event, the allocation answering a planted
block and the apply answering a planted status that becomes the function's answer. A case plants a second
pattern-filled block for the command-line object; what is observed is the ordered event log, the whole struct
block afterwards (past 0x3cd only the pattern survives) and the returned word. Named cases vary the planted
status; random builds vary it too. `--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

FUNC = 0x4059A0
MEMSET_THUNK = 0x681EF0              # memset(struct, val, size); the caller drops its three words
INI_LOAD = 0x405450                  # stdcall on one word: the callee pops it
ALLOC = 0x6114E0                     # no arguments; the allocation wrapper behind an SEH frame
CMDLINE_APPLY = 0x4058A0             # thiscall (ECX) on one stack word: a stdcall callee, pops it
ZERO_SIZE = 0x3CD                    # PUSH 0x3cd before the memset thunk
STRUCT_OBS = 0x520                   # more than ZERO_SIZE, so the pattern past it shows through
ALLOC_SIZE = 0x188                   # the SEH-guarded allocation's own size at 0x6114e0
PATTERN = 0xA5
CALL_LIMIT = 20000
NAME = "struct_ini_cmdline_boot"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events, writes or end state are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def model(spec, claim=None):
    """The events and the struct block as the disassembly says."""
    base = spec["base"]
    size = 0x100 if claim == "size_wrong" else ZERO_SIZE
    ini_arg = wrap(base + 4) if claim == "ini_arg_plus_four" else wrap(base)
    this = wrap(base) if claim == "cmdline_this_is_struct" else wrap(spec["cmdline"])

    events = [("ini_load", ini_arg)]
    if claim != "alloc_event_dropped":
        events.append(("alloc",))
    events.append(("cmdline", this, wrap(base)))
    memset = ("memset", wrap(base), 0, wrap(size))
    if claim == "memset_after_cmdline":
        events.append(memset)
    else:
        events.insert(0, memset)

    block = bytearray(PATTERN for _ in range(STRUCT_OBS))
    if claim != "zero_fill_skipped":
        for offset in range(size):
            block[offset] = 0

    answer = spec["alloc_result"] if claim == "answer_is_alloc_status" else spec["status"]
    return events, bytes(block), wrap(answer)


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.box = {"status": 0, "alloc_result": machine.alloc(ALLOC_SIZE)}

        def on_memset(e):
            """the thunk's three words logged; the zero fill performed so it is observable."""
            dst, size = e.arg(0), e.arg(2)
            self.events.append(("memset", wrap(dst), wrap(e.arg(1)), wrap(size)))
            e.mu.mem_write(dst, bytes(size))
            return dst

        def on_ini_load(e):
            """the ini load: its word logged; the body reads EAX no further."""
            self.events.append(("ini_load", wrap(e.arg(0))))
            return 0

        def on_alloc(e):
            """the allocation wrapper: logged; it answers the planted block."""
            self.events.append(("alloc",))
            return self.box["alloc_result"]

        def on_cmdline_apply(e):
            """the apply: its this pointer and stack word logged; the planted status answered."""
            this = e.mu.reg_read(UC_X86_REG_ECX)
            self.events.append(("cmdline", wrap(this), wrap(e.arg(0))))
            return self.box["status"]

        machine.hook(MEMSET_THUNK, on_memset, 0)   # the real callee keeps its words for the caller
        machine.hook(INI_LOAD, on_ini_load, 1)     # stdcall: RET over one word
        machine.hook(ALLOC, on_alloc, 0)           # a plain call with no arguments
        machine.hook(CMDLINE_APPLY, on_cmdline_apply, 1)

    def place(self, spec):
        """Plant the pattern-filled struct and command-line blocks."""
        machine = self.machine
        struct_block = machine.alloc(STRUCT_OBS)
        cmdline_block = machine.alloc(0x40)
        machine.mu.mem_write(struct_block, bytes([PATTERN] * STRUCT_OBS))
        machine.mu.mem_write(cmdline_block, bytes([PATTERN] * 0x40))
        spec["base"] = struct_block
        spec["cmdline"] = cmdline_block

    def run(self, spec):
        """Call the body and read the struct block back."""
        machine = self.machine
        self.box["status"] = spec["status"] & 0xFFFFFFFF
        self.events = []
        answer = machine.call(FUNC, ecx=spec["base"], edx=spec["cmdline"], limit=CALL_LIMIT)
        return (self.events, bytes(machine.mu.mem_read(spec["base"], STRUCT_OBS)), wrap(answer))


def prepare(spec):
    """The shared fields; place() resolves the real addresses."""
    spec.setdefault("status", 0)
    spec.setdefault("alloc_result", 0)
    spec.setdefault("base", 0)
    spec.setdefault("cmdline", 0)
    return spec


def build(rig, seed):
    """A case with random fields; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    spec = prepare({"status": rng.choice((-1, 0, 1, rng.getrandbits(32)))})
    rig.place(spec)
    spec["alloc_result"] = rig.box["alloc_result"]
    model(spec)
    return spec


NAMED_CASES = (
    ("a fresh boot answers zero when the command line does", {"status": 0}),
    ("the apply's negative status becomes the function's answer", {"status": -7}),
    ("a planted high-bit status passes through unchanged", {"status": 2 ** 31}),
)


CLAIMS = ("size_wrong", "zero_fill_skipped", "memset_after_cmdline", "ini_arg_plus_four",
          "alloc_event_dropped", "cmdline_this_is_struct", "answer_is_alloc_status")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    rig.place(spec)
    spec["alloc_result"] = rig.box["alloc_result"]
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the event log", "the struct block", "the answer")
    for index, name in enumerate(names):
        if got[index] != wanted[index]:
            raise CaseFailure(f"{name} differs: got {got[index]!r:.400}, want {wanted[index]!r:.400}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [dict(given, claim=claim) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = dict(candidates[probe % len(candidates)]) if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                candidate["claim"] = claim
                try:
                    verify(rig, candidate)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()