# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00406a10 (make_directory) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python make_directory.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00406a10

FUN_00406a10 (0x406a10..0x406a59 and 0x406a60..0x406b14, the gaps row
records 255 bytes, excluding the 6-byte padding at 0x406a5a..0x406a5f; ECX a
path, `RET 0`, the answer in EAX) makes the directory prefixes of a path.
For each backslash that FUN_00413490 (str_find_char) finds from index 1 on,
the text before it is copied with FUN_006829c0 (memmove) into the 0x104-byte
frame buffer, NUL-terminated, and handed to CreateDirectoryA (the import at
0x6cc1b8, KERNEL32.dll per the PE import table read 2026-12-18) with a null
security word. A create that answers 0 is re-checked when GetLastError
(0x6cc1b4) says ERROR_ALREADY_EXISTS (0xb7) or ERROR_ACCESS_DENIED (5):
GetFileAttributesA (0x6cc1b0) must then show FILE_ATTRIBUTE_DIRECTORY
(0x10) under the TEST AL,0x10 at 0x406ab7, else the answer is 0; the
0xFFFFFFFF a missing name answers passes that test, so only a name that
exists as a file fails the re-check. Any other create error answers 0 at
once. A
separator at offset 0x104 or beyond answers 0 before any create; a null or
empty path answers 0; a path that runs out of separators answers 1.

    param ECX = path

The body, seen in the disassembly of 0x406a10..0x406a59 and 0x406a60..0x406b14
(Ghidra headless
Disasm on 2026-12-18):

    path null or *path == 0 -> 0
    hit = str_find_char(path + 1, '\\'); no hit -> 1
    loop: offset = hit - path
          offset >= 0x104 -> 0
          memmove(local, path, offset); local[offset] = 0
          CreateDirectoryA(local, 0):
              answer != 0 -> the next hit from hit + 1
              error not 0xb7 and not 5 -> 0
              GetFileAttributesA(local) & 0x10 == 0 -> 0
              else the next hit from hit + 1

