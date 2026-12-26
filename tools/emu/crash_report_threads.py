# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00403a20 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python crash_report_threads.py --exe
/path/to/game.exe --mutation-check (no shebang; the sha256 of the exe is
checked)

# gaps-runs: FUN_00403a20

`crash_report_threads` (the gap map's 151 bytes at 0x403a20, last instruction
RET at 0x403ab4; ECX the line callback, EDX the report object, one stack word
the thread id to skip - crash-report.md:87 names it the Crash.txt "Threads:"
walk, "every other thread of the process ... skipping the one passed in"):

    a 0x1c-byte THREADENTRY32 local, its dwSize preset, zeroed otherwise
    CALL CreateToolhelp32Snapshot(4, 0)              ; TH32CS_SNAPTHREAD, this
                                                     ; process; -1 -> answer at once
    CALL GetCurrentProcessId                         ; the owner to match
    Thread32First(handle, &local); its nonzero answer starts the walk
    each entry:
        local.th32OwnerProcessID == pid  and
        local.th32ThreadID != skip       ->
            CALL FUN_00403070 (thiscall ECX = the entry's thread id; stack:
                the callback, its argument, 1, 1, 0 - another claim's code,
                "a line per frame" below it)
            CALL the callback (ECX the report object, EDX 0x6ffcb0 - the
                one-byte newline, h-strings.md:30)      ; a blank line after
        Thread32Next(handle, &local); a nonzero answer continues
    CloseHandle(handle) through its import; the answer is CloseHandle's

