# SPDX-License-Identifier: GPL-3.0-or-later
r"""plrmode_block_start against game.exe (FUN_0057FDC0).

    cd tools/emu
    .venv/bin/python -u plrmode_block_start.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0057fdc0

FUN_0057FDC0 (0x57fdc0..0x57fe1b, 92 bytes; player-frontier.md's `plrmode_block_start`,
the at-a-spot entry for mode 9 - Block - in the 20-mode table at 0x6e1740,
read by FUN_005809D0). Fastcall: ECX is the first argument (the player), EDX
is a unit; three stack words and RET 0xc. The unit is fatal when null - the
line number goes through FUN_00408090, the message at 0x6CC837 through
FUN_00408A60, then FUN_00681E09 with -1 and the run stops. With a unit:

    FUN_00553570(ECX the player, the first stack word)   ; start (skill data)
    FUN_005533D0(ECX the unit)                           ; stop what it does
    FUN_00620210(ECX the unit, the unit, 0)              ; clear current skill
    FUN_00553990(ECX the player, EDX the unit)
    FUN_005539B0(ECX the player, EDX the unit)           ; its answer is EAX

The observables are the ordered call log (the registers each hooked callee
sees and its stack words), EAX carrying the last callee's answer on the live
path, and on the fatal path the three events and no return. The run returns
to the sentinel with ESP at its base.

Eight mutants - the null test inverted, the fatal line or its message off by
one in a low byte, the exit code changed, the first stack word read from the
next slot, the stop taking the player, the cleared skill's second word not
zero and the last call's EDX taking the player - each diverge on one of the
two fixed cases (the self-check below proves it) and are caught at the
default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x57FDC0
NAME = "plrmode_block_start"
FN_FMT_LINE = 0x408090                 # the line-number formatter; plain RET
FN_LOG_FATAL = 0x408A60                # the assert logger; plain RET
FN_EXIT = 0x681E09                     # the exit; never returns in game.exe
FN_START = 0x553570                    # (ECX, one stack word)
FN_STOP = 0x5533D0                     # (ECX the unit)
FN_SKILL_CLEAR = 0x620210              # (ECX, two stack words)
FN_RATE = 0x553990                     # (ECX, EDX)
FN_END = 0x5539B0                      # (ECX, EDX); its answer is EAX
FATAL_TEXT = 0x6CC837
FATAL_LINE = 0x447
CALL_LIMIT = 4_000_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("null_test_inverted", 0x57FDCB, 0x75, 0x74),           # je instead of jne
    ("fatal_line_off_by_one", 0x57FDCE, 0x47, 0x46),        # line 0x446
    ("fatal_text_high_byte", 0x57FDDA, 0xC8, 0xC9),         # the text is 0x6cc937
    ("exit_code_changed", 0x57FDE6, 0xFF, 0xFE),            # exit with -2
    ("first_word_from_next_slot", 0x57FDEE, 0x08, 0x0C),   # [ebp+0xc] starts it
    ("stop_takes_player", 0x57FDF6, 0xCE, 0xCF),            # stop gets ECX the player
    ("skill_arg_not_zeroed", 0x57FDFD, 0x00, 0x01),         # the skill word is 1
    ("last_call_edx_is_player", 0x57FE0E, 0xD6, 0xD7),      # last call's EDX the player
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


M32 = 0xFFFFFFFF


def plan(case):
    """The ordered call log and the answer EAX should carry.

    A case is (player, unit, w1, w2, w3, start_ret, fmt_ptr, stop_ret,
    skill_ret, rate_ret, end_ret, exit_code)."""
    player, unit = case[0], case[1]
    if unit == 0:
        return {
            "log": [("fmt_line", FATAL_LINE), ("fatal", FATAL_TEXT, case[6], FATAL_LINE),
                    ("exit", case[11] & M32)],
            "exited": True,
        }
    return {
        "log": [("mode_start", player, case[2]), ("stop", unit),
                ("skill_clear", unit, unit, 0), ("rate", player, unit),
                ("end", player, unit)],
        "answer": case[10] & M32,
        "exited": False,
    }


class Rig:
    """One emulator; the eight callees are recorders."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.answers = {}          # fn address -> planted answer
        self.fmt_ptr = 0x8888_0000
        self.exited = False
        self.exit_code = None
        machine.hook(FN_FMT_LINE, self._fmt_line, 0)
        machine.hook(FN_LOG_FATAL, self._log_fatal, 0)
        machine.hook(FN_EXIT, self._exit, 0)
        machine.hook(FN_START, self._mode_start, 1)
        machine.hook(FN_STOP, self._stop, 0)
        machine.hook(FN_SKILL_CLEAR, self._skill_clear, 2)
        machine.hook(FN_RATE, self._rate, 0)
        machine.hook(FN_END, self._end, 0)

    def _ecx(self, machine):
        return machine.mu.reg_read(UC_X86_REG_ECX) & M32

    def _edx(self, machine):
        return machine.mu.reg_read(UC_X86_REG_EDX) & M32

    def _fmt_line(self, machine):
        self.log.append(("fmt_line", machine.arg(0)))
        return self.fmt_ptr

    def _log_fatal(self, machine):
        self.log.append(("fatal", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def _exit(self, machine):
        self.log.append(("exit", machine.arg(0) & M32))
        self.exited = True
        self.exit_code = machine.arg(0) & M32
        machine.mu.emu_stop()
        return 0

    def _mode_start(self, machine):
        self.log.append(("mode_start", self._ecx(machine), machine.arg(0)))
        return self.answers[FN_START]

    def _stop(self, machine):
        self.log.append(("stop", self._ecx(machine)))
        return self.answers[FN_STOP]

    def _skill_clear(self, machine):
        self.log.append(("skill_clear", self._ecx(machine), machine.arg(0), machine.arg(1)))
        return self.answers[FN_SKILL_CLEAR]

    def _rate(self, machine):
        self.log.append(("rate", self._ecx(machine), self._edx(machine)))
        return self.answers[FN_RATE]

    def _end(self, machine):
        self.log.append(("end", self._ecx(machine), self._edx(machine)))
        return self.answers[FN_END]


def verify(rig, case):
    """One real call against the model. The planted answers and the
    formatter's pointer come from the case."""
    machine = rig.machine
    want = plan(case)
    rig.log.clear()
    rig.exited = False
    rig.answers = {FN_START: case[5], FN_STOP: case[7], FN_SKILL_CLEAR: case[8],
                   FN_RATE: case[9], FN_END: case[10]}
    rig.fmt_ptr = case[6]
    machine.call(FUNC, case[2], case[3], case[4], ecx=case[0], edx=case[1], limit=CALL_LIMIT)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    if rig.exited != want["exited"]:
        raise CaseFailure(f"the run {'stopped' if rig.exited else 'returned'}, "
                          f"want {'a stop' if want['exited'] else 'a return'}")
    if not want["exited"]:
        eax = machine.mu.reg_read(UC_X86_REG_EAX) & M32
        if eax != want["answer"] & M32:
            raise CaseFailure(f"EAX came back {eax:#x}, want the last callee's "
                              f"answer {want['answer']:#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"the run stopped at "
                              f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
            raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                              f"want {BASE:#x}")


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


def make_case(machine, rng):
    """One case whose values differ from each other; the answers may be zero."""
    return (rng.getrandbits(32) | 1,                 # the player
            rng.getrandbits(32) | 1,                 # the unit
            rng.getrandbits(32),                     # the three stack words
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice((0, rng.getrandbits(32))),    # each callee's planted answer
            rng.getrandbits(31),                     # the formatter's pointer stays low
            rng.choice((0, rng.getrandbits(32))),
            rng.choice((0, rng.getrandbits(32))),
            rng.choice((0, rng.getrandbits(32))),
            rng.choice((0, rng.getrandbits(32))),
            -1)                                      # the exit code


# One live case and one fatal case, every value apart: each mutant diverges
# on one of them (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    # the fatal case: a null unit
    (0x4141_4141, 0, 0x5151_5151, 0x6161_6161, 0x7171_7171,
     0x8181_8181, 0x8282_8282, 0x8383_8383, 0x8484_8484, 0x8585_8585,
     0x8686_8686, -1),
    # the live case: every value distinct from the plants and each other
    (0x1111_1111, 0x2222_2222, 0x3333_3333, 0x4444_4444, 0x5555_5555,
     0x6666_6666, 0x7777_7777, 0x8888_8888, 0x9999_9999, 0xAAAA_AAAA,
     0xBBBB_BBBB, -1),
]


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

    made = 0
    for case in FIXED:
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = make_case(rig.machine, rng)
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
            for case in FIXED:                     # fixed cases first, so --count 1
                if probe(exe, address, broken, case):   # reaches it
                    caught = True
                    break
            if not caught:       # no fixed case sees it; random probes must
                index = 0
                while not caught and index < 60:
                    if probe(exe, address, broken,
                             make_case(rig.machine, random.Random(args.seed + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()