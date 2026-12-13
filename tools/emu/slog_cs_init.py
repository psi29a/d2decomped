# SPDX-License-Identifier: GPL-3.0-or-later
"""The SLog critical-section initialiser of game.exe 1.14d, against a model from
its disassembly.

Run: cd tools/emu && .venv/bin/python slog_cs_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00420040

`FUN_00420040` (34 bytes, 0x420040..0x420063) takes no arguments and writes
nothing of its own. It loads the `InitializeCriticalSection` import word
`[0x6cc210]` into EBX once, then calls it four times with the pointer
`0x779238 + k * 0x18` for k = 0..3:

    00420040  PUSH EBX
    00420041  MOV EBX,dword ptr [0x006cc210]
    00420047  PUSH ESI
    00420048  PUSH EDI
    00420049  MOV ESI,0x779238
    0042004e  MOV EDI,0x4
    00420053  PUSH ESI
    00420054  CALL EBX
    00420056  ADD ESI,0x18
    00420059  SUB EDI,0x1
    0042005c  JNZ 0x00420053
    0042005e  POP EDI / POP ESI / POP EBX / RET

The four sections are the ones `slog_unlock` (FUN_0041fce0) later leaves through
`LeaveCriticalSection(0x779238 + index * 0x18)`; `storm_init` (FUN_0041bee0, the
sole caller per XrefsTo on 2026-12-13) calls this between the memory-protection
section init and the power-of-10 table build (source-storm-init.md). The callee
cleans the one pushed word itself — the call site has no `ADD ESP` — so the hook
answers with a stack delta of 1, exactly like emu's own default stub.

The observable of a case is therefore the four logged calls (the import slot's
name, the pointer passed and the return address on the stack at entry) plus the
EAX the function returns: nothing reloads EAX after the loop, so it keeps the
last answer the hook gave. The 0x40 bytes around 0x779238 are checked unchanged;
the body makes no writes of its own, and a stub that touched them would show up
as dirty.

tools/emu/slog_cs_init.py runs against game.exe 1.14d; the hook's answer per call
varies with the case seed so a model that dropped or reordered the propagation of
that value fails. Six mutants are planted in the model only (`loop_count_off_by_one`,
`section_step_wrong`, `table_base_shifted`, `import_word_swapped`,
`advance_before_call`, `final_answer_dropped`); every fixed case alone fires each
of them, so a single-case run covers the set.

Trace date: 2026-12-13.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const

import emu

UC_X86_REG_ESP = unicorn.x86_const.UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x420040                # the initialiser itself; no arguments, RET with nothing pushed back
IMPORT_WORD = 0x6CC210         # the InitializeCriticalSection slot (pe.DIRECTORY_ENTRY_IMPORT agrees)
CS_BASE = 0x779238             # first of the four SLog sections
STRIDE = 0x18                  # CRITICAL_SECTION size as SLog uses it (slog_unlock: base + index*0x18)
CALL_COUNT = 4
CALL_RETADDR = 0x420056        # the word after CALL EBX, on the stack at every stub entry
SENTINEL = 0xA5


def _fill(n):
    return bytes([SENTINEL]) * n


class Case:
    """One run: junk incoming registers (the body reads none) and the four answers."""

    def __init__(self, rng):
        self.junk_ecx = rng.randrange(1 << 32)
        self.junk_edx = rng.randrange(1 << 32)
        self.replies = tuple(rng.randrange(1 << 32) for _ in range(CALL_COUNT))


class Rig:
    """One emulator per case, with the import word's stub logging each call."""

    def __init__(self, exe):
        self.exe = str(exe)
        e = emu.Emu(exe)
        slot = e.r32(IMPORT_WORD)
        name, _ = e.slots.get(slot) or (None, None)
        if name != "InitializeCriticalSection":
            raise SystemExit(f"the word at {IMPORT_WORD:#x} is not InitializeCriticalSection but {name!r}")
        self.slot_name = name
        e.mu.mem_write(CS_BASE - 0x40, _fill(0x40))          # sentinel: the body must not write here
        e.mu.mem_write(CS_BASE + STRIDE * CALL_COUNT, _fill(0x40))
        self.e = e
        self.calls = []
        self.case = None
        self.reply_index = 0

        def handler(e):
            ptr = e.arg(0)
            retaddr = e.r32(e.mu.reg_read(UC_X86_REG_ESP))
            self.calls.append((self.slot_name, ptr, retaddr))
            reply = self.case.replies[self.reply_index]
            self.reply_index += 1
            return reply, 1                      # cdecl: the callee pops its one word

        e.slots[slot] = (self.slot_name, handler)

    def run(self, case):
        self.case = case
        self.calls = []
        self.reply_index = 0
        eax = self.e.call(FUNC, ecx=case.junk_ecx, edx=case.junk_edx, limit=10_000)
        dirty = self.e.read(CS_BASE - 0x40, 0x20) != _fill(0x20) or \
            self.e.read(CS_BASE + STRIDE * CALL_COUNT, 0x20) != _fill(0x20)
        return {"trace": tuple(self.calls), "eax": eax, "dirty": dirty}


# ---- the model ----------------------------------------------------------------


def model_case(case, mutation=None):
    """The four logged calls and the returned EAX FUN_00420040 should produce."""
    count = CALL_COUNT - 1 if mutation == "loop_count_off_by_one" else CALL_COUNT
    stride = 0x1C if mutation == "section_step_wrong" else STRIDE
    base = CS_BASE + 0x28 if mutation == "table_base_shifted" else CS_BASE
    name = "GetCurrentThreadId" if mutation == "import_word_swapped" else "InitializeCriticalSection"
    trace = []
    for k in range(count):
        ptr = base + (k + 1) * stride if mutation == "advance_before_call" else base + k * stride
        trace.append((name, ptr, CALL_RETADDR))
    eax = 0 if mutation == "final_answer_dropped" else case.replies[count - 1]
    return tuple(trace), eax


MUTATIONS = (
    "loop_count_off_by_one", "section_step_wrong", "table_base_shifted",
    "import_word_swapped", "advance_before_call", "final_answer_dropped",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = [Case(random.Random(seed ^ 0x1234)), Case(random.Random(seed ^ 0x9ABC))]
    while len(cases) < count:
        cases.append(Case(rng))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want_trace, want_eax = model_case(case, mutation)
        if got["trace"] != want_trace:
            first = next((k for k, (g, w) in enumerate(zip(got["trace"], want_trace)) if g != w),
                         min(len(got["trace"]), len(want_trace)))
            return (f"case {number} FUN_{FUNC:08x}: trace[{first}] got={got['trace'][first:first+1]} "
                    f"want={want_trace[first:first+1]}")
        if got["eax"] != want_eax:
            return f"case {number} FUN_{FUNC:08x}: eax got={got['eax']:#x} want={want_eax:#x}"
        if got["dirty"]:
            return f"case {number} FUN_{FUNC:08x}: the window around 0x779238 is dirty"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    data = exe.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()