# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00517332 (archive_open_with_retry) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python archive_open_with_retry.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00517332

FUN_00517332 (`0x517332..0x5173ab`, fastcall ECX and EDX plus two stack words,
`RET 0x8`) is the primary-archive open with a caller-driven retry. The debug
allocator runs once with the stack dwords 0x20a and 0, ECX 0x108 and EDX the
`.\\SRC\\Archive.cpp` tag at `0x6debb8`; word +0 of the block starts as 0 and
the sub-object at +4 goes to the open. Then, per attempt:

1. FUN_00517299 receives the saved ECX, the second stack word and the saved EDX
   (in that push order) with EAX pointing at record +4; it self-cleans its three
   words (`ret 0xc`), so the hook pops them. Its answer lands at +0 of the block.
2. A nonzero answer returns the block. Otherwise a zero first stack word ends the
   function in the failure path, and a nonzero callback address runs as
   `CALL [arg]`; cb returning 0 also fails, otherwise Sleep(100) through the IAT
   at `0x6cc258` (stdcall, so its stub pops one word) and the open repeats.

The failure path frees with 0x21a and returns 0; no cookie is checked here.

## The oracle

Every callee is replaced by a recorder whose answers are scripted per attempt:
the allocator hands back a junk-filled block, FUN_00517299 reports a scripted
answer while popping its three words, the callback reports a scripted answer,
Sleep records its milliseconds and pops one word, and the free records its tag.

Fixed cases cover an immediate success; a missing callback with a failed open;
a callback that lets one retry through before failing; and a retry that ends in
success. Random cases re-roll the values and pick one of those shapes.

`--mutation-check` flips one expectation per defect; case 0 catches each alone:
`alloc_size_wrong`, `open_args_swapped`, `handle_not_stored`,
`sleep_on_success`, `free_on_success`, `callback_always_called`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x517332
ALLOC = 0x40B380            # debug allocator; hooked, records tag and size words
FREE = 0x40B3C0             # its free counterpart; self-cleans (ret 8), pops two
PRIMARY_OPEN = 0x517299     # the primary open; self-cleans (ret 0xc), pops three
SLEEP_IAT = 0x6CC258        # Sleep's IAT slot, read post-init to find the stub
TAG_ADDR = 0x6DEBB8         # ".\\SRC\\Archive.cpp", what EDX carries at both alloc and free
ALLOC_ECX = 0x108           # the size word ECX says at the alloc
RECORD_SIZE = 0x20A         # the first stack word of the alloc call
FAIL_TAG = 0x21A            # the tag word on the failure free
SLEEP_MS = 100              # the milliseconds Sleep is pushed
MAX_ATTEMPTS = 64           # oracle-side guard for a case whose script never ends
CALL_LIMIT = 5000