The five calls are Win32 stdcalls of two, zero and one words; their slots hold
the stubs listed here on 2026-12-24 (CreateToolhelp32Snapshot 0x6cc1e4 behind
the thunk 0x6b1446, GetCurrentProcessId 0x6cc1ec called through its slot,
Thread32First 0x6cc2a8 and Thread32Next 0x6cc2ac behind 0x6b156c/0x6b1572,
CloseHandle 0x6cc134). crash-report.md:143 documents FUN_00403070 ("thiscall,
a thread; stack: the callback, its argument, two flags and a last dword") and
crash-report.md:63 the line callback at 0x407980. Both call sites pass ECX
0x407980 (XrefsTo on 2026-12-24 lists FUN_004082e0 at 0x40847f and
FUN_00408660 at 0x4087c8).

Hook rationale: the five imports are hooked at their stub slots with stdcall
word counts, scripted per case - the snapshot answers a planted handle (-1 on
the early-exit case), Thread32First/Next walk a planted thread list writing a
THREADENTRY32 each and answer 0 past its end, GetCurrentProcessId answers the
planted pid and CloseHandle answers a scripted value. FUN_00403070 is hooked
because its own behaviour is another claim's: it logs the id and the two
arguments it receives and pops its five words. The callback lives at a planted
heap address, hookable like H335's, logging ECX and EDX. Observables: the
event log and the answer. Fixed cases cover an empty list, a mixed list with
an owner from another process and a matching thread to skip, a single fully
skipped thread, the -1 snapshot, swapped-looking id/owner pairs and a large
list; random cases vary every planted value. Every mutant is caught by a
fixed case, so `--count 1` proves the same as the full run. The mutants:
snapshot_flags_zero, owner_check_inverted, skip_thread_id_ignored,
newline_dropped, dump_not_called, entry_fields_swapped, dump_args_wrong,
line_text_wrong, close_skipped, ret_zeroed.

Re-check: Ghidra headless `Disasm 0x403a20 0x403b00`, `XrefsTo 0x403a20`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, \
    UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x403A20                  # crash_report_threads
THREAD_DUMP = 0x403070           # another claim's code: the per-thread frames
IAT_SNAPSHOT = 0x6CC1E4          # CreateToolhelp32Snapshot's slot
IAT_PID = 0x6CC1EC               # GetCurrentProcessId's slot
IAT_FIRST = 0x6CC2A8             # Thread32First's slot
IAT_NEXT = 0x6CC2AC              # Thread32Next's slot
IAT_CLOSE = 0x6CC134             # CloseHandle's slot
NEWLINE_TEXT = 0x6FFCB0          # the one-byte newline the callback gets
CALL_LIMIT = 20000

MUTATIONS = ("snapshot_flags_zero", "owner_check_inverted",
             "skip_thread_id_ignored", "newline_dropped", "dump_not_called",
             "entry_fields_swapped", "dump_args_wrong", "line_text_wrong",
             "close_skipped", "ret_zeroed")

OBSERVABLES = ("events", "ret")


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = [("snapshot", (0 if mutation == "snapshot_flags_zero" else 4, 0))]
    handle = case["handle"] & MASK
    if handle == MASK:
        return {"events": tuple(events), "ret": handle}

    pid = case["pid"] & MASK
    skip = case["skip"] & MASK
    entries = case["entries"]
    for tid, owner in entries:
        events.append(("entry", (tid, owner)))
        read_tid, read_owner = tid, owner
        if mutation == "entry_fields_swapped":
            read_tid, read_owner = owner, tid
        owns = (read_owner == pid) != (mutation == "owner_check_inverted")
        not_skipped = read_tid != skip or mutation == "skip_thread_id_ignored"
        if owns and not_skipped:
            if mutation != "dump_not_called":
                events.append(("dump", (tid, case["callback"] & MASK,
                                        0 if mutation == "dump_args_wrong"
                                        else case["report_obj"] & MASK)))
            if mutation != "newline_dropped":
                events.append(("line", (case["report_obj"] & MASK,
                                        0 if mutation == "line_text_wrong"
                                        else NEWLINE_TEXT)))
    if mutation != "close_skipped":
        events.append(("close", (handle,)))
        ret = case["close_ret"] & MASK
    else:
        ret = 0
    if mutation == "ret_zeroed":
        ret = 0
    return {"events": tuple(events), "ret": ret}


def plan(base, handle, pid, skip, entries, close_ret, callback_target):
    """Plant one shape and return the case."""
    return {"record": base, "handle": handle & MASK, "pid": pid & MASK,
            "skip": skip & MASK, "entries": list(entries),
            "close_ret": close_ret & MASK,
            "callback": callback_target & MASK, "report_obj": base + 0x40}


def fixed_cases(base, callback_target):
    """The covering configurations; see the module docstring."""
    return [
        plan(base, 0xABCD_0001, 7, 99, [], 3, callback_target),
        # an empty list
        plan(base, 0xABCD_0002, 7, 20,                 # a mixed list
             [(5, 7), (20, 7), (6, 8)], 4, callback_target),
        plan(base, 0xABCD_0003, 9, 11, [(11, 9)], 0, callback_target),
        # one fully skipped
        plan(base, MASK, 3, 4, [(1, 3)], 5, callback_target),   # the -1 snapshot
        plan(base, 0xABCD_0005, 7, 99, [(2, 7), (3, 7), (4, 7), (5, 7),
                                        (6, 7), (7, 8)], 9, callback_target),
        # a large list
        plan(base, 0xABCD_0006, 12, 30, [(30, 12), (13, 12)], 6, callback_target),
    ]


def random_case(rng, base, callback_target):
    """A random shape within the bounds the fixed cases cover."""
    pid = rng.randrange(1, 40)
    length = rng.randrange(0, 9)
    entries = []
    for _ in range(length):
        tid = rng.choice([rng.randrange(1, 40), pid, rng.randrange(1, 6)])
        owner = rng.choice([rng.randrange(1, 40), pid])
        entries.append((tid, owner))
    handle = MASK if rng.random() < 0.15 else (0xABCD_0000 | rng.getrandbits(16))
    return plan(base, handle, pid, rng.randrange(1, 40), entries,
                rng.getrandbits(32), callback_target)


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Rig:
    """One emulator; each case plants its handle, pid and thread list. The
    five imports are hooked at their stub slots with their stdcall word
    counts, FUN_00403070 pops the five words it is called with, and the line
    callback lives at a planted heap address."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.script = {}
        machine = self.machine
        self.position = 0                      # how far the walk has got
        for slot, nstack in ((IAT_SNAPSHOT, 2), (IAT_PID, 0), (IAT_FIRST, 2),
                             (IAT_NEXT, 2), (IAT_CLOSE, 1)):
            stub = machine.r32(slot) & MASK
            handler = {"snapshot": self.on_snapshot, "pid": self.on_pid,
                       "first": self.on_first, "next": self.on_next,
                       "close": self.on_close}[self.who(slot)]
            # the slot's own entry carries the handler: _stub dispatches it and
            # pops the stdcall words itself
            name, _old = machine.slots[stub]
            machine.slots[stub] = (name, lambda e, h=handler, n=nstack: (h(e), n))
        machine.hook(THREAD_DUMP, self.on_dump, 5)
        self.callback_target = machine.alloc(16) & MASK
        machine.hook(self.callback_target, self.on_line, 0)
        self.base = machine.alloc(0x100) & MASK

    def who(self, slot):
        """Which handler a slot gets."""
        return {IAT_SNAPSHOT: "snapshot", IAT_PID: "pid", IAT_FIRST: "first",
                IAT_NEXT: "next", IAT_CLOSE: "close"}[slot]

    def on_snapshot(self, c):
        """CreateToolhelp32Snapshot: log its two arguments; answer the plant."""
        self.events.append(("snapshot", (c.arg(0) & MASK, c.arg(1) & MASK)))
        return self.script["handle"]

    def on_pid(self, c):
        """GetCurrentProcessId: answer the plant."""
        return self.script["pid"]

    def step(self, c):
        """One walk step: write the next entry's THREADENTRY32 at the given
        address and answer whether there is one."""
        entries = self.script["entries"]
        if self.position >= len(entries):
            return 0
        tid, owner = entries[self.position]
        c.mu.mem_write(c.arg(1) & MASK, struct.pack(
            "<7I", 0x1C, 1, tid & MASK, owner & MASK, 8, 0, 0))
        self.events.append(("entry", (tid & MASK, owner & MASK)))
        self.position += 1
        return 1

    def on_first(self, c):
        """Thread32First: the first walk step."""
        self.position = 0
        return self.step(c)

    def on_next(self, c):
        """Thread32Next: the next walk step."""
        return self.step(c)

    def on_close(self, c):
        """CloseHandle: log the handle; answer the script."""
        self.events.append(("close", (c.arg(0) & MASK,)))
        return self.script["close_ret"]

    def on_dump(self, c):
        """FUN_00403070: log the id in ECX and its two arguments; answer 0."""
        self.events.append(("dump", (c.mu.reg_read(UC_X86_REG_ECX) & MASK,
                                     c.arg(0) & MASK, c.arg(1) & MASK)))
        return 0

    def on_line(self, c):
        """The line callback: log ECX and EDX; answer 0."""
        self.events.append(("line", (c.mu.reg_read(UC_X86_REG_ECX) & MASK,
                                     c.mu.reg_read(UC_X86_REG_EDX) & MASK)))
        return 0

    def setup(self, case):
        """Remember this case's script and rewind the walk."""
        self.events = []
        self.script = case
        self.position = 0

    def run(self, case):
        """Call FUN_00403a20 with the callback in ECX, the report object in
        EDX and the skip id on the stack; report how it ended."""
        machine = self.machine
        eax = machine.call(FUNC, case["skip"], ecx=self.callback_target,
                           edx=case["record"] + 0x40, limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return {"events": tuple(self.events), "ended": "return",
                "ret": eax & MASK}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.base, rig.callback_target)
    while len(cases) < count:
        cases.append(random_case(rng, rig.base, rig.callback_target))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} crash_report_threads")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()