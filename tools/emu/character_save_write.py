# SPDX-License-Identifier: GPL-3.0-or-later
"""The new-character save writer `FUN_0043c6b0` under Unicorn, against game.exe.

Character creation finishes a new character with it (frontend-mainmenus.md:
the mode 0/2/3 tails of FUN_004365b0 call FUN_0043c540 then this); ECX the
character name string. save_path_resolve (FUN_00407050) fills a 0x400 buffer
with the save folder, the CRT formats "%s%s.d2s" (0x6d4230) through the
sprintf wrapper (0x6823fd), and the CreateFileA wrapper (FUN_00406960) opens
it with access 0x40000000 (GENERIC_WRITE), share word 2, flags 0x8000000: a
null handle returns 0 at once. Otherwise the save checksum (0x411130 over the
global block 0x77ac10, size 0x14f) is stored at 0x77ac1c, the whole block is
written through the write wrapper (FUN_004069d0) and closed (FUN_004069a0);
the function returns 1.

The oracle hooks the six callees with scripted per-case values, plants a
marker at 0x77ac1c, presets the directory and name strings and checks the
call trace with arguments, the returned EAX, the stored checksum word and
the size word the write wrapper fills. `--mutation-check` plants model
defects and requires each to be caught.

Run:
    cd tools/emu && .venv/bin/python character_save_write.py --exe /path/to/game.exe
    cd tools/emu && .venv/bin/python character_save_write.py --exe ... --mutation-check
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI)

import emu

# gaps-runs: 0043c6b0
FUNC = 0x43C6B0
NAME = "character_save_write"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
PATH_RESOLVE = 0x407050          # save_path_resolve: ECX buffer, EDX size
SPRINTF = 0x6823FD               # _sprintf via the CRT wrapper, cdecl
CREATE = 0x406960                # CreateFileA wrapper: ECX path, EDX access, five words
CHECKSUM = 0x411130              # save_checksum(base, size): stdcall, ret 8
WRITE = 0x4069D0                 # write wrapper: ECX handle, EDX buffer; count, &written, 0
CLOSE = 0x4069A0                 # close wrapper: ECX handle
FMT = b"%s%s.d2s"                # the format string at 0x6d4230
BLOCK = 0x77AC10                 # the global save block; +0xc holds its checksum
CK_MARK = 0xC0FFEE00             # the marker planted at 0x77ac1c before the run
SIZE = 0x14F                     # the block size both calls name
ACCESS = 0x40000000              # GENERIC_WRITE on every create
LIMIT = 200_000
PATH_ROOM = 0x1E0                # the name keeps dir+name+".d2s" inside the frame slot

EBX_KEEP = 0x5A5A5A5A
ESI_KEEP = 0xA5A5A5A5


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def u32(value):
    return value & M32


class Rig:
    """The emulated game with the file side hooked; everything runs scripted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.s = {}
        machine = self.machine
        machine.hook(PATH_RESOLVE, self.on_path_resolve, 0)
        machine.hook(SPRINTF, self.on_sprintf, 0)
        machine.hook(CREATE, self.on_create, 5)
        machine.hook(CHECKSUM, self.on_checksum, 2)
        machine.hook(WRITE, self.on_write, 3)
        machine.hook(CLOSE, self.on_close, 0)

    def on_path_resolve(self, machine):
        buf = u32(machine.mu.reg_read(UC_X86_REG_ECX))
        size = u32(machine.mu.reg_read(UC_X86_REG_EDX))
        directory = self.s.get("directory", b"C:\\Save\\")
        machine.mu.mem_write(buf, directory + b"\0" * (size - len(directory)))
        self.s["a_path"] = buf
        self.s["events"].append(("path_resolve", buf, size))
        return 0

    def on_sprintf(self, machine):
        dst = u32(machine.arg(0))
        fmt = machine.cstr(u32(machine.arg(1))).encode("latin-1")
        first = machine.cstr(u32(machine.arg(2))).encode("latin-1")
        second = machine.cstr(u32(machine.arg(3))).encode("latin-1")
        self.s["events"].append(("sprintf", dst, fmt, first, second))
        formatted = first + second + b".d2s"
        machine.mu.mem_write(dst, formatted + b"\0")
        return len(formatted)

    def on_create(self, machine):
        path = machine.cstr(u32(machine.mu.reg_read(UC_X86_REG_ECX))).encode("latin-1")
        access = u32(machine.mu.reg_read(UC_X86_REG_EDX))
        words = tuple(u32(machine.arg(index)) for index in range(5))
        self.s["events"].append(("open", path, access, *words))
        return u32(self.s.get("handle", 0x5A5A))

    def on_checksum(self, machine):
        self.s["events"].append(("checksum", u32(machine.arg(0)), u32(machine.arg(1))))
        return u32(self.s.get("ck", 0x1234ABCD))

    def on_write(self, machine):
        handle = u32(machine.mu.reg_read(UC_X86_REG_ECX))
        buffer = u32(machine.mu.reg_read(UC_X86_REG_EDX))
        count = u32(machine.arg(0))
        out_cell = u32(machine.arg(1))
        self.s["events"].append(("write", handle, buffer, count, u32(machine.arg(2))))
        written = u32(self.s.get("written", SIZE))
        machine.mu.mem_write(out_cell, (written & M32).to_bytes(4, "little"))
        self.s["out_cell"] = out_cell
        return 1

    def on_close(self, machine):
        handle = u32(machine.mu.reg_read(UC_X86_REG_ECX))
        self.s["events"].append(("close", handle))
        return 0

    def run(self, case):
        """Place the name and seed the globals, call the writer, collect events."""
        machine = self.machine
        directory = case.get("directory", b"C:\\Save\\")
        name = case.get("name", b"Hero")
        name_block = machine.alloc(len(name) + 8, zero=True)
        machine.mu.mem_write(name_block, name + b"\0")
        machine.w32(BLOCK + 0xC, CK_MARK)

        self.s = {"events": [], "directory": directory,
                  "handle": u32(case.get("handle", 0x5A5A)),
                  "ck": u32(case.get("ck", 0x1234ABCD)),
                  "written": u32(case.get("written", SIZE))}

        result = machine.call(FUNC, ecx=name_block, limit=LIMIT,
                              regs={"ebx": EBX_KEEP, "esi": ESI_KEEP})
        require(u32(result) in (0, 1), f"EAX {u32(result):#x}, want a handle-fail 0 or 1")
        out_cell = self.s.get("out_cell")
        got = {"result": u32(result), "events": [tuple(entry) for entry in self.s["events"]],
               "ctx": {key: self.s[key] for key in ("a_path",)},
               "stored": machine.r32(BLOCK + 0xC),
               "out_word": machine.r32(out_cell) if out_cell else None,
               "esi_left": u32(machine.mu.reg_read(UC_X86_REG_ESI)),
               "ebx_left": u32(machine.mu.reg_read(UC_X86_REG_EBX))}
        return got


