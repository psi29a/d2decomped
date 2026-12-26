# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005def30 (the town NPC walk request) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python town_walk_to.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005def30

FUN_005def30 sends one town NPC unit walking to (x, y) (town-npcs.md:112;
callers FUN_005e6ae0 and FUN_005e6de0). ECX is an owner pointer, EDX the
unit, the stack carries x then y, and the function ends in RET 8 (0x5def70).
It calls FUN_00649070([unit+0x2c], 0), a walk-state setter whose mode 0 is
outside its 1..0x13 range, so a non-null pointer gets NUL at +0x93 and a null
one nothing (0x649087/0x649093); then FUN_005a7e60(unit, 2, &buf), which fills
a mode record in the stack local: +0 the mode, +4 the unit, +8..+0x1c zeroed,
byte +0x15 becomes 0x65 or 0x64 by FUN_005a6b10's monster_mode_flag answer;
the function then overwrites buf+0xc with x and buf+0x10 with y and tail-calls
FUN_005a7c20(owner, &buf, 1), whose return value passes straight through.
Existing oracles only hook this address (ai_town_linger.py and two others);
no shipped oracle executes the body, so this harness does: it plants a unit
record with a head dword and a +0x2c pointer to a junk-filled state record,
runs the real function with all three callees hooked and logged, and checks
the ordered calls with their exact arguments (the buffer contents included at
dispatch time), the walk-state byte write or its absence, EAX against the
c20 head gate (FUN_005a7c20 reads [buf+4]'s first dword at 0x5a7c2d; the hook
returns 1 through that gate and 0 around it, deeper c20 paths unmodelled),
ESI/EDI restored to their sentinels and the stack back where it started.

Mutants, each on the model side only: the first callee's argument expected to
be the unit itself; the walk-state mode expected as 1; the path-fill mode
expected as 1; x and y expected swapped in the buffer; the dispatch call's
first argument expected to be the unit; EAX expected 1 whatever the head;
ESI/EDI expected to keep their internal values on return. Each must fail
some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x5DEF30
WALK_CLEAR_G = 0x649070              # walk-state setter (record, mode), ret 8
PATH_FILL_G = 0x5A7E60               # fills the mode record (unit, mode, &buf), ret 0xc
DISPATCH_G = 0x5A7C20                # runs the record (owner, &buf, kind), ret 0xc

M32 = 0xFFFFFFFF
UNIT_SIZE = 0x100
STATE_SIZE = 0xA0


