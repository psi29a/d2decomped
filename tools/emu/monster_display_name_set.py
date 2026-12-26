# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0063e810 (the monster display-name setter) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python monster_display_name_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0063e810

FUN_0063e810 installs a monster's display name (thiscall: ECX unit, EDX
UTF-16 name; plain RET). Four guards — a null unit, [unit] != 1, a null
MonsterData at [unit + 0x14] and a null name — leave EAX exactly as it came
in and do nothing. On the success path FUN_00526800 counts the words up to
the NUL, FUN_0040B380 allocates count*2 + 2 bytes for ".\\Monsters\\MONSTERS.
CPP" (0x6ea9b8) line 0xc3 with a zero stack argument, the buffer goes into
MonsterData +0x2c and FUN_005267E0 copies it including the NUL word; the
function answers that buffer. monsters.md "Random unique names": the client's
formatted unique text is installed by this function. monster_name_slot.py
covers the assignment but re-runs only where an mpq-cat binary and MPQ
archives exist (neither is here) and checks neither the guards' EAX residue
nor the alloc's file and line arguments; this harness hooks only FUN_0040B380,
runs both leaf helpers for real on planted memory, fills every allocation with
0xcc so unwritten words stay visible, and verifies: the alloc log carries the
size count*2 + 2, the source file, line 0xc3 and the zero argument in order,
each guarded call answers its incoming EAX, each successful call answers its
buffer, MonsterData +0x2c holds the last buffer and the copied block is the
name words plus the NUL word with nothing else written.

