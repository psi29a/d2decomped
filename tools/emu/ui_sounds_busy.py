# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's UI sound busy test, FUN_00514fb0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u ui_sounds_busy.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00514fb0

FUN_00514fb0 (`ui_sounds_busy`) takes no argument. It reads the flag at
DAT_0x8817fc and answers 0 at once when that word is clear; otherwise it walks
the eight sample pointers of DAT_0x8817dc (stride 4, the loop bound the
immediate 0x8817fc, the address just past the eighth entry) and passes each one
to FUN_00515710 (`sample_key_get`, src-frontier.md:191: the dword at +0x1c of
the key struct). The first nonzero key ends the walk with EAX = 1; a walk that
reaches the bound leaves the zero of the last `TEST EAX,EAX`.

Both words belong to `ui_sounds_init` (FUN_00514db0, src-frontier.md:184): it
fills the eight slots through FUN_00515530 and then stores 1 at DAT_0x8817fc,
so the flag is the "UI sounds are up" marker while the immediate 0x8817fc is
the list's end address. `d2d_frontend_screen_run` (FUN_004359d0) is the only
caller: XrefsTo 0x514fb0 on 2026-12-14 gives its two calls at 0x435c63 and
0x435c75, inside the Sleep(0) loop net-join.md:973 reads as the front end
waiting on its sounds before FUN_00515070.

The oracle writes its own eight key blocks and the two globals, runs the real
code, and checks the answer, the pointers the key getter was entered with (a
code hook on its first instruction, so the real getter still runs), the 36
bytes of globals the call must leave alone, ESI across the PUSH/POP, and the
return landing on the magic address.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x514FB0
KEY_GET = 0x515710                # sample_key_get: returns [ECX+0x1c]
LIST = 0x8817DC                   # the eight sample pointers
FLAG = 0x8817FC                   # ui_sounds_init's marker; also the list's end address
SLOTS = 8
REGION = FLAG + 4 - LIST          # the eight pointers plus the flag
KEY_SIZE = 0x30
KEY_JUNK = 0x5A5A5A5A             # the getter's guarded first word
DECOY = 0x1E1E1E1E                # written at +0x18, the word an offset bug reads
ESI_IN = 0x11223344


class CaseFailure(Exception):
    pass


class Case:
    """One UI sound list: the init flag and the eight samples' key words."""

    def __init__(self, init, keys, decoys):
        self.init = init
        self.keys = tuple(keys)
        self.decoys = tuple(decoys)


class Scene:
    """The globals plus a key block per slot, as ui_sounds_init would leave them."""

    def __init__(self, machine, case):
        self.machine = machine
        self.blocks = []
        for key, decoy in zip(case.keys, case.decoys, strict=True):
            block = machine.alloc(KEY_SIZE)
            machine.w32(block, KEY_JUNK)              # +0x0: the getter's guard
            machine.w32(block + 0x4, 0xC0FFEE11)      # +0x4: read by nothing here
            machine.w32(block + 0x18, decoy)          # +0x18: the decoy word
            machine.w32(block + 0x1C, key)            # +0x1c: what the getter returns
            self.blocks.append(block)
        for index, block in enumerate(self.blocks):
            machine.w32(LIST + index * 4, block)
        machine.w32(FLAG, 1 if case.init else 0)

    def image(self):
        return self.machine.read(LIST, REGION)


def model(case, claim=None):
    """The answer and the slots the key getter runs on, from the case alone."""
    if not case.init and claim != "flag_gate_dropped":
        return 0, ()
    count = SLOTS
    stride = 1
    if claim == "loop_off_by_one":
        count = SLOTS - 1
    if claim == "end_from_flag":            # the loop bound taken from the flag word
        count = 1
    if claim == "loop_step_8":
        stride = 2
    seen = []
    for index in range(0, count, stride):
        seen.append(index)
        if claim == "idle_always_busy":
            return 1, tuple(seen)
        key = case.decoys[index] if claim == "key_offset_wrong" else case.keys[index]
        if claim == "key_signed_test" and key & 0x80000000:
            continue                        # a bug reading the key as a signed word
        if key != 0:
            return (key if claim == "returns_key_word" else 1), tuple(seen)
    return 0, tuple(seen)


