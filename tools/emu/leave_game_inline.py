# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0044dd60 of game.exe 1.14d, the client's game-leave sequence with two of
its four steps inlined, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python leave_game_inline.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044dd60

`FUN_0044dd60` (`0x44dd60..0x44dd81`, 33 bytes, `Disasm 0x44dd60 0x44dd81`,
2026-12-16):

    0044dd60  XOR ECX,ECX                    ; 31 c9
    0044dd62  CALL 0x0044b880                ; e8 19 db ff ff   set_quit_program, ECX 0
    0044dd67  MOV dword ptr [0x007a0674],0x1 ; c7 05 74 06 7a 00 01 00 00 00
    0044dd71  CALL 0x00477ee0                ; e8 69 a1 02 00   the C->S 0x69 leave send
    0044dd76  MOV dword ptr [0x007a0620],0x1 ; c7 05 20 06 7a 00 01 00 00 00
    0044dd80  RET                            ; c3

net-join.md "The client's leave flags" documents the same four steps as the
out-of-line sequence the client runs when it leaves a game: clear the quit flag
(`set_quit_program` FUN_0044b880, ECX 0, back to the menus), set the "we left"
flag (`set_left_game` FUN_0044c860, `DAT_007a0674` := 1), send C->S 0x69
(`FUN_00477ee0`) and set the leave flag (`FUN_0044d520`, `DAT_007a0620` := 1,
an 11-byte setter). This function does the two flag stores inline, quit flag
first. It takes no arguments and returns plainly; `XrefsTo 0x44dd60` (2026-12-16)
lists one caller, `FUN_00482ef0` at `0x4832ca`, in the case `[EBP-8] == 7`
between `FUN_0044d530` (ECX 0), the byte store `DAT_007bc9d4` := 0 with
`FUN_0044d510`, and `FUN_004fad70`.

The rig runs `set_quit_program` stock (seven bytes, `mov [0x70ee8c], ecx` and
`RET`, so ECX 0 reaches the send untouched) and hooks the 0x69 send
`FUN_00477ee0` (its own oracle covers it elsewhere), recording the ECX, the ESP
and the quit flag the call arrives with, and answering a per-case value the
model expects back in `EAX`. Watched memory is the three flag neighborhoods —
0x18 bytes at `0x70ee80` (`DAT_0070ee8c` at +0xc), 0x30 bytes at `0x7a0660`
(`DAT_007a0674` at +0x14) and 0x28 bytes at `0x7a0610` (`DAT_007a0620` at
+0x10) — seeded with patterns per case, so the dwords beside the flags act as
decoys. The fixed cases put a nonzero entry ECX, nonzero seeds and a nonzero
answer in the first case, zeros in the second and a nonzero answer with a
nonzero entry ECX in the third, and each mutant is caught there. `--mutation-check`
plants defects in the model: skipping one of the two flag stores, writing 1 to
the quit flag, not calling the send, calling it before the quit-flag store,
letting the entry ECX reach the send, or losing the answer in `EAX`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC, SEND = 0x44DD60, 0x477EE0
QUIT_FLAG, WE_LEFT, LEAVE_FLAG = 0x70EE8C, 0x7A0674, 0x7A0620
REGIONS = ((0x70EE80, 0x18), (0x7A0660, 0x30), (0x7A0610, 0x28))
NAME = "leave_game_inline"

MUTATIONS = ("we_left_flag_skipped",     # the model leaves DAT_007a0674 on its seed
             "leave_flag_skipped",       # the model leaves DAT_007a0620 on its seed
             "quit_flag_set_to_one",     # the model expects 1 at DAT_0070ee8c
             "send_not_called",          # the model expects zero sends
             "send_before_quit_flag",    # the model expects the quit flag still on its seed at the send
             "ecx_not_cleared",          # the model expects the entry ECX at the send
             "answer_not_echoed")        # the model expects 0 in EAX


