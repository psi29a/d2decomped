# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041ba60 (sfile_open_plain) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sfile_open_plain.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0041ba60

`FUN_0041ba60` (`0x41ba60..0x41bc9c`, 572 bytes) opens a plain file as an
archive record. Four stack arguments: the ANSI name (ESI), a record field
(arg2), the flag word (arg3) and an output pointer (arg4, kept at
[EBP-0x10c] and zeroed at the entry when given). A null output pointer, a
null name or an empty name sets error 0x57 (`FUN_0041c340`, Storm's
set-last-error) and answers 0.

Else the Storm critical section at `0x779068` is taken, `FUN_00415b90` runs
(the initialized flag at `0x779048` makes it return at once), and the name
goes into the 0x104-byte frame buffer through `FUN_004135d0` (bounded copy:
the string up to count-1 characters plus a NUL, nothing past that).
`FUN_00415940` asks `GetFileAttributesA` about the buffer: bit 4 clear (an
existing file, not a directory) answers 1 and the path stays as given.
Otherwise a leading backslash, a ":\\ " pair or a "\\\\" pair in the name
keeps it as given; a name with neither goes through `FUN_00415a80`
(sfile_resolve_path: ECX the name, EDI the buffer, strip flag 0).
`FUN_00415960` then inspects the buffer; its answer EBX feeds the record
and the gate below.

Flag bit 0 set with EBX 0 raises error 0xf and leaves. Else `CreateFileA`
opens the buffer for read (GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING):
a -1 handle leaves with 0. Two `FUN_00413020` (storm_mem_alloc) blocks
follow: a 0x25c-byte AUARCHIVEREC (".?AUARCHIVEREC@SFile@Storm@@", line -2,
flags 8) whose first 8 bytes are zeroed, the buffer copied into +8, the
handle at +0x10c, EBX nonzero giving +0x110 = 3 else (arg3>>1)&1,
(arg3>>2)&1 at +0x114, arg2 at +0x118, 1 at +0x148; a 0x20-byte block
(".\\SOURCE\\SFILE.CPP", line 0x1052) lands at +0x138, 0 at +0x130 and
+0x258, and `GetFileSize` fills +0x134. `FUN_0041b6b0` finishes the record
(thiscall, EDX the flags, EBX and arg4 on the stack, RET 8) and its answer
is the return value. The section is left on the way out; the cookie at
`0x749de0` guards the exits.

## The oracle

The imports EnterCriticalSection, LeaveCriticalSection, CreateFileA,
GetFileSize, GetFileAttributesA and SetLastError get slot handlers that log
and answer per case; `FUN_00415960`, `FUN_0041b6b0`, `FUN_00415a80` and
`FUN_00413020` are hooked the same way. The copy (`FUN_004135d0`), the
attribute probe (`FUN_00415940`), the strstr pair (`FUN_00686900`, a
two-character needle both times) and the cookie check (`0x681a48`) run as
stock. The rig seeds the initialized flag, the error global and the name
buffer, calls the entry, and reads back the answer, the output pointer,
the ordered call log, both record blocks, the name bytes and the error
global. `--mutation-check` plants one defect at a time in the model: the
guards, the probe answer, the three keep-the-path checks, the resolve skip,
the bit-0 gate, the record stores, the allocation log, the finish
arguments, the critical-section leave, the copy padding and the answer.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI

FUNC = 0x41BA60
NAME = "sfile_open_plain"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CALL_LIMIT = 20000

STORM_FLAG = 0x779048              # the initialized flag FUN_00415b90 tests
ERR_GLOBAL = 0x7790F4              # the last error FUN_0041c340 stores
ERR_GLOBAL_SEED = 0x5A5A5A5A
ARG4_FILL = 0x13579B11             # what the output pointer starts as
IAT_ENTER = 0x6CC218
IAT_LEAVE = 0x6CC214
IAT_CREATE = 0x6CC19C
IAT_SIZE = 0x6CC2F0
IAT_ATTRS = 0x6CC1B0
IAT_LASTERR = 0x6CC2E4
IATS = ((IAT_ENTER, "EnterCriticalSection"), (IAT_LEAVE, "LeaveCriticalSection"),
        (IAT_CREATE, "CreateFileA"), (IAT_SIZE, "GetFileSize"),
        (IAT_ATTRS, "GetFileAttributesA"), (IAT_LASTERR, "SetLastError"))
