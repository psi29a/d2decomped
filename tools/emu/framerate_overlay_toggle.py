# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00477c00 (framerate_overlay_toggle) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python framerate_overlay_toggle.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00477c00 005fe060

FUN_00477c00 (`0x477c00..0x477c5f`, 96 bytes, no arguments, plain `RET`
except for its tail) is the `/framerate` chat command (chat-commands.md).
Its two callers are `chat_parse_line` (FUN_0047c420) at `0x47c498` and
FUN_00477c60 (`/fps`) at `0x477c72`, XrefsTo measured 2026-12-26. It:

- stores 0 in the fps flag 0x7bb3ac;
- sets the overlay flag 0x7bb3a4 to (old == 0) - a toggle, so any nonzero
  old value turns it off - and returns at once when that is 0;
- otherwise calls `renderer_stats` (FUN_004f5290, video-drivers.md +0x4c:
  the Glide / Direct3D stats record at 0x7c90c8, software 0) and zeroes 16
  counter dwords of a non-null answer (+4, +8, +0x10, +0x14, +0x24..+0x38,
  +0x48, +0x4c, +0x50, +0x60, +0x64, +0x68);
- pops ESI and tail-jumps to `clear_88cb0c` (FUN_005fe060), which runs for
  real here: 0x88cb10 and 0x88cb0c both get 0.

The oracle hooks only the stats getter; the toggle, the zeroing and the tail
jump run as game.exe wrote them. Every case pre-plants the two flags and the
two cleared globals, fills a sentinel-patterned record block, then compares
the ordered log, the four globals, every byte of the block, the preserved
registers (ESI carries a sentinel through the PUSH / POP) and the stack
pointer. Fixed cases cover the full on path, the off path (early return), an
on path with a null stats record (the tail still runs) and a nonzero-but-one
old overlay flag; random cases re-roll them. Every mutation must be caught by
a fixed case, so `--count 1` proves the same thing as the default run.

No MPQs are read.
"""
import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x477C00                # the /framerate handler itself
STATS_GETTER = 0x4F5290        # renderer_stats: the debug overlays' stats record
OVERLAY_FLAG = 0x7BB3A4        # the frame-rate overlay flag, toggled
FPS_FLAG = 0x7BB3AC            # the /fps "already asked" flag, cleared
CLEAR_A = 0x88CB10             # clear_88cb0c's two globals (FUN_005FE060 runs for real)
CLEAR_B = 0x88CB0C
CLEAR_SENTINELS = {CLEAR_A: 0x51515151, CLEAR_B: 0x61616161}
ESI_SENTINEL = 0x42424242
RECORD_SIZE = 0x100
# the counter dwords a non-null stats record gets zeroed at
ZEROED = (0x4, 0x8, 0x10, 0x14, 0x24, 0x28, 0x2C, 0x30, 0x34, 0x38,
          0x48, 0x4C, 0x50, 0x60, 0x64, 0x68)
MASK = 0xFFFFFFFF
LIMIT = 100_000

MUTATIONS = (
    "the_fps_flag_is_not_cleared",               # 0x7bb3ac keeps its old value
    "the_overlay_toggle_latches_on",             # the overlay flag is set to 1 whatever it was
    "the_stats_call_is_skipped_when_on",         # turning the overlay on does not call renderer_stats
    "an_offset_is_missing_from_the_clear_list",  # +0x4c is left out of the zeroed dwords
    "the_null_record_skips_the_clear",           # a null stats record also skips clear_88cb0c
    "the_clear_runs_also_when_the_overlay_goes_off",  # the early return still runs stats and the tail
)

Case = namedtuple("Case", "overlay fps has_record pattern")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def model(case, mutation):
    """The (log, overlay, fps, globals cleared) under a mutation; the real flow
    is the no-mutation path. The record block's zeroes follow from `overlay`."""
    calls = []
    new_overlay = 1 if case.overlay == 0 else 0
    if mutation == "the_overlay_toggle_latches_on":
        new_overlay = 1
    fps = case.fps if mutation == "the_fps_flag_is_not_cleared" else 0
    turned_off = new_overlay == 0
    # the early return is real; only a mutant runs the tail as well
    if turned_off and mutation != "the_clear_runs_also_when_the_overlay_goes_off":
        return calls, new_overlay, fps, False
    if mutation != "the_stats_call_is_skipped_when_on":
        calls.append(("stats",))
    cleared = not (case.has_record is False and mutation == "the_null_record_skips_the_clear")
    return calls, new_overlay, fps, cleared