VALUES = {"ecx": 0x1A2B3C4D, "edx": 0x5E6F7081, "s2": 0x20212223}


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00517332 on game.exe with every callee replaced by a recorder."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.sleep_addr = _u32(self.machine.r32(SLEEP_IAT))
        # the callback target: an import slot works, its handler is replaced below
        self.cb_addr = next(a for a, (n, _) in self.machine.slots.items() if n == "GetFileAttributesA")
        self.open_script = []
        self.cb_script = []
        self.attempts = 0
        self.cbs = 0
        self.calls = []            # one record per case

    def install(self):
        m = self.machine

        def alloc(e):
            a0, a1 = _u32(e.arg(0)), _u32(e.arg(1))
            ecx = _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))
            edx = _u32(e.mu.reg_read(emu.UC_X86_REG_EDX))
            block = _u32(m.alloc(RECORD_SIZE, zero=False))
            m.mu.mem_write(block, b"\xCC" * RECORD_SIZE)   # junk so each written word shows
            self.calls.append(("alloc", a0, a1, ecx, edx, block))
            return block

        def primary(e):
            args = tuple(_u32(e.arg(i)) for i in range(3))
            eax = _u32(e.mu.reg_read(emu.UC_X86_REG_EAX))
            answer = self.open_script[min(self.attempts, len(self.open_script) - 1)]
            self.attempts += 1
            self.calls.append(("open", args, eax, answer))
            return answer

        def cb(e):
            self.cbs += 1
            answer = self.cb_script[min(self.cbs - 1, len(self.cb_script) - 1)] if self.cb_script else 0
            self.calls.append(("cb", answer))
            return (answer, 0)      # slot handler: the caller cleans up its own frame here

        def sleep(e):
            self.calls.append(("sleep", _u32(e.arg(0))))
            return (0, 1)          # stdcall: the stub pops the milliseconds itself

        def free(e):
            args = (_u32(e.arg(0)), _u32(e.arg(1)),
                    _u32(e.mu.reg_read(emu.UC_X86_REG_ECX)),
                    _u32(e.mu.reg_read(emu.UC_X86_REG_EDX)))
            self.calls.append(("free", args))
            return 0

        m.hook(ALLOC, alloc, 2)
        m.hook(PRIMARY_OPEN, primary, 3)   # ret 0xc: the stub pops its three words
        m.hook(FREE, free, 2)              # ret 8: the stub pops its two words
        m.slots[self.sleep_addr] = ("Sleep", sleep)
        m.slots[self.cb_addr] = ("GetFileAttributesA", cb)

    def run_case(self, case):
        """Script the answers, call the function and hand back its recorded calls."""
        self.open_script = list(case["opens"])
        self.cb_script = list(case["callbacks"])
        self.attempts = 0
        self.cbs = 0
        self.calls.clear()
        ret = self.machine.call(
            FUNC, case["cb_ptr"], VALUES["s2"],
            ecx=VALUES["ecx"], edx=VALUES["edx"],
            regs={"ecx": VALUES["ecx"], "edx": VALUES["edx"]}, limit=CALL_LIMIT)
        if self.machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return _u32(ret), list(self.calls)


def simulate(case):
    """Replays the game's own control flow over the scripted answers."""
    opens, callbacks = case["opens"], case["callbacks"]
    cbs = sleeps = 0
    for attempt in range(MAX_ATTEMPTS):
        answer = opens[min(attempt, len(opens) - 1)] if opens else 0
        if answer != 0:
            return {"success": True, "attempts": attempt + 1, "cbs": cbs, "sleeps": sleeps, "frees": 0, "handle_word": answer}
        if case["cb_ptr"] == 0:
            return {"success": False, "attempts": attempt + 1, "cbs": 0, "sleeps": 0, "frees": 1, "handle_word": answer}
        cbs += 1     # noqa: SIM113 - not a loop index; it selects the scripted answer
        cb_answer = callbacks[min(cbs - 1, len(callbacks) - 1)] if callbacks else 0
        if cb_answer == 0:
            return {"success": False, "attempts": attempt + 1, "cbs": cbs, "sleeps": sleeps, "frees": 1, "handle_word": answer}
        sleeps += 1     # noqa: SIM113 - not a loop index; it counts the scripted waits
    raise SystemExit("case ran past MAX_ATTEMPTS without ending")


def make_case(opens, callbacks, cb_live, cb_ptr):
    return {"opens": list(opens), "callbacks": list(callbacks),
            "cb_ptr": cb_ptr if cb_live else 0}

FIXED_CASES = [
    ([0x13579BDF], [], False),                    # an immediate success
    ([0], [], False),                             # failed open, no callback: straight to the free path
    ([0, 0], [1, 0], True),                       # one retry through the callback, then failure
    ([0, 0x2468ACEF], [1], True),                 # one retry through the callback, then success
]


def case_from(fixed, rng, cb_ptr):
    if fixed is not None:
        return make_case(fixed[0], fixed[1], fixed[2], cb_ptr)
    opens, callbacks, cb_live = FIXED_CASES[rng.randrange(len(FIXED_CASES))]
    handle = rng.randrange(1, 0xFFFFFF) | 1
    varied = [handle if h else h for h in opens]      # nonzero answers vary per case
    return make_case(varied, callbacks, cb_live, cb_ptr)


