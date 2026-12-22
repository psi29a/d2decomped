# SPDX-License-Identifier: GPL-3.0-or-later
"""The D2SoundSmp sample free on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sample_free.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: FUN_005160d0

A small `Src/D2SoundSmp.cpp` function (src-frontier.md names its neighbours):
  * FUN_005160d0: thiscall ECX the sample. A null one raises the unrecoverable
    internal error trio (`FUN_00408090` with line 0x211, `FUN_00408a60` with
    the site answer and the empty text at 0x6cc837, then exit(-1)). Otherwise
    under the lock at 0x88174c (`Enter/LeaveCriticalSection` through the import
    slots, left to the stock stubs): `sample_release` (FUN_00516070) on it, the
    list unlink FUN_00516980 with ECX = DAT_0x881808 and EDX = the sample, then
    the debug free FUN_0040b3c0 (sample, ".\\Src\\D2SoundSmp.cpp" at 0x6deaec,
    line 0x21d, tag 0). It returns whatever the free left in EAX.

The six callees are hooked with scripted per-case values; the two Critical-
Section imports keep their stock stubs. The null case stops at the exit hook
(FatalAbort), which is how the real process would end. `--mutation-check`
plants defects in the model and requires each to be caught. Checks game.exe
only: d2d owns its audio side (no counterpart row needed).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5160D0
LINE_CALL = 0x408090       # line in, site answer out; the caller cleans up
REPORT = 0x408A60          # (text, site) reporter, same cleanup
EXIT_THUNK = 0x681E09      # exit(code)
RELEASE = 0x516070         # sample_release, reads ESI
UNLINK = 0x516980          # fastcall list unlink: ECX the head word, EDX the value
FREE = 0x40B3C0            # debug free(ptr, file, line, tag): two stack words
LIST_HEAD = 0x881808       # the global the unlink takes its list from
EMPTY_TEXT = 0x6CC837      # the reporter's empty text
SMP_FILE = 0x6DEAEC        # ".\\Src\\D2SoundSmp.cpp"


class FatalAbort(Exception):
    pass


class Model:
    """The expected call trace and answer from the case.
    The mutation is a planted defect in the model."""

    def __init__(self, script, halted, mutation=None):
        self.script = script          # (site, release_ret, unlink_ret, free_ret)
        self.halted = halted          # the null-this case: stops at exit(-1)
        self.mutation = mutation

    def run(self, sample):
        m = self.mutation
        site, _rel_ret, _unl_ret, fre_ret = self.script
        if self.halted:
            trace = [(LINE_CALL, (0x211,)),
                     (REPORT, (EMPTY_TEXT, 0 if m == "site_not_propagated" else site)),
                     (EXIT_THUNK, (0xFFFFFFFF,))]
            if m == "teardown_runs_on_null":
                return (trace + [(RELEASE, ()), (UNLINK, (LIST_HEAD, sample)),
                                 (FREE, (sample, SMP_FILE, 0x21D, 0))], fre_ret)
            return (trace, None)
        trace = []
        if m != "release_skipped":
            trace.append((RELEASE, ()))
        if m != "unlink_missing":
            head = LIST_HEAD - 4 if m == "unlink_head_wrong" else LIST_HEAD
            trace.append((UNLINK, (head, sample)))
        line = 0x21E if m == "free_line_wrong" else 0x21D
        trace.append((FREE, (sample, SMP_FILE, line, 0)))
        want_ret = 0 if m == "free_ret_dropped" else fre_ret
        return (trace, want_ret)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.script = (0, 0, 0, 0)
        self.trace = []
        for addr, nstack in ((LINE_CALL, 0), (REPORT, 0), (EXIT_THUNK, 0),
                             (RELEASE, 0), (UNLINK, 0), (FREE, 2)):
            self.machine.hook(addr, getattr(self, f"_on_{addr:08x}"), nstack)

    def _on_00408090(self, e):
        self.trace.append((LINE_CALL, tuple(e.arg(i) for i in range(1))))
        return self.script[0]

    def _on_00408a60(self, e):
        self.trace.append((REPORT, tuple(e.arg(i) for i in range(2))))
        return 0

    def _on_00681e09(self, e):
        self.trace.append((EXIT_THUNK, tuple(e.arg(i) for i in range(1))))
        raise FatalAbort()

    def _on_00516070(self, e):
        self.trace.append((RELEASE, ()))
        return self.script[1]

    def _on_00516980(self, e):
        self.trace.append((UNLINK, (e.mu.reg_read(UC_X86_REG_ECX),
                                    e.mu.reg_read(UC_X86_REG_EDX))))
        return self.script[2]

    def _on_0040b3c0(self, e):
        self.trace.append((FREE, (e.mu.reg_read(UC_X86_REG_ECX),
                                  e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1))))
        return self.script[3]


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    cases = [(rng.randrange(0x1_0000, 0x2000_0000), False) for _ in range(3)] + [(0, True)]
    for _ in range(count):
        null = rng.choice((False,) * 9 + (True,))
        sample = 0 if null else rng.randrange(0x1_0000, 0x2000_0000)
        cases.append((sample, null))
    for number, (sample, null) in enumerate(cases):
        script = tuple(rng.randrange(1, 0x1_0000) for _ in range(4))
        rig.script = script
        rig.trace = []
        try:
            got_ret = rig.machine.call(FUNC, ecx=sample, limit=100_000)
        except FatalAbort:
            got_ret = None
        if got_ret is not None and rig.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        want_trace, want_ret = Model(script, null, mutation).run(sample)
        got = (tuple(rig.trace), got_ret)
        if got != (tuple(want_trace), want_ret):
            return (f"case {number} FUN_{FUNC:08x} sample={sample:#x}: "
                    f"got {got!r:.200} != want {(want_trace, want_ret)!r:.200}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count + 4} cases of the D2SoundSmp sample free")
    if args.mutation_check:
        for mutation in ("release_skipped", "unlink_missing", "free_line_wrong",
                         "unlink_head_wrong", "free_ret_dropped", "site_not_propagated",
                         "teardown_runs_on_null"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()