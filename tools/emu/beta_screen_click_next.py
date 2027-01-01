# SPDX-License-Identifier: GPL-3.0-or-later
r"""beta_screen_click_next against game.exe (FUN_0044d0a0).

    cd tools/emu
    .venv/bin/python -u beta_screen_click_next.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0044d0a0

FUN_0044D0A0 (0x44d0a0..0x44d0c4, 37 bytes) is the beta exit screens'
button handler (net-join.md's table row; stubs.md: the screens show only
with `0x7a0600` set). One stack word, `RET 4`, the message record; ECX and
EDX are not read. The body:

    DAT_007A060D += 1               ; the beta screen index FUN_0044d100 shows
    message+0x18 := 1               ; handled, with +0x1c cleared
    message+0x1C := 0
    FUN_00420290(message)           ; the notify, on the stack; its answer is returned

The observables are the call log (the notify's argument), the final EAX (the
notify's scripted answer), the message's two words and the global byte after
the return, and the frame: the run returns to the sentinel with ESP at its
base. The notify's body does not run here.

Six mutants - the bump becoming 2, the handled word written one byte below
its slot, the cleared word set to 1, the global's address shifted by one, the
message read from the slot above its stack word and the RET popping eight -
each diverge on a fixed case (the self-check below proves it) and are caught
at the default count and at `--count 1`.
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

FUNC = 0x44D0A0
NAME = "beta_screen_click_next"
NOTIFY_F = 0x420290                # the notify; the record arrives on the stack, pops 1
SCREEN_INDEX_F = 0x7A060D          # DAT_007A060D, the beta screen index byte

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("bump_is_two", 0x44D0A7, 0x01, 0x02),              # ECX 2: the bump and +0x18 both double
    ("handled_word_below_slot", 0x44D0B4, 0x18, 0x17),  # writes one byte below its slot
    ("cleared_word_set_to_one", 0x44D0B8, 0x00, 0x01),  # +0x1c becomes 1
    ("global_address_shifted", 0x44D0AD, 0x0D, 0x0E),   # bumps the byte above the index
    ("message_from_second_slot", 0x44D0A5, 0x08, 0x0C), # reads above the stack word
    ("ret_pops_eight", 0x44D0C3, 0x04, 0x08),           # the frame leaves a word behind
]


def _u32(value):
    return value & MASK


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The call log and the final EAX: the notify, then its answer through."""
    return {"log": [("notify", cfg["message"])], "eax": _u32(cfg["notify_answer"])}


class Rig:
    """One emulator; the notify is a recorder that leaves registers in place."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.answer = 0
        machine.hook(NOTIFY_F, self._notify, 1)   # the real callee pops its word

    def _notify(self, machine):
        self.log.append(("notify", _u32(machine.arg(0))))
        return self.answer


def verify(rig, case):
    """One real call against the model."""
    cfg = {"message": 0x5150, "at_18": 0xDEAD, "at_1c": 0xBEEF,
           "index_pre": 0x2A, "notify_answer": 0x5A, **case}
    rig.answer = cfg["notify_answer"]
    machine = rig.machine
    pointer = machine.alloc(0x40)
    machine.mu.mem_write(pointer, bytes(0x40))
    machine.w32(pointer + 0x18, cfg["at_18"])
    machine.w32(pointer + 0x1C, cfg["at_1c"])
    machine.mu.mem_write(SCREEN_INDEX_F, bytes([cfg["index_pre"]]))
    rig.log.clear()
    machine.call(FUNC, pointer)
    want = plan({**cfg, "message": pointer})
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")
    got_index = machine.mu.mem_read(SCREEN_INDEX_F, 1)[0]
    if got_index != _u32(cfg["index_pre"] + 1) & 0xFF:
        raise CaseFailure(f"the screen index came back {got_index:#x}, "
                          f"want {_u32(cfg['index_pre'] + 1) & 0xFF:#x}")
    for offset, label in ((0x18, "+0x18"), (0x1C, "+0x1c")):
        got = machine.r32(pointer + offset)
        want_word = 1 if offset == 0x18 else 0
        if got != want_word:
            raise CaseFailure(f"the message's {label} came back {got:#x}, "
                              f"want {want_word:#x}")
    if machine.mu.reg_read(UC_X86_REG_EAX) != want["eax"]:
        raise CaseFailure(f"eax: got {_u32(machine.mu.reg_read(UC_X86_REG_EAX)):#x} "
                          f"want {want['eax']:#x}")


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


# One run from a recognisable index and prefilled message words (so the wrong
# slot and the doubled bump show), one whose index starts at 0xff so the bump
# wraps and the doubled one lands somewhere else again, and one with other
# values - together every mutant diverges on one of these (fixed cases first
# so `--count 1` reaches each catch).
FIXED = [
    ("click_message", {}),
    ("index_wraps", {"index_pre": 0xFF}),
    ("other_values", {"at_18": 7, "at_1c": 0x12345678, "index_pre": 3,
                      "notify_answer": 0xC0FFEE}),
]


def random_case(rng):
    """Prefilled message words, a starting index and a notify answer of any shape."""
    return {"at_18": rng.randrange(1 << 32), "at_1c": rng.randrange(1 << 32),
            "index_pre": rng.randrange(256), "notify_answer": rng.randrange(1 << 32)}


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