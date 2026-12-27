# SPDX-License-Identifier: GPL-3.0-or-later
r"""The `/fps` overlay toggle on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python fps_overlay.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00477c60 FUN_00477c00

FUN_00477c60 (`0x477c60..0x477c81`, 34 bytes, no arguments, plain `RET`) is the chat
parser's `/fps` handler, its only caller `FUN_0047c420` at `0x47c46a`. Two dwords hold
the overlay state: `0x7bb3a4` (overlay on or off) and `0x7bb3ac` (the `/fps` flavour of
the overlay, set by this function).

- When `0x7bb3ac` is non-zero or `0x7bb3a4` is zero, FUN_00477c60 calls
  `FUN_00477c00` (`0x477c00..0x477c60`, the `/framerate` handler). When the
  overlay is already on (`0x7bb3a4` non-zero) with `0x7bb3ac` clear, it
  calls nothing.
- FUN_00477c00 clears `0x7bb3ac`, flips `0x7bb3a4` (zero becomes one, any
  non-zero value becomes zero), and stops when the overlay went off.
  When the overlay went on it asks `FUN_004f5290` for the debug stats record
  (`[0x7c8cc0] + 0x4c`, a jump through a driver table), zeroes the sixteen
  dwords at record offsets `+0x4, +0x8, +0x10, +0x14, +0x24, +0x28, +0x2c, +0x30,
  +0x34, +0x38, +0x48, +0x4c, +0x50, +0x60, +0x64, +0x68` when the answer is
  non-zero, and tail-jumps `FUN_005fe060`, which zeroes `0x88cb10` and
  `0x88cb0c`.
- FUN_00477c60 then sets `0x7bb3ac` to one, whatever happened before.

## The oracle

Both FUN_00477c60 and FUN_00477c00 run as game.exe wrote them. Only
`FUN_004f5290` is hooked at its entry: it is logged and answered from the
case, either zero or a freshly allocated record prefilled with `0xa5` bytes,
so a dword the pass does not zero stays recognisable. `FUN_005fe060` runs
for real, and `0x88cb10` / `0x88cb0c` start as non-zero sentinels, so the
model can tell whether the tail jump happened. Afterwards the call log,
both overlay dwords, the record's bytes and both clear dwords are compared
against the model.

Fixed cases cover the four gate combinations, non-zero magnitudes for both
dwords and a null record answer; random cases re-roll all of it.
`--mutation-check` plants defects in the model: `call_skipped`,
`call_always`, `call_on_ac_only`, `toggle_stays`, `toggle_always_on`,
`ac_not_forced`, `stats_on_off`, `record_not_zeroed`, `record_zeroed_all`
and `fe060_skipped`.

No MPQs are read. `chat_parse.py` only hooked both toggles; this oracle runs
them.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu

FUNC = 0x477C60                  # the /fps handler
FRAMERATE = 0x477C00             # the /framerate handler, called by FUNC
STATS_RECORD = 0x4F5290          # [0x7c8cc0] + 0x4c: the debug stats record
OVERLAY = 0x7BB3A4               # non-zero: the frame-rate overlay is on
FPS_ON = 0x7BB3AC                # one: the overlay shows /fps, set by FUNC
CLEAR_LO = 0x88CB0C              # zeroed by FUN_005fe060
CLEAR_HI = 0x88CB10              # zeroed by FUN_005fe060
RECORD_SIZE = 0x80               # past the last zeroed dword at +0x68
RECORD_ZEROED = (0x04, 0x08, 0x10, 0x14, 0x24, 0x28, 0x2C, 0x30,
                 0x34, 0x38, 0x48, 0x4C, 0x50, 0x60, 0x64, 0x68)
FILLER = 0xA5
GARBAGE_LO = 0x11223344
GARBAGE_HI = 0x55667788
M32 = 0xFFFFFFFF


def _u32(value):
    return value & M32


class Rig:
    """Runs FUN_00477c60 on game.exe with only the stats-record getter hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.log = []
        self.handle = 0
        self.machine.hook(STATS_RECORD, self.on_stats_record, 0)

    def on_stats_record(self, _current):
        """Logs the call and answers with the case's record handle."""
        self.log.append(("stats_record",))
        return _u32(self.handle)