def pattern(size, seed):
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def fixed_cases():
    return [
        {"entry_ecx": 0x11223344, "answer": 0x9ABCDEF0,
         "seeds": {0x70EE80: pattern(0x18, 3), 0x7A0660: pattern(0x30, 5), 0x7A0610: pattern(0x28, 7)}},
        {"entry_ecx": 0, "answer": 0,
         "seeds": {0x70EE80: bytes(0x18), 0x7A0660: bytes(0x30), 0x7A0610: bytes(0x28)}},
        {"entry_ecx": 0x7A0620, "answer": 0x1234,
         "seeds": {0x70EE80: pattern(0x18, 11), 0x7A0660: pattern(0x30, 13), 0x7A0610: pattern(0x28, 17)}},
    ]


def random_case(rng):
    return {"entry_ecx": rng.randrange(1 << 32), "answer": rng.randrange(1 << 32),
            "seeds": {0x70EE80: pattern(0x18, rng.randrange(1 << 20)),
                      0x7A0660: pattern(0x30, rng.randrange(1 << 20)),
                      0x7A0610: pattern(0x28, rng.randrange(1 << 20))}}


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.answer = 0
        self.machine.hook(SEND, self.send, 0)

    def send(self, machine):
        self.log.append((machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_ESP),
                         machine.r32(QUIT_FLAG)))
        return self.answer

    def run_case(self, case):
        machine = self.machine
        for addr, data in case["seeds"].items():
            machine.mu.mem_write(addr, data)
        self.log = []
        self.answer = case["answer"]
        machine.call(FUNC, ecx=case["entry_ecx"], limit=1_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        if machine.mu.reg_read(UC_X86_REG_ESP) != base:
            raise SystemExit(f"FUN_{FUNC:08x} left the wrong ESP")
        image = {addr: machine.read(addr, len(data)) for addr, data in case["seeds"].items()}
        return {"log": list(self.log),
                "eax": machine.mu.reg_read(UC_X86_REG_EAX),
                "image": image}


def seed_dword(case, addr):
    for base, data in case["seeds"].items():
        if base <= addr < base + len(data) - 3:
            return int.from_bytes(data[addr - base:addr - base + 4], "little")
    raise SystemExit(f"no seed covers {addr:#x}")


def expected(case, mutation, base):
    image = {addr: bytearray(data) for addr, data in case["seeds"].items()}

    def patch(addr, value):
        for region, buf in image.items():
            if region <= addr < region + len(buf) - 3:
                buf[addr - region:addr - region + 4] = struct.pack("<I", value)

    if mutation != "we_left_flag_skipped":
        patch(WE_LEFT, 1)
    if mutation != "leave_flag_skipped":
        patch(LEAVE_FLAG, 1)
    patch(QUIT_FLAG, 1 if mutation == "quit_flag_set_to_one" else 0)
    if mutation == "send_not_called":
        log = []
    else:
        ecx = case["entry_ecx"] if mutation == "ecx_not_cleared" else 0
        quit_at_hook = seed_dword(case, QUIT_FLAG) if mutation == "send_before_quit_flag" else 0
        log = [(ecx, base - 8, quit_at_hook)]
    eax = 0 if mutation == "answer_not_echoed" else case["answer"]
    return {"log": log, "eax": eax, "image": image}


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and on the model; returns the first difference."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    cases = list(fixed) + [random_case(rng) for _ in range(max(0, count - len(fixed)))]
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    for number, case in enumerate(cases):
        got = rig.run_case(case)
        want = expected(case, mutation, base)
        if got["log"] != want["log"]:
            return (f"case {number} FUN_{FUNC:08x} entry_ecx={case['entry_ecx']:#x} "
                    f"answer={case['answer']:#x}: send log {got['log']} != expected {want['log']}")
        if got["eax"] != want["eax"]:
            return (f"case {number} FUN_{FUNC:08x}: EAX {got['eax']:#x} != "
                    f"expected {want['eax']:#x}")
        for addr in sorted(want["image"]):
            got_bytes, want_bytes = got["image"][addr], want["image"][addr]
            if got_bytes != want_bytes:
                at = next(i for i in range(len(want_bytes)) if got_bytes[i] != want_bytes[i])
                return (f"case {number} FUN_{FUNC:08x}: memory {addr + at:#x} got "
                        f"{got_bytes[at]:#x} != expected {want_bytes[at]:#x} (region {addr:#x})")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    fixed = len(fixed_cases())
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"mutant {mutation}: caught")
    print("mutation-check ok" if args.mutation_check else "done")


if __name__ == "__main__":
    main()