# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00434060 on game.exe 1.14d, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python realm_list_load.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00434060

`realm_list_load` (0x434060..0x4341e9, no stack arguments, frame restored
through EBP) loads the realm list from the Battle.net interface:

    head         FUN_0042f6e0, then FUN_004fa590 with the callback at
                 0x431d10; DAT_0077abf0 non-null: the word at +0x40 is
                 called with ECX 0 and its answer lands in DAT_007795c0;
                 then FUN_0042f3f0 (0x434063..0x43408e)
    no data      DAT_007795c0 null: DAT_0077998c = -1 and return
                 (0x434094..0x4340a6)
    count        ESI = DAT_007795c0; the dword at +4 is the count and
                 goes to DAT_0077998c; a signed count of 0x200 or more
                 runs the assert chain (line 0x1181, avoided; the exit
                 hook ends the case where the real one does not return)
    free         ESI += 8, then FUN_00430a20 frees the old list
                 (0x4340d5..0x4340d8)
    array        the count as n: n of 0 returns; else FUN_0040b380 for
                 n*4 bytes (line 0x118c), the pointer to DAT_00779988,
                 then FUN_00681ef0 zeroes it (0x4340ed..0x43411d)
    entries      per entry: FUN_0040b380 for an 8-byte record (line
                 0x1192), skip the entry's id dword, the name and the
                 description each copied out of the data with FUN_004135d0
                 into a len+1 block from FUN_0040b380 (lines 0x119f,
                 0x11a4), the two pointers kept at +0/+4 of the record,
                 then realm_list_add FUN_004309c0 takes the record
                 (0x434130..0x4341ba)
    sort         qsort FUN_00685b50 over the array with the count and
                 element size 4, the comparator FUN_00430b00 a byte-wise
                 unsigned strcmp of the two records' names (0x4341c6..0x4341dd)

The data layout the function reads: +0 a marker dword, +4 the count,
then per entry an id dword, the NUL-terminated name and the
NUL-terminated description.

Fixtures per case: the interface word DAT_0077abf0 (null, or a block
whose +0x40 points at a hooked heap stub answering the scripted data
pointer), the seed for DAT_007795c0, the data struct, decoys for the
list and count globals, and a bump pool the debug allocator hands out
from (16-byte aligned, the pool refilled with a no-zero pattern per
case). The six UI/lifecycle callees and the three assert helpers are
hooked as recorders; the allocator hook answers from the pool cursor;
the exit hook ends the case. realm_list_add, the bounded copy, the
zeroing, qsort and the comparator run as game.exe's own code. The
observables are the logged calls, the three globals read after the
call, the pool image and whether the case returned.

The fixed cases take the seed and the interface data paths, both early
returns, a null count, the 0x200 assert, empty strings, the qsort
reorder against a description order that disagrees, a long name, an
already sorted pair, high name bytes and a mixed set. `--mutation-check`
plants one defect per run; a mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x434060                  # realm_list_load
FN_SETUP = 0x42F6E0              # FUN_0042f6e0, no stack words
FN_BOX = 0x4FA590                # FUN_004fa590, one stack word (ret 4)
FN_CALLBACK = 0x42F3F0           # FUN_0042f3f0, no stack words
FN_FREE = 0x430A20               # FUN_00430a20 realm_list_free (ret 0)
FN_ALLOC = 0x40B380              # FUN_0040b380 debug allocator, 2 stack words
ASSERT_ADDR = 0x408090           # assert_caller_address (cdecl, frame cleans)
FATAL = 0x408A60                 # the fatal report (cdecl, frame cleans)
EXIT = 0x681E09                  # the exit, which does not return
IFACE = 0x77ABF0                 # the Battle.net interface word
DATA95 = 0x7795C0                # the realm data the interface answers
LIST = 0x779988                  # the realm list
COUNT = 0x77998C                 # the realm count
CALLBACK = 0x431D10              # the word FUN_004fa590 is handed
FILE_STR = 0x6D41C0              # ".\Src\MainMenus.cpp"
LINE_BIG = 0x1181                # the count-threshold assert line
LINE_ARRAY = 0x118C              # the array alloc line
LINE_REC = 0x1192                # the record alloc line
LINE_NAME = 0x119F               # the name copy line
LINE_DESC = 0x11A4               # the description copy line
THRESH = 0x200                   # a count of 0x200 or more is refused
REPORT = 0x6CC837
EXIT_CODE = 0xFFFFFFFF           # PUSH -0x1, and the null-data count
LIST_DECOY = 0x0A0A0000          # the list decoy the fixtures seed
COUNT_DECOY = 0x0C0C0000         # the count decoy the fixtures seed
POOL_SIZE = 0x1000               # the bump pool the allocator hands from
ZERO_PAD = 64                    # the m.put zero padding the model mirrors
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000000