class Rig:
    """The machine and the log of ordered callee calls."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.fill_byte = 0x64
        machine.hook(WALK_CLEAR_G, self.walk_clear, 2)
        machine.hook(PATH_FILL_G, self.path_fill, 3)
        machine.hook(DISPATCH_G, self.dispatch, 3)

    def walk_clear(self, machine):
        """Hook: log the setter and apply its real byte write (0x64907a..0x64909b)."""
        record = machine.arg(0) & M32
        mode = machine.arg(1) & M32
        self.log.append(("walk_clear", record, mode))
        if record != 0:
            byte = ((mode - 1) & 0xFF) if 1 <= (mode & 0xFF) <= 0x13 else 0
            machine.mu.mem_write(record + 0x93, bytes([byte]))
        return 0

    def path_fill(self, machine):
        """Hook: log and write the record FUN_005a7e60 fills (0x5a7e9b..0x5a7ee1)."""
        unit = machine.arg(0) & M32
        mode = machine.arg(1) & M32
        buffer = machine.arg(2) & M32
        self.log.append(("path_fill", unit, mode))
        machine.w32(buffer, mode)
        machine.w32(buffer + 4, unit)
        for offset in (0x8, 0xC, 0x10, 0x14, 0x18, 0x1C):
            machine.w32(buffer + offset, 0)
        machine.w32(buffer + 0x14, (self.fill_byte & 0xFF) << 8)
        return 0

    def dispatch(self, machine):
        """Hook: log the record contents; return through the c20 head gate."""
        owner = machine.arg(0) & M32
        buffer = machine.arg(1) & M32
        kind = machine.arg(2) & M32
        fields = tuple(machine.r32(buffer + offset) for offset in (0, 4, 8, 0xC, 0x10, 0x14))
        self.log.append(("dispatch", owner, *fields, kind))
        record = machine.r32(buffer + 4)
        return 1 if record != 0 and machine.r32(record) == 1 else 0


def plant(machine, case):
    """A junk-filled unit record with the case's head and +0x2c pointer; a state record."""
    unit = case["unit"]
    blob = bytearray()
    for index in range(UNIT_SIZE // 4):
        value = (case["junk"] ^ (index * 0x9E3779B1)) & M32
        blob += value.to_bytes(4, "little")
    machine.mu.mem_write(unit, bytes(blob))
    machine.w32(unit, case["head"])
    machine.w32(unit + 0x2C, case["state"])
    state_before = b""
    if case["state"] != 0:
        blob = bytearray()
        for index in range(STATE_SIZE // 4):
            value = (case["junk"] ^ (index * 0x5D93B7C1)) & M32
            blob += value.to_bytes(4, "little")
        machine.mu.mem_write(case["state"], bytes(blob))
        state_before = bytes(machine.read(case["state"], STATE_SIZE))
    return bytes(machine.read(unit, UNIT_SIZE)), state_before


def expected_log(case, claim):
    unit = case["unit"] & M32
    owner = case["owner"] & M32
    walk_record = unit if claim == "walk_arg_is_unit" else case["state"] & M32
    walk_mode = 1 if claim == "walk_mode_one" else 0
    fill_mode = 1 if claim == "fill_mode_one" else 2
    dispatch_owner = unit if claim == "dispatch_first_is_unit" else owner
    x, y = case["x"] & M32, case["y"] & M32
    if claim == "xy_swapped":
        x, y = y, x
    fill_byte = 0x65 if case["mode_flag"] else 0x64
    return [("walk_clear", walk_record, walk_mode),
            ("path_fill", unit, fill_mode),
            ("dispatch", dispatch_owner, fill_mode, unit, 0, x, y, fill_byte << 8, 1)]


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    rig.fill_byte = 0x65 if case["mode_flag"] else 0x64
    unit_before, state_before = plant(machine, case)
    machine.call(FUNC, case["x"], case["y"], ecx=case["owner"], edx=case["unit"],
                 limit=50_000, regs={"ESI": case["esi_sentinel"], "EDI": case["edi_sentinel"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    head = case["head"] & M32
    want_eax = 1 if claim == "return_always_one" or head == 1 else 0
    got_eax = machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32
    if got_eax != (want_eax & M32):
        problems.append(f"EAX {got_eax:#x}, want {want_eax:#x}")
    if claim == "registers_clobbered":
        want_esi, want_edi = case["unit"] & M32, case["owner"] & M32
    else:
        want_esi, want_edi = case["esi_sentinel"], case["edi_sentinel"]
    got_esi = machine.mu.reg_read(emu.UC_X86_REG_ESI) & M32
    got_edi = machine.mu.reg_read(emu.UC_X86_REG_EDI) & M32
    if got_esi != (want_esi & M32):
        problems.append(f"ESI {got_esi:#x}, want {want_esi:#x}")
    if got_edi != (want_edi & M32):
        problems.append(f"EDI {got_edi:#x}, want {want_edi:#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want_log = expected_log(case, claim)
    if rig.log != want_log:
        for index, (got_entry, expect) in enumerate(zip(rig.log, want_log)):
            if got_entry != expect:
                rendered = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in got_entry)
                wanted = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in expect)
                problems.append(f"call {index}: {rendered}, want {wanted}")
                break
        else:
            problems.append(f"{len(rig.log)} calls, want {len(want_log)}")
    for entry in rig.log:
        if entry[0] == "walk_clear" and entry[1] != 0:
            mode = entry[2] & 0xFF
            want_byte = ((entry[2] - 1) & 0xFF) if 1 <= mode <= 0x13 else 0
            got_byte = machine.read(entry[1] + 0x93, 1)[0]
            if got_byte != want_byte:
                problems.append(f"state byte +0x93 is {got_byte:#02x}, want {want_byte:#02x}")
                break
    after = bytes(machine.read(case["unit"], UNIT_SIZE))
    for index in range(UNIT_SIZE):
        if after[index] != unit_before[index]:
            problems.append(f"unit byte {index:#x} is {after[index]:#02x}, want {unit_before[index]:#02x}")
            break
    if state_before:
        after_state = bytes(machine.read(case["state"], STATE_SIZE))
        for index in range(STATE_SIZE):
            if index == 0x93:
                continue
            if after_state[index] != state_before[index]:
                problems.append(f"state byte {index:#x} is {after_state[index]:#02x}, "
                                f"want {state_before[index]:#02x}")
                break
    return problems


def fixed_cases():
    def case(head=1, x=3, y=5, owner=0x1234_5678, mode_flag=True, state_set=True,
             esi=0xDEAD_0001, edi=0xBEEF_0002, junk=0xA5A5_0000):
        return {"head": head & M32, "x": x & M32, "y": y & M32, "owner": owner & M32,
                "mode_flag": mode_flag, "state_set": state_set,
                "esi_sentinel": esi & M32, "edi_sentinel": edi & M32, "junk": junk}

    return [
        case(),                                                   # head 1: EAX 1, full record
        case(head=0, mode_flag=False, x=-7, y=M32),                # head 0: EAX 0, byte 0x64
        case(head=2, x=0, y=0, state_set=False),                   # no state record: nothing written
        case(head=1, state_set=False, x=M32, y=1),                 # a negative x, no state write
        case(head=0, x=4, y=4, owner=0, mode_flag=True),           # x == y and a null owner
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        cases.append({
            "head": rng.choice((0, 1, 2, rng.randrange(M32 + 1))),
            "x": rng.choice((-1, -300, 0, 5, M32, rng.randrange(M32 + 1))),
            "y": rng.choice((-1, 7, 0, rng.randrange(M32 + 1))),
            "owner": rng.randrange(1, M32 + 1),
            "mode_flag": rng.random() < 0.5,
            "state_set": rng.random() >= 0.3,
            "esi_sentinel": (rng.randrange(M32 + 1) | 1),
            "edi_sentinel": (rng.randrange(M32 + 1) | 3),
            "junk": rng.randrange(M32 + 1),
        })
    return cases


CLAIMS = ("walk_arg_is_unit", "walk_mode_one", "fill_mode_one", "xy_swapped",
          "dispatch_first_is_unit", "return_always_one", "registers_clobbered")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))
    for number, case in enumerate(cases):
        case["unit"] = machine.alloc(UNIT_SIZE + 16)
        case["state"] = machine.alloc(STATE_SIZE + 16) if case["state_set"] else 0
        problems = verify(rig, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} town_walk_to")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                problems = verify(rig, case, claim)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()