# SPDX-License-Identifier: GPL-3.0-or-later
r"""The message log's close handler, on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python message_log_close.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a01a0

FUN_004a01a0 (`0x4a01a0..0x4a01d5`, 54 bytes, no arguments, plain `RET`) is
the close for the message log, called once from `FUN_00455ae0` at `0x455df7`
(UI dispatch case 0x18). The two slots it tears down are the ones
`message_log_open` (`FUN_004a0050`) sets: `0x7bf1b0` is the log's window
handle and `0x7bf1b4` is the log's control object.

- When `0x7bf1b0` is non-zero, it calls `FUN_004b8020` with fastcall ECX
  the handle (plain `RET`), then clears the slot.
- When `0x7bf1b4` is non-zero, it calls through the object's vtable slot 0
  with ECX the object and one stack argument, 1, then clears the slot.

The two guards are independent: a missing window still destroys the
control, and a missing control still closes the window. The order is
window first, control second.

## The oracle

The function runs as game.exe wrote it. Only its two callees are hooked at
their entry and recorded: `FUN_004b8020` (nstack 0) and the vtable slot-0
target, standing in at `FUN_004a0050` (nstack 1; a real function start that
this oracle never runs for real). Fixed cases cover both slots empty,
window only, control only, both set, and the handle 0xffffffff; random
cases re-roll all of it. `--mutation-check` plants defects in the model:
`window_gate_dropped`, `window_not_cleared`, `destroy_gate_dropped`,
`destroy_not_cleared`, `destroy_arg_wrong` and `order_swapped`.

No MPQs are read. `ui_state.py` only hooked `FUN_004a01a0` as a stand-in
getter; `ui_dispatch.py` only listed it in the dispatch table. This oracle
runs it for real.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu
from unicorn.x86_const import UC_X86_REG_ECX

FUNC = 0x4A01A0                  # the message log close
CLOSE_WINDOW = 0x4B8020          # close the window, fastcall ECX the handle
VTABLE_TARGET = 0x4A0050         # stand-in for the control's vtable slot 0
WINDOW = 0x7BF1B0                # the message log's window handle
CONTROL = 0x7BF1B4               # the message log's control object


def _u32(value):
    return value & 0xFFFFFFFF


class Rig:
    """Runs FUN_004a01a0 on game.exe with only its two callees hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.log = []
        machine = self.machine
        machine.hook(CLOSE_WINDOW, self.on_close_window, 0)
        machine.hook(VTABLE_TARGET, self.on_destroy, 1)

    def on_close_window(self, current):
        self.log.append(("close_window", _u32(current.mu.reg_read(UC_X86_REG_ECX))))
        return 0

    def on_destroy(self, current):
        self.log.append(("destroy", _u32(current.mu.reg_read(UC_X86_REG_ECX)), _u32(current.arg(0))))
        return 0

    def make_control(self):
        """A control object whose vtable slot 0 is the hooked stand-in."""
        machine = self.machine
        vtable = machine.alloc(4)
        machine.w32(vtable, VTABLE_TARGET)
        control = machine.alloc(16)
        machine.w32(control, vtable)
        return control


def expected(case, mutation=None):
    """What the call log and the two globals must hold afterwards."""
    window, control = case["window"], case["control"]
    log = []
    new_window, new_control = window, control
    if window or mutation == "window_gate_dropped":
        if mutation != "window_not_cleared":
            new_window = 0
        log.append(("close_window", window))
    if control or mutation == "destroy_gate_dropped":
        if mutation != "destroy_not_cleared":
            new_control = 0
        log.append(("destroy", control, 0 if mutation == "destroy_arg_wrong" else 1))
    if mutation == "order_swapped" and len(log) == 2:
        log.reverse()
    return log, new_window, new_control


def fixed_cases():
    """The guards on and off, in both orders, and the handle -1."""
    def case(window, control):
        return {"window": window, "control": control}

    return [
        case(0, 0),              # both empty: nothing
        case(0x1111, 0),         # window only
        case(0, 0x2222),         # control only
        case(0x1111, 0x2222),    # both, window first
        case(1, 1),              # both, smallest handles
        case(0xFFFFFFFF, 0x2222),  # handle -1, with a control
    ]


def random_case(rng):
    return {"window": rng.choice((0, 1, 0x1111, 0xFFFFFFFF, rng.randrange(0x10000))),
            "control": rng.choice((0, 1, 0x2222, rng.randrange(0x10000)))}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        machine.w32(WINDOW, _u32(one["window"]))
        if one["control"]:
            one = dict(one, control=rig.make_control())
        else:
            one = dict(one, control=0)
        machine.w32(CONTROL, _u32(one["control"]))
        rig.log = []
        want_log, want_window, want_control = expected(one, mutation)
        machine.call(FUNC)
        if list(rig.log) != want_log:
            return f"case {number}: the calls are {list(rig.log)}, the model says {want_log}"
        got = (_u32(machine.r32(WINDOW)), _u32(machine.r32(CONTROL)))
        want = (want_window, want_control)
        if got != want:
            return f"case {number}: the globals are {got}, the model says {want}"
    return None


MUTATIONS = [
    "window_gate_dropped",       # the window is closed even when the slot is zero
    "window_not_cleared",        # 0x7bf1b0 keeps the handle after the close
    "destroy_gate_dropped",      # the control is destroyed even when the slot is zero
    "destroy_not_cleared",       # 0x7bf1b4 keeps the control after the destroy
    "destroy_arg_wrong",         # the vtable slot is called with 0, not 1
    "order_swapped",             # the control is destroyed before the window closes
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
    print(f"ok: {total} FUN_{FUNC:08x} message log close cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