def parse(case, mutation):
    """The model: which calls run and what comes back."""
    mutation = mutation or ""
    events = []
    directory = case.get("directory", b"C:\\Save\\")
    name = case.get("name", b"Hero")
    handle = u32(case.get("handle", 0x5A5A))
    ck = u32(case.get("ck", 0x1234ABCD))
    written = u32(case.get("written", SIZE))
    suffix = b"" if mutation == "suffix_dropped" else b".d2s"
    path = directory + name + suffix

    events.append(("path_resolve", None, 0x400))          # the buffer address arrives via ctx
    first, second = (name, directory) if mutation == "sprintf_args_swapped" \
        else (directory, name)
    events.append(("sprintf", None, FMT, first, second))

    access = 0xC000_0000 if mutation == "access_word_wrong" else ACCESS
    open_row = ("open", path, access, 0, 0, 2, 0x8000000, 0)
    size = 0x14E if mutation == "checksum_size_short" else SIZE
    checksum_row = ("checksum", BLOCK, size)

    def tail():
        count = 0 if mutation == "write_count_zero" else SIZE
        rows = [checksum_row, ("write", handle, BLOCK, count, 0)]
        if not mutation == "close_skipped":
            rows.append(("close", handle))
        return rows

    if mutation == "checksum_order_swapped":
        events += [checksum_row, open_row]
    else:
        events.append(open_row)

    failed = handle == 0 and mutation != "open_failure_ignored"
    if not failed:
        events += tail()
    stored = CK_MARK if (failed or mutation == "checksum_store_dropped") else ck
    return {"result": 0 if failed or mutation == "success_zero" else 1,
            "events": events, "stored": stored,
            "out_word": None if failed else written}


