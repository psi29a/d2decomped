# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00515020 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python ui_sounds_stop_busy.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00515020

`FUN_00515020` (`0x515020..0x515055`, 54 bytes) takes no argument and returns
nothing. It stops the front end's UI samples that are still playing:

    CMP dword ptr [0x008817fc], 0     ; ui_sounds_init's "sounds are up" marker
    JZ 0x00515055                     ; sound down: nothing to do
    PUSH ESI
    MOV ESI, 0x8817dc                 ; the eight sample pointers
    NOP
  loop:
    MOV ECX, [ESI]
    CALL FUN_00515710                 ; sample_key_get -> [key + 0x1c]
    TEST EAX, EAX
    JZ 0x00515049                     ; no key: this sample is idle
    MOV ECX, [ESI]
    PUSH 0xc8                         ; the ramp time, 200
    XOR EDX, EDX                      ; the target, 0
    CALL FUN_00515c60                 ; the volume ramp of d2win-messages.md:176
  next:
    ADD ESI, 4
    CMP ESI, 0x8817fc                 ; the immediate: the address past slot eight
    JL loop
    POP ESI
    RET

So with the flag clear the walk never starts; with it set, each of the eight
slots whose `sample_key_get` key (`+0x1c` of the key struct, structs.tsv) is
nonzero gets `FUN_00515c60(sample, 0, 0xc8)`, and a slot with no key is passed
over. The walk stops at the immediate `0x8817fc`, eight slots of four bytes past
`0x8817dc`; the flag word is that same address read as a dword, which is why
`ui_sounds_busy` (`FUN_00514fb0`, ui_sounds_busy.md) walks the same list with
the same bound. `ui_sounds_init` (`FUN_00514db0`) fills the eight slots and then
stores 1 at the flag.

The five callers are `FUN_0042fdd0`, `FUN_00433bf0`, `FUN_00434790`,
`frontend_screen_run` (`FUN_004359d0`, names.tsv) and `FUN_004361b0`;
net-join.md:973's front-end `Sleep(0)` wait sits between this call and
`FUN_00515070`.

