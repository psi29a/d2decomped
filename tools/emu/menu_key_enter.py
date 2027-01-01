# SPDX-License-Identifier: GPL-3.0-or-later
r"""menu_key_enter against game.exe (FUN_0047db80).

    cd tools/emu
    .venv/bin/python -u menu_key_enter.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0047db80

FUN_0047DB80 (0x47db80..0x47dba5, 37 bytes) is the game menu's Enter key
(menu.md: "Enter (`0x47db80`) activates"; d2d's counterpart apps/d2d/panels/
gamemenu.cpp). One stack word, `RET 4`, the message record; ECX and EDX are
not read. The body:

    ESI = the record (the stack word)
    FUN_0047D5C0()                 ; activate; no arguments - it reads its own
                                    ; global panel; plain RET, answer dropped
    record+0x18 := 1               ; handled, with +0x1c cleared
    record+0x1C := 0
    FUN_00420290(record)           ; the notify, on the stack; its answer is
                                    ; what this function returns

The observables are the call log (the order: activate, then the notify with
the record), the final EAX (the notify's scripted answer), the record's two
words after the return, and the frame: the run returns to the sentinel with
ESP at its base. Neither callee's body runs here.

Six mutants - the record read from the slot above its stack word, the handled
word set to 0 or written one byte below its slot, the cleared word set to 1,
the notify handed EDI instead of the record and the RET popping eight - each
diverges on a fixed case (the self-check below proves it) and are caught at
the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


MASK = 0xFFFFFFFF
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x47DB80
NAME = "menu_key_enter"
ACTIVATE_F = 0x47D5C0              # the activate routine; no arguments, plain RET
NOTIFY_F = 0x420290                # the notify; the record on the stack, pops 1
LIMIT = 200000                     # a mutant's misdirected call may run on

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("record_from_second_slot", 0x47DB86, 0x08, 0x0C),   # reads above the stack word
    ("handled_set_to_zero", 0x47DB90, 0x01, 0x00),       # +0x18 becomes 0
    ("handled_written_below_slot", 0x47DB8F, 0x18, 0x17), # writes one byte below its slot
    ("cleared_word_set_to_one", 0x47DB97, 0x00, 0x01),   # +0x1c becomes 1
    ("notify_gets_edi", 0x47DB8C, 0x56, 0x57),           # EDI pushed instead of the record
    ("ret_pops_eight", 0x47DBA3, 0x04, 0x08),            # the frame leaves a word behind
]


def _u32(value):
    return value & MASK


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The call log and the final EAX: activate, then the notify, then its answer."""
    return {"log": [("activate",), ("notify", cfg["record"])],
            "eax": _u32(cfg["notify_answer"])}


class Rig:
    """One emulator; both callees are recorders that leave registers in place."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.answer = 0
        machine.hook(ACTIVATE_F, self._activate, 0)
        machine.hook(NOTIFY_F, self._notify, 1)   # the real callee pops its word

    def _activate(self, machine):
        self.log.append(("activate",))
        return 0

    def _notify(self, machine):
        self.log.append(("notify", _u32(machine.arg(0))))
        return self.answer


def verify(rig, case):
    """One real call against the model."""
    cfg = {"at_18": 0xDEAD, "at_1c": 0xBEEF, "notify_answer": 0x5A, **case}
    machine = rig.machine
    pointer = machine.alloc(0x40)
    machine.mu.mem_write(pointer, bytes(0x40))
    machine.w32(pointer + 0x18, cfg["at_18"])
    machine.w32(pointer + 0x1C, cfg["at_1c"])
    rig.answer = cfg["notify_answer"]
    rig.log.clear()
    machine.call(FUNC, pointer, limit=LIMIT)
    want = plan({**cfg, "record": pointer})
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    for offset, label in ((0x18, "+0x18"), (0x1C, "+0x1c")):
        got = machine.r32(pointer + offset)
        want_word = 1 if offset == 0x18 else 0
        if got != want_word:
            raise CaseFailure(f"the record's {label} came back {got:#x}, "
                              f"want {want_word:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")
    got_eax = _u32(machine.mu.reg_read(UC_X86_REG_EAX))
    if got_eax != want["eax"]:
        raise CaseFailure(f"eax: got {got_eax:#x} want {want['eax']:#x}")


class PeCheck:
    """The pristine bytes of game.exe, so a mutation's original is re-checked
    against the file and never against a machine another mutant touched."""

    def __init__(self, exe):
        import pefile
        pe = pefile.PE(str(exe), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.pe = pe

    def check(self, address, original):
        got = self.pe.get_data(address - self.base, 1)
        if bytes(got) != bytes([original]):
            raise SystemExit(f"game.exe has {got.hex()} at {address:08x}, want "
                             f"{original:02x} — the mutation table is stale")


# One run from a prefilled record (so the wrong slot and both immediates
# show), one with other values, and one whose notify answer differs -
# together every mutant diverges on one of these (fixed cases first so
# `--count 1` reaches each catch).
FIXED = [
    ("enter_key", {}),
    ("other_values", {"at_18": 7, "at_1c": 0x12345678, "notify_answer": 0xC0FFEE}),
    ("clear_already", {"at_18": 0, "at_1c": 0}),
]


def random_case(rng):
    """Prefilled record words and a notify answer of any shape."""
    return {"at_18": rng.randrange(1 << 32), "at_1c": rng.randrange(1 << 32),
            "notify_answer": rng.randrange(1 << 32)}


def probe(exe, address, broken, case):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. A mutant that faults has diverged too."""
    mrig = Rig(exe)
    mrig.machine.mu.mem_write(address, bytes([broken]))
    try:
        verify(mrig, case)
        return False
    except (CaseFailure, RuntimeError):
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261229)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    pe_check = PeCheck(exe)
    rig = Rig(exe)

    for name, case in FIXED:
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
    made = len(FIXED)
    rng = random.Random(args.seed)
    while made < args.count:
        case = random_case(rng)
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for entry in FIXED:                    # fixed cases first, so --count 1
                if probe(exe, address, broken, entry[1]):   # reaches it
                    caught = True
                    break
            if not caught:       # no fixed case sees it; random probes must
                index = 0
                while not caught and index < 60:
                    if probe(exe, address, broken,
                             random_case(random.Random(args.seed + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()