class Rig:
    """One emulated game.exe with the stats getter hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.record_pointer = 0
        self.record_base = machine.alloc(RECORD_SIZE)
        machine.hook(STATS_GETTER, self.on_stats, 0)

    def on_stats(self, emu_obj):
        self.calls.append(("stats",))
        return self.record_pointer

    def plant(self, case):
        """Pre-plant the flags and the two globals; fill the record block with
        the case's pattern byte. Returns the block's pre-image."""
        machine = self.machine
        machine.w32(OVERLAY_FLAG, case.overlay)
        machine.w32(FPS_FLAG, case.fps)
        for address, value in CLEAR_SENTINELS.items():
            machine.w32(address, value)
        block = bytes([case.pattern]) * RECORD_SIZE
        machine.mu.mem_write(self.record_base, block)
        self.record_pointer = self.record_base if case.has_record else 0
        return block

    def run(self, case):
        """One call against the real code. Returns every observation."""
        machine = self.machine
        pre = self.plant(case)
        self.calls.clear()
        try:
            ret = machine.call(ADDR, regs={"esi": ESI_SENTINEL}, limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        observations = {
            "log": list(self.calls),
            "overlay": machine.r32(OVERLAY_FLAG),
            "fps": machine.r32(FPS_FLAG),
            "block": machine.read(self.record_base, RECORD_SIZE),
            "pre": pre,
            "clear": (machine.r32(CLEAR_A), machine.r32(CLEAR_B)),
            "registers": {register: machine.mu.reg_read(register) for register in
                          (UC_X86_REG_EBX, UC_X86_REG_EDI, UC_X86_REG_ESI)},
            "esp_ok": machine.mu.reg_read(UC_X86_REG_ESP) == emu.STACK + emu.STACK_SIZE - 0x1000,
            "ret": ret,
        }
        return observations


def compare(number, case, got, mutation):
    """The log, the globals, the record block, the registers and the stack
    against the model's. Raises on the first difference."""
    want_calls, want_overlay, want_fps, want_cleared = model(case, mutation)
    if tuple(got["log"]) != tuple(want_calls):
        raise SystemExit(f"case {number}: call log differs:\n  got  {got['log']}\n  want {want_calls}")
    if got["overlay"] != want_overlay:
        raise SystemExit(f"case {number}: overlay flag {got['overlay']:#x}, model {want_overlay:#x}")
    if got["fps"] != want_fps & MASK:
        raise SystemExit(f"case {number}: fps flag {got['fps']:#x}, model {want_fps & MASK:#x}")
    zeroed_offsets = ZEROED if mutation != "an_offset_is_missing_from_the_clear_list" else \
        tuple(offset for offset in ZEROED if offset != 0x4C)
    want_block = bytearray(got["pre"])
    if case.has_record and want_overlay != 0:
        for offset in zeroed_offsets:
            struct.pack_into("<I", want_block, offset, 0)
    if got["block"] != bytes(want_block):
        idx = next(k for k in range(len(got["block"])) if got["block"][k] != want_block[k])
        raise SystemExit(f"case {number}: record block differs at offset {idx:#x}: "
                         f"got={got['block'][idx]:#02x} want={want_block[idx]:#02x}")
    want_clear = (0, 0) if want_cleared else tuple(CLEAR_SENTINELS[address] for address in (CLEAR_A, CLEAR_B))
    if got["clear"] != want_clear:
        raise SystemExit(f"case {number}: cleared globals {[hex(v) for v in got['clear']]}, "
                         f"model {[hex(v) for v in want_clear]}")
    for register, value in got["registers"].items():
        want = ESI_SENTINEL if register == UC_X86_REG_ESI else 0
        if value != want:
            raise SystemExit(f"case {number}: clobbered register {register:#x}: "
                             f"got {value:#x} want {want:#x}")
    if not got["esp_ok"]:
        raise SystemExit(f"case {number}: the stack pointer did not come back")


def fixed_cases():
    return [
        # the full on path: the overlay turns on, the stats record's counters
        # are zeroed and the tail runs
        Case(0, 0x1234, True, 0xA5),
        # the off path: an overlay that is on goes off and returns at once;
        # the record block and both globals keep their planted values
        Case(1, 0x7777, True, 0x3C),
        # on with a null stats record: no zeroing, but the tail still runs
        Case(0, 5, False, 0xA5),
        # any nonzero old overlay flag is off (SETZ over "old == 0")
        Case(2, MASK, True, 0x96),
    ]


def random_case(rng):
    """Random shapes: any preset flag values, a record or not, and a pattern
    byte that is never zero."""
    overlay = rng.choice([0, 0, 1, 2, rng.randrange(1 << 32)])
    return Case(overlay, rng.randrange(1 << 32), rng.random() < 0.75, rng.randrange(1, 256))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261226)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases()
    rng = random.Random(args.seed)
    cases = list(fixed) + [random_case(rng) for _ in range(max(args.count - len(fixed), 0))]

    def check(number, case, mutation):
        compare(number, case, rig.run(case), mutation)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (framerate_overlay_toggle)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except Budget as err:
                    raise SystemExit(f"FAIL {err}") from None
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()