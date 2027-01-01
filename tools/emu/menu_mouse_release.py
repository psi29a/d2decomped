# SPDX-License-Identifier: GPL-3.0-or-later
r"""menu_mouse_release against game.exe (FUN_0047D840).

    cd tools/emu
    .venv/bin/python -u menu_mouse_release.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0047d840

FUN_0047D840 (0x47d840..0x47d899, 90 bytes) is the game menu's LMB-up
handler (menu.md's "LMB up" row; d2d models it as GameMenu::input's
release branch). One stack word, the menu record, with ret 4:

    EBX = word[record+0xe]               ; read before any branch
    if DAT_007bc948 (held):
        FUN_0047D520()                   ; the hit row from the globals and
                                         ; EBX; plain RET -> nstack 0
        if its answer == DAT_007bc938 (the selected row):
            FUN_0047D5C0()               ; activate; plain RET, its answer drops
    FUN_0044DA40()                       ; mouse_buttons_reset; plain RET
    DAT_007bc948 := 0 and DAT_007bc94c := 0   ; held = drag = 0
    record+0x18 := 1, record+0x1c := 0   ; the handled idiom of gated_record_setup
    return FUN_00420290(record)          ; break_cmd_add's thunk with the record
                                         ; pushed; ret 4 there -> nstack 1

The observables are the ordered call records - ECX and EBX at the hit stub,
the reset and the record word at break_cmd_add - the four stored words and
the returned word, which on every path is break_cmd_add's answer. The run
returns to the sentinel with ESP at its base.

Eight mutants - the held gate reading the drag slot, both branch
directions inverted, EBX taking the next word, the selected row compared
through 0x7bc93c, the drag store writing the held slot, the first record
store swapping slots and break_cmd_add pushing EDI - each diverge on a
fixed case (the self-check below proves it) and are caught at the default
count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x47D840
NAME = "menu_mouse_release"
HELD = 0x7BC948                       # the menu's held flag
DRAG = 0x7BC94C                       # the menu's drag flag
SELECTED = 0x7BC938                   # the selected row
SHIFT_SLOT = 0x7BC93C                 # the word one above it, a mutant reads this
HIT_FN = 0x47D520                     # the hit row; plain RET
ACTIVATE_FN = 0x47D5C0                # activate the selected row; plain RET
RESET_FN = 0x44DA40                   # mouse_buttons_reset; plain RET
BREAK_CMD = 0x420290                  # break_cmd_add's thunk; ret 4 here -> nstack 1
CALL_LIMIT = 4_000_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("held_gate_reads_drag", 0x47D845, 0x48, 0x4C),           # cmps DAT_007bc94c
    ("hold_branch_inverted", 0x47D853, 0x74, 0x75),           # asks the hit on a clear held
    ("ebx_takes_the_next_word", 0x47D852, 0x0E, 0x10),        # word[record+0x10]
    ("selected_slot_shifted", 0x47D85C, 0x38, 0x3C),          # compares DAT_007bc93c
    ("selected_branch_inverted", 0x47D860, 0x75, 0x74),       # activates on another row
    ("break_cmd_pushes_edi", 0x47D86C, 0x56, 0x57),           # EDI, not the record
    ("drag_store_writes_held_slot", 0x47D879, 0x4C, 0x48),    # DAT_007bc948 twice
    ("first_record_store_swapped", 0x47D883, 0x18, 0x1C),     # the 1 lands at +0x1c
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


M32 = 0xFFFFFFFF


def plan(case):
    """The call records; the returned word is break_cmd_add's answer."""
    log = []
    if case["held"]:
        log.append(("hit", case["ecx"], case["ebx"]))
        if (case["hit_answer"] & M32) == (case["selected"] & M32):
            log.append(("activate",))
    log.append(("reset",))
    log.append(("break_cmd", case["record"]))
    return {"log": log, "answer": case["break_answer"]}