HOOK_PROBE2 = 0x415960             # inspects the buffer, its answer is EBX
HOOK_RESOLVE = 0x415A80            # sfile_resolve_path
HOOK_ALLOC = 0x413020              # storm_mem_alloc
HOOK_FINISH = 0x41B6B0             # finishes the record, its answer is the return
REC1_SIZE = 0x25C                  # the AUARCHIVEREC block
REC2_SIZE = 0x20                   # the source-line block
REC1_FILE = ".?AUARCHIVEREC@SFile@Storm@@"
REC2_FILE = ".\\SOURCE\\SFILE.CPP"
PATH_SIZE = 0x104                  # the frame buffer and the path field
DRIVE_NEEDLE = b":\\"              # 0x6cf09c
UNC_NEEDLE = b"\\\\"               # 0x6cf098, two backslashes
INVALID = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def string_part(data):
    """The bytes up to the first NUL."""
    return data.split(b"\0")[0]


def copy_str(s, count=PATH_SIZE):
    """What FUN_004135d0 leaves as the string: up to count-1 characters."""
    return s[:min(len(s), count - 1)]


def txt(data):
    """The log words: the run reads them back as latin-1 text."""
    return data.decode("latin-1")


def bounded_copy(s, count=PATH_SIZE):
    """The bytes FUN_004135d0 writes: the string up to count-1 characters
    plus a NUL, and nothing past that."""
    return copy_str(s, count) + b"\0"


