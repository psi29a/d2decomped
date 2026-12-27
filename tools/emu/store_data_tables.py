# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's .bin cache writer (FUN_006121f0, StoreDataTables).

Run: cd tools/emu && .venv/bin/python store_data_tables.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006121f0

FUN_006121f0 (stdcall, four stack words, `ret 0x10`, 131 bytes
0x6121f0..0x612272) writes a compiled table's .bin cache (table-loaders.md
"CompileTxt": the first dword of a .bin is the row count and the records
follow it):

    0061220b  PUSH [EBP+8] ... CALL [0x6cc468]   ; wsprintfA(buffer, "%s\\%s",
                                                   "DATA\\GLOBAL\\EXCEL", name)
    0061222f  CALL 0x68239A                      ; fopen(path, "wb")
    00612239  TEST ESI,ESI; JE                   ; a null FILE skips the writes
                                                  ; silently - no error at all
    00612246  CALL 0x684449                      ; fwrite(&arg4's slot, 4, 1, f)
                                                  ; Ghidra types arg4 undefined1
                                                  ; but the 4-byte size reads the
                                                  ; whole pushed dword: the row
                                                  ; count goes out little-endian
    00612253  CALL 0x684449                      ; fwrite(records, size, 1, f)
    00612259  CALL 0x681FDC                      ; fclose(f)
                                                  ; one `add esp` cleans each batch

The four arguments are (name, records pointer, byte size, row count).  The
CRT calls are caller-cleaned cdecl here (one add esp covers both), so every
hook is nstack 0.

txt_loaders.py registers this address but only hooks it as STORE in its
CompileTxt flow (its `store` logs and returns 0; the body never runs there),
so this dedicated oracle writes through hooked fopen/fwrite/fclose into an
event log instead: open(path, mode), write(chunk) per fwrite and close.
The wsprintf target behind [0x6cc468] is hooked like txt_loaders.py's slot
override, answering "DATA\\GLOBAL\\EXCEL\\<name>" for this format only.
No MPQs are read.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

FUNC = 0x6121F0
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FOLDER = "DATA\\GLOBAL\\EXCEL"
FORMAT = "%s\\%s"
MODE = "wb"
HANDLE = 0xF11EFACE               # the fake FILE* a successful open answers with
WSPRINTF_SLOT = 0x6CC468          # IAT slot; its stub is hooked like txt_loaders.py does
FOPEN, FWRITE, FCLOSE = 0x68239A, 0x684449, 0x681FDC
CALL_LIMIT = 100_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def fixed_cases():
    """Hand-picked inputs.  Each mutant below diverges on at least one of
    these: the endian and presence of the row-count dword, the write order,
    a zero row count, the silent null open and the path join."""
    return [
        {"name": "levels.bin", "records": b"\x22" * 12, "size": 12, "rows": 3, "open_null": False},
        {"name": "levels.bin", "records": b"\x22" * 12, "size": 12, "rows": 3, "open_null": True},
        {"name": "empty.bin", "records": b"", "size": 0, "rows": 0, "open_null": False},
        {"name": "long.bin", "records": bytes((i * 37) % 251 + 1 for i in range(0x100)),
         "size": 0x100, "rows": 1, "open_null": False},
        {"name": "words.bin", "records": b"\xaa\xbb\xcc", "size": 3, "rows": 0x12345678,
         "open_null": False},
        {"name": "sub\\inner.bin", "records": b"", "size": 0, "rows": 0xFFFFFFFF,
         "open_null": False},
    ]


NAME_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789_.-"


def random_case(rng):
    """A random name (occasionally with a backslash), records with NULs and
    high bytes, a size that may cut the records short, any row count and an
    open that fails about a time in five."""
    name = "".join(rng.choice(NAME_ALPHABET) for _ in range(rng.randrange(1, 25)))
    if rng.random() < 0.2:
        name = "dir\\" + name
    records = bytes(rng.getrandbits(8) for _ in range(rng.randrange(0, 0x41)))
    size = rng.randrange(0, len(records) + 1) if records else 0
    return {"name": name, "records": records, "size": size,
            "rows": rng.getrandbits(32), "open_null": rng.random() < 0.2}


def model(case, mutation=None):
    """The event log game.exe should produce: one open of the joined path,
    then - only when it succeeded - a write of the row-count dword and a
    write of exactly `size` record bytes, then the close.  Mutants bend one
    detail each."""
    separator = "" if mutation == "path_join_missing" else "\\"
    events = [("open", FOLDER + separator + case["name"], MODE)]
    if case["open_null"] and mutation != "null_open_still_writes":
        return {"events": events}
    rows = case["rows"] & 0xFFFFFFFF
    drop_header = mutation == "no_rows_header" or (
        mutation == "header_omitted_when_zero" and rows == 0)
    header = b""
    if not drop_header:
        header = struct.pack(">I" if mutation == "rows_big_endian" else "<I", rows)
    payload = case["records"][:case["size"]]
    chunks = [payload, header] if mutation == "records_before_header" else [header, payload]
    for chunk in chunks:
        events.append(("write", chunk))
    events.append(("close", HANDLE))
    return {"events": events}


MUTATIONS = ("rows_big_endian", "no_rows_header", "null_open_still_writes",
             "records_before_header", "header_omitted_when_zero", "path_join_missing")


def describe(got, want):
    """A short line naming the first difference."""
    for index in range(max(len(got), len(want))):
        left = got[index] if index < len(got) else None
        right = want[index] if index < len(want) else None
        if left != right:
            return f"first difference at event {index}: got={left!r} want={right!r}"
    return ""


class Rig:
    """One emulator; each case builds the name and records blocks, then calls
    FUN_006121f0.  fopen answers a fake handle (or null), fwrite appends its
    bytes to the log and wsprintf fills the path buffer for this one format."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        require(machine.cstr(0x6D4124) == FORMAT, "the format word moved")
        require(machine.cstr(0x6D8ED4) == FOLDER, "the folder word moved")
        require(machine.cstr(0x6D69E0) == MODE, "the mode word moved")
        self.events = []
        self.open_null = False

        def wsprintf(current):
            """wsprintfA(buffer, "%s\\%s", folder, name) for this call only."""
            require(current.cstr(current.arg(1)) == FORMAT, "an unexpected format")
            text = current.cstr(current.arg(2)) + "\\" + current.cstr(current.arg(3))
            current.mu.mem_write(current.arg(0), text.encode("latin-1") + b"\0")
            return len(text)

        machine.hook(machine.r32(WSPRINTF_SLOT), wsprintf, 0)

        def fopen(current):
            self.events.append(("open", current.cstr(current.arg(0)), current.cstr(current.arg(1))))
            return 0 if self.open_null else HANDLE

        def fwrite(current):
            chunk = bytes(current.mu.mem_read(current.arg(0), current.arg(1) * current.arg(2)))
            self.events.append(("write", chunk))
            return current.arg(2)

        def fclose(current):
            self.events.append(("close", current.arg(0)))
            return 0

        machine.hook(FOPEN, fopen, 0)
        machine.hook(FWRITE, fwrite, 0)
        machine.hook(FCLOSE, fclose, 0)

    def run(self, case):
        machine = self.machine
        name_block = machine.put(case["name"].encode("latin-1"))
        records_block = machine.put(case["records"])
        del self.events[:]
        self.open_null = case["open_null"]
        machine.call(FUNC, name_block, records_block, case["size"], case["rows"], limit=CALL_LIMIT)
        return {"events": list(self.events), "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        message = describe(got["events"], want["events"])
        if message:
            return f"case {number} FUN_{FUNC:08x} name={case['name']!r} rows={case['rows']}: {message}"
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} store_data_tables ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()