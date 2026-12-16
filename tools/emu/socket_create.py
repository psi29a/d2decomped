# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006bc6a0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python socket_create.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bc6a0

`socket_create` builds the socket object (0x6bc6a0..0x6bc77a, three stack
words, `RET 0xc`; the caller FUN_0044a070 builds the "clt->mcp" connection,
docs/design/battlenet.md):

    name = arg1, zero: the assert triad at line 0x242, exit(-1)
    strlen(name) >= 0x103: the triad at line 0x243
    block = FUN_0040b380(ECX 0x194, EDX file 0x6fc418, line 0x245, 0)
    block == 0: return 0, nothing initialized
    FUN_00681ef0(block, 0, 0x194)            ; memset, the caller cleans
    FUN_004135d0(block + 8, name, 0x104)     ; bounded string copy, ret 0xc
    arg3 zero:   FUN_004135d0(block + 0x128, 0x6cced8, 0x40)
    arg3 set:    FUN_004135d0(block + 0x128, arg3, 4)
    block + 0x10c = arg2
    FUN_006c1f60(block + 0x170)              ; critical_section_object_init
    block + 0x118 = 2, block + 0x11c = 0
    return block

`FUN_004135d0` is a bounded string copy: it writes at most n - 1 characters,
stops at an earlier source NUL, writes a NUL at the stop position and leaves
the bytes after it unchanged.

The allocator, the memset, the string copy, the critical-section init and the
assert triad are hooked. The hooks perform their memory effects (the init
writes a marker at +4 in place of the import call) and record their
arguments. The object block comes from the emu heap pre-filled with a
pattern that holds no zero byte, so a missed store shows up in the
0x194-byte region the oracle reads back, together with the call list, EAX
and the fatal code. `--mutation-check` plants one defect per run; each
mutant must be caught by a fixed case. Fixed fixtures cover the null name,
the length bound from both sides (0x103 fails, 0x102 passes), the empty
name, the default-block branch, a provided arg3, the failed allocation and
a one-character name.

Context: d2qs-queue.md documents the socket: the queue lives at +0x170 and
socket_destroy frees the socket with the same file word 0x6fc418; the init
at +0x170 is critical_section_object_init (names.tsv 006c1f60), and
bnet_conn_set_dispatch (names.tsv 006bc010) writes +0x168/+0x16c on the
built object.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6BC6A0                  # socket_create
ASSERT = 0x408090                # the caller-address assert (line on the stack)
REPORT = 0x408A60                # the internal-error report
FATAL = 0x681E09                 # exit(-1), does not return
ALLOC = 0x40B380                 # the debug allocator (size ECX, file EDX)
MEMSET = 0x681EF0                # cdecl: dst, val, n; the caller cleans
COPY = 0x4135D0                  # bounded string copy: dst, src, n; ret 0xc
CRITINIT = 0x6C1F60              # critical_section_object_init, fastcall ECX
EMPTY_STRING = 0x6CC837
ASSERT_RET = 0xCAFEBABE          # what the assert hook hands back
FILE_TAG = 0x6FC418              # the file word the allocator receives
DEFAULT_SRC = 0x6CCED8           # the default block the copy reads
OBJ_SIZE = 0x194
NAME_FIELD = 0x8
NAME_LEN = 0x104
NAME_MAX = 0x103                 # strlen bound: >= fails the gate
ARG2_FIELD = 0x10C
FLAG_FIELD = 0x118
ZERO_FIELD = 0x11C
DEF_FIELD = 0x128
SECTION_OFF = 0x170
CRIT_MARKER = 0x5E5E5E5E         # the init hook writes this at +4 of the sub object
SEED = 0x5A                      # the pattern seed of the fresh block
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000


def wrap(x):
    return x & M32


def pattern(size, seed=SEED):
    """A block with no zero byte in it, so a missed store shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class FatalStop(Exception):
    """Raised out of the exit hook: game.exe's exit does not return."""


