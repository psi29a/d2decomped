# SPDX-License-Identifier: GPL-3.0-or-later
"""The Storm read forwarder FUN_00406900 on local game.exe 1.14d, against a scripted ReadFile.

Run: uv run python sfile_read_forward.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 00406900

FUN_00406900 (`0x406900..0x406922`, 34 bytes) is a thunk: ECX a Storm file
record, EDX the buffer and five stack words (the count, the bytes-read out
pointer, an overlapped record, a mask and an unused word). It pushes those seven
in the callee's order and calls `FUN_0041aad0` (SFileReadFileEx2), then
`RET 0x14`. It adds no check of its own, so its observable contract is the pair
(the return value, the bytes-read word) plus the order the arguments arrive in.
Measured 2026-12-18: `PUSH EBP` / `MOV EBP,ESP`, then five `MOV EAX,[EBP+n]` /
`PUSH EAX` pairs at +0x14, +0x18, +0x10, +0x0c and +0x08 (mask before unused,
then overlapped, the bytes-read out pointer and the count), then
`PUSH EDX` and `PUSH ECX`, the call and `RET 0x14`; the bytes are
`558bec8b4514508b4518508b4510508b450c508b4508505251e8b2410100 5dc21400`. The
callee reads its record at `[EBP+8]` and its buffer at `[EBP+0xc]`, so the two
last pushes place ECX and EDX where the callee's first two arguments go
(storm-file.md:104 lists the callee's seven arguments). `XrefsTo 0x406900`
lists eight call sites: `00516fd4` in the region `file_read_error_name` cites,
two in `d2d_async_data_create` (`0040a793`, `0040a7b6`), `FUN_00430cd0`, two in
`FUN_005fe990` and two in `FUN_0060bf20`. The sibling thunk `FUN_0041b050`
(`sfile_read5`, frontier-ring.md:216) pushes two extra zero words for the same
callee; this one forwards its five words.

The oracle builds a Storm record whose +0x110 field holds a loose Win32 handle,
scripts the `ReadFile` import to answer with a fixed number of bytes and runs
the thunk natively: the read runs through `FUN_004154b0`'s `ReadFile` attempt
(the record's handle at +0x110 is what reaches ReadFile, as sfile_loose_read.py
establishes), a short but successful read reports Storm error 0x26 through
`FUN_0041c340`, and a failed `ReadFile` under the stock retry policy 2 is
reported through `FUN_0041caf0` and retried on a scripted later success. Each
case also carries a sentinel in the buffer past the scripted bytes, so a wrong
length shows up as different contents; every call must reach `RET 0x14` with
`EIP == emu.RET_MAGIC` and the expected ESP before outputs are compared.
`--mutation-check` plants defects in the model and requires each to be caught.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CORE, HANDLE_FIELD, POLICY = 0x406900, 0x110, 0x70834C
SHORT_REPORT, IO_REPORT = 0x41C340, 0x41CAF0      # Storm's last-error setter, the I/O reporter
SHORT_ERROR = 0x26                                # the error a short read reports
CALL_LIMIT = 4_000_000
STACK_TOP = emu.STACK + emu.STACK_SIZE - 0x1000
LOOKUP = {"FindFirstFileA": 0, "FindNextFileA": 0, "GetFileAttributesA": 0xFFFFFFFF}
HANDLE, FILL = 0x4242, 0xCC


class Case:
    """One scripted read: the bytes ReadFile eventually answers with, the count
    asked for, how many first ReadFile calls fail and the I/O-error policy."""

    def __init__(self, data, count, failures=0, policy=2):
        self.data = bytes(data)
        self.count = count
        self.failures = failures
        self.policy = policy

    def describe(self):
        return (f"data {self.data!r} count {self.count} failures {self.failures} "
                f"policy {self.policy}")


def written(case):
    """The bytes a successful scripted ReadFile puts in the buffer."""
    return len(case.data[:case.count])


def predict(case):
    """The thunk's contract: (ret, out, short reports, I/O reports, reads)."""
    if case.count == 0:
        return 1, 0, (), (), []
    got = written(case)
    short = (("short", SHORT_ERROR),) if got < case.count else ()
    reads = [("read", HANDLE, case.count)]
    if case.failures:
        if case.policy in (0, 1):
            # the first failed ReadFile ends the helper without reporting
            return 0, 0, (), (), reads
        # policy 2 reports each failure through FUN_0041caf0 and retries
        reports = (("io",),) * case.failures if case.policy == 2 else ()
        reads *= case.failures + 1
        ret = 1 if got == case.count else 0
        return ret, got, short, reports, reads
    if got == case.count:
        return 1, got, (), (), reads
    return 0, got, short, (), reads