class Exited(Exception):
    """The exit callee does not return: the case ends where the real one does."""


def dword(v):
    return (v & MASK).to_bytes(4, "little")


def pattern(size, seed):
    """A block with no zero byte in it, so a zeroed region shows."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def build_data(data):
    """The realm data struct: the marker, the count, then per entry an id
    dword, the name and the description, each NUL-terminated."""
    if data is None:
        return b""
    out = bytearray(dword(data["marker"]) + dword(data["count"]))
    for k, (name, desc) in enumerate(data["entries"]):
        out += dword(0x51510000 + k) + bytes(name) + b"\x00"
        out += bytes(desc) + b"\x00"
    return bytes(out)


def cstr(img, off):
    """The NUL-terminated run at off in the simulated data image."""
    return bytes(img[off:img.index(0, off)])


def model(case, mutation=None):
    """What the function should do, from the case spec."""
    calls = [("42f6e0",),
             ("4fa590", 0 if mutation == "b_arg_wrong" else CALLBACK)]
    ninefive = case["seed95"]
    if case["iface"]:
        calls.append(("virt",))
        if mutation != "virtual_skipped":
            ninefive = case["answer"]
    calls.append(("42f3f0",))
    img = bytearray(pattern(POOL_SIZE, case["seed"] & 0xFF))
    list_val = LIST_DECOY
    count_val = COUNT_DECOY
    if ninefive == 0:
        count_val = 0 if mutation == "early_count_wrong" else EXIT_CODE
        return {"returned": True, "calls": calls,
                "globals": (list_val, count_val, ninefive), "pool": bytes(img)}
    sim = case["data_img"]
    off = 0 if mutation == "count_offset_wrong" else 4
    count_word = int.from_bytes(sim[off:off + 4], "little")
    count_val = count_word
    count = count_word if count_word < 0x80000000 else count_word - 0x100000000
    if count >= THRESH:
        if mutation != "assert_not_called":
            calls.append(("assert", LINE_BIG + 1 if mutation == "assert_line_wrong"
                          else LINE_BIG))
            calls.append(("fatal", REPORT, case["fatal_value"]))
            calls.append(("exit", EXIT_CODE))
        return {"returned": False, "calls": calls,
                "globals": (list_val, count_val, ninefive), "pool": bytes(img)}
    if mutation != "free_not_called":
        calls.append(("free", ninefive + 8))
    pool = case["pool"]
    cursor = [pool]

    def bump(size):
        cursor[0] += (size + 15) & ~15
        return cursor[0] - ((size + 15) & ~15)

    def at(p):
        return p - pool

    entries = []
    if count > 0:
        calls.append(("alloc", count * 4, FILE_STR, LINE_ARRAY, 0))
        array = bump(count * 4)
        if mutation != "list_not_set":
            list_val = array
        if mutation != "memset_dropped":
            img[at(array):at(array) + count * 4] = bytes(count * 4)
        limit = count - 1 if mutation == "loop_n_minus_one" else count
        eoff = 8
        for _ in range(min(limit, len(case["data"]["entries"]))):
            if mutation != "stride4_dropped":
                eoff += 4
            name = cstr(sim, eoff)
            eoff += len(name) + 1
            desc = cstr(sim, eoff)
            eoff += len(desc) + 1
            rec_size = 16 if mutation == "rec_alloc_size_16" else 8
            rec = bump(rec_size)
            calls.append(("alloc", rec_size, FILE_STR, LINE_REC, 0))
            name_size = len(name) if mutation == "str_alloc_size_len" \
                else len(name) + 1
            name_buf = bump(name_size)
            calls.append(("alloc", name_size, FILE_STR, LINE_NAME, 0))
            desc_size = len(desc) if mutation == "str_alloc_size_len" \
                else len(desc) + 1
            desc_buf = bump(desc_size)
            calls.append(("alloc", desc_size, FILE_STR, LINE_DESC, 0))
            kept = len(name) if mutation == "copy_size_len" else len(name) + 1
            whole = bytes(name) + b"\x00"
            img[at(name_buf):at(name_buf) + kept] = whole[:kept]
            kept = len(desc) if mutation == "copy_size_len" else len(desc) + 1
            whole = bytes(desc) + b"\x00"
            img[at(desc_buf):at(desc_buf) + kept] = whole[:kept]
            first, second = (desc_buf, name_buf) \
                if mutation == "name_desc_swapped" else (name_buf, desc_buf)
            img[at(rec):at(rec) + 4] = dword(first)
            img[at(rec) + 4:at(rec) + 8] = dword(second)
            entries.append((rec, name, desc))
    if entries:
        if mutation == "qsort_not_called":
            order = entries
        elif mutation == "sort_by_desc":
            order = sorted(entries, key=lambda t: t[2])
        elif mutation == "sort_reverse":
            order = sorted(entries, key=lambda t: t[1])[::-1]
        else:
            order = sorted(entries, key=lambda t: t[1])
        # realm_list_add stores into the first zero slot below the count,
        # so an unzeroed array (memset_dropped) keeps no record pointers.
        if mutation not in ("add_not_called", "memset_dropped"):
            for slot, (rec, _name, _desc) in enumerate(order):
                img[at(array) + 4 * slot:at(array) + 4 * slot + 4] = dword(rec)
    return {"returned": True, "calls": calls,
            "globals": (list_val, count_val, ninefive), "pool": bytes(img)}


MUTATIONS = ("b_arg_wrong", "virtual_skipped", "early_count_wrong",
             "count_offset_wrong", "assert_line_wrong", "assert_not_called",
             "free_not_called", "stride4_dropped", "loop_n_minus_one",
             "rec_alloc_size_16", "str_alloc_size_len", "name_desc_swapped",
             "copy_size_len", "list_not_set", "memset_dropped",
             "add_not_called", "qsort_not_called", "sort_by_desc",
             "sort_reverse")

OBSERVABLES = ("returned", "calls", "globals", "pool")


class Rig:
    """One emulator; each case seeds the interface word, the data slot and
    the two list globals, refills the bump pool with the no-zero pattern and
    hooks the UI/lifecycle callees, the assert helpers and the allocator."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        self.pool = m.alloc(POOL_SIZE)
        self.cursor = self.pool
        self.calls = []
        self.answer = 0
        self.fatal_value = 0
        self.vstub = m.alloc(16)
        self.iface = m.alloc(0x48)
        m.hook(FN_SETUP, self.on_setup_call, 0)
        m.hook(FN_BOX, self.on_box, 1)
        m.hook(FN_CALLBACK, self.on_callback, 0)
        m.hook(FN_FREE, self.on_free, 0)
        m.hook(FN_ALLOC, self.on_alloc, 2)
        m.hook(ASSERT_ADDR, self.on_assert, 0)
        m.hook(FATAL, self.on_fatal, 0)
        m.hook(EXIT, self.on_exit, 0)
        m.hook(self.vstub, self.on_virt, 0)
        m.w32(self.iface + 0x40, self.vstub)

    def on_setup_call(self, e):
        self.calls.append(("42f6e0",))
        return 0

    def on_box(self, e):
        self.calls.append(("4fa590", e.arg(0)))
        return 0

    def on_callback(self, e):
        self.calls.append(("42f3f0",))
        return 0

    def on_free(self, e):
        self.calls.append(("free", e.mu.reg_read(UC_X86_REG_ESI)))
        return 0

    def on_alloc(self, e):
        size = e.mu.reg_read(UC_X86_REG_ECX)
        f = e.mu.reg_read(UC_X86_REG_EDX)
        self.calls.append(("alloc", size, f, e.arg(0), e.arg(1)))
        if self.cursor + ((size + 15) & ~15) > self.pool + POOL_SIZE:
            raise RuntimeError("pool exhausted")
        p = self.cursor
        self.cursor += (size + 15) & ~15
        return p

    def on_assert(self, e):
        self.calls.append(("assert", e.arg(0)))
        return self.fatal_value

    def on_fatal(self, e):
        self.calls.append(("fatal", e.arg(0), e.arg(1)))
        return 0

    def on_exit(self, e):
        self.calls.append(("exit", e.arg(0)))
        raise Exited()

    def on_virt(self, e):
        self.calls.append(("virt",))
        return self.answer

    def setup(self, spec):
        """A spec: the interface word, the data seed, the data struct and the
        scripted assert answer. The globals get the case's values, the pool is
        refilled and the allocator cursor reset."""
        m = self.machine
        self.calls = []
        self.cursor = self.pool
        self.fatal_value = spec["fatal_value"]
        m.mu.mem_write(self.pool, pattern(POOL_SIZE, spec["seed"] & 0xFF))
        data_ptr = m.put(build_data(spec["data"])) if spec["data"] else 0
        seed95 = data_ptr if spec["seed_data"] else 0
        answer = 0 if spec["virt_zero"] else data_ptr
        self.answer = answer
        m.w32(IFACE, self.iface if spec["iface"] else 0)
        m.w32(DATA95, seed95)
        m.w32(LIST, LIST_DECOY)
        m.w32(COUNT, COUNT_DECOY)
        return dict(spec, data_ptr=data_ptr, seed95=seed95, answer=answer,
                    pool=self.pool,
                    data_img=build_data(spec["data"]) + bytes(ZERO_PAD))

    def run(self, case):
        m = self.machine
        returned = True
        try:
            m.call(FUNC, limit=CALL_LIMIT)
        except Exited:
            returned = False
        if returned and m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        return returned

    def observe(self, returned):
        m = self.machine
        return {"returned": returned, "calls": list(self.calls),
                "globals": (m.r32(LIST), m.r32(COUNT), m.r32(DATA95)),
                "pool": bytes(m.read(self.pool, POOL_SIZE))}