MUTATIONS = {   # one flipped expectation each; case 0 catches every one alone
    "alloc_size_wrong": lambda exp: {**exp, "ecx_at_alloc": 0},
    "open_args_swapped": lambda exp: {**exp, "swap_open_args": True},
    "handle_not_stored": lambda exp: {**exp, "handle_word": 0},
    "sleep_on_success": lambda exp: {**exp, "sleeps": exp["sleeps"] + 1},
    "free_on_success": lambda exp: {**exp, "frees": 1},
    "callback_always_called": lambda exp: {**exp, "cbs": max(exp["cbs"], 1)},
}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES))
    for number in range(total):
        case = case_from(FIXED_CASES[number] if number < len(FIXED_CASES) else None, rng, rig.cb_addr)
        exp = MUTATIONS[mutation](simulate(case)) if mutation else simulate(case)

        ret, calls = rig.run_case(case)
        problems = []
        m = rig.machine

        allocs = [c for c in calls if c[0] == "alloc"]
        if len(allocs) != 1:
            problems.append(f"{len(allocs)} allocs != 1")
        else:
            _, a0, a1, ecx, edx, _ = allocs[0]
            if a0 != RECORD_SIZE or a1 != 0:
                problems.append(f"alloc stack words ({a0:#x}, {a1:#x}) != (0x20a, 0)")
            if exp.get("ecx_at_alloc", ALLOC_ECX) != ecx:
                problems.append(f"alloc ECX {ecx:#x} != expected {exp.get('ecx_at_alloc', ALLOC_ECX):#x}")
            if edx != TAG_ADDR:
                problems.append(f"alloc tag {edx:#x} != {TAG_ADDR:#x}")
        record = allocs[0][5] if len(allocs) == 1 else 0

        opens = [c for c in calls if c[0] == "open"]
        if len(opens) != exp["attempts"]:
            problems.append(f"{len(opens)} opens != expected {exp['attempts']}")
        want_args = (VALUES["ecx"], VALUES["s2"], VALUES["edx"])
        if exp.get("swap_open_args"):
            want_args = (want_args[0], want_args[2], want_args[1])
        for i, c in enumerate(opens[:exp["attempts"]]):
            if tuple(c[1]) != want_args:
                problems.append(f"open {i} args {tuple(hex(v) for v in c[1])} != expected")
            if c[2] != _u32(record + 4):
                problems.append(f"open {i} EAX points at {c[2]:#x}, not record+4")

        cb_calls = [c for c in calls if c[0] == "cb"]
        sleeps = [c for c in calls if c[0] == "sleep"]
        if len(cb_calls) != exp["cbs"]:
            problems.append(f"{len(cb_calls)} callback runs != expected {exp['cbs']}")
        if len(sleeps) != exp["sleeps"]:
            problems.append(f"{len(sleeps)} sleeps != expected {exp['sleeps']}")
        for c in sleeps:
            if c[1] != SLEEP_MS:
                problems.append(f"Sleep got {c[1]} != {SLEEP_MS}")

        frees = [c for c in calls if c[0] == "free"]
        if len(frees) != exp["frees"]:
            problems.append(f"{len(frees)} frees != expected {exp['frees']}")
        elif frees:
            tag, zero, ecx, edx = frees[0][1]
            if (tag, zero, ecx, edx) != (FAIL_TAG, 0, record, TAG_ADDR):
                problems.append("the failure free carries the wrong words")

        stored = _u32(m.r32(record)) if record else None
        if exp["handle_word"] != stored:
            problems.append(f"record word +0 holds {stored} != expected handle {exp['handle_word']}")
        if (ret == record) != exp["success"]:
            problems.append(f"returned {ret:#x} as a {'success' if exp['success'] else 'failure'}")

        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()