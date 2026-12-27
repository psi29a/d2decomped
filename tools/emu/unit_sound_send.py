# SPDX-License-Identifier: GPL-3.0-or-later
r"""A unit's sound packet (S->C 0x2c), on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python unit_sound_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00571740

FUN_00571740 (`0x571740..0x571787`, 72 bytes, fastcall ECX a unit, EDX a
client record, plain `RET`) is called from four sites (`FUN_00580860`,
`FUN_00581ad0`, `FUN_00585f60`, `FUN_00598220`):

- The owner is the dword at `unit + 0x70`. A zero owner sends at once;
  otherwise `FUN_00537860(EDX, 0)` is called and the packet sends only
  when its answer equals the owner. Any other answer sends nothing.
- The packet, 8 bytes on the stack, is `0x2c`, the low byte of
  `*unit`, the dword at `unit + 0xc`, then the word at `unit + 0x6e`,
  handed to `FUN_0053d780` as fastcall ECX the EDX argument and EDX the
  packet.

## The oracle

`FUN_00571740` runs as game.exe wrote it. Its two callees are hooked
and logged: `FUN_00537860` (two stack words) returns a scripted
owner answer, and `FUN_0053d780` (fastcall) records the ECX it is
handed and the 8 packet bytes. Fixed cases cover a zero owner, a
resolver answer equal to and different from the owner, and a resolver
that must not be called; random cases re-roll the unit fields and the
resolver answer. `--mutation-check` plants defects in the model:
`owner_zero_skipped`, `resolver_gate_dropped`, `resolver_args_swapped`,
`send_ecx_wrong`, `packet_type_from_id` and `packet_opcode_wrong`.

No MPQs are read. `unit_state_burst.py` and `drops.py` only hooked
`FUN_00571740`; this oracle runs it for real.
"""
import argparse
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import checked_emu
import emu

FUNC = 0x571740                  # the sound packet send
RESOLVER = 0x537860              # client record -> owner unit (stack args)
SEND = 0x53D780                  # scmd_copy_8, fastcall (ECX record, EDX packet)


def _u32(value):
    return value & 0xFFFFFFFF


def expected(case, mutation=None):
    """The hook log the model predicts: resolver first, then the send."""
    log = []
    if case["owner"] == 0 and mutation != "owner_zero_skipped":
        send = True
    else:
        log.append(("resolver", case["second"], 0))
        if mutation == "resolver_args_swapped":
            log[-1] = ("resolver", 0, case["second"])
        send = case["resolver"] == case["owner"] or mutation == "resolver_gate_dropped"
    if send:
        packet = bytes([
            0x2D if mutation == "packet_opcode_wrong" else 0x2C,
            (case["unit_id"] & 0xFF) if mutation == "packet_type_from_id" else case["kind"],
        ]) + struct.pack("<I", _u32(case["unit_id"])) + struct.pack("<H", case["code"])
        log.append(("send",
                    case["unit_addr"] if mutation == "send_ecx_wrong" else case["second"],
                    packet))
    return log


class Rig:
    """One emulated game.exe with a unit and the two callees hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.unit = self.machine.alloc(0x100)
        self.second = self.machine.alloc(0x100)
        self.events = []
        self.resolver_result = 0
        machine = self.machine

        def resolver(current):
            self.events.append(("resolver", current.arg(0), current.arg(1)))
            return self.resolver_result

        def send(current):
            packet_addr = current.mu.reg_read(UC_X86_REG_EDX)
            self.events.append(("send", current.mu.reg_read(UC_X86_REG_ECX),
                                bytes(current.mu.mem_read(packet_addr, 8))))
            return 0

        machine.hook(RESOLVER, resolver, 2)
        machine.hook(SEND, send, 0)


def fixed_cases():
    """Zero owner, resolver match and miss, and a code word past one byte."""
    return [
        {"owner": 0, "resolver": 0xBEEF, "second": 0x2000,
         "kind": 3, "code": 0x1234, "unit_id": 0x11223344},
        {"owner": 0x3000, "resolver": 0x3000, "second": 0x2000,
         "kind": 1, "code": 2, "unit_id": 42},
        {"owner": 0x3000, "resolver": 0x4000, "second": 0x2000,
         "kind": 1, "code": 2, "unit_id": 42},
        {"owner": 0x3000, "resolver": 0, "second": 0x2000,
         "kind": 5, "code": 0xFF, "unit_id": 0xABCDEF01},
        {"owner": 0x3000, "resolver": 0x3000, "second": 0x9000,
         "kind": 0xFF, "code": 0xBEEF, "unit_id": 7},
    ]


def random_case(rng):
    owner = rng.choice((0, 0x1000, 0x2000, 0x3000, rng.randrange(0, 0x10000)))
    resolver = rng.choice((owner, 0, 0x1000, 0x2000, 0x3000, rng.randrange(0, 0x10000)))
    return {"owner": owner, "resolver": resolver, "second": rng.randrange(1, 0x10000),
            "kind": rng.randrange(256), "code": rng.randrange(0x10000),
            "unit_id": rng.randrange(0, 0x100000000)}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        one = dict(one, unit_addr=rig.unit)
        machine = rig.machine
        machine.w32(rig.unit, one["kind"])
        machine.w32(rig.unit + 0xC, _u32(one["unit_id"]))
        machine.mu.mem_write(rig.unit + 0x6E, struct.pack("<H", one["code"]))
        machine.w32(rig.unit + 0x70, _u32(one["owner"]))
        rig.resolver_result = one["resolver"]
        rig.events.clear()
        machine.call(FUNC, ecx=rig.unit, edx=one["second"])
        want = expected(one, mutation)
        if rig.events != want:
            return (f"case {number}: {one} gives {rig.events}, "
                    f"the model says {want}")
    return None


MUTATIONS = [
    "owner_zero_skipped",    # a zero owner resolves instead of sending at once
    "resolver_gate_dropped",  # send even when the resolver answer differs
    "resolver_args_swapped",  # the resolver gets (0, second) instead of (second, 0)
    "send_ecx_wrong",         # the packet goes to the unit, not the client record
    "packet_type_from_id",    # byte 1 is the id's low byte, not *unit
    "packet_opcode_wrong",    # opcode 0x2d instead of 0x2c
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
    print(f"ok: {total} FUN_{FUNC:08x} sound packet cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