CLAIMS = (
    "flag_gate_dropped",
    "end_from_flag",
    "loop_step_8",
    "loop_off_by_one",
    "key_offset_wrong",
    "idle_always_busy",
    "returns_key_word",
    "key_signed_test",
)


def idle():
    """A list whose eight samples are all idle."""
    return [0] * SLOTS


def fixed_cases():
    """(name, Case): each announced boundary and each claim's showing case."""
    keys = idle()
    return [
        # the flag clear: the walk never starts, even with a busy sample in the list
        ("flag_clear_busy_third", Case(False, [0, 0, 5] + keys[3:], [0] * SLOTS)),
        ("first_busy", Case(True, [7] + keys[1:], [0] * SLOTS)),
        ("last_busy", Case(True, keys[:7] + [9], [0] * SLOTS)),
        # a busy sample in the middle: the visited prefix shows the stride
        ("middle_busy_fourth", Case(True, [0, 0, 0, 6] + keys[4:], [0] * SLOTS)),
        ("all_idle", Case(True, keys, [0] * SLOTS)),
        # nonzero decoys at +0x18 with every key zero
        ("decoys_only", Case(True, keys, [DECOY] * SLOTS)),
        # the key word itself is what the code turns into 1
        ("busy_word_five", Case(True, [0, 0, 5] + keys[3:], [0] * SLOTS)),
        # bit 31 set is still a busy sample: the test is on nonzero, signed or not
        ("high_bit_busy", Case(True, keys[:5] + [0x80000000] + keys[6:], [0] * SLOTS)),
        # the flag clear with an idle list answers 0 and visits nothing
        ("flag_clear_idle", Case(False, keys, [0] * SLOTS)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        init = rng.random() < 0.7
        keys = []
        decoys = []
        for _ in range(SLOTS):
            roll = rng.random()
            if roll < 0.55:
                keys.append(0)
            elif roll < 0.70:
                keys.append(rng.choice((1, 0x80000000, 0x7FFFFFFF, 0xFFFFFFFF)))
            else:
                keys.append(rng.getrandbits(32))
            decoys.append(0 if rng.random() < 0.5 else rng.getrandbits(32))
        cases.append(("random", Case(init, keys, decoys)))
    return cases


def describe(case):
    return f"init={int(case.init)} keys=[{', '.join(f'{k:#x}' for k in case.keys)}]"


def verify(machine, seen, scene, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    seen.clear()
    before = scene.image()
    eax = machine.call(ADDR, regs={"esi": ESI_IN}, limit=4000)
    want, want_seen = model(case, claim)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the call did not return")
    if eax != want:
        raise CaseFailure(f"{describe(case)}: EAX {eax:#x}, model wants {want:#x}")
    want_ptrs = tuple(scene.blocks[index] for index in want_seen)
    if tuple(seen) != want_ptrs:
        slots = tuple(scene.blocks.index(pointer) if pointer in scene.blocks else -1
                      for pointer in seen)
        raise CaseFailure(f"{describe(case)}: the getter ran on slots {slots}, "
                          f"model wants {want_seen}")
    if machine.read(LIST, REGION) != before:
        raise CaseFailure(f"{describe(case)}: the list and the flag moved")
    if machine.r32(FLAG) != (1 if case.init else 0):
        raise CaseFailure(f"{describe(case)}: the flag is {machine.r32(FLAG):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESI) != ESI_IN:
        raise CaseFailure(f"{describe(case)}: ESI came back "
                          f"{machine.mu.reg_read(UC_X86_REG_ESI):#x}")
    return eax


def main():
    parser = argparse.ArgumentParser(description="the UI sound busy test")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    saved = machine.read(LIST, REGION)
    seen = []
    machine.mu.hook_add(UC_HOOK_CODE, lambda mu, _addr, _size, _user: seen.append(
        mu.reg_read(UC_X86_REG_ECX)), begin=KEY_GET, end=KEY_GET)

    fixed = fixed_cases()
    extra = max(0, args.count - len(fixed))          # --count 1 keeps the fixed boundaries
    cases = fixed + random_cases(random.Random(args.seed), extra)

    def run(case, claim=None):
        scene = Scene(machine, case)
        try:
            return verify(machine, seen, scene, case, claim)
        finally:
            machine.mu.mem_write(LIST, saved)

    for number, (name, case) in enumerate(cases):
        try:
            run(case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_00514fb0 ui_sounds_busy")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    run(case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_00514fb0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