def data(marker=0x5A5A0000, count=None, entries=()):
    if count is None:
        count = len(entries)
    return {"marker": marker, "count": count, "entries": list(entries)}


def case(d=None, iface=0, seed_data=0, virt_zero=0, fatal_value=0x32000000,
         seed=1):
    return {"data": d, "iface": iface, "seed_data": seed_data,
            "virt_zero": virt_zero, "fatal_value": fatal_value, "seed": seed}


def fixed_cases():
    """The seed and the interface data paths, both early returns, the null
    count, the 0x200 assert, empty strings, the reorder the qsort makes, a
    long name, an already sorted pair, high name bytes and a mixed set."""
    return [
        case(data(0x5A5A0000, 2, [(b"bravo", b"d1"), (b"alpha", b"d2")]),
             seed_data=1, seed=1),                       # f1 reorder via seed
        case(data(0x5B5B0000, 1, [(b"solo", b"sd")]),
             iface=1, seed=2),                           # f2 interface data
        case(iface=1, virt_zero=1, seed=3),              # f3 virtual answers 0
        case(seed=4),                                    # f4 no data seeded
        case(data(0x5C5C0000, 0), iface=1, seed=5),     # f5 null count
        case(data(0x5D5D0000, THRESH), seed_data=1, seed=6),   # f6 assert
        case(data(0x5E5E0000, 1, [(b"", b"")]), seed_data=1, seed=7),
        case(data(0x5F5F0000, 3, [(b"zeta", b"a"), (b"alpha", b"c"),
                                  (b"mid", b"b")]),
             seed_data=1, seed=8),                       # f8 disagreeing order
        case(data(0x60600000, 1,
                  [(b"abcdefghijklmnopqrstuvwxyz", b"x")]),
             seed_data=1, seed=9),                       # f9 long name
        case(data(0x61610000, 2, [(b"a", b"1"), (b"b", b"2")]),
             seed_data=1, seed=10),                      # f10 sorted pair
        case(data(0x62620000, 3, [(b"a", b""), (b"b", b""), (b"c", b"")]),
             seed_data=1, seed=11),
        case(data(0x63630000, 2, [(b"\x80\x01", b"hi"), (b"\x01\xff", b"lo")]),
             seed_data=1, seed=12),                      # f12 unsigned bytes
        case(data(0x64640000, 4, [(b"q", b""), (b"", b"qq"), (b"ab", b"c"),
                                  (b"a", b"")]),
             seed_data=1, seed=13),                      # f13 mixed set
        case(data(0x65650000, 1, [(b"one", b"two")]),
             iface=1, virt_zero=1, seed=14),             # f14 unused data
    ]


def random_case(rng):
    """Up to eight entries with distinct non-empty names (the qsort order is
    unique then), random descriptions, and the three input paths."""
    n = rng.randrange(0, 9)
    names = set()
    entries = []
    while len(entries) < n:
        name = bytes(rng.randrange(1, 0x80)
                     for _ in range(rng.randrange(0, 7)))
        if name in names:
            continue
        names.add(name)
        desc = bytes(rng.randrange(0, 0x80) for _ in range(rng.randrange(0, 7)))
        entries.append((name, desc))
    iface = rng.randrange(2)
    seed_data = 1 - iface
    virt_zero = bool(rng.randrange(4)) if iface else False
    d = None if (not seed_data and virt_zero) \
        else data(rng.getrandbits(32), n, entries)
    return case(d=d, iface=iface, seed_data=seed_data,
                virt_zero=int(virt_zero),
                fatal_value=rng.getrandbits(32), seed=rng.getrandbits(8))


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
            enriched = rig.setup(spec)
            returned = rig.run(enriched)
            got = rig.observe(returned)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(enriched, mutation)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} realm_list_load")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
