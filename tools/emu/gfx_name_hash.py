# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046db90 (the Gfx name hash) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python gfx_name_hash.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0046db90

FUN_0046db90 hashes a Gfx file name (the string in ESI, plain RET): a byte
loop measures it; a length of 8 or more is fatal — FUN_00408090 answers its
own return address (names.tsv's assert_caller_address, the pushed 0x79 unread)
which goes to the report at FUN_00408A60 with the empty file string at
0x6cc837 and the leftover 0x79, then FUN_00681E09 exits with -1; otherwise
FUN_00413CE0 (SStrHash) gets (name, 1, 0) by stdcall and the answer folds
(((h >> 8 ^ h) >> 16) ^ (h >> 8) ^ h) & 0x1ff — the bucket of the 512-entry
Gfx caches. chat.md's FUN_0046dc40 entry ("a name of 8 or more characters is
fatal") and gfx.md:42 ("the bucket hash"). engine_cof_file.py registers this
address but hooks it as a callee answering a chosen bucket, so no registered
oracle executes the body; this harness runs it for real with SStrHash, the
report and the exit hooked, assert_caller_address stock.

Mutants, each on the model side only: the length bound expected above 8
(an 8-character name passing); the SStrHash constants expected (name, 0, 1);
the hashed pointer expected one byte into the name; the reported line
expected 0x7a; the report's first two arguments expected swapped; the exit
code expected 0; and three fold defects — the last xor expected dropped, the
mask expected 0x3ff, the inner shift expected taken from h. Each must fail
some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x46DB90
SSTR_HASH = 0x413CE0                     # FUN_00413CE0 (SStrHash): stdcall, rets 0xc like engine_cof_file hooks it
REPORT = 0x408A60                        # the fatal report; its three pushes are cleaned by the caller's add esp, 0xc
EXIT_FN = 0x681E09                       # exit(-1), never returns in the game
EMPTY_FILE_G = 0x6CC837                  # the empty file string of the report
REPORT_ANSWER = 0x46DBAC                 # assert_caller_address answers its own return address (the call at 0x46dba7)
LINE = 0x79

M32 = 0xFFFFFFFF


class Rig:
    """The machine with SStrHash, the report and the exit hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.exited = False
        self.next_hash = 0
        machine.hook(SSTR_HASH, self.sstr_call, 3)
        machine.hook(REPORT, self.report_call, 0)
        machine.hook(EXIT_FN, self.exit_call, 1)

    def sstr_call(self, current):
        self.log.append(("sstr", current.arg(0), current.arg(1), current.arg(2)))
        return self.next_hash

    def report_call(self, current):
        self.log.append(("report", current.cstr(current.arg(0)), current.arg(1), current.arg(2)))
        return 0

    def exit_call(self, current):
        self.log.append(("exit", current.arg(0)))
        current.w32(current.mu.reg_read(emu.UC_X86_REG_ESP) & M32, emu.RET_MAGIC)
        self.exited = True
        return 0


def plant(machine, case):
    """Plant the name with its NUL and keep the before-bytes."""
    raw = case["name"] + b"\x00"
    case["name_addr"] = machine.alloc(len(raw))
    machine.mu.mem_write(case["name_addr"], raw)
    case["before"] = bytes(machine.read(case["name_addr"], len(raw)))


def fold(value, claim):
    """The function's answer for one SStrHash result under one model."""
    shifted = value >> 8
    mixed = (shifted ^ value) & M32
    if claim == "fold_missing_final_xor":
        return ((mixed >> 0x10) ^ shifted) & 0x1FF
    if claim == "fold_mask_wrong":
        return ((mixed >> 0x10) ^ shifted ^ value) & 0x3FF
    if claim == "fold_shift_lost":
        return (((value >> 0x10) ^ shifted ^ value) & M32) & 0x1FF
    return ((mixed >> 0x10) ^ shifted ^ value) & 0x1FF


def model(case, claim):
    """What the function answers under one model: the call log and EAX (None when fatal)."""
    fatal = len(case["name"]) >= (9 if claim == "length_bound_off_by_one" else 8)
    if fatal:
        line = LINE + 1 if claim == "report_line_wrong" else LINE
        text = case["machine_cstr"](EMPTY_FILE_G)
        answer, first = REPORT_ANSWER, text
        if claim == "report_args_swapped":
            answer, first = first, answer
        entries = [("report", first, answer, line),
                   ("exit", 0 if claim == "exit_code_zero" else M32)]
        return entries, None
    pointer = case["name_addr"] + (1 if claim == "hash_offset_by_one" else 0)
    constants = (0, 1) if claim == "hash_args_swapped" else (1, 0)
    return [("sstr", pointer, constants[0], constants[1])], fold(case["hash"], claim)


def compare_listed(got, want, label, problems):
    """Diff two ordered lists with one message per first difference."""
    if len(got) != len(want):
        problems.append(f"{len(got)} {label}, want {len(want)}")
    for index, (got_item, want_item) in enumerate(zip(got, want)):
        if got_item != want_item:
            problems.append(f"{label} {index}: {got_item}, want {want_item}")
            break


def verify(machine, case):
    """Run the real function on the planted name and diff it against the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig = case["rig"]
    plant(machine, case)
    claim = case.get("claim")
    want_entries, want_eax = model(case, claim)

    rig.log.clear()
    rig.exited = False
    rig.next_hash = case["hash"] & M32
    machine.call(FUNC, regs={"ESI": case["name_addr"]}, limit=50_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if not rig.exited and (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry through a plain RET")
    compare_listed(rig.log, want_entries, "calls", problems)
    if want_eax is not None and not rig.exited:
        got = machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32
        if got != want_eax:
            problems.append(f"EAX {got:#x}, want {want_eax:#x}")
    if bytes(machine.read(case["name_addr"], len(case["before"]))) != case["before"]:
        problems.append("the planted name changed")
    return problems


def fixed_cases():
    def case(name, hash_value):
        return {"name": name, "hash": hash_value & M32}

    return [
        case(b"abc", 0xDEAD_BEEF),                       # a plain short name: the fold of a mixed hash
        case(b"", 0xFFFF_FFFF),                          # the empty name: every fold bit set
        case(b"abcdefg", 0x0000_01FF),                   # seven characters: the last length that passes
        case(b"abcdefgh", 0x1234_5678),                  # eight characters: the first fatal length
        case(b"\xc3\xa9longname", 0xABCD_0001),          # high bytes count as bytes, ten of them: fatal
    ]


CHARS = bytes(b"abcXYZ_01.\xc3\xfe\xff")


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        length = rng.choice((0, 1, 6, 7, 8, 9, 10, rng.randrange(0, 24)))
        name = bytes(rng.choice(CHARS) for _ in range(length))
        cases.append({"name": name, "hash": rng.randrange(M32 + 1)})
    return cases


CLAIMS = ("length_bound_off_by_one", "hash_args_swapped", "hash_offset_by_one",
          "report_line_wrong", "report_args_swapped", "exit_code_zero",
          "fold_missing_final_xor", "fold_mask_wrong", "fold_shift_lost")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} gfx_name_hash")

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