The oracle writes its own eight key blocks and the two globals, runs the real
code with the real `sample_key_get` behind it, and hooks `FUN_00515c60` to
record the sample, the target and the time each busy slot is stopped with.
Observables of a case: the pointers handed to the key getter, the ramp calls,
the 36 bytes of globals, `ESI` across the `PUSH`/`POP`, `ESP` after the `RET`
and `EIP == emu.RET_MAGIC`. Every global is preset dirty before each run, so a
store that does not fire shows up as residue. The stock body is checked byte
for byte first. `--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function (not compared): d2d has no
DirectSound UI sample list.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x515020
NAME = "ui_sounds_stop_busy"
KEY_GET = 0x515710                   # sample_key_get: answers [ECX + 0x1c]
RAMP = 0x515C60                      # FUN_00515c60: the volume ramp, RET 4
LIST = 0x8817DC                      # the eight sample pointers
FLAG = 0x8817FC                      # ui_sounds_init's marker; also the list's end
SLOTS = 8
KEY_SIZE = 0x30
KEY_JUNK = 0x5A5A5A5A                # the getter's guarded first word
DECOY = 0x1E1E1E1E                   # written at +0x18, the word an offset bug reads
RAMP_TIME = 0xC8                     # the time the busy slots are stopped with
RAMP_TARGET = 0                      # the target it passes
REGION = FLAG + 4 - LIST             # the eight pointers plus the flag
ESI_IN = 0x11223344
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4              # emu.call leaves RET_MAGIC at ESP, no argument
AFTER_RET = ENTRY_ESP + 4            # the bare RET pops only the return word
STOCK = ((FUNC, "833d fc17880000742c56be dc178800908b0ee8 d90600"
                 "0085c0740e8b0e68c800000033d2e817 0c000083 c604"
                 "81fe fc178800 7cdc 5ec3".replace(" ", ""), "body"),)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    for address, text, _ in STOCK:
        want = bytes.fromhex(text)
        if len(want) != 0x515056 - FUNC:
            raise SystemExit(f"STOCK for FUN_{address:08x} is {len(want)} bytes")
        got = bytes(machine.read(address, len(want)))
        if got != want:
            raise SystemExit(f"FUN_{address:08x} does not carry the {len(want)} body "
                             f"the oracle rebuilds: {got.hex()}")


class Case:
    """One UI sound list: the init flag and the eight samples' key words."""

    def __init__(self, up, keys, decoys):
        self.up = up
        self.keys = tuple(keys)
        self.decoys = tuple(decoys)


class Rig:
    """The globals plus a key block per slot, as ui_sounds_init would leave them."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.keys_seen = []
        self.ramps = []
        machine = self.machine
        machine.mu.hook_add(UC_HOOK_CODE, self.on_key_get, begin=KEY_GET, end=KEY_GET)
        machine.hook(RAMP, self.on_ramp, 1)   # FUN_00515c60 is RET 4 over the time word

    def on_key_get(self, mu, address, size, _):
        self.keys_seen.append(mu.reg_read(UC_X86_REG_ECX))

    def on_ramp(self, machine):
        # The call site leaves the sample in ECX and the target in EDX; the time
        # is the stack word FUN_00515c60's own RET 4 pops.
        self.ramps.append((machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return 0

    def build(self, case):
        """Write the case's blocks and globals; return the block per slot."""
        machine = self.machine
        blocks = []
        for key, decoy in zip(case.keys, case.decoys):
            block = machine.alloc(KEY_SIZE)
            machine.w32(block, KEY_JUNK)              # +0x0: the getter's guard
            machine.w32(block + 0x4, 0xC0FFEE11)      # +0x4: read by nothing here
            machine.w32(block + 0x18, decoy)          # +0x18: the decoy word
            machine.w32(block + 0x1C, key)            # +0x1c: what the getter returns
            blocks.append(block)
        for index, block in enumerate(blocks):
            machine.w32(LIST + index * 4, block)
        machine.w32(FLAG, 1 if case.up else 0)
        return blocks

    def run(self, case):
        """Set the list up and call FUN_00515020."""
        machine = self.machine
        mu = machine.mu
        blocks = self.build(case)
        self.keys_seen.clear()
        self.ramps.clear()
        machine.mu.mem_write(ENTRY_ESP - 0x20, pattern(0x40, 0x5A))
        machine.call(FUNC, limit=10000, regs={"esi": ESI_IN})
        index_of = {block: index for index, block in enumerate(blocks)}
        return {
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "keys_seen": [index_of.get(pointer, -1) for pointer in self.keys_seen],
            "ramps": [(index_of.get(sample, -1), target, time_)
                      for sample, target, time_ in self.ramps],
            "globals": bytes(machine.read(LIST, REGION)),
            "blocks": [bytes(machine.read(block, KEY_SIZE)) for block in blocks],
        }


def model(rig, case, mutation=None):
    """What FUN_00515020 should leave behind, from the disassembly and the case."""
    up = case.up
    if mutation == "flag_gate_dropped":
        up = True
    elif mutation == "flag_gate_inverted":
        up = not case.up
    count = SLOTS
    stride = 1
    if mutation == "loop_step_8":
        stride = 2
    elif mutation == "loop_off_by_one":
        count = SLOTS - 1
    elif mutation == "loop_bound_is_the_flag_word":
        count = 1                              # the bound read from the flag, not the address
    keys_seen = []
    ramps = []
    slots = [] if not up else list(range(0, count, stride))
    for index in slots:
        key = case.decoys[index] if mutation == "key_offset_wrong" else case.keys[index]
        if mutation == "key_at_plus_20":
            key = 0xC0FFEE11
        keys_seen.append(index)
        busy = key != 0
        if mutation == "busy_test_is_signed" and key & 0x80000000:
            busy = False
        elif mutation == "idle_always_stopped":
            busy = True
        elif mutation == "busy_never_stopped":
            busy = False
        if busy:
            sample = index
            if mutation == "ramp_gets_the_next_slot":
                sample = min(index + 1, SLOTS - 1)
            target = RAMP_TARGET
            if mutation == "target_is_minus_one":
                target = 0xFFFFFFFF
            time_ = RAMP_TIME
            if mutation == "time_is_0xc7":
                time_ = 0xC7
            elif mutation == "time_is_0xc9":
                time_ = 0xC9
            ramps.append((sample, target, time_))
    return {
        "keys_seen": keys_seen,
        "ramps": ramps,
        "esi": ESI_IN if mutation != "esi_not_restored" else ESI_IN + count * stride * 4,
        "esp": AFTER_RET if mutation != "esp_off_by_four" else AFTER_RET - 4,
    }


def fixed_cases():
    """(name, Case): each announced boundary and each mutant's showing case."""
    keys = [0] * SLOTS
    return [
        ("flag_clear_busy_third", Case(False, [0, 0, 5] + keys[3:], [0] * SLOTS)),
        ("first_busy", Case(True, [7] + keys[1:], [0] * SLOTS)),
        ("last_busy", Case(True, keys[:7] + [9], [0] * SLOTS)),
        ("middle_busy_fourth", Case(True, [0, 0, 0, 6] + keys[4:], [0] * SLOTS)),
        ("all_idle", Case(True, keys, [0] * SLOTS)),
        ("decoys_only", Case(True, keys, [DECOY] * SLOTS)),
        ("high_bit_busy", Case(True, keys[:5] + [0x80000000] + keys[6:], [0] * SLOTS)),
        ("two_busy", Case(True, [3, 0, 0, 0, 0, 0, 0, 4], [0] * SLOTS)),
        ("flag_clear_idle", Case(False, keys, [0] * SLOTS)),
    ]


def random_case(rng):
    """A list whose flag and key words move, so both arms of the gate run."""
    up = rng.random() < 0.7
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
    return Case(up, keys, decoys)


def describe(case):
    return f"up={int(case.up)} keys=[{', '.join(f'{k:#x}' for k in case.keys)}]"


OBSERVABLES = ("esi", "esp", "keys_seen", "ramps")

MUTATIONS = ("flag_gate_dropped", "flag_gate_inverted", "loop_step_8",
             "loop_off_by_one", "loop_bound_is_the_flag_word", "key_offset_wrong",
             "key_at_plus_20", "busy_test_is_signed", "idle_always_stopped",
             "busy_never_stopped", "ramp_gets_the_next_slot",
             "target_is_minus_one", "time_is_0xc7", "time_is_0xc9",
             "esi_not_restored", "esp_off_by_four")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, entry in enumerate(cases):
        case = entry[1] if isinstance(entry, tuple) else entry
        want = model(rig, case, mutation)
        got = rig.run(case)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {describe(case)} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()