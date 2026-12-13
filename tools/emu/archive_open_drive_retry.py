# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00517128 (archive_open_drive_retry) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python archive_open_drive_retry.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00517128

FUN_00517128 is the archive open its caller falls back to, the one that
passes flags 2 (switches.md and mpq-archives.md place
FUN_00517332 -> FUN_00517299 -> FUN_00517128). Three stack arguments (the
path, a selector and an out pointer) plus a 0x104-byte buffer the caller
leaves in ESI; `RET 0xc`. It reads the module path with
GetModuleFileNameA, cuts it at its last separator, appends a separator and
then the path to the buffer, and asks FUN_0041ba60 (sfile_open_plain) to
open it with flags 2. A nonzero answer returns 1 at once. Otherwise
GetLogicalDriveStringsA fills a 0x104-byte local; a zero length or a
length past 0x104 returns 0. The leading separators of the path are
skipped, and each root of the drive list whose GetDriveType says 5 (fixed)
and whose GetVolumeInformation succeeds gets that root copied over the
buffer, the path appended to it, and the same open retried. The first
success returns 1, the walk running to its end returns 0.

Two helpers differ here and the oracle tells them apart: FUN_004135d0
copies over its destination from offset 0, FUN_00413800 appends at the
destination's NUL. So the buffer ends up holding the module folder plus
the path for the first open, and a drive root plus the path for each
retry. The oracle records what each open was asked for and compares it
with an input-only model. `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x517128
SFILE_OPEN = 0x41BA60            # FUN_0041ba60 (path, selector, flags, out), RET 0x10
FLAGS = 2                        # the constant third argument
DRIVE_FIXED = 5
DRIVE_NOROOT = 1
LIST_SIZE = 0x104                # GetLogicalDriveStringsA's buffer, and the local
BUF_SIZE = 0x200                 # the caller's buffer, so the poison past 0x104 shows
POISON = 0x5E
LIMIT = 200000


def blank_case():
    """A case with each key present."""
    return {
        "module": "C:\\D2\\Game.exe",
        "path": "d2data.mpq",
        "selector": 2,
        "out": 0x1234,
        "drives": ["C:\\", "D:\\"],
        "types": {"C:\\": DRIVE_FIXED, "D:\\": DRIVE_FIXED},
        "volumes": {},
        "open_ok": (),
    }


def drive_listing(case):
    """The bytes GetLogicalDriveStringsA reports: one NUL-terminated root each, then a NUL."""
    return b"".join(d.encode("latin-1") + b"\0" for d in case["drives"]) + b"\0"


def listing_written(case, size):
    """What lands in the buffer: truncated with a NUL when the listing does not fit."""
    listing = drive_listing(case)
    return listing if len(listing) <= size else listing[:size - 1] + b"\0"


def module_written(case, size):
    """What GetModuleFileNameA writes: at most size-1 bytes plus a NUL."""
    return case["module"].encode("latin-1")[:size - 1]


def model(case, mutation):
    """Predict (return value, the buffer bytes up to its NUL, the open records)."""
    opens = []

    def record(buf):
        selector = 0 if mutation == "selector_dropped" else case["selector"]
        out = 0 if mutation == "out_dropped" else case["out"]
        flags = 3 if mutation == "flags_three" else FLAGS
        opens.append((buf, selector, flags, out))

    def attempt(buf):
        record(buf)
        if mutation == "open_always_ok" and not opens[1:]:
            return True
        return buf in case["open_ok"]

    # GetModuleFileNameA(NULL, ESI, 0x104)
    buf = module_written(case, LIST_SIZE)
    # the walk: the last separator at index 1 or later, then a NUL over it
    index, last = 1, 0
    while True:
        found = buf.find(b"\\", index)
        if found < 0:
            break
        last, index = found, found + 1
    if mutation != "module_dir_kept":
        buf = buf[:last]
    # the separator and the path, appended to the module folder
    path = case["path"].encode("latin-1")
    buf = buf + (b"" if mutation == "separator_dropped" else b"\\") + path
    if attempt(buf):
        return 1, buf, opens
    # GetLogicalDriveStringsA(0x104, local)
    count = len(drive_listing(case)) - 1
    over = count >= LIST_SIZE if mutation == "limit_ge" else count > LIST_SIZE
    if count == 0 or over:
        return 0, buf, opens
    local = listing_written(case, LIST_SIZE)
    # the leading separators of the path are skipped
    if mutation == "leading_sep_kept":
        root = path
    elif mutation == "leading_sep_once":
        root = path[1:] if path[:1] == b"\\" else path
    else:
        root = path.lstrip(b"\\")
    if local[:1] == b"":
        return 0, buf, opens
    tokens = local.split(b"\0")
    if mutation == "token_order_reversed":
        tokens = tokens[:len(tokens) - 1][::-1]
    else:
        tokens = tokens[:len(tokens) - 1]
    for token in tokens:
        if token == b"" and mutation != "empty_token_walked":
            break
        kind = case["types"].get(token.decode("latin-1"), DRIVE_NOROOT)
        if kind != DRIVE_FIXED and mutation != "drive_type_ignored":
            continue
        if not case["volumes"].get(token.decode("latin-1"), True) and mutation != "volume_ignored":
            continue
        if mutation == "buffer_keeps_root":
            buf = token
        elif mutation == "root_copy_skipped":
            buf = buf + root
        else:
            buf = token + root
        if attempt(buf):
            return 1, buf, opens
        if mutation == "drive_walk_first_only":
            break
    return 0, buf, opens


def path_ptr(machine, case):
    """A copy of the path argument in the emulator heap."""
    data = case["path"].encode("latin-1")
    address = machine.alloc(len(data) + 1)
    machine.mu.mem_write(address, data + b"\0")
    return address


def run_case(exe, case):
    """Run FUN_00517128 once and collect what the call leaves behind."""
    machine = emu.Emu(str(exe))
    opens = []
    buffer = machine.alloc(BUF_SIZE)
    machine.mu.mem_write(buffer, bytes([POISON]) * BUF_SIZE)
    path = path_ptr(machine, case)

    def module_name(current):
        data = module_written(case, current.arg(2))
        current.mu.mem_write(current.arg(1), data + b"\0")
        return len(data), 3

    def drive_strings(current):
        current.mu.mem_write(current.arg(1), listing_written(case, current.arg(0)))
        return len(drive_listing(case)) - 1, 2

    def drive_type(current):
        return case["types"].get(current.cstr(current.arg(0)), DRIVE_NOROOT), 1

    def volume_information(current):
        return (1 if case["volumes"].get(current.cstr(current.arg(0)), True) else 0), 8

    def sfile_open(current):
        name = current.cstr(current.arg(0)).encode("latin-1")
        opens.append((name, current.arg(1), current.arg(2), current.arg(3)))
        return 1 if name in case["open_ok"] else 0

    for name, handler in (("GetModuleFileNameA", module_name),
                          ("GetLogicalDriveStringsA", drive_strings),
                          ("GetDriveTypeA", drive_type),
                          ("GetVolumeInformationA", volume_information)):
        for address, (slot, _) in list(machine.slots.items()):
            if slot == name:
                machine.slots[address] = (name, handler)
                break
        else:
            raise SystemExit(f"game.exe does not import {name}")
    machine.hook(SFILE_OPEN, sfile_open, 4)
    machine.call(ADDR, path, case["selector"], case["out"], regs={"ESI": buffer}, limit=LIMIT)
    tail = machine.read(buffer, BUF_SIZE)
    end = tail.find(b"\0")
    return {
        "eip": machine.mu.reg_read(emu.UC_X86_REG_EIP),
        "ret": machine.mu.reg_read(emu.UC_X86_REG_EAX),
        "buffer": tail[:end],
        "tail": tail,
        "opens": opens,
    }


def check(exe, case, mutation):
    """Compare one run with the model; a list of problems, empty when they agree."""
    got = run_case(exe, case)
    if got["eip"] != emu.RET_MAGIC:
        return [f"did not return cleanly (eip {got['eip']:x})"]
    want_ret, want_buffer, want_opens = model(case, mutation)
    problems = []
    if got["ret"] != want_ret:
        problems.append(f"return {got['ret']} want {want_ret}")
    if got["buffer"] != want_buffer:
        problems.append(f"buffer {got['buffer']!r} want {want_buffer!r}")
    if got["opens"] != want_opens:
        problems.append(f"opens {got['opens']} want {want_opens}")
    # a write to the buffer is a prefix of the module string or of one of the
    # paths handed to the open, so past the longest of those the poison must stand,
    # apart from the one byte the function zeroes at [ESI + 0x103]
    start = max([len(module_written(case, LIST_SIZE))] + [len(o[0]) for o in got["opens"]]) + 1
    quiet = bytearray(bytes([POISON]) * (BUF_SIZE - start))
    if start <= LIST_SIZE - 1:
        quiet[LIST_SIZE - 1 - start] = 0
    if got["tail"][start:] != bytes(quiet):
        problems.append("bytes past the module string changed")
    return problems


FIXED = [
    ("the path opens under the module folder",
     dict(path="d2data.mpq", open_ok=("C:\\D2\\d2data.mpq",))),
    ("the path opens under a drive root",
     dict(path="\\Patch_D2.mpq", open_ok=("C:\\Patch_D2.mpq",))),
    ("two leading separators",
     dict(path="\\\\Patch_D2.mpq", open_ok=("C:\\Patch_D2.mpq",))),
    ("the first drive is not fixed",
     dict(path="\\Patch_D2.mpq", drives=["A:\\"], types={"A:\\": 2},
          open_ok=("A:\\Patch_D2.mpq",))),
    ("the fixed drive has no volume information",
     dict(path="\\Patch_D2.mpq", volumes={"C:\\": False}, open_ok=("D:\\Patch_D2.mpq",))),
    ("the second fixed drive takes it",
     dict(path="\\Patch_D2.mpq", volumes={"C:\\": False}, open_ok=("D:\\Patch_D2.mpq",))),
    ("no drive takes it", dict(path="\\Patch_D2.mpq", drives=["C:\\", "D:\\", "E:\\"])),
    ("an empty drive list", dict(drives=[])),
    ("a drive list past the buffer",
     dict(drives=[f"Root{i:02d}:\\" for i in range(40)])),
    ("a drive list exactly the size of the buffer",
     dict(path="\\Patch_D2.mpq", drives=[f"R{i:02d}\\" for i in range(52)],
          types={f"R{i:02d}\\": DRIVE_FIXED for i in range(52)},
          open_ok=("R00\\Patch_D2.mpq",))),
    ("the path is empty", dict(path="", open_ok=("C:\\D2\\",))),
    ("the path is only separators", dict(path="\\\\")),
    ("the module path holds no separator", dict(module="Game.exe", open_ok=("d2data.mpq",))),
    ("the module path is empty", dict(module="", open_ok=("\\d2data.mpq",))),
    ("the module path is clamped to the buffer", dict(module="Z:" + "\\dir" * 60)),
    ("the selector and the out pointer reach the open",
     dict(selector=7, out=0xBEEF, open_ok=("C:\\D2\\d2data.mpq",))),
    ("an empty root says fixed",
     dict(types={"": DRIVE_FIXED}, path="\\Patch_D2.mpq", open_ok=("Patch_D2.mpq",))),
    ("the drives come back in another order",
     dict(path="\\Patch_D2.mpq", drives=["E:\\", "C:\\"], volumes={"C:\\": False},
          open_ok=("D:\\Patch_D2.mpq",))),
]

MUTATIONS = (
    "drive_type_ignored",
    "volume_ignored",
    "drive_walk_first_only",
    "token_order_reversed",
    "empty_token_walked",
    "leading_sep_kept",
    "leading_sep_once",
    "limit_ge",
    "open_always_ok",
    "buffer_keeps_root",
    "root_copy_skipped",
    "module_dir_kept",
    "separator_dropped",
    "selector_dropped",
    "out_dropped",
    "flags_three",
)


def draw_cases(rng, count):
    """Random cases over the same shapes."""
    out = []
    for _ in range(count):
        case = blank_case()
        roots = [f"{chr(ord('C') + i)}:\\" for i in range(rng.randrange(0, 5))]
        case["drives"] = roots
        case["types"] = {r: rng.choice([DRIVE_FIXED, DRIVE_NOROOT, 2, 3]) for r in roots}
        case["volumes"] = {r: rng.random() < 0.6 for r in roots}
        case["module"] = rng.choice(["C:\\D2\\Game.exe", "Game.exe", "", "D:\\a\\b\\Game.exe"])
        case["path"] = rng.choice(["d2data.mpq", "\\Patch_D2.mpq", "sub\\unit\\druid.dc6",
                                   "", "\\\\x.mpq", "C:\\D2\\d2exp.mpq"])
        case["selector"] = rng.randrange(0, 8)
        case["out"] = rng.randrange(1 << 20)
        prefix = rng.choice(["", "C:\\D2\\", "C:\\", "D:\\", "E:\\"])
        target = prefix + case["path"].lstrip("\\")
        case["open_ok"] = (target,) if rng.random() < 0.6 else ()
        out.append(case)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--count", type=int, default=60)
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

    cases = [dict(blank_case(), **case) for _label, case in FIXED] \
        + draw_cases(random.Random(args.seed), max(0, args.count - len(FIXED)))
    failures = 0
    for number, case in enumerate(cases):
        problems = check(exe, case, None)
        if problems:
            failures += 1
            print(f"case {number} path={case['path']!r}: " + "; ".join(problems))
    if failures:
        raise SystemExit(f"FAIL: {failures} of {len(cases)} cases")
    print(f"ok: {len(cases)} cases of FUN_00517128 (archive_open_drive_retry)")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = False
            for number, case in enumerate(cases):
                problems = check(exe, case, mutation)
                if problems:
                    print(f"caught {mutation}: case {number} path={case['path']!r}: {problems[0]}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")


if __name__ == "__main__":
    main()