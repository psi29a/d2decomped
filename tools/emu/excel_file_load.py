# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005043e0 (excel_file_load) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python excel_file_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005043e0

FUN_005043e0 is the named file reader LoadTxt uses for a table's .txt
(stdcall pool, name, ext, &size; RET 0x10). It formats "%s\\%s%s" through the
wsprintfA import at 0x6cc468 with DATA\\GLOBAL\\EXCEL (0x6d8ed4), the format
string (0x6dcc4c), the name and the ext — DATA\\GLOBAL\\EXCEL\\<name><ext> in
a 0x104-byte stack buffer — then calls the shared file reader FUN_00517079
with the pool in ECX, that buffer in EDX and the &size pointer,
".\\Src\\D2Comp.cpp" (0x6dcc20) and line 0x958 on the stack (0x5043e3..
0x50442a), answering whatever the reader answers. table-loaders.md "LoadTxt":
with flag 0x72ef2c off LoadTxt reads <name>.txt through it (its caller maps
leveldefs to levels). txt_loaders.py registers this address only as a hooked
callee of LoadTxt (txt_loaders.py:75) and runs its own stand-in in its place,
so no registered oracle executes the body; this harness slots wsprintfA to
build the path from the arguments it is given, hooks FUN_00517079 to log
(pool, path, &size, file, line) and answer a planted value, then runs the
function itself: the reader's log must carry the pool, DATA\\GLOBAL\\EXCEL\\
<name><ext>, the &size cell (planted with a decoy and left untouched), the
source file and line 0x958 in that order of arguments, EAX must be the
reader's answer, the stack must come back through RET 0x10, and nothing else
may be written.

Mutants, each on the model side only: name and ext expected swapped in the
path; the DATA\\GLOBAL\\EXCEL prefix expected dropped from the path; the line
expected 0x959; the source file expected DataTbls.cpp; pool and &size
expected swapped between ECX and the first stack argument; the reader's
answer expected discarded. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x5043E0
READER = 0x517079                       # shared file reader: ECX pool, EDX path, &size, file, line
WSPRINTF_SLOT = 0x6CC468                # the wsprintfA import this function formats through
EXCEL_DIR_G = 0x6D8ED4                  # "DATA\GLOBAL\EXCEL"
FORMAT_G = 0x6DCC4C                     # "%s\\%s%s"
SOURCE_FILE_G = 0x6DCC20                # ".\Src\D2Comp.cpp"
DATATBLS_FILE_G = 0x6E6370              # ".\DATATBLS\DataTbls.cpp", the misread source file
LINE = 0x958

M32 = 0xFFFFFFFF