The oracle answers the three imports from a scripted file system, with no
Windows import: CreateDirectoryA fails with 0xb7 on a name the case lists
as a directory or a file, with 5 on a denied name, with 3 on a name whose
parent the case lists as missing, and otherwise adds the name as a
directory; GetFileAttributesA shows 0x10 for a directory, 0x80 for a file
and 0xFFFFFFFF for a missing name, the answer the game's TEST AL,0x10
passes, so the re-check fails only on a file; GetLastError is the
emulator's own handler, which answers the last-error word the create
handler sets.
FUN_00413490, FUN_006829c0 and the cookie check FUN_00681a48 run for real.
The observable is the answer plus the ordered log of the prefixes the
create and the attribute calls saw. A mutant plants one wrong rule in the
model; each is caught when the run disagrees on a case. Checks game.exe
only; d2d has no counterpart here (not ported).
"""
import argparse
import hashlib
import os
import random
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x406A10
NAME = "make_directory"
CREATE_DIR = "CreateDirectoryA"          # the import at 0x6cc1b8
GET_ATTRIBUTES = "GetFileAttributesA"    # the import at 0x6cc1b0
GET_LAST_ERROR = "GetLastError"          # the import at 0x6cc1b4, the emu's own handler
PREFIX_MAX = 0x104                       # the frame buffer a prefix is cut into
FILE_ATTRIBUTE_DIRECTORY = 0x10
ERROR_ACCESS_DENIED = 0x5
ERROR_PATH_NOT_FOUND = 0x3
ERROR_ALREADY_EXISTS = 0xB7
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4   # RET_MAGIC, no stack word


def _slot(machine, name):
    """The stub slot the emu prepared for one import."""
    for address, (slot_name, _) in list(machine.slots.items()):
        if slot_name == name:
            return address
    raise SystemExit(f"emu has no import stub for {name}")


def fixed_cases():
    """Paths over a scripted file system; each also drives at least one mutant to disagree."""
    def case(path, dirs=(), files=(), denied=(), missing=()):
        return {"path": path, "dirs": set(dirs), "files": set(files),
                "denied": set(denied), "missing": set(missing)}

    return [
        # a null path answers 0 before any call.
        case(None),
        # an empty path answers 0 too.
        case(""),
        # no separator: the search answers 0 and the flag stays 1.
        case("abc"),
        # a separator at index 0: the search starts at index 1 and misses it.
        case("\\abc"),
        # a lone separator: the same exit.
        case("\\"),
        # one prefix, made fresh.
        case("a\\b"),
        # two prefixes, made fresh.
        case("a\\b\\c"),
        # a trailing separator: the text after it stays out of the prefixes.
        case("a\\b\\"),
        # a doubled separator: the second prefix ends in a separator.
        case("a\\\\b"),
        # the prefix exists as a directory: 0xb7, the attribute says directory, on.
        case("a\\b", dirs={"a"}),
        # the prefix exists as a file: 0xb7, the attribute says no directory, off.
        case("a\\b", files={"a"}),
        # denied but a directory: 5, the attribute says directory, on.
        case("a\\b\\c", dirs={"a"}, denied={"a"}),
        # denied and a file: 5, the attribute says no directory, off.
        case("a\\b", files={"a"}, denied={"a"}),
        # the parent missing: error 3, outside 0xb7 and 5, off at once.
        case("a\\b\\c", missing={"a\\b"}),
        # a separator at offset 259: the prefix fits the 0x104-byte buffer.
        case("a" * 259 + "\\b"),
        # a separator at offset 260: the gate leaves before any create.
        case("a" * 260 + "\\b"),
        # long text without a separator: the search answers 0, whatever its length.
        case("a" * 300),
        # a directory then a file: the second prefix fails the attribute check.
        case("a\\b\\c", dirs={"a"}, files={"a\\b"}),
    ]


SEGMENTS = ("a", "bb", "ccc", "x.y", "z9", "SAVE", "GameLogs", "d")


def random_case(rng):
    """A draw over the same fields: a path, and the file-system names around it."""
    roll = rng.random()
    if roll < 0.04:
        path = None
    elif roll < 0.08:
        path = ""
    else:
        parts = [rng.choice(SEGMENTS) for _ in range(rng.randrange(1, 6))]
        path = "\\".join(parts)
        if rng.random() < 0.15:
            path = "\\" + path
        if rng.random() < 0.15:
            path += "\\"
        if rng.random() < 0.10:
            path = "f" * rng.randrange(250, 265) + "\\" + path
        if rng.random() < 0.10:
            path = path.replace("\\", "\\\\", 1)
    case = {"path": path, "dirs": set(), "files": set(), "denied": set(), "missing": set()}
    pos = path.find("\\", 1) if path else -1
    while pos != -1:
        prefix = path[:pos]
        roll = rng.random()
        if roll < 0.30:
            case["dirs"].add(prefix)
        elif roll < 0.42:
            case["files"].add(prefix)
        elif roll < 0.54:
            case["denied"].add(prefix)
        elif roll < 0.64:
            case["missing"].add(prefix)
        pos = path.find("\\", pos + 1)
    return case


def want(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    log = []
    path = case["path"]
    if path is None or path == "":
        return {"result": 1 if mutation == "empty_path_ok" else 0, "log": log}
    start = 0 if mutation == "search_from_zero" else 1
    gate = 0x103 if mutation == "offset_gate_one_low" else PREFIX_MAX
    result = 1
    pos = path.find("\\", start)
    while pos != -1:
        if pos >= gate and mutation != "offset_gate_off":
            result = 0
            break
        end = pos + 1 if mutation == "prefix_includes_backslash" else pos
        prefix = path[:end]
        log.append(("create", prefix))
        err = 0
        if prefix in case["denied"]:
            err = ERROR_ACCESS_DENIED
        elif prefix in case["missing"]:
            err = ERROR_PATH_NOT_FOUND
        elif prefix in case["dirs"] or prefix in case["files"]:
            err = ERROR_ALREADY_EXISTS
        if err != 0 and err not in (ERROR_ALREADY_EXISTS, ERROR_ACCESS_DENIED):
            result = 0                          # the gate at 0x406aa8 leaves at once
            break
        if err != 0:
            blind = mutation == "denied_blind_pass" and err == ERROR_ACCESS_DENIED
            if not blind and mutation != "attrs_check_dropped":
                log.append(("attrs", prefix))
                # the TEST AL,0x10 at 0x406ab7 passes on the 0xFFFFFFFF a missing
                # name answers, so only a name that exists as a file fails here
                attrs = FILE_ATTRIBUTE_DIRECTORY if prefix in case["dirs"] \
                    else 0x80 if prefix in case["files"] else 0xFFFFFFFF
                bit = 0x80 if mutation == "attrs_bit_80" else FILE_ATTRIBUTE_DIRECTORY
                if not attrs & bit:
                    result = 0
                    break
        step = 2 if mutation == "next_search_skip_one" else 1
        pos = path.find("\\", pos + step)
    if result == 1 and mutation == "trailing_component_created" and "\\" in path:
        log.append(("create", path[path.rfind("\\") + 1:]))
    return {"result": result, "log": log}


OBSERVABLES = ("result", "log")

MUTATIONS = ("search_from_zero", "offset_gate_off", "offset_gate_one_low",
             "next_search_skip_one", "attrs_check_dropped", "attrs_bit_80",
             "denied_blind_pass", "prefix_includes_backslash",
             "trailing_component_created", "empty_path_ok")


class Rig:
    """One emulator; each case answers the imports from a fresh scripted file system."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.dirs = set()
        self.files = set()
        self.denied = set()
        self.missing = set()
        self.last_pointer = 0
        m = self.machine
        m.slots[_slot(m, CREATE_DIR)] = (CREATE_DIR, self._create_directory)
        m.slots[_slot(m, GET_ATTRIBUTES)] = (GET_ATTRIBUTES, self._attributes)
        _slot(m, GET_LAST_ERROR)        # the emu's handler answers the last-error word

    def _create_directory(self, e):
        pointer = e.arg(0)
        if e.arg(1) != 0:
            sys.exit("CreateDirectoryA is not given the null security word")
        path = e.cstr(pointer)
        self.last_pointer = pointer
        self.log.append(("create", path))
        if path in self.denied:
            e.last_error = ERROR_ACCESS_DENIED
            return 0, 2
        if path in self.missing:
            e.last_error = ERROR_PATH_NOT_FOUND
            return 0, 2
        if path in self.dirs or path in self.files:
            e.last_error = ERROR_ALREADY_EXISTS
            return 0, 2
        self.dirs.add(path)
        e.last_error = 0
        return 1, 2

    def _attributes(self, e):
        pointer = e.arg(0)
        if pointer != self.last_pointer:
            sys.exit("GetFileAttributesA is not given the prefix the create just cut")
        path = e.cstr(pointer)
        self.log.append(("attrs", path))
        if path in self.dirs:
            return FILE_ATTRIBUTE_DIRECTORY, 1
        if path in self.files:
            return 0x80, 1
        return 0xFFFFFFFF, 1

    def run(self, case):
        m = self.machine
        self.log = []
        self.dirs = set(case["dirs"])
        self.files = set(case["files"])
        self.denied = set(case["denied"])
        self.missing = set(case["missing"])
        self.last_pointer = 0
        ecx = 0 if case["path"] is None \
            else m.put(case["path"].encode("latin-1") + b"\0")
        result = m.call(FUNC, ecx=ecx, limit=1_000_000)
        eip = m.mu.reg_read(UC_X86_REG_EIP)
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        return {"result": result, "log": list(self.log), "eip": eip, "esp": esp}


def check(exe, seed, count, mutation=None):
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        expected = want(case, mutation)
        if (got["eip"], got["esp"]) != (emu.RET_MAGIC, ENTRY_ESP + 4):
            return (f"case {number} FUN_{FUNC:08x} inputs={case!r} did not return cleanly: "
                    f"eip={got['eip']:#x} esp={got['esp']:#x}")
        for key in OBSERVABLES:
            g = got[key]
            w = expected[key]
            if g != w:
                return f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: got={g!r} want={w!r}"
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != \
            "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf":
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
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()