SHORT_EVENT = (("short", SHORT_ERROR),)


MUTATIONS = {   # model defects the oracle must catch
    "flag_inverted": lambda c: (int(predict(c)[0] == 0), *predict(c)[1:]),
    "out_zeroed": lambda c: (predict(c)[0], 0, *predict(c)[2:]),
    "short_not_reported": lambda c: (predict(c)[0], predict(c)[1], (), *predict(c)[3:]),
    "error_always": lambda c: (predict(c)[0], predict(c)[1], SHORT_EVENT, *predict(c)[3:]),
    "short_error_wrong": lambda c: (predict(c)[0], predict(c)[1],
                                    tuple(("short", 0x57) for _ in predict(c)[2]),
                                    *predict(c)[3:]),
    "count_plus_one": lambda c: predict(Case(c.data, c.count + 1, c.failures, c.policy)),
    "buffer_shifted": lambda c: (predict(c)[0], 0 if not c.failures else predict(c)[1],
                                 *predict(c)[2:]),
    "handle_slot_wrong": lambda c: (*predict(c)[:4],
                                    [("read", 0, n) for _kind, _h, n in predict(c)[4]]),
    "policy_cleared": lambda c: predict(Case(c.data, c.count, c.failures, 0)),
    "short_not_retried": lambda c: (predict(Case(c.data, written(c), c.failures, c.policy))[0],
                                    predict(c)[1], *predict(c)[2:]),
}


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []                 # every stubbed OS call, in order
        self.case = None                # the case being run
        self.reads_made = 0             # ReadFile calls in this case
        for slot, (name, _handler) in list(self.machine.slots.items()):
            if name == "ReadFile":
                self.machine.slots[slot] = (name, lambda m: (self.read_file(m), 5))
            elif name == "SetFilePointer":
                self.machine.slots[slot] = (name, lambda m: (self.seek(m), 4))
            elif name in LOOKUP:
                self.machine.slots[slot] = (name, lambda m, value=LOOKUP[name]: (value, 2))
        self.machine.hook(SHORT_REPORT, lambda m: self.calls.append(("short", m.arg(0))) or 1, 1)
        self.machine.hook(IO_REPORT, lambda m: self.calls.append(("io",)) or 1, 4)

    def read_file(self, machine):
        """The scripted ReadFile stand-in: fail the first case.failures calls,
        then answer with the case's data."""
        handle, buffer, want, got = machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)
        failed = self.reads_made < self.case.failures
        self.reads_made += 1
        written_bytes = 0 if failed else len(self.case.data[:want])
        if written_bytes:
            machine.mu.mem_write(buffer, self.case.data[:written_bytes])
        machine.w32(got, written_bytes)
        self.calls.append(("read", handle, want))
        return 0 if failed else 1

    def seek(self, machine):
        """A SetFilePointer stand-in: record (handle, position), report the position."""
        handle, position = machine.arg(0), machine.arg(1)
        self.calls.append(("seek", handle, position))
        return position

    def run_case(self, case, record=None, buffer=None):
        """Build the record and the buffer, set the policy and call the thunk."""
        machine = self.machine
        self.case = case
        self.calls.clear()
        self.reads_made = 0
        if record is None:
            record = machine.alloc(0x200)
            machine.w32(record + HANDLE_FIELD, HANDLE)
        if buffer is None:
            buffer = machine.put(bytes([FILL]) * (case.count + 8))
        outp = machine.alloc(4)
        machine.w32(outp, 0xA5A5A5A5)         # a sentinel the read must overwrite
        machine.w32(POLICY, case.policy)
        # ECX the record, EDX the buffer, then the five stack words: the count,
        # the bytes-read out pointer, the overlapped record, a mask and an
        # unused word. Every case must complete through RET 0x14.
        ret = machine.call(CORE, case.count, outp, 0, 0, 0,
                           ecx=record, edx=buffer, limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        return ret, machine.r32(outp), buffer, eip, esp


FIXED_CASES = [   # data, count, failures, policy
    (b"abcdefgh", 8, 0, 2),                    # a full read: flag 1, out 8, one attempt
    (b"abc", 8, 0, 2),                         # a short success: error 0x26 reported, flag 0
    (b"", 6, 0, 2),                            # an empty file: a short success
    (b"abcd", 0, 0, 2),                        # a zero count reads nothing at all
    (b"abcd", 4, 1, 2),                        # a failed read reported once, then success
    (b"abcd", 4, 1, 0),                        # a failed read at policy 0: one attempt, answer 0
    (b"abcd", 4, 1, 1),                        # a failed read at policy 1: one attempt, answer 0
    (bytes(range(16)), 16, 0, 2),
    (b"\x00\x01\x02", 3, 0, 2),
    (b"x" * 300, 512, 0, 2),                   # a short read of a larger buffer
    (b"y" * 512, 512, 0, 1),                   # a full read under retry policy 1
]


def case_from(fixed):
    data, count, failures, policy = fixed
    return Case(data, count, failures, policy)


def compare(rig, seed, count_, mutation=None):
    """Runs the cases on game.exe and the model; returns the first difference or None."""
    rng = random.Random(seed)
    count_ = max(count_, len(FIXED_CASES))
    for number in range(count_):
        if number < len(FIXED_CASES):
            case = case_from(FIXED_CASES[number])
        else:
            n = rng.choice((0, 1, 2, 4, 8, 16, 64, 256))
            failures = 1 if n and rng.random() < 0.2 else 0
            ok = rng.random() < 0.75 or n == 0
            take = n if (ok and rng.random() < 0.6) else rng.randrange(0, n + 1)
            case = Case(bytes(rng.randrange(256) for _ in range(take)), n, failures,
                        rng.choice((0, 1, 2)))
        want = MUTATIONS.get(mutation, predict)(case)
        record = None
        buffer = None
        if mutation == "buffer_shifted":
            buffer = rig.machine.put(bytes([FILL]) * (case.count + 8))
        got_ret, got_out, buffer, got_eip, got_esp = rig.run_case(case, record, buffer)
        problems = []
        if got_eip != emu.RET_MAGIC:
            problems.append(f"stopped at EIP {got_eip:#x}, not RET_MAGIC")
        if got_esp != STACK_TOP:
            problems.append(f"ESP ended at {got_esp:#x}, expected {STACK_TOP:#x}")
        if got_ret != want[0]:
            problems.append(f"ret {got_ret} != expected {want[0]}")
        if got_out != want[1]:
            problems.append(f"out {got_out!r} != expected {want[1]}")
        short_got = [tuple(c) for c in rig.calls if c[0] == "short"]
        if short_got != list(want[2]):
            problems.append(f"short reports {short_got} != expected {list(want[2])}")
        io = [c for c in rig.calls if c[0] == "io"]
        if len(io) != len(want[3]):
            problems.append(f"{len(io)} io reports != expected {len(want[3])}")
        seeks = [tuple(c) for c in rig.calls if c[0] == "seek"]
        if seeks:
            problems.append(f"seeks {seeks} while the thunk forwards none")
        got_reads = [tuple(c) for c in rig.calls if c[0] == "read"]
        if got_reads != [tuple(r) for r in want[4]]:
            problems.append(f"ReadFile calls {got_reads} != expected {[list(r) for r in want[4]]}")
        failed_only = case.failures and case.policy in (0, 1)
        filled = 0 if case.count == 0 or failed_only else written(case)
        if filled and rig.machine.read(buffer, filled) != case.data[:filled]:
            problems.append("buffer contents differ from the scripted data")
        tail = case.count + 8 - filled
        if tail and any(byte != FILL for byte in rig.machine.read(buffer + filled, tail)):
            problems.append(f"the buffer was written past {filled} bytes")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=20261218)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{CORE:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")
        print("mutants ok")


if __name__ == "__main__":
    main()