class Rig:
    """The machine, the fake wsprintfA and the planted reader answer."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.answer = 0
        machine.hook(READER, self.reader_call, 3)
        machine.slots[machine.r32(WSPRINTF_SLOT)] = ("wsprintfA", self.wsprintf)

    def wsprintf(self, current):
        """The real format only: build and store DIR \\ name + ext."""
        fmt = current.cstr(current.arg(1))
        require(fmt == "%s\\%s%s", f"unexpected format {fmt!r}")
        directory, name, extension = (current.cstr(current.arg(index)) for index in (2, 3, 4))
        text = directory + "\\" + name + extension
        current.mu.mem_write(current.arg(0), text.encode() + b"\x00")
        return len(text), 0

    def reader_call(self, current):
        pool = current.mu.reg_read(emu.UC_X86_REG_ECX) & M32
        path = current.cstr(current.mu.reg_read(emu.UC_X86_REG_EDX) & M32)
        file_string = current.cstr(current.arg(1))
        self.log.append(("read", pool, path, current.arg(0), file_string, current.arg(2)))
        return self.answer


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def plant(machine, case):
    """Plant the name, ext and &size cell; returns their before-bytes."""
    name = case["name"].encode() + b"\x00"
    extension = case["ext"].encode() + b"\x00"
    case["name_addr"] = machine.alloc(len(name))
    case["ext_addr"] = machine.alloc(len(extension))
    case["out_addr"] = machine.alloc(4)
    machine.mu.mem_write(case["name_addr"], name)
    machine.mu.mem_write(case["ext_addr"], extension)
    machine.w32(case["out_addr"], case["decoy"] & M32)
    return (bytes(machine.read(case["name_addr"], len(name))),
            bytes(machine.read(case["ext_addr"], len(extension))),
            bytes(machine.read(case["out_addr"], 4)))


def expected_path(case, claim):
    directory = case["machine_cstr"](EXCEL_DIR_G)
    name, extension = case["name"], case["ext"]
    if claim == "name_and_ext_swapped":
        return directory + "\\" + extension + name
    if claim == "dir_dropped_from_path":
        return name + extension
    return directory + "\\" + name + extension


def expected_reader_log(case, claim):
    pool = case["pool_addr"]
    out = case["out_addr"]
    if claim == "pool_and_out_swapped":
        pool, out = out, pool
    file_string = (case["machine_cstr"](DATATBLS_FILE_G) if claim == "source_file_wrong"
                   else case["machine_cstr"](SOURCE_FILE_G))
    line = LINE + 1 if claim == "line_number_off_by_one" else LINE
    return [("read", pool & M32, expected_path(case, claim), out & M32,
              file_string, line)]


def verify(machine, case):
    """Run the real function on the planted strings and diff it against the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig = case["rig"]
    rig.answer = case["answer"] & M32
    rig.log.clear()
    before = plant(machine, case)
    machine.call(FUNC, case["pool_addr"], case["name_addr"], case["ext_addr"], case["out_addr"],
                 limit=50_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry through RET 0x10")
    claim = case.get("claim")
    want_log = expected_reader_log(case, claim)
    got_log = rig.log
    if got_log != want_log:
        for index, (got_entry, expect) in enumerate(zip(got_log, want_log)):
            if got_entry != expect:
                problems.append(f"reader call {index}: {got_entry}, want {expect}")
                break
        else:
            problems.append(f"{len(got_log)} reader calls, want {len(want_log)}")
    want_answer = 0 if claim == "result_discarded" else case["answer"] & M32
    got_answer = machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32
    if got_answer != want_answer:
        problems.append(f"EAX {got_answer:#x}, want {want_answer:#x}")
    for addr, before_bytes in zip((case["name_addr"], case["ext_addr"], case["out_addr"]), before):
        after = bytes(machine.read(addr, len(before_bytes)))
        if after != before_bytes:
            problems.append(f"planted bytes at {addr:#x} changed")
            break
    return problems


def fixed_cases():
    def case(name, ext, answer, decoy=0xDEAD_0000):
        return {"name": name, "ext": ext, "answer": answer & M32, "decoy": decoy}

    return [
        case("Levels", ".txt", 0xABCD_1234),                      # a plain table read
        case("", "", 0),                                          # an empty name and ext: the bare directory
        case("leveldefs", ".bin", (-1) & M32),                    # a negative answer propagates unchanged
        case("SUB\\Deep", ".txt", 7, decoy=7),                    # a backslash inside the name; the decoy equals it
    ]


def random_cases(rng, count):
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_\\. "
    cases = []
    for _ in range(count):
        name = "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 12)))
        suffix = "".join(rng.choice(alphabet) for _ in range(rng.randrange(1, 5)))
        ext = rng.choice(("", ".txt", ".bin", "." + suffix))
        cases.append({"name": name, "ext": ext,
                      "answer": rng.choice((0, 1, (-1) & M32, rng.randrange(M32 + 1))),
                      "decoy": rng.randrange(M32 + 1)})
    return cases


CLAIMS = ("name_and_ext_swapped", "dir_dropped_from_path", "line_number_off_by_one",
          "source_file_wrong", "pool_and_out_swapped", "result_discarded")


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
        case["pool_addr"] = machine.alloc(16)
        case["machine_cstr"] = lambda address: machine.cstr(address)
        problems = verify(machine, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} excel_file_load")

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