class Rig:
    """One emulator; the four callees are recorders with planted answers."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.hit_answer = 0
        self.activate_answer = 0
        self.break_answer = 0
        machine.hook(HIT_FN, self._hit, 0)
        machine.hook(ACTIVATE_FN, self._activate, 0)
        machine.hook(RESET_FN, self._reset, 0)
        machine.hook(BREAK_CMD, self._break_cmd, 1)

    def _hit(self, machine):
        self.log.append(("hit", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EBX)))
        return self.hit_answer

    def _activate(self, machine):
        self.log.append(("activate",))
        return self.activate_answer

    def _reset(self, machine):
        self.log.append(("reset",))
        return 0

    def _break_cmd(self, machine):
        self.log.append(("break_cmd", machine.arg(0)))
        return self.break_answer


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    record = machine.alloc(0x40)
    want = plan(dict(case, record=record))
    machine.mu.mem_write(record + 0xE, struct.pack("<H", case["ebx"] & 0xFFFF))
    machine.mu.mem_write(record + 0x10, struct.pack("<H", (case["ebx"] ^ 0xDEAD) & 0xFFFF))
    machine.w32(record + 0x18, case["field_18"])
    machine.w32(record + 0x1c, case["field_1c"])
    machine.w32(HELD, case["held"] & M32)
    machine.w32(DRAG, case["drag"] & M32)
    machine.w32(SELECTED, case["selected"])
    machine.w32(SHIFT_SLOT, case["shift_slot"])
    rig.log.clear()
    rig.hit_answer = case["hit_answer"] & M32
    rig.activate_answer = case["activate_answer"] & M32
    rig.break_answer = case["break_answer"] & M32
    machine.call(FUNC, record, ecx=case["ecx"], limit=CALL_LIMIT)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    for address, value, label in ((HELD, 0, "held"), (DRAG, 0, "drag"),
                                  (record + 0x18, 1, "the record's +0x18"),
                                  (record + 0x1c, 0, "the record's +0x1c")):
        got = machine.r32(address)
        if got != value:
            raise CaseFailure(f"{label} came back {got:#x}, want {value:#x}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & M32
    if eax != want["answer"] & M32:
        raise CaseFailure(f"EAX came back {eax:#x}, want {want['answer'] & M32:#x}")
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


# A held release that activates and one that hits another row, plus a
# released one with the drag flag set - together every mutant diverges on
# one of these (fixed cases first so `--count 1` reaches each catch). The
# two record words start apart from what the stores write and the shifted
# selected slot differs from the real one in every case.
FIXED = [
    ("held_hit_row_selected_activates",
     {"ecx": 0x0ECCA_0001, "ebx": 0xBEEF, "held": 1, "drag": 5,
      "selected": 0x2A, "shift_slot": 0x999, "hit_answer": 0x2A,
      "activate_answer": 0x4D4D_4D4D, "break_answer": 0x1357_2468,
      "field_18": 0x77, "field_1c": 0x33}),
    ("held_other_row_only_resets",
     {"ecx": 0x0ECCA_0002, "ebx": 0xBEE5, "held": 1, "drag": 6,
      "selected": 0x2A, "shift_slot": 0x998, "hit_answer": 0x2B,
      "activate_answer": 0x4D4D_4D4E, "break_answer": -1,
      "field_18": 0x76, "field_1c": 0x34}),
    ("released_with_drag_only_resets",
     {"ecx": 0x0ECCA_0003, "ebx": 0xBEE6, "held": 0, "drag": 7,
      "selected": 0x2A, "shift_slot": 0x997, "hit_answer": 0x2B,
      "activate_answer": 0x4D4D_4D4F, "break_answer": 3,
      "field_18": 0x75, "field_1c": 0x35}),
]


def random_case(rng):
    """Any flags, rows and answers; the three shapes come up by chance too."""
    return {"ecx": rng.getrandbits(32), "ebx": rng.randrange(0x10000),
            "held": rng.choice((0, 1, rng.randrange(2))),
            "drag": rng.choice((0, 1, rng.randrange(0x100))),
            "selected": rng.choice((0, 1, -1, rng.getrandbits(32))),
            "shift_slot": rng.getrandbits(32),
            "hit_answer": rng.choice((-1, 0, 1, rng.getrandbits(32))),
            "activate_answer": rng.getrandbits(32),
            "break_answer": rng.choice((-1, 0, 1, rng.getrandbits(32))),
            "field_18": rng.getrandbits(32), "field_1c": rng.getrandbits(32)}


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