def expected(case, mutation=None):
    """What the two flags, the call log, the record and the clear dwords must hold afterwards."""
    overlay_init, fps_init, record = case["overlay"], case["fps"], case["record"]
    calls = fps_init != 0 or overlay_init == 0
    if mutation == "call_always":
        calls = True
    if mutation == "call_skipped":
        calls = False
    if mutation == "call_on_ac_only":
        calls = fps_init != 0
    overlay = overlay_init
    log = []
    record_bytes = bytes([FILLER]) * RECORD_SIZE if record else None
    clear = (GARBAGE_LO, GARBAGE_HI)
    if calls:
        if mutation == "toggle_stays":
            overlay = overlay_init
        elif mutation == "toggle_always_on":
            overlay = 1
        else:
            overlay = 0 if overlay_init != 0 else 1
        if overlay_init == 0 or mutation == "stats_on_off":
            log.append(("stats_record",))
            if overlay_init == 0:
                if record and mutation != "record_not_zeroed":
                    data = bytearray(record_bytes)
                    offsets = range(RECORD_SIZE) if mutation == "record_zeroed_all" else (
                        byte for offset in RECORD_ZEROED for byte in range(offset, offset + 4))
                    for byte in offsets:
                        data[byte] = 0
                    record_bytes = bytes(data)
                if mutation != "fe060_skipped":
                    clear = (0, 0)
    fps = 1 if mutation != "ac_not_forced" else (0 if calls else fps_init)
    return log, _u32(overlay), _u32(fps), record_bytes, clear


def fixed_cases():
    """One case per gate combination, non-zero magnitudes and a null record."""
    def case(overlay, fps, record):
        return {"overlay": overlay, "fps": fps, "record": record}

    return [
        case(0, 0, True),                            # overlay off: toggle on
        case(0, 0, False),                           # overlay off, no record
        case(0, 1, True),                            # overlay off, /fps already set
        case(1, 0, True),                            # overlay on, /fps clear: no call
        case(1, 1, True),                            # overlay on, /fps set: toggle off
        case(1, 0, False),                           # no-call path, no record
        case(2, 0, True),                            # non-zero magnitude, no call
        case(0, 2, False),                           # non-zero /fps magnitude
        case(0x80000000, 0, True),                   # large non-zero, no call
        case(1, 0xFFFFFFFF, False),                  # toggle off, large /fps value
    ]


def random_case(rng):
    return {"overlay": rng.choice((0, 1, 2, 0x80000000, 0xFFFFFFFF)),
            "fps": rng.choice((0, 1, 2, 0x80000000)),
            "record": rng.random() < 0.5}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        machine.w32(OVERLAY, _u32(one["overlay"]))
        machine.w32(FPS_ON, _u32(one["fps"]))
        machine.w32(CLEAR_LO, GARBAGE_LO)
        machine.w32(CLEAR_HI, GARBAGE_HI)
        buffer = machine.alloc(RECORD_SIZE) if one["record"] else 0
        if buffer:
            machine.mu.mem_write(buffer, bytes([FILLER]) * RECORD_SIZE)
        rig.handle, rig.log = buffer, []
        want_log, want_overlay, want_fps, want_record, want_clear = expected(one, mutation)
        machine.call(FUNC)
        if list(rig.log) != want_log:
            return f"case {number}: the calls are {list(rig.log)}, the model says {want_log}"
        got_overlay, got_fps = _u32(machine.r32(OVERLAY)), _u32(machine.r32(FPS_ON))
        if (got_overlay, got_fps) != (want_overlay, want_fps):
            return (f"case {number}: the flags are {got_overlay:#x} and {got_fps:#x}, "
                    f"the model says {want_overlay:#x} and {want_fps:#x}")
        if buffer:
            got_record = bytes(machine.read(buffer, RECORD_SIZE))
            for at in range(RECORD_SIZE):
                if got_record[at] != want_record[at]:
                    return (f"case {number}: record byte +{at:#x} is {got_record[at]:#x}, "
                            f"the model says {want_record[at]:#x}")
        got_clear = (_u32(machine.r32(CLEAR_LO)), _u32(machine.r32(CLEAR_HI)))
        if got_clear != want_clear:
            return f"case {number}: the clear dwords are {got_clear}, the model says {want_clear}"
    return None


MUTATIONS = [
    "call_skipped",              # FUN_00477c00 never called, so the overlay never flips
    "call_always",               # called even when the overlay is on with /fps clear
    "call_on_ac_only",           # the overlay-off half of the gate dropped
    "toggle_stays",              # 0x7bb3a4 keeps its incoming value
    "toggle_always_on",          # 0x7bb3a4 ends at one on every toggle
    "ac_not_forced",             # 0x7bb3ac not set to one at the end
    "stats_on_off",              # the stats record asked for on the turn-off path too
    "record_not_zeroed",         # the record's sixteen dwords left as filler
    "record_zeroed_all",         # every byte of the record cleared, not the sixteen dwords
    "fe060_skipped",             # 0x88cb10 and 0x88cb0c left as sentinels on turn-on
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} fps overlay toggle cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