class Rig:
    """One emulator; the hooks answer from the case being run, so nothing
    carries over between cases."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        self.current = None
        self.log = []
        self.blocks = []
        m = self.machine
        for iat, want in IATS:
            got = m.slots[m.r32(iat)][0]
            if got != want:
                raise SystemExit(f"IAT 0x{iat:x} holds {got}, expected {want}")
        m.slots[m.r32(IAT_ENTER)] = ("EnterCriticalSection", self._enter)
        m.slots[m.r32(IAT_LEAVE)] = ("LeaveCriticalSection", self._leave)
        m.slots[m.r32(IAT_CREATE)] = ("CreateFileA", self._open)
        m.slots[m.r32(IAT_SIZE)] = ("GetFileSize", self._size)
        m.slots[m.r32(IAT_ATTRS)] = ("GetFileAttributesA", self._attrs)
        m.slots[m.r32(IAT_LASTERR)] = ("SetLastError", self._lasterr)
        m.hook(HOOK_PROBE2, self._probe2, 1)
        m.hook(HOOK_RESOLVE, self._resolve, 1)
        m.hook(HOOK_ALLOC, self._alloc, 4)
        m.hook(HOOK_FINISH, self._finish, 2)

    def _enter(self, e):
        self.log.append(("enter",))
        return (0, 1)

    def _leave(self, e):
        self.log.append(("leave",))
        return (0, 1)

    def _attrs(self, e):
        self.log.append(("attrs", e.cstr(e.arg(0))))
        return (self.current["desc"]["attrs"], 1)

    def _lasterr(self, e):
        self.log.append(("lasterr", e.arg(0)))
        return (0, 1)

    def _open(self, e):
        self.log.append(("open", e.cstr(e.arg(0)), e.arg(1), e.arg(2), e.arg(3),
                         e.arg(4), e.arg(5), e.arg(6)))
        return (self.current["desc"]["handle"], 7)

    def _size(self, e):
        self.log.append(("filesize", e.arg(0), e.arg(1)))
        return (self.current["desc"]["fsize"], 2)

    def _probe2(self, e):
        self.log.append(("probe2", e.cstr(e.arg(0))))
        return self.current["desc"]["ebx"]

    def _resolve(self, e):
        desc = self.current["desc"]
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edi = e.mu.reg_read(UC_X86_REG_EDI)
        self.log.append(("resolve", e.cstr(ecx), e.arg(0)))
        e.mu.mem_write(edi, bounded_copy(desc["resolved"]))
        return 0

    def _alloc(self, e):
        size = e.arg(0)
        self.log.append(("alloc", size, e.cstr(e.arg(1)), e.arg(2), e.arg(3)))
        block = e.alloc(size, zero=False)
        e.mu.mem_write(block, pattern(size, self.current["seed"]))
        self.blocks.append(block)
        return block

    def _finish(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        self.log.append(("finish", ecx, edx, e.arg(0), e.arg(1)))
        return self.current["desc"]["retval"]

    def run(self, case):
        m = self.machine
        self.current = case
        self.log = []
        self.blocks = []
        desc = case["desc"]
        m.w32(STORM_FLAG, 1)
        m.w32(ERR_GLOBAL, ERR_GLOBAL_SEED)
        namep = m.put(desc["name"] + b"\0")
        if desc["arg4_null"]:
            arg4p = 0
        else:
            arg4p = m.alloc(4)
            m.w32(arg4p, ARG4_FILL)
        case["_arg4p"] = arg4p
        retval = m.call(FUNC, namep, desc["arg2"], desc["arg3"], arg4p, limit=CALL_LIMIT)
        case["_rec1"] = self.blocks[0] if self.blocks else None
        case["_rec2"] = self.blocks[1] if len(self.blocks) > 1 else None
        return {"retval": retval,
                "arg4": m.r32(arg4p) if arg4p else None,
                "log": tuple(self.log),
                "rec1": m.read(self.blocks[0], REC1_SIZE) if self.blocks else None,
                "rec2": m.read(self.blocks[1], REC2_SIZE) if len(self.blocks) > 1 else None,
                "name": m.read(namep, len(desc["name"]) + 1),
                "errglobal": m.r32(ERR_GLOBAL)}


def model(case, mutation=None):
    """What the function should do, from the case description; independent of
    the run."""
    desc = case["desc"]
    seed = case["seed"]
    s = string_part(desc["name"])
    arg2, arg3 = desc["arg2"], desc["arg3"]
    arg4_null = desc["arg4_null"]
    attrs, ebx = desc["attrs"], desc["ebx"]
    handle, fsize = desc["handle"], desc["fsize"]
    retval, resolved = desc["retval"], desc["resolved"]
    log = []

    probe = 0 if (attrs >> 4) & 1 else 1
    if mutation == "probe_ignored":
        probe = 0
    elif mutation == "probe_inverted":
        probe = 1 - probe

    arg4_out = ARG4_FILL if mutation == "arg4_not_zeroed" else 0
    guard = (not arg4_null) and len(s) > 0
    if mutation == "guard_arg4_ignored":
        guard = len(s) > 0
    elif mutation == "guard_empty_allowed":
        guard = not arg4_null
    if not guard:
        return {"retval": 0, "arg4": None if arg4_null else arg4_out,
                "log": (("lasterr", 0x57),), "rec1": None, "rec2": None,
                "name": desc["name"] + b"\0", "errglobal": 0x57}

    buf = copy_str(s)
    log.append(("enter",))
    log.append(("attrs", txt(buf)))
    if probe == 0:
        leading = mutation != "leading_skip_ignored" and s[:1] == b"\\"
        drive = mutation != "drive_skip_ignored" and DRIVE_NEEDLE in s
        unc = mutation != "unc_skip_ignored" and UNC_NEEDLE in s
        if not (leading or drive or unc):
            if mutation == "resolve_skipped":
                pass
            else:
                log.append(("resolve", txt(s), 0))
                buf = copy_str(resolved)
    log.append(("probe2", txt(buf)))
    if (arg3 & 1) and ebx == 0 and mutation != "bit0_gate_ignored":
        log.append(("lasterr", 0xF))
        log.append(("leave",))
        return {"retval": 0, "arg4": arg4_out, "log": tuple(log), "rec1": None,
                "rec2": None, "name": desc["name"] + b"\0", "errglobal": 0xF}
    log.append(("open", txt(buf), 0x80000000, 1, 0, 3, 0, 0))
    if handle == INVALID:
        log.append(("leave",))
        return {"retval": 0, "arg4": arg4_out, "log": tuple(log), "rec1": None,
                "rec2": None, "name": desc["name"] + b"\0", "errglobal": ERR_GLOBAL_SEED}

    log.append(("alloc", REC1_SIZE, REC1_FILE, INVALID - 1, 8))
    rec1 = bytearray(pattern(REC1_SIZE, seed))
    rec1[0:8] = b"\0" * 8
    if mutation == "copy_pads":
        rec1[8:8 + PATH_SIZE] = buf + b"\0" * (PATH_SIZE - len(buf))
    else:
        rec1[8:8 + len(buf) + 1] = buf + b"\0"
    if mutation != "handle_not_stored":
        struct.pack_into("<I", rec1, 0x10C, handle)
    flag1 = 3 if ebx else (arg3 >> 1) & 1
    if mutation == "ebx_zero_gives_zero":
        flag1 = 0
    elif mutation == "flag1_from_flag2":
        flag1 = (arg3 >> 2) & 1
    struct.pack_into("<I", rec1, 0x110, flag1)
    flag2 = (arg3 >> 2) & 1
    if mutation == "flag2_from_flag1":
        flag2 = (arg3 >> 1) & 1
    struct.pack_into("<I", rec1, 0x114, flag2)
    if mutation != "arg2_not_stored":
        struct.pack_into("<I", rec1, 0x118, arg2)
    struct.pack_into("<I", rec1, 0x130, 0)
    struct.pack_into("<I", rec1, 0x148, 1)
    log.append(("alloc", REC2_SIZE, REC2_FILE, 0x1051 if mutation == "alloc2_line_wrong" else 0x1052, 0))
    if mutation != "filesize_not_stored":
        struct.pack_into("<I", rec1, 0x134, fsize)
    # the run's block addresses; a mutant past a gate the run stopped at has
    # no blocks, and 0 stands in (the comparison flags the difference anyway)
    rec1_addr = case["_rec1"] or 0
    rec2_addr = case["_rec2"] or 0
    if mutation != "rec2_not_stored":
        struct.pack_into("<I", rec1, 0x138, rec2_addr)
    struct.pack_into("<I", rec1, 0x258, 0)
    log.append(("filesize", handle, 0))
    log.append(("finish", rec1_addr, arg3,
                arg2 if mutation == "finish_ebx_wrong" else ebx, case["_arg4p"]))
    if mutation != "leave_missing":
        log.append(("leave",))
    return {"retval": 0 if mutation == "retval_zero" else retval,
            "arg4": arg4_out, "log": tuple(log), "rec1": bytes(rec1),
            "rec2": pattern(REC2_SIZE, seed), "name": desc["name"] + b"\0",
            "errglobal": ERR_GLOBAL_SEED}


def base(**over):
    desc = {"name": b"rel.mpq", "arg2": 0x55, "arg3": 0, "arg4_null": False,
            "attrs": INVALID, "ebx": 7, "handle": 0x01230040, "fsize": 0x1234,
            "retval": 1, "resolved": b"C:\\RES\\rel.mpq"}
    desc.update(over)
    return {"desc": desc, "seed": 0}


def fixed_cases():
    """The fixtures. Defaults: an absent file (attributes -1), a relative
    name (the resolve path), EBX 7, flag 0, a valid handle and answer 1."""
    cases = [
        base(),                                              # 1 the resolve path, EBX 7
        base(name=b""),                                      # 2 the empty name: 0x57
        base(arg4_null=True),                                # 3 the null output: 0x57
        base(name=b"C:\\dir\\file.mpq"),                     # 4 the drive pair keeps the path
        base(name=b"\\f.mpq"),                               # 5 the leading backslash keeps it
        base(name=b"a\\\\b\\f.mpq"),                         # 6 the UNC pair keeps it
        base(attrs=0x80),                                    # 7 an existing file keeps the path
        base(ebx=0, arg3=1),                                 # 8 bit 0 with EBX 0: 0xf
        base(ebx=0, arg3=2),                                 # 9 bit 1 gives +0x110 = 1
        base(ebx=0, arg3=0),                                 # 10 no bits: +0x110 = 0
        base(ebx=0, arg3=4),                                 # 11 bit 2 gives +0x114 = 1
        base(ebx=0, arg3=3),                                 # 12 bits 1 and 2
        base(handle=INVALID),                                # 13 the open fails: 0
        base(ebx=9, arg3=1),                                 # 14 bit 0 with EBX 9 passes
        base(name=b"L" * 0x120),                             # 15 the long name truncates
        base(name=b"ab\0cd"),                                # 16 the embedded NUL ends the string
        base(name=b"X" * 0x103),                             # 17 the buffer-filling name
        base(ebx=3, arg3=5),                                 # 18 bits 0 and 2 with EBX 3
        base(attrs=0x10),                                    # 19 a directory attribute probes 0
    ]
    for i, case in enumerate(cases):
        case["seed"] = 100 + i
    return cases


def random_case(rng):
    """A random name (relative, absolute, UNC, drive, long, with an embedded
    NUL or empty), random attributes, EBX, handle, flags and answer."""
    kind = rng.randrange(8)
    if kind == 0:
        name = b""
    elif kind == 1:
        name = bytes(rng.randrange(0x20, 0x7F) for _ in range(rng.randrange(1, 12)))
    elif kind == 2:
        name = b"C:\\" + bytes(rng.randrange(0x61, 0x7B) for _ in range(rng.randrange(1, 8)))
    elif kind == 3:
        name = b"\\\\srv\\f.mpq"
    elif kind == 4:
        name = b"x" * rng.randrange(0x100, 0x130)
    elif kind == 5:
        name = b"ab\0cd"
    elif kind == 6:
        name = b"d\\f.mpq"
    else:
        name = bytes(rng.randrange(0x20, 0x7F) for _ in range(rng.randrange(1, 6)))
    return {"desc": {"name": name, "arg2": rng.randrange(1 << 16),
                     "arg3": rng.randrange(0x100), "arg4_null": rng.randrange(16) == 0,
                     "attrs": rng.choice([INVALID, 0x80, 0x10, 0x20, rng.randrange(0x100)]),
                     "ebx": rng.choice([0, 0, rng.randrange(1, 9)]),
                     "handle": INVALID if rng.randrange(6) == 0 else 0x01000000 + rng.randrange(0x10000),
                     "fsize": rng.randrange(1 << 20), "retval": rng.choice([0, 1, 2]),
                     "resolved": b"C:\\RES\\" + bytes(rng.randrange(0x41, 0x5B)
                                                      for _ in range(rng.randrange(1, 9)))},
            "seed": rng.randrange(1 << 20)}


OBSERVABLES = ("retval", "arg4", "log", "rec1", "rec2", "name", "errglobal")

MUTATIONS = ("guard_arg4_ignored", "guard_empty_allowed", "arg4_not_zeroed",
             "probe_ignored", "probe_inverted", "leading_skip_ignored",
             "drive_skip_ignored", "unc_skip_ignored", "resolve_skipped",
             "bit0_gate_ignored", "flag1_from_flag2", "ebx_zero_gives_zero",
             "flag2_from_flag1", "handle_not_stored", "arg2_not_stored",
             "filesize_not_stored", "rec2_not_stored", "finish_ebx_wrong",
             "alloc2_line_wrong", "leave_missing", "copy_pads", "retval_zero")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (bytes, tuple)) and isinstance(want, (bytes, tuple)):
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                if isinstance(left, (bytes, bytearray)) or isinstance(right, (bytes, bytearray)):
                    for j in range(min(len(left or b""), len(right or b""))):
                        if left[j] != right[j]:
                            return (f"first difference at +0x{j:x}: got=0x{left[j]:02x} "
                                    f"want=0x{right[j]:02x}")
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(exe)
    rng = random.Random(seed)
    fixed = fixed_cases()
    cases = list(fixed)
    cases.extend(random_case(rng) for _ in range(max(0, count - len(fixed))))
    return check_cases(rig, cases, mutation)


def check_cases(rig, cases, mutation):
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} desc={summarize(case['desc'])} "
                        f"{key}: {describe(key, got[key], want[key])}")
    return None


def summarize(desc):
    return (f"name={desc['name'][:20]!r} attrs={desc['attrs']:#x} ebx={desc['ebx']} "
            f"arg3={desc['arg3']:#x} handle={desc['handle']:#x} "
            f"arg4_null={desc['arg4_null']}")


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
            print(f"mutant {mutation}: caught")
    print("mutation-check ok" if args.mutation_check else "done")


if __name__ == "__main__":
    main()