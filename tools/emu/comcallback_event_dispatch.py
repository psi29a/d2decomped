#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00447740 (comcallback_event_dispatch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python comcallback_event_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00447740

FUN_00447740 takes the event in EAX (86 bytes, 0x447740..0x447795).
comcallback.md "The event table" describes it: an event is +0 its id, +4 and
+8 passed on to the handler in ECX and EDX, the user name at +0x18 and the
text after its terminator; ids from 0x18 up are refused. Measured body:

1. The name at event+0x18 is measured with a byte loop (EAX ends as its
   length). An id of 0x18 or more refuses at once.
2. The handler comes from the table at 0x70ec20; a null entry refuses too.
3. Otherwise the handler runs with ECX and EDX from +4/+8 and the name and
   the text pointer (name + length + 1) pushed: its nonzero answer is the
   function's, otherwise 1 answers.

## The oracle

Each case plants an event block, writes one of its own handlers into the
table slot for the id (or none), seeds what that handler answers, and calls;
the observations are EAX and the handler's captured registers and name/text
offsets. Mutants `id_gate_open`, `missing_handler_returns_zero`,
`text_pointer_off_by_one`, `zero_result_kept`, `swapped_registers` and
`name_length_plus_one` plant model faults; each is caught at the default
count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x447740
NAME = "comcallback_event_dispatch"
TABLE = 0x70EC20              # the event table: one handler pointer per id, 24 ids
REFUSE_ID = 0x18              # ids at or above this never reach the table
EVENT_WORDS = 0x100           # a planted event block
NAME_OFF = 0x18               # the user name's offset in the event
HANDLER_RET_DEFAULT = 7       # what the planted handler answers when seeded otherwise
LIMIT = 20000
STOCK = ("55" "8b ec" "51" "8b 50 08" "8b 48 04" "56" "57" "8b 38" "8d 70 18"
         "8b c6" "89 55 fc" "8d 50 01" "53" "8d 9b 00 00 00 00" "8a 18"
         "83 c0 01" "84 db" "75 f7" "2b c2" "83 ff 18" "5b" "73 1a"
         "8b 3c bd 20 ec 70 00" "85 ff" "74 0f" "8b 55 fc" "8d 44 30 01"
         "50" "56" "ff d7" "85 c0" "75 05" "b8 01 00 00 00" "5f" "5e"
         "8b e5" "5d" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case plants an event and its own handler in the table."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.event = machine.alloc(EVENT_WORDS)
        self.handler_code = machine.alloc(0x40)
        self.calls = []
        self.answer = [HANDLER_RET_DEFAULT]

        def on_handler(e):
            self.calls.append((e.mu.reg_read(UC_X86_REG_ECX),
                               e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
            return self.answer[0] & 0xFFFFFFFF

        machine.hook(self.handler_code, on_handler, 2)

    def run(self, case):
        (event_id, arg_cx, arg_dx, name, text, handler, answer) = case
        machine = self.machine
        self.calls = []
        self.answer[0] = answer
        machine.w32(self.event, event_id & 0xFFFFFFFF)
        machine.w32(self.event + 4, arg_cx & 0xFFFFFFFF)
        machine.w32(self.event + 8, arg_dx & 0xFFFFFFFF)
        machine.mu.mem_write(self.event + NAME_OFF, bytes(name) + b"\0" + bytes(text))
        slot = TABLE + 4 * (event_id & 0xFF)
        machine.w32(slot, self.handler_code if handler else 0)
        result = machine.call(ADDR, regs={"EAX": self.event}, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                # The pushes and pops balance; ESP ends at the call base.
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_00447740 should answer: 1 or the handler's own."""
    (event_id, arg_cx, arg_dx, name, text, handler, answer) = case
    calls = ()
    refused = event_id >= REFUSE_ID and mutation != "id_gate_open"
    result = 1
    if not refused:
        if handler is not None or mutation == "id_gate_open":
            # The native text pointer sits one byte past the name's NUL.
            length = len(bytes(name)) + (1 if mutation == "name_length_plus_one" else 0)
            off_by_one = 1 if mutation == "text_pointer_off_by_one" else 0
            cx, dx = ((arg_dx, arg_cx) if mutation == "swapped_registers"
                      else (arg_cx, arg_dx))
            calls = ((cx, dx, rig.event + NAME_OFF,
                      rig.event + NAME_OFF + length + 1 - off_by_one),)
            result = answer & 0xFFFFFFFF
            if result == 0 and mutation != "zero_result_kept":
                result = 1
        elif event_id < REFUSE_ID:
            result = 0 if mutation == "missing_handler_returns_zero" else 1
    return {"eax": result & 0xFFFFFFFF, "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "calls": calls}


def fixed_cases():
    """(id, ECX, EDX, name, text, handler?, answer): every refusal and the call."""
    return [
        (3, 0x11111111, 0x22222222, b"User", b"the text", True, 7),   # a normal dispatch
        (9, 0, 0, b"", b"", True, 0),                                 # a zero answer becomes 1
        (0x18, 5, 6, b"name", b"text", True, 4),                      # refused at the gate
        (0x17, 5, 6, b"name", b"text", None, 4),                      # an empty table slot
        (2, 0xABCD, 0xEF01, b"Bo\xff", b"after", True, -3),           # high byte in the name
    ]


def random_case(rng):
    event_id = rng.choice((rng.getrandbits(5), REFUSE_ID, REFUSE_ID + rng.getrandbits(4)))
    name = bytes(rng.getrandbits(8) or 0x20 for _ in range(rng.getrandbits(6)))
    text = bytes(rng.getrandbits(8) or 0x20 for _ in range(rng.getrandbits(6)))
    return (event_id & 0xFF, rng.getrandbits(32), rng.getrandbits(32), name, text,
            rng.choice((True, None)), rng.choice((0, 1, -1, rng.getrandbits(32))))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("id_gate_open", "missing_handler_returns_zero", "text_pointer_off_by_one",
             "zero_result_kept", "swapped_registers", "name_length_plus_one")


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()