class Rig:
    """One emulator; the case fills the argument buffers, the hooks record
    the calls and perform the memory effects."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.default_block = self.machine.read(DEFAULT_SRC, 0x40)
        self.calls = []
        self.fatal_code = None
        self.alloc_fails = False
        m = self.machine
        m.hook(ASSERT, self.on_assert, 0)
        m.hook(REPORT, self.on_report, 0)
        m.hook(FATAL, self.on_fatal, 1)
        m.hook(ALLOC, self.on_alloc, 2)
        m.hook(MEMSET, self.on_memset, 0)
        m.hook(COPY, self.on_copy, 3)
        m.hook(CRITINIT, self.on_critinit, 0)

    def on_assert(self, e):
        self.calls.append(("assert", e.arg(0)))
        return ASSERT_RET

    def on_report(self, e):
        self.calls.append(("report", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_fatal(self, e):
        code = e.arg(0)
        self.calls.append(("fatal", code))
        self.fatal_code = code
        raise FatalStop()

    def on_alloc(self, e):
        size = e.mu.reg_read(UC_X86_REG_ECX)
        file_word = e.mu.reg_read(UC_X86_REG_EDX)
        line, extra = e.arg(0), e.arg(1)
        self.calls.append(("alloc", size, file_word, line, extra))
        if self.alloc_fails:
            return 0
        block = e.alloc(size, zero=False)
        e.mu.mem_write(block, pattern(size))
        return block

    def on_memset(self, e):
        dst, val, n = e.arg(0), e.arg(1), e.arg(2)
        self.calls.append(("memset", dst, val, n))
        if n:
            e.mu.mem_write(dst, bytes([val & 0xFF]) * n)
        return 0

    def on_copy(self, e):
        dst, src, n = e.arg(0), e.arg(1), e.arg(2)
        self.calls.append(("copy", dst, src, n))
        if n:
            data = e.read(src, n - 1)
            stop = data.find(b"\x00")
            if stop >= 0:
                data = data[:stop]
            e.mu.mem_write(dst, data + b"\x00")
        return dst

    def on_critinit(self, e):
        obj = e.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("critinit", obj))
        for off in (0, 0x1C, 0x20):
            e.w32(obj + off, 0)
        e.w32(obj + 4, CRIT_MARKER)
        return 0

    def setup(self, spec):
        """(name, arg2, arg3, alloc_fails): the name bytes (None for a null
        name), the dword stored at +0x10c, the arg3 dword (None for a null
        arg3) and the flag that makes the allocator answer 0."""
        (name, arg2, arg3, alloc_fails) = spec
        m = self.machine
        self.calls = []
        self.fatal_code = None
        self.alloc_fails = alloc_fails
        name_buf = 0
        if name is not None:
            name_buf = m.alloc(NAME_LEN)
            m.mu.mem_write(name_buf, name + b"\x00" * (NAME_LEN - len(name)))
        arg3_buf = 0
        if arg3 is not None:
            arg3_buf = m.alloc(4)
            m.w32(arg3_buf, arg3)
        return {"name": name, "arg2": arg2, "arg3": arg3,
                "alloc_fails": alloc_fails, "name_buf": name_buf,
                "arg3_buf": arg3_buf, "block": 0,
                "default_block": self.default_block}

    def run(self, case):
        """The call; (eax, None) on the return path, (None, code) on the
        fatal path."""
        try:
            eax = self.machine.call(FUNC, case["name_buf"], case["arg2"],
                                    case["arg3_buf"], limit=CALL_LIMIT)
        except FatalStop:
            return None, self.fatal_code
        eip = self.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"did not return (EIP {eip:#x})")
        case["block"] = eax
        return eax, None

    def observe(self, case, eax, fatal):
        region = None
        if case["block"]:
            region = bytes(self.machine.read(case["block"], OBJ_SIZE))
        return {"calls": list(self.calls), "fatal": fatal, "eax": eax,
                "region": region}


def fixed_cases():
    """(name, arg2, arg3, alloc_fails): the null name, a plain build with the
    default block, the length bound on 0x103, the passing bound 0x102 with a
    provided arg3, the empty name, the failed allocation, a one-character
    name and a long name with the default block."""
    return [
        (None, 0x11223344, None, False),
        (b"clt-mcp", 0x11223344, None, False),
        (b"A" * NAME_MAX, 0, None, False),
        (b"B" * (NAME_MAX - 1), 0x55667788, 0xAABBCCDD, False),
        (b"", 0, 0, False),
        (b"sock", 0x99, 0x1234, True),
        (b"x", 0xFFFFFFFF, None, False),
        (b"q" * 0x101, 0x66778899, None, False),
    ]


def random_case(rng):
    """A random name (length around the bound), arg2, an arg3 half the time
    and a failed allocation one time in ten."""
    length = rng.randrange(0, 0x105)
    name = bytes(rng.choice(b"ACEFlowxyz") for _ in range(length))
    arg2 = rng.getrandbits(32)
    arg3 = None if rng.random() < 0.5 else rng.getrandbits(32)
    return (name, arg2, arg3, rng.random() < 0.1)


def bounded_copy(region, dst, src, n):
    """FUN_004135d0's rule: at most n-1 bytes up to a NUL, then a NUL."""
    if not n:
        return
    data = src[:n - 1]
    stop = data.find(b"\x00")
    if stop >= 0:
        data = data[:stop]
    region[dst:dst + len(data)] = data
    region[dst + len(data)] = 0


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    name = case["name"]

    def fatal(line, rep_line=None, rep_string=EMPTY_STRING):
        code = wrap(-1)
        rep = line if rep_line is None else rep_line
        return {"calls": [("assert", line),
                          ("report", rep_string, ASSERT_RET, rep),
                          ("fatal", code)],
                "eax": None, "fatal": code, "region": None}

    if name is None:
        return fatal(0x242, rep_line=0x243 if mutation == "name_gate_line_wrong"
                     else None,
                     rep_string=0 if mutation == "report_string_wrong"
                     else EMPTY_STRING)
    limit = 0x104 if mutation == "len_bound_wrong" else NAME_MAX
    if len(name) >= limit and mutation != "len_gate_dropped":
        return fatal(0x243)

    calls = []
    size = 0x190 if mutation == "alloc_size_wrong" else OBJ_SIZE
    line = 0x244 if mutation == "alloc_line_wrong" else 0x245
    calls.append(("alloc", size, FILE_TAG, line, 0))
    if case["alloc_fails"] or mutation == "alloc_fail_forced":
        return {"calls": calls, "eax": 0, "fatal": None, "region": None}
    block = case["block"]
    region = bytearray(pattern(OBJ_SIZE))

    memset_n = 0x190 if mutation == "memset_n_wrong" else OBJ_SIZE
    if mutation != "memset_dropped":
        calls.append(("memset", block, 0, memset_n))
        region[:memset_n] = bytes(memset_n)

    copy_n = 0x100 if mutation == "name_copy_n_wrong" else NAME_LEN
    if mutation != "name_copy_dropped":
        calls.append(("copy", block + NAME_FIELD, case["name_buf"], copy_n))
        bounded_copy(region, NAME_FIELD, name + b"\x00", copy_n)

    use_default = case["arg3"] is None
    if mutation == "branch_swapped":
        use_default = not use_default
    if use_default:
        default_n = 0x38 if mutation == "default_n_wrong" else 0x40
        calls.append(("copy", block + DEF_FIELD, DEFAULT_SRC, default_n))
        bounded_copy(region, DEF_FIELD, case["default_block"], default_n)
    elif case["arg3"] is None:
        # branch_swapped with a null arg3: the model reads nothing
        calls.append(("copy", block + DEF_FIELD, 0, 4))
    else:
        calls.append(("copy", block + DEF_FIELD, case["arg3_buf"], 4))
        bounded_copy(region, DEF_FIELD, case["arg3"].to_bytes(4, "little"), 4)

    off = 0x110 if mutation == "arg2_off_wrong" else ARG2_FIELD
    region[off:off + 4] = (case["arg2"] & M32).to_bytes(4, "little")
    flag = 1 if mutation == "flag_wrong" else 2
    region[FLAG_FIELD:FLAG_FIELD + 4] = flag.to_bytes(4, "little")
    zeroed = 1 if mutation == "zero_store_wrong" else 0
    region[ZERO_FIELD:ZERO_FIELD + 4] = zeroed.to_bytes(4, "little")

    if mutation != "critinit_dropped":
        calls.append(("critinit", block + SECTION_OFF))
        if mutation != "crit_marker_dropped":
            region[SECTION_OFF + 4:SECTION_OFF + 8] = \
                CRIT_MARKER.to_bytes(4, "little")

    eax = 0 if mutation == "return_zero" else block
    return {"calls": calls, "eax": eax, "fatal": None, "region": bytes(region)}


MUTATIONS = ("name_gate_line_wrong", "report_string_wrong", "len_bound_wrong",
             "len_gate_dropped", "alloc_line_wrong", "alloc_size_wrong",
             "alloc_fail_forced", "memset_n_wrong", "memset_dropped",
             "name_copy_n_wrong", "name_copy_dropped", "arg2_off_wrong",
             "flag_wrong", "zero_store_wrong", "branch_swapped",
             "default_n_wrong", "critinit_dropped", "crit_marker_dropped",
             "return_zero")

OBSERVABLES = ("calls", "fatal", "eax", "region")


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            eax, fatal = rig.run(case)
            got = rig.observe(case, eax, fatal)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} socket_create")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()