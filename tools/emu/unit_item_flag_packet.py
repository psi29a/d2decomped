# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4c2020 item-flag packet handler of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python unit_item_flag_packet.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c2020

`FUN_004c2020` (0x4c2020..0x4c2044, plain `RET`, ECX the packet body) is the opcode-0x40 row of the handler
table at 0x7114d0 through the wrapper `FUN_0045e240` (collision.md batch 25). Measured at the disassembly:

    ESI = ECX                          ; the packet body
    client_unit_find(ECX = dword at +1, EDX = 4)   ; FUN_00463990, names.tsv's client_unit_find
    TEST EAX, EAX / JZ                 ; a missing unit is dropped silently
    FUN_006280d0(EAX, dword at +5, dword at +9)    ; pushed ECX then EDX then EAX; stdcall RET 0xc

The second callee is the item-flag setter of items.md:77: it clears `item_data[+0x18]` bits for a zero third
word and ORs them in otherwise, but only for a type-4 unit with item data. Neither callee's result beyond the
zero test feeds this body; EAX carries the setter's status out when there was a unit, and 0 when there was not.

## The oracle

Both callees are hooked, so no unit table and no item data is touched: the find hook answers with a planted
unit word and logs (id, type), the setter hook answers with a planted status and logs its three words. A case
plants one 16-byte packet behind a pattern fill — id at +1, value at +5, mode at +9, all unaligned on purpose
as the body reads them — and observes the returned word, the ordered event log and the whole packet afterwards
(the body only reads it). Named cases cover a found unit, a missing one, a high-bit unit word passing back, a
status passing out and value equal to mode; random builds vary all of it. `--mutation-check` plants one defect
at a time in the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX

FUNC = 0x4C2020
FIND = 0x463990                    # client_unit_find(ECX id, EDX type); fastcall, no stack to pop
FLAGS = 0x6280D0                   # the item-flag setter (items.md:77): stdcall, pops its three words
PACKET_SIZE = 16                   # the body reads +1..+13; the pattern around must survive
PATTERN = 0xA5
CALL_LIMIT = 100000
NAME = "unit_item_flag_packet"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events, writes or end state are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def model(spec, claim=None):
    """The events and the packet bytes as the disassembly says."""
    block = bytearray(spec["block"])
    id_at = 0 if claim == "id_offset_wrong" else 1
    id_word = int.from_bytes(block[id_at:id_at + 4], "little")
    type_sent = {"find_type_wrong": 3, "find_type_zero": 0}.get(claim, 4)
    events = [("find", wrap(id_word), type_sent)]
    unit = spec["unit"]
    if unit or claim == "flags_when_find_null":
        value = int.from_bytes(block[5:9], "little")
        mode = int.from_bytes(block[9:13], "little")
        if claim == "flag_args_swapped":
            value, mode = mode, value
        events.append(("flags", wrap(unit), wrap(value), wrap(mode)))
        answer = 0 if claim == "status_clobbered" else spec["status"]
    else:
        answer = unit
    return events, bytes(block), wrap(answer)


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        box = {"unit": 0, "status": 0}

        def on_find(current):
            """client_unit_find: the id and type logged, the planted unit answered."""
            self.events.append(("find", wrap(current.mu.reg_read(UC_X86_REG_ECX)),
                                wrap(current.mu.reg_read(UC_X86_REG_EDX))))
            return box["unit"]

        def on_flags(current):
            """the item-flag setter: its three words logged and the planted status answered."""
            self.events.append(("flags", wrap(current.arg(0)), wrap(current.arg(1)), wrap(current.arg(2))))
            return box["status"]

        machine.hook(FIND, on_find, 0)
        machine.hook(FLAGS, on_flags, 3)       # the real callee's RET 0xc: three words to pop
        self.box = box

    def place(self, spec):
        """Plant the packet behind its pattern fill."""
        machine = self.machine
        base = machine.alloc(PACKET_SIZE)
        machine.mu.mem_write(base, bytes(spec["block"]))
        spec["packet"] = base
        spec["block_base"] = base

    def run(self, spec):
        """Call the body and read the packet back."""
        machine = self.machine
        self.box["unit"] = spec["unit"]
        self.box["status"] = spec["status"]
        self.events = []
        answer = machine.call(FUNC, ecx=spec["packet"], limit=CALL_LIMIT)
        return self.events, bytes(machine.mu.mem_read(spec["block_base"], PACKET_SIZE)), wrap(answer)


def prepare(spec):
    """The shared fields; place() gives the block a real address."""
    spec.setdefault("unit", 0)
    spec.setdefault("status", 0)
    spec.setdefault("id", 0x11223344)
    spec.setdefault("value", 0xAABBCCDD)
    spec.setdefault("mode", 0x01020304)
    block = bytearray(PATTERN for _ in range(PACKET_SIZE))
    block[1:5] = (spec["id"] & 0xFFFFFFFF).to_bytes(4, "little")
    block[5:9] = (spec["value"] & 0xFFFFFFFF).to_bytes(4, "little")
    block[9:13] = (spec["mode"] & 0xFFFFFFFF).to_bytes(4, "little")
    spec["block"] = bytes(block)
    return spec


def build(rig, seed):
    """A case with random fields; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    spec = prepare({"unit": rng.choice((0, 0, rng.randrange(1, 0x400), rng.randrange(0x80000000, 0x100000000))),
                    "status": rng.choice((-1, 0, 1, rng.randrange(-0x80000000, 0x100000000))),
                    "id": rng.randrange(0, 0x100000000),
                    "value": rng.randrange(0, 0x100000000),
                    "mode": rng.choice((0, rng.randrange(0, 0x100000000)))})
    model(spec)
    return spec


NAMED_CASES = (
    ("a found unit gets the packet's words", {"unit": 0x5150, "status": 0}),
    ("no unit calls nothing else", {"unit": 0, "status": -1}),
    ("the setter's status passes back in EAX", {"unit": 0xF0000010, "status": -1}),
    ("a value equal to its mode still goes as two words",
     {"unit": 0x220, "status": 7, "value": 0x0F0F0F0F, "mode": 0x0F0F0F0F}),
    ("a high-bit id is logged as it lies", {"unit": 0x330, "id": 0xFFFF8000, "status": 1}),
)

CLAIMS = ("id_offset_wrong", "find_type_wrong", "find_type_zero", "flags_when_find_null",
          "flag_args_swapped", "status_clobbered")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    rig.place(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the event log", "the packet block", "the answer")
    for index, name in enumerate(names):
        if got[index] != wanted[index]:
            raise CaseFailure(f"{name} differs: got {got[index]!r:.400}, want {wanted[index]!r:.400}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [dict(given, claim=claim) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = dict(candidates[probe % len(candidates)]) if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                candidate["claim"] = claim
                try:
                    verify(rig, candidate)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()