# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0040eb10 (video_mode_stub) of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python video_mode_stub.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0040eb10

`FUN_0040eb10` (3 bytes, 0x40eb10..0x40eb12) answers zero. The listing below is
`Disasm 0x40eb10 0x40eb13` of 2026-12-22; run-start-state-reset.md:25 already records
the body as `XOR EAX,EAX; RET`.

    0040eb10  XOR EAX,EAX                ; 31 c0   the answer, whatever arrived in the registers
    0040eb12  RET                        ; c3      no stack word to clean

Its five callers are all frames that ask a question and act on the answer:
`cinematic_play` (`FUN_00431870`, names.tsv) at 0x431898, `menu_intro_setup`
(`FUN_00433640`, names.tsv — which copies "640x292" on the zero answer and "640x146"
on a non-zero one), `run_start_state_reset` (`FUN_00483310`, names.tsv) at 0x483317,
which stores the zero flag at +2 of its state block, and two more single-call frames.
video.md:15 reads it as the interlaced video-mode setter, so this build answers that
setter with mode-less zero rather than a real mode."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x40EB10
NAME = "video_mode_stub"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("33c0" "c3")

# Scratch regions: below the frame the caller's own words live, above it room for two
# more dwords. Nothing of the function may touch either.
SCRATCH_BELOW = 4                # dwords under ENTRY_ESP
SCRATCH_ABOVE = 4                # dwords over the return word

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4           # no stack arguments: the return word alone
ESP_AFTER_RET = ENTRY_ESP + 4

PRESERVED = ("EDX", "EBX", "ESI", "EDI")


class Rig:
    """One emulator running the stub with preset registers and a prefilled scratch."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")

    def run(self, preset):
        """Call the stub with one value in each register and read back what it left."""
        machine = self.machine
        regs = {"EAX": preset["eax"]}
        for name in PRESERVED:
            regs[name] = preset[name.lower()]
        below_at = ENTRY_ESP - 4 * SCRATCH_BELOW
        above_at = ENTRY_ESP + 4
        patterns = [bytes(range(0x31, 0x31 + 4 * SCRATCH_BELOW)),
                    bytes(range(0x61, 0x61 + 4 * SCRATCH_ABOVE))]
        machine.mu.mem_write(below_at, patterns[0])
        machine.mu.mem_write(above_at, patterns[1])
        result = machine.call(FUNC, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "eax": result & 0xFFFFFFFF,
            "registers": [machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name)) for name in PRESERVED],
            "below": bytes(machine.read(below_at, len(patterns[0]))),
            "above": bytes(machine.read(above_at, len(patterns[1]))),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def model(preset, scratch_below, scratch_above, mutation=None):
    """What the stub should do from the disassembly and the case inputs only."""
    eax = 0
    if mutation == "result_not_zero":                       # as if it answered -1
        eax = 0xFFFFFFFF
    elif mutation == "result_is_the_preset":                # as if it passed EAX through
        eax = preset["eax"]

    registers = [preset[name.lower()] for name in PRESERVED]
    if mutation == "presets_dropped":                       # as if the RET cleared them too
        registers = [0] * len(registers)

    below, above = scratch_below, scratch_above
    if mutation == "scratch_written":                       # as if it stored into the frame's room
        below = bytearray(below)
        below[0] = 0
    elif mutation == "words_above_zeroed":                  # as if it wrote over its caller's words
        above = b"\0" * len(above)

    stack = b"" if mutation == "entry_word_missing" else struct.pack("<I", emu.RET_MAGIC & 0xFFFFFFFF)
    esp = ESP_AFTER_RET + (4 if mutation == "esp_off_by_four_after" else 0)
    return {
        "eax": eax,
        "registers": registers,
        "below": bytes(below),
        "above": bytes(above),
        "stack": stack,
        "esp": esp,
    }


OBSERVABLES = ("eax", "registers", "below", "above", "stack", "esp")

MUTATIONS = ("result_not_zero", "result_is_the_preset", "presets_dropped", "scratch_written",
             "words_above_zeroed", "entry_word_missing", "esp_off_by_four_after")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, list) and isinstance(want, list):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return f"{key}[{index}] got=0x{a & 0xFFFFFFFF:08x} want=0x{b & 0xFFFFFFFF:08x}"
        return None
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"{key} first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x}")
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the model over preset register values."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = [{"eax": 0x2A, "edx": 0, "ebx": 0, "esi": 0, "edi": 0},
               {"eax": 0xFFFFFFFF, "edx": 1, "ebx": 2, "esi": 3, "edi": 4}]
    while len(presets) <= max(count, 6):
        presets.append({"eax": rng.getrandbits(32),
                        **{name.lower(): rng.getrandbits(32) for name in PRESERVED}})
    below = bytes(range(0x31, 0x31 + 4 * SCRATCH_BELOW))
    above = bytes(range(0x61, 0x61 + 4 * SCRATCH_ABOVE))
    for case_index, preset in enumerate(presets):
        got = rig.run(preset)
        want = model(preset, below, above, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} eax_in=0x{preset['eax']:08x} "
                        f"{key}: {difference}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = 2
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()
