# SPDX-License-Identifier: GPL-3.0-or-later
"""Loose-file read wrapper on local game.exe 1.14d, against a scripted ReadFile.

Run: uv run python sfile_loose_read.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: FUN_00415560

FUN_00415560 (sfile_loose_read) takes EAX a Storm record whose + 0x110 field
is the Win32 handle, and three stack arguments: buffer, count and a DWORD out.
It reads through FUN_004154b0's ReadFile attempt; when EDI is not -1 it first
repositions the handle with SetFilePointer(handle, EDI). The bytes ReadFile
reports become the out word (when one is given) and the return value says
whether the read filled the whole count. A short but successful read makes the
helper report error 0x26 through FUN_0041c340; a failed ReadFile with the
I/O-error policy cleared returns at once. The retry loop and sector cache live
inside FUN_004154b0 / SFileReadFileEx2 (storm-file.md, checked by
source_storm.py); this oracle covers the wrapper's own contract: return flag,
out word, repositioning call and buffer contents. `--mutation-check` plants
defects in the model and requires each to be caught.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CORE, HANDLE_FIELD, POLICY, EOF_REPORT = 0x415560, 0x110, 0x70834C, 0x41C340


def written_count(script):
    return len(script["data"][:script["count"]]) if script["ok"] else 0


def predict(script):
    """The wrapper's observable contract: (ret, out, seeks, eof_reports)."""
    written = written_count(script)
    seeks = () if script["edi"] == -1 else (("seek", 0x4242, script["edi"]),)
    return int(written == script["count"]), written, seeks, int(bool(script["ok"]) and written < script["count"])


MUTATIONS = {   # model defects the oracle must catch
    "flag_inverted": lambda s: (int(predict(s)[0] == 0), *predict(s)[1:]),
    "out_zeroed": lambda s: (predict(s)[0], 0, *predict(s)[2:]),
    "seek_never": lambda s: (*predict(s)[:2], (), predict(s)[3]),
    "seek_offset_is_count": lambda s: (*predict(s)[:2],
                                        (("seek", 0x4242, s["count"]),) if s["edi"] != -1 else (),
                                         predict(s)[3]),
}


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []                 # every stubbed OS call, in order
        self.script = {}                # the case being run
        for slot, (name, _) in list(self.machine.slots.items()):
            if name == "ReadFile":
                self.machine.slots[slot] = (name, lambda m: (self.read_file(m), 5))
            elif name == "SetFilePointer":
                self.machine.slots[slot] = (name, lambda m: (self.seek(m), 4))
        self.machine.hook(EOF_REPORT, lambda m: self.calls.append(("eof", m.arg(0))) or 1, 1)

    def read_file(self, machine):
        """The scripted ReadFile stand-in: honour the case's data and success flag."""
        handle, buffer, want, got = machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)
        written = len(self.script["data"][:want]) if self.script["ok"] else 0
        if written:
            machine.mu.mem_write(buffer, self.script["data"][:written])
        machine.w32(got, written)
        self.calls.append(("read", handle, want))
        return 1 if self.script["ok"] else 0

    def seek(self, machine):
        """A SetFilePointer stand-in: record (handle, position), report the position."""
        handle, position = machine.arg(0), machine.arg(1)
        self.calls.append(("seek", handle, position))
        return position

    def run_case(self, script):
        """Build the record, set the policy and call the wrapper; returns (ret, out, buffer)."""
        machine = self.machine
        self.script = script
        self.calls.clear()
        rec = machine.alloc(0x200)
        machine.w32(rec + HANDLE_FIELD, 0x4242)   # a loose handle value, as SFileReadFileEx2 uses
        buffer = machine.put(b"\xCC" * (script["count"] + 8))
        if script.get("no_out"):
            outp = 0
        else:
            outp = machine.alloc(4)
            machine.w32(outp, 0xA5A5A5A5)         # a sentinel the wrapper must overwrite
        machine.w32(POLICY, script["policy"])
        ret = machine.call(CORE, buffer, script["count"], outp,
                           regs={"eax": rec, "edi": script["edi"]}, limit=5_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{CORE:08x} did not return within the budget")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise SystemExit(f"FUN_{CORE:08x} popped the wrong number of arguments")
        out = machine.r32(outp) if outp else None
        return ret, out, buffer


FIXED_CASES = [   # data, count, ok, position (-1: none), policy, no_out
    (b"abcdefgh", 8, 1, -1, 2, False),            # a full read: flag 1, out 8, no reposition
    (b"abc", 8, 1, -1, 0, False),                 # short success: error 0x26 reported, flag 0
    (b"abcd", 4, 1, 3, 2, False),                 # a reposition to 3 before the read
    (b"", 6, 0, -1, 0, True),                     # a failed ReadFile with the policy cleared, no out
]


def case_from(fixed):
    data, n, ok, edi, policy, no_out = fixed
    return {"data": data, "count": n, "ok": ok, "edi": edi, "policy": policy, "no_out": no_out}


def compare(rig, seed, count_, mutation=None):
    """Runs the cases on game.exe and the model; returns the first difference or None."""
    rng = random.Random(seed)
    count_ = max(count_, len(FIXED_CASES))
    for number in range(count_):
        if number < len(FIXED_CASES):
            script = case_from(FIXED_CASES[number])
        else:
            n = rng.randrange(0, 10)
            ok = rng.random() < 0.7 or n == 0
            script = {"data": bytes(rng.randrange(256) for _ in range(n))[:n], "count": n, "ok": ok,
                      "edi": rng.choice((-1, -1, 3, 7)), "policy": 2 if ok else 0}
        want = MUTATIONS.get(mutation, predict)(script)
        got_ret, got_out, buffer = rig.run_case(script)
        problems = []
        if script.get("no_out"):
            if got_out is not None:
                problems.append(f"out written as {got_out:#x} though no out was given")
        elif got_out != want[1]:
            problems.append(f"out {got_out!r} != expected {want[1]}")
        if got_ret != want[0]:
            problems.append(f"ret {got_ret} != expected {want[0]}")
        seeks = [tuple(c) for c in rig.calls if c[0] == "seek"]
        if seeks != list(want[2]):
            problems.append(f"seeks {seeks} != expected {list(want[2])}")
        eof = len([c for c in rig.calls if c[0] == "eof"])
        if eof != want[3]:
            problems.append(f"{eof} error reports != expected {want[3]}")
        written = written_count(script)
        if written and rig.machine.read(buffer, written) != script["data"][:written]:
            problems.append("buffer contents differ from the scripted data")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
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


if __name__ == "__main__":
    main()