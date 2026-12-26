# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049c0a0 (party_ui_dc6_load) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_ui_dc6_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049c0a0

FUN_0049c0a0 loads the party UI's five graphics (no arguments, plain RET):
it calls ui_dc6_load (FUN_004520c0, names.tsv) five times — Menu\\party,
Menu\\partybuttons, Menu\\partyboxes, Panel\\inv_goldbtn and Menu\\partybar,
the string addresses in *descending* order (0x49c0a5..0x49c0e6: 0x6da0c0,
0x6da0ac, 0x6da09c, 0x6da088, 0x6da078) — storing each result in turn at
DAT_007bf018, 007bf01c, 007bf020, 007bf024 and 007bf028 (the stores at
0x49c0af..0x49c0e6). It writes nothing else; its twin FUN_0049c0f0 frees the
five. ui_state.py registers it as a hooked callee of FUN_00453d90's call-order
walk (ui_state.py:35 and :252) and load.cpp:275 cites it for the sprite list,
but neither executes the body, so this harness hooks ui_dc6_load to return
planted values and runs the function itself: the call log must be the five
strings in that exact order with their planted results, the five globals must
hold those results in order, the string bytes at each address must be exactly
the constants above NUL-terminated, and the bytes around the globals must not
change.

Mutants, each on the model side only: the loads expected in ascending string
address order; the last two strings expected swapped; the stores expected to
start one global late (slot 0 keeps its decoy); a zero result expected not to
be stored; every global expected to receive the last result. Each must fail
some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x49C0A0
LOADER = 0x4520C0                       # ui_dc6_load(ECX name), plain ret
GLOBALS = 0x7BF018                      # five dwords, one per load
STRINGS = ((0x6DA0C0, b"Menu\\party"), (0x6DA0AC, b"Menu\\partybuttons"),
           (0x6DA09C, b"Menu\\partyboxes"), (0x6DA088, b"Panel\\inv_goldbtn"),
           (0x6DA078, b"Menu\\partybar"))   # the load order, descending by address
WINDOW = 64                             # bytes checked around the globals (five dwords + neighbours)

M32 = 0xFFFFFFFF


class Rig:
    """The machine and the planted loader results."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.results = []
        machine.hook(LOADER, self.load_call, 0)

    def load_call(self, emu_machine):
        ecx = emu_machine.mu.reg_read(emu.UC_X86_REG_ECX) & M32
        value = self.results[len(self.log)] & M32
        self.log.append((ecx, value))
        return value


def plant(machine, case):
    """Plant the five globals with decoys and return the before-bytes of the window."""
    for index in range(5):
        machine.w32(GLOBALS + 4 * index, case["decoys"][index] & M32)
    return bytes(machine.read(GLOBALS - WINDOW // 2, WINDOW))


def expected_log(case):
    """The call sequence the real body produces (or its claim's misreading).

    A loader result depends on the call position, so a mutant that changes
    which string is loaded keeps results[call index] with that position.
    """
    addresses = [address for address, _ in STRINGS]
    claim = case.get("claim")
    if claim == "ascending_address_order":
        addresses = sorted(addresses)
    elif claim == "last_two_strings_swapped":
        addresses[3], addresses[4] = addresses[4], addresses[3]
    return list(zip(addresses, case["results"]))


def expected_globals(machine, case):
    """The five global dwords the real body leaves (or its claim's misreading)."""
    results = list(case["results"])
    decoys = list(case["decoys"])
    claim = case.get("claim")
    if claim == "globals_shifted_one_slot":
        return [decoys[0]] + results[:4]
    if claim == "zero_return_not_stored":
        return [value if value else decoy for value, decoy in zip(results, decoys)]
    if claim == "all_globals_get_last_value":
        return [results[-1]] * 5
    return results


def verify(machine, case):
    """Run the real function on the planted globals and diff it against the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    case["rig"].results = list(case["results"])
    case["rig"].log.clear()
    before = plant(machine, case)
    machine.call(FUNC, limit=10_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want_log = expected_log(case)
    got_log = case["rig"].log
    if got_log != want_log:
        for index, (got_entry, expect) in enumerate(zip(got_log, want_log)):
            if got_entry != expect:
                problems.append(f"call {index}: ({got_entry[0]:#x}, {got_entry[1]:#x}), "
                                f"want ({expect[0]:#x}, {expect[1]:#x})")
                break
        else:
            problems.append(f"{len(got_log)} calls, want {len(want_log)}")
    want_globals = expected_globals(machine, case)
    for index in range(5):
        got = machine.r32(GLOBALS + 4 * index)
        if got != (want_globals[index] & M32):
            problems.append(f"global {index} is {got:#x}, want {want_globals[index] & M32:#x}")
    after = bytes(machine.read(GLOBALS - WINDOW // 2, WINDOW))
    slot_lo, slot_hi = WINDOW // 2, WINDOW // 2 + 20      # the five dwords inside the window
    for index in range(len(before)):
        if slot_lo <= index < slot_hi:
            continue                                       # checked through want_globals above
        if after[index] != before[index]:
            problems.append(f"window byte {index:#x} is {after[index]:#02x}, "
                            f"want {before[index]:#02x}")
            break
    for address, text in STRINGS:
        expected = text + b"\x00"
        raw = bytes(machine.read(address, len(expected)))
        if raw != expected:
            problems.append(f"string at {address:#x} is {raw!r}, want {expected!r}")
    return problems


def fixed_cases():
    def case(results, decoys):
        return {"results": [value & M32 for value in results],
                "decoys": [value & M32 for value in decoys]}

    return [
        case([0x1111_0001, 0x1111_0002, 0x1111_0003, 0x1111_0004, 0x1111_0005],
             [0xD000_0001, 0xD000_0002, 0xD000_0003, 0xD000_0004, 0xD000_0005]),
        case([7, 0, (-1) & M32, 0x2A, 0],                 # zero and negative results are stored as they come
             [0x91, 0x92, 0x93, 0x94, 0x95]),
        case([0x77] * 5, [0x88] * 5),                     # equal results in every slot
        case([0xDEAD_0000 + index for index in range(5)], # high results against low, distinct decoys
             [0xBEEF_0000 - index for index in range(5)]),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        results = [rng.choice((0, 1, -1 & M32, rng.randrange(M32 + 1),
                               rng.choice(range(0x10000)))) for _ in range(5)]
        decoys = [rng.randrange(M32 + 1) for _ in range(5)]
        cases.append({"results": results, "decoys": decoys})
    return cases


CLAIMS = ("ascending_address_order", "last_two_strings_swapped",
          "globals_shifted_one_slot", "zero_return_not_stored",
          "all_globals_get_last_value")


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
        problems = verify(machine, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} party_ui_dc6_load")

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