# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's account-list control constructor (D2WinAccountList.cpp,
FUN_00507ca0).

Run: cd tools/emu && .venv/bin/python account_list_create.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00507ca0

FUN_00507ca0 (stdcall, `ret 0x10`, 197 bytes 0x507ca0..0x507d62): ECX = X
(the record's +4), EDX = Y (the record's +8); then four stack words a=record+0xc
(W), b=record+0x10 (H), c=record+0x2c (a sub-table id), d=record+0x28 (a pointer
to a two-dword pair, or 0).  It allocates 0x58 bytes (D2WinAccountList.cpp line
0x24) through the debug allocator (FUN_0040b380, ECX size, EDX the file string,
stack: line then a zero), zeroes them and fills: +0 type 12, +8 the two state
masks ORed (0x6ce268 | 0x6ce270), +0xc X, +0x10 Y, +0x14 W, +0x18 H, +0x1c draw
0x507b30, +0x24 grid-select 0x507a10, +0x4c the sub-table id, and +0x50/+0x54
the pair's two dwords or {1, 0} when the pointer is 0; then adds the control to
the list (FUN_004f9210).  The single caller FUN_004f93c0 reaches this case from a
kind-12 screen record.  No kind-12 record sits in the image's static record pool,
so each case builds its own inputs.  The allocator, memset and the list add are
hooked; no MPQs are read.

    00507ccf  MOV dword ptr [ESI],0xc          ; type 12
    00507cd5  MOV EAX,[0x6ce268]               ; mask 1
    00507cda  OR  dword ptr [ESI+0x8],EAX      ; +8 |= g1
    00507ce0  OR  EAX,dword ptr [0x6ce270]     ; |= g2
    00507ce6  MOV [ESI+0x4c],ECX               ; +0x4c = sub-table id
    00507cf2  MOV [ESI+0x14],EAX               ; +0x14 = W
    00507d03  MOV [ESI+0x18],ECX               ; +0x18 = H
    00507d06  MOV [ESI+0x1c],0x507b30          ; draw handler
    00507d0d  MOV [ESI+0x24],0x507a10          ; grid-select handler
    00507d2e  (pair path) +0x50/+0x54 = *pair, *pair+4
    00507d4b  (null path) +0x50=1, +0x54=0
    00507d3a  CALL FUN_004f9210                ; add to the control list
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

FUNC = 0x507CA0
NAME = "account_list_create"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ALLOC = 0x40B380
MEMSET = 0x681EF0
ADD_CONTROL = 0x4F9210
FILE_NAME = 0x6DD070
DRAW_HANDLER = 0x507B30
SELECT_HANDLER = 0x507A10
MASK_ONE = 0x6CE268
MASK_TWO = 0x6CE270
CALL_LIMIT = 100_000