def compare(got, want_model):
    """The first difference between the run and the model, or None."""
    if got["result"] != u32(want_model["result"]):
        return f"result: got={got['result']:#x} want={u32(want_model['result']):#x}"
    want_events = []
    for entry in want_model["events"]:
        row = list(entry)
        if row[0] == "path_resolve":
            row[1] = got["ctx"]["a_path"]
        elif row[0] == "sprintf":
            row[1] = got["ctx"]["a_path"] + 0x400        # the frame's second slot, by construction
        want_events.append(tuple(row))
    if got["events"] != want_events:
        return f"events:\n  got ={got['events']}\n  want={want_events}"[:500]
    if got["stored"] != u32(want_model["stored"]):
        return f"the word at {BLOCK:#x}+0xc is {got['stored']:#x}, want {u32(want_model['stored']):#x}"
    if got["out_word"] != (None if want_model["out_word"] is None else u32(want_model["out_word"])):
        return f"the size word is {got['out_word']!r}, want {want_model['out_word']!r}"
    if got["esi_left"] != ESI_KEEP:
        return f"the call left ESI at {got['esi_left']:#x}, want {ESI_KEEP:#x}"
    if got["ebx_left"] != EBX_KEEP:
        return f"the call left EBX at {got['ebx_left']:#x}, want {EBX_KEEP:#x}"
    return None


def fixed_cases():
    """One deterministic case per gate and string edge."""
    long_name = b"W" * 0xC8
    return [
        {"name": b"Hero"},                                             # 0: the plain success path
        {"name": b"Warlord", "handle": 0},                             # 1: create fails, EAX 0
        {"name": b"", "directory": b".\\",                             # 2: an empty name on a bare folder
         "ck": 0},
        {"name": long_name,                                            # 3: the name at its path limit
         "handle": 0x5A5A, "written": 0},
        {"directory": b"D:\\Saves\\Hero\\", "name": b"Nazgul",         # 4: another folder, another checksum
         "ck": 0xDEADBEEF},
        {"name": b"H\xe9ro\xff"},                                      # 5: name bytes above ASCII
        {"name": b"Zero", "ck": 0, "written": 0},                      # 6: zero checksum and size word
        {"directory": b"", "name": b"Solo.d2s", "handle": 0x11},       # 7: a name that already ends in .d2s
    ]


def random_case(rng):
    """Randomised folders, names, handles and checksum words."""
    directory = rng.choice([b"C:\\Save\\", b"D:\\Saves\\Hero\\", b".\\", b"",
                            bytes(rng.randrange(1, 256) for _ in range(rng.randrange(0, 8)))])
    room = PATH_ROOM - len(directory) - 4
    long_name = rng.random() < 0.15 and room > 8
    name = (bytes(rng.randrange(1, 256) for _ in range(room if long_name else rng.randrange(0, 24))))
    return {"directory": directory, "name": name,
            "handle": rng.choice([0, 0, rng.randrange(1, 0x200)]),
            "ck": rng.choice([0, rng.randrange(1 << 32)]),
            "written": rng.choice([SIZE, rng.randrange(SIZE + 1)])}


MUTATIONS = [
    "open_failure_ignored",     # a null handle is treated as a created file
    "checksum_order_swapped",   # the checksum runs before the open
    "checksum_size_short",      # the block's size word loses one byte
    "checksum_store_dropped",   # 0x77ac1c keeps its marker on success
    "write_count_zero",         # nothing of the block is written
    "close_skipped",            # the handle stays open
    "sprintf_args_swapped",     # the name goes where the folder goes
    "suffix_dropped",           # the path loses ".d2s"
    "access_word_wrong",        # the create asks for read access
    "success_zero",             # a completed write still answers 0
]


def check(rig, seed, count, mutation=None):
    """The fixed cases and then the random ones; returns the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(count)]
    for index, case in enumerate(cases):
        got = rig.run(case)
        want_model = parse(case, mutation)
        difference = compare(got, want_model)
        if difference:
            return (f"case {index} name={case.get('name')!r} "
                    f"handle={case.get('handle', 0x5A5A):#x} {difference}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True)
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()

    exe = Path(options.exe).resolve()
    require(exe.name.lower() == "game.exe", "--exe must name game.exe")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    require(digest == SHA256, f"sha256 {digest} != {SHA256}")

    rig = Rig(exe)
    note = check(rig, options.seed, options.count)
    require(note is None, f"FAIL {note}")
    print(f"ok: {len(fixed_cases()) + options.count} cases for FUN_0043c6b0 ({NAME})")

    if options.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            note = check(rig, options.seed, options.count, mutation)
            require(note is not None, f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_0043c6b0.{mutation}: {note}")
            caught += 1
        print(f"ok: {caught} mutations caught for FUN_0043c6b0")


if __name__ == "__main__":
    main()