Mutants, each on the model side only: the guards expected to answer 0 instead
of the incoming EAX; the alloc size expected count*2 (terminator dropped);
the line expected 0xc4; the source file expected .\\UNIT\\Monster.cpp; the
type check expected not to gate ([unit] != 1 still allocating); the NUL word
expected not copied (the block's tail left at its planted junk). Each must
fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x63E810
ALLOC_HELPER = 0x40B380                 # the one hooked callee: ECX size, EDX file, line and zero on the stack
SOURCE_FILE_G = 0x6EA9B8                # ".\Monsters\MONSTERS.CPP"
MISREAD_FILE_G = 0x6DA5C8               # ".\UNIT\Mo nster.cpp", the misread source file
LINE = 0xC3

JUNK = 0xCC
DATA_NAME_OFFSET = 0x2C                 # MonsterData +0x2c holds the installed buffer
UNIT_SIZE = 0x20                        # enough for [unit] and [unit + 0x14]
DATA_SIZE = 0x40                        # enough for the +0x2c word
M32 = 0xFFFFFFFF


class Rig:
    """The machine and the fake allocator: hands out planted blocks in order."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.handout = []
        self.queue = []
        machine.hook(ALLOC_HELPER, self.alloc_call, 2)

    def alloc_call(self, current):
        size = current.mu.reg_read(emu.UC_X86_REG_ECX) & M32
        file_string = current.cstr(current.mu.reg_read(emu.UC_X86_REG_EDX) & M32)
        self.log.append(("alloc", size, file_string, current.arg(0), current.arg(1)))
        if not self.queue:
            raise AssertionError("the allocator was called past its planted blocks")
        block = self.queue.pop(0)
        self.handout.append(block)
        return block[0]


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def name_words(name):
    """The UTF-16 words of a planted name as integers."""
    raw = name.encode("utf-16-le")
    return [int.from_bytes(raw[index:index + 2], "little") for index in range(0, len(raw), 2)]


def measured_length(name):
    """What FUN_00526800 answers: words up to the first NUL word."""
    words = name_words(name)
    return words.index(0) if 0 in words else len(words)


def plant(machine, case):
    """Plant the unit, MonsterData, names and junk-filled allocation blocks."""
    case["unit_addr"] = None
    case["data_addr"] = None
    case["name_addrs"] = []
    case["blocks"] = []
    if case["unit_type"] is not None:
        unit_addr = machine.alloc(UNIT_SIZE, zero=False)
        machine.mu.mem_write(unit_addr, bytes([JUNK]) * UNIT_SIZE)
        machine.w32(unit_addr, case["unit_type"] & M32)
        if case["has_data"]:
            data_addr = machine.alloc(DATA_SIZE, zero=False)
            machine.mu.mem_write(data_addr, bytes([JUNK]) * DATA_SIZE)
            machine.w32(unit_addr + 0x14, data_addr)
            case["data_addr"] = data_addr
        else:
            machine.w32(unit_addr + 0x14, 0)
        case["unit_addr"] = unit_addr
        case["unit_before"] = bytes(machine.read(unit_addr, UNIT_SIZE))
    for name in case["calls"]:
        if name is None:
            case["name_addrs"].append(None)
            continue
        raw = name.encode("utf-16-le") + b"\x00\x00"
        name_addr = machine.alloc(len(raw), zero=False)
        machine.mu.mem_write(name_addr, raw)
        case["name_addrs"].append(name_addr)
        block = machine.alloc(measured_length(name) * 2 + 2, zero=False)
        machine.mu.mem_write(block, bytes([JUNK]) * (measured_length(name) * 2 + 2))
        case["blocks"].append((block, measured_length(name) * 2 + 2))


def guarded(case, name, claim):
    """Whether this call takes a guard under the model's rules."""
    unit_null = case["unit_type"] is None
    data_null = not case["has_data"]
    name_null = name is None
    type_bad = case["unit_type"] != 1
    if claim == "unit_type_any_passes":
        return unit_null or data_null or name_null
    return unit_null or type_bad or data_null or name_null


def expected_blob(name, length, claim):
    """The bytes the copied block must hold: the name words and the tail word."""
    body = name.encode("utf-16-le")[: length * 2]
    tail = bytes([JUNK, JUNK]) if claim == "terminator_not_copied" else b"\x00\x00"
    return body + tail


def model(case, claim):
    """What the function answers under one model: log, blocks' contents, EAXes, data word."""
    entries = []
    blobs = []
    eaxes = []
    data_final = None
    for name in case["calls"]:
        if guarded(case, name, claim):
            eaxes.append(0 if claim == "guard_returns_zero" else case["incoming"] & M32)
            continue
        length = measured_length(name)
        size = length * 2 + (0 if claim == "size_without_terminator" else 2)
        file_string = (case["machine_cstr"](MISREAD_FILE_G) if claim == "file_string_wrong"
                       else case["machine_cstr"](SOURCE_FILE_G))
        line = LINE + 1 if claim == "alloc_line_wrong" else LINE
        block = case["blocks"][len(entries)]
        entries.append(("alloc", size, file_string, line, 0))
        blobs.append(expected_blob(name, length, claim))
        eaxes.append(block[0] & M32)
        if case["has_data"]:
            data_final = block[0] & M32
    return entries, blobs, eaxes, data_final


def compare_listed(got, want, label, problems):
    """Diff two ordered lists with one message per first difference."""
    if len(got) != len(want):
        problems.append(f"{len(got)} {label}, want {len(want)}")
    for index, (got_item, want_item) in enumerate(zip(got, want)):
        if got_item != want_item:
            problems.append(f"{label} {index}: {got_item}, want {want_item}")
            break


def verify(machine, case):
    """Run the real function on the planted state and diff it against the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig = case["rig"]
    plant(machine, case)
    claim = case.get("claim")
    want_entries, want_blobs, want_eaxes, want_data_final = model(case, claim)

    rig.log.clear()
    rig.handout.clear()
    rig.queue = list(case["blocks"])
    got_eaxes = []
    for index, name in enumerate(case["calls"]):
        ecx_value = 0 if case["unit_type"] is None else case["unit_addr"]
        edx_value = 0 if name is None else case["name_addrs"][index]
        machine.call(FUNC, ecx=ecx_value, edx=edx_value,
                     regs={"EAX": case["incoming"]}, limit=50_000)
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            problems.append(f"call {index}: did not return to the stub")
        if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
            problems.append(f"call {index}: stack not back at its entry through a plain RET")
        got_eaxes.append(machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32)

    compare_listed(got_eaxes, want_eaxes, "EAX answers", problems)
    compare_listed(rig.log, want_entries, "alloc calls", problems)
    for index, (block, size) in enumerate(rig.handout):
        got = bytes(machine.read(block, size))
        want = want_blobs[index] if index < len(want_blobs) else None
        if got != want:
            problems.append(f"block {index}: {got!r}, want {want!r}")
    if case["data_addr"] is not None:
        want_data = bytearray(bytes([JUNK]) * DATA_SIZE)
        if want_data_final is not None:
            want_data[DATA_NAME_OFFSET:DATA_NAME_OFFSET + 4] = (want_data_final).to_bytes(4, "little")
        if bytes(machine.read(case["data_addr"], DATA_SIZE)) != bytes(want_data):
            problems.append("MonsterData contents differ from the model")
    if case["unit_addr"] is not None and bytes(machine.read(case["unit_addr"], UNIT_SIZE)) != case["unit_before"]:
        problems.append("the unit's planted bytes changed")
    for name, name_addr in zip(case["calls"], case["name_addrs"]):
        if name is None:
            continue
        raw = name.encode("utf-16-le") + b"\x00\x00"
        if bytes(machine.read(name_addr, len(raw))) != raw:
            problems.append(f"the planted name at {name_addr:#x} changed")
            break
    return problems


def fixed_cases():
    def case(unit_type, has_data, calls, incoming):
        return {"unit_type": unit_type, "has_data": has_data, "calls": calls, "incoming": incoming}

    return [
        case(1, True, ["Champion Fallen"], 0x5A5A_0001),          # a plain install
        case(1, True, [""], 0x1234_5678),                          # an empty name: the bare NUL word
        case(2, True, ["Fallen"], 0x00C0_FFEE),                    # unit type 2: a guard, EAX as it came in
        case(None, True, ["Fallen"], 0xDEAD_BEEF),                 # a null unit: the first guard
        case(1, False, ["Fallen"], 0xABCD_0123),                   # a null MonsterData: a guard
        case(1, True, [None], 0xFACE_0001),                        # a null name: a guard
        case(1, True, ["Baal", "Diablo"], 0x9999_0002),            # two installs: the slot keeps the last buffer
    ]


ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789äöüéñß🐉"


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        unit_type = rng.choice((1, 1, 1, 1, 1, 0, 2, 3))
        if rng.random() < 0.08:
            unit_type = None                                        # a null unit
        has_data = rng.random() > 0.12
        name = (None if rng.random() < 0.1
                else "".join(rng.choice(ALPHABET) for _ in range(rng.randrange(0, 13))))
        cases.append({"unit_type": unit_type, "has_data": has_data, "calls": [name],
                      "incoming": rng.randrange(M32 + 1)})
    return cases


CLAIMS = ("guard_returns_zero", "size_without_terminator", "alloc_line_wrong",
          "file_string_wrong", "unit_type_any_passes", "terminator_not_copied")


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
        case["rig"] = rig
        case["machine_cstr"] = lambda address: machine.cstr(address)
        problems = verify(machine, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} monster_display_name_set")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                case["rig"] = rig
                case["claim"] = claim
                problems = verify(machine, case)
                del case["claim"]
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()