# The control's 22 dwords, laid out from +0x00 to +0x54.
FIELDS = 22


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def incoming(index, case):
    """A distinct value per callee-saved register so a clobber shows."""
    return {"eax": (case["sub"] ^ 0x5A5A5A5A ^ (index << 3)) & 0xFFFFFFFF,
            "ebx": 0x0C000000 + index, "edx": 0x60000000 + index,
            "esi": 0x40000000 + index, "edi": 0x10000000 + index,
            "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Hand-picked inputs: X != Y and W != H so a swap shows; one with a pair
    whose two dwords differ; one null pair (the {1, 0} default); a zero record."""
    return [
        {"x": 10, "y": 20, "w": 30, "h": 40, "sub": 0x12345678, "pair": None},
        {"x": 1, "y": 2, "w": 3, "h": 4, "sub": 0xA1B2C3D4, "pair": (0xAA, 0xBB)},
        {"x": 0x55, "y": 0x66, "w": 0x77, "h": 0x88, "sub": 1, "pair": (0, 0x99)},
        {"x": 0x7FFFFFFF, "y": 0x80000001, "w": 0xFFFFE, "h": 0x123,
         "sub": 0, "pair": (0x11, 0x22)},
        {"x": 0, "y": 0, "w": 0, "h": 0, "sub": 0, "pair": None},
    ]


def random_case(rng):
    """A random record; the pair is present half the time."""
    case = {"x": rng.getrandbits(32), "y": rng.getrandbits(32),
            "w": rng.getrandbits(32), "h": rng.getrandbits(32),
            "sub": rng.getrandbits(32)}
    if rng.random() < 0.5:
        case["pair"] = (rng.getrandbits(32), rng.getrandbits(32))
    else:
        case["pair"] = None
    return case


def model(case, g1, g2, mutation=None):
    """What the control should hold, from the disassembly and the case inputs
    only.  `g1`/`g2` are the two state masks read from the image at run time;
    the control's +8 is their OR."""
    pair = case["pair"]
    state = g1 | g2
    words = [12, 0, state, case["x"], case["y"], case["w"], case["h"],
             DRAW_HANDLER, 0, SELECT_HANDLER, 0, 0, 0, 0, 0, 0, 0, 0, 0,
             case["sub"], pair[0] if pair else 1, pair[1] if pair else 0]

    if mutation == "kind_wrong":
        words[0] = 3
    elif mutation == "state_g1_only":
        words[2] = g1  # keep only the first mask; drops the second
    elif mutation == "handler_swap":
        words[7], words[9] = SELECT_HANDLER, DRAW_HANDLER
    elif mutation == "pair_default_missing" and not pair:
        words[20], words[21] = 0, 0
    elif mutation == "pair_fields_swapped" and pair:
        words[20], words[21] = pair[1], pair[0]
    elif mutation == "r2c_field_offset":
        # read the pair pointer (record+0x28) into +0x4c instead of the sub-table.
        words[19] = case.get("pair_ptr", 0)
    elif mutation == "xy_swapped":
        words[3], words[4] = case["y"], case["x"]
    elif mutation == "w_h_swapped":
        words[5], words[6] = case["h"], case["w"]

    return words


def describe(key, got, want):
    """A short line naming the first difference."""
    if isinstance(got, list) and isinstance(want, list):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at dword {index} (+{4 * index:#x}): "
                        f"got=0x{got[index]:08x} want=0x{want[index]:08x}")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


MUTATIONS = ("kind_wrong", "state_g1_only", "handler_swap", "pair_default_missing",
             "pair_fields_swapped", "r2c_field_offset", "xy_swapped", "w_h_swapped")

OBSERVABLES = ("fields", "added", "alloc")


class Rig:
    """One emulator; each case builds its own pair block, calls the constructor
    and reads back the control it built."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        require(machine.cstr(FILE_NAME).lower().endswith("d2winaccountlist.cpp"),
                f"0x{FILE_NAME:x} is not D2WinAccountList.cpp")
        self.g1 = machine.r32(MASK_ONE)
        self.g2 = machine.r32(MASK_TWO)
        require(self.g1 or self.g2, "the state masks at 0x6ce268/0x6ce270 are both zero")
        calls = {"alloc": [], "added": []}

        def alloc(current):
            """Game alloc (ECX size, EDX file, stack: line then a zero)."""
            size = current.mu.reg_read(UC_X86_REG_ECX)
            calls["alloc"].append((size, current.mu.reg_read(UC_X86_REG_EDX), current.arg(0)))
            block = current.alloc(size)
            current.mu.mem_write(block, b"\xab" * size)
            return block

        def memset(current):
            """cdecl memset(dest, value, size)."""
            current.mu.mem_write(current.arg(0), bytes([current.arg(1) & 0xFF]) * current.arg(2))
            return current.arg(0)

        machine.hook(ALLOC, alloc, 2)
        machine.hook(MEMSET, memset, 0)
        machine.hook(ADD_CONTROL, lambda current: calls["added"].append(current.arg(0)), 1)
        self.calls = calls

    def run(self, case):
        """Call FUN_00507ca0 with X,Y in ECX/EDX and W,H,sub,pair on the stack;
        return the control's 22 dwords and what it recorded."""
        machine = self.machine
        self.calls["alloc"].clear()
        self.calls["added"].clear()
        pair_ptr = 0
        if case["pair"]:
            block = machine.alloc(8)
            machine.w32(block, case["pair"][0])
            machine.w32(block + 4, case["pair"][1])
            pair_ptr = block
        case["pair_ptr"] = pair_ptr
        built = machine.call(FUNC, case["w"], case["h"], case["sub"], pair_ptr,
                             ecx=case["x"], edx=case["y"], limit=CALL_LIMIT)
        got = {"fields": [machine.r32(built + 4 * index) for index in range(FIELDS)],
               "added": list(self.calls["added"]),
               "alloc": list(self.calls["alloc"]),
               "eip": machine.mu.reg_read(UC_X86_REG_EIP),
               "built": built}
        return got


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = {"fields": model(case, rig.g1, rig.g2, mutation),
                "added": [got["built"]],
                "alloc": [(0x58, FILE_NAME, 0x24)]}
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()