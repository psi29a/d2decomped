# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004043C0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python report_file_wopen.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004043C0

`report_file_wopen` (the gap map's 138 bytes at 0x4043c0, last instruction
RET at 0x404447; one stack word, the path; a `FILE *` or 0 comes back):

    PUSH EBP ; SUB ESP,0x24c ; [EBP-4] := EBP XOR [0x749de0]   ; the cookie
    EAX := [EBP+8]                                            ; the path word
    ESI := [0x6cc29c]                                         ; MultiByteToWideChar's slot
    PUSH 0x104 ; PUSH &[EBP-0x4c] ; PUSH -1 ; PUSH EAX
    PUSH 0 ; PUSH 0xfde9 ; CALL ESI                           ; cp 65001, no flags,
    EAX == 0 -> answer 0                                      ;   the path, NUL-terminated,
                                                              ;   into 260 units at EBP-0x4c
    PUSH 0x20 ; PUSH &[EBP-0x44] ; PUSH -1 ; PUSH 0x6ff97c    ; "w"
    PUSH 0 ; PUSH 0xfde9 ; CALL ESI                           ; into 32 units at EBP-0x44
    result == 0 -> answer 0
    PUSH &[EBP-0x44] ; PUSH &[EBP-0x4c] ; CALL FUN_00685eed   ; the CRT's fopen wrapper:
                                                              ; path first, mode second;
                                                              ; cdecl, the caller pops
    ADD ESP,8 ; cookie check via FUN_00681a48 ; RET 4         ; its EAX is the answer

crash-report.md ("Where the report goes") describes this exact step: the
report file "is ... opened by FUN_004043c0 (both strings to UTF-16, _wfopen
with 'w')". The single caller per XrefsTo on 2026-12-24 is FUN_00401100 at
0x4011d3; the string at 0x6ff97c reads "w" in the image. 0xfde9 is 65001,
the UTF-8 code page crash-report.md names for the same conversion elsewhere.

Hook rationale: the MultiByteToWideChar import slot [0x6cc29c] = 0x7f0005f0
is replaced per case with a handler that logs (codepage, flags, source,
length, size) and writes a scripted UTF-16 payload plus NUL into the
destination when its answer is nonzero - the two destinations are the stack
buffers, so the payloads, not pointers, are what fopen can observe. FUN_00685eed
is hooked as a leaf with no popped words (its body only forwards to 0x685e27
and cleans its own pushes; the caller pops the two arguments itself), logging
the strings decoded from both buffers and answering a scripted FILE *. The
cookie check at FUN_00681a48 runs as game.exe's own code. Observables: the
ordered event log and the answer. Fixed cases cover the full open, a failing
first conversion, a failing second one, an empty path, a longer path and a
null FILE *; random cases vary every planted value within those shapes. Every
mutant is caught by a fixed case, so `--count 1` proves the same as the full
run. The mutants: path_fail_ignored, mode_fail_ignored, cp_wrong,
flags_wrong, count_not_minus_one, path_size_swap, mode_src_wrong,
fopen_arg_order, early_ret_one, success_returns_zero.

Re-check: Ghidra headless `Disasm 0x4043C0 0x40444A`, `XrefsTo 0x4043C0`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4043C0                  # report_file_wopen
MBWC_SLOT = 0x7F0005F0           # the MultiByteToWideChar import slot [0x6cc29c] holds
MODE_LITERAL = 0x6FF97C          # the "w" string in the image
CODEPAGE = 0xFDE9                # 65001, UTF-8
PATH_UNITS = 0x104               # the path conversion's size
MODE_UNITS = 0x20                # the mode conversion's size
FOPEN = 0x685EED                 # the CRT's fopen wrapper, cdecl with no popping
ARENA_SIZE = 0x400               # where each case plants its path string
CALL_LIMIT = 20000

MUTATIONS = ("path_fail_ignored", "mode_fail_ignored", "cp_wrong",
             "flags_wrong", "count_not_minus_one", "path_size_swap",
             "mode_src_wrong", "fopen_arg_order", "early_ret_one",
             "success_returns_zero")

OBSERVABLES = ("events", "ret")


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    cp = CODEPAGE if mutation != "cp_wrong" else 0xFDE8
    flags = 1 if mutation == "flags_wrong" else 0
    length = 0 if mutation == "count_not_minus_one" else MASK

    path_units = MODE_UNITS if mutation == "path_size_swap" else PATH_UNITS
    events.append(("mbwc", (cp, flags, case["path"] & MASK, length, path_units)))
    first_ok = case["r_path"] != 0 or mutation == "path_fail_ignored"
    if not first_ok:
        return {"events": tuple(events), "ret": 1 if mutation == "early_ret_one" else 0}

    mode_src = MODE_LITERAL + 1 if mutation == "mode_src_wrong" else MODE_LITERAL
    events.append(("mbwc", (cp, flags, mode_src, length, MODE_UNITS)))
    second_ok = case["r_mode"] != 0 or mutation == "mode_fail_ignored"
    if not second_ok:
        return {"events": tuple(events), "ret": 1 if mutation == "early_ret_one" else 0}

    opened = (case["w_mode"], case["w_path"]) if mutation == "fopen_arg_order" \
        else (case["w_path"], case["w_mode"])
    events.append(("fopen", opened))
    ret = case["file"] & MASK
    return {"events": tuple(events), "ret": 0 if mutation == "success_returns_zero" else ret}


def plan(base, path, r_path, w_path, r_mode, w_mode, file_value):
    """Plant one shape: the ASCII path in the arena and every scripted answer."""
    pointer = (base + 0x100) & MASK
    return {"path": pointer, "text": path, "r_path": r_path & MASK,
            "w_path": w_path, "r_mode": r_mode & MASK, "w_mode": w_mode,
            "file": file_value & MASK}


def fixed_cases(base):
    """The covering configurations; see the module docstring."""
    return [
        plan(base, "ab", 3, "AB", 2, "W", 0xF1E5),     # the full open, ret the FILE *
        plan(base, "cd", 0, "", 4, "EF", 0x33),        # the first conversion fails
        plan(base, "ef", 4, "EF", 0, "", 0x77),        # the second conversion fails
        plan(base, "", 1, "", 1, "w", 0xBEEF),         # an empty path still opens
        plan(base, "xyz", 2, "XYZ", 5, "w", 0x1234),   # a longer path
        plan(base, "gh", 7, "GH", 9, "w", 0),          # fopen itself fails: ret 0
    ]


def random_case(rng, base):
    """A random shape within the bounds the fixed cases cover."""
    alphabet = "abcdefXYZ"
    path = "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 4)))
    wide = "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 4)))
    return plan(base, path, rng.randrange(0, 8), wide.upper(),
                rng.randrange(0, 8), wide.lower() or "w", rng.getrandbits(32))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def wide_string(machine, address, limit=64):
    """Decode the UTF-16 units at address until their NUL."""
    out = []
    while len(out) < limit:
        unit = machine.r16(address + 2 * len(out))
        if unit == 0:
            break
        out.append(chr(unit))
    return "".join(out)


class Rig:
    """One emulator; each case zeroes the arena, replants its string and
    answers the scripted values. The import slot is replaced per run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.script = {}
        machine = self.machine
        machine.hook(FOPEN, self.on_fopen, 0)
        self.base = machine.alloc(ARENA_SIZE) & MASK

    def on_mbwc(self, machine):
        """MultiByteToWideChar: log the conversion's shape and answer the
        script, writing the payload into the destination when it succeeds."""
        args = [machine.arg(i) & MASK for i in range(6)]
        cp, flags, src, length, dst, size = args
        self.events.append(("mbwc", (cp, flags, src, length, size)))
        if src == self.script["path"] & MASK:
            answer, payload = self.script["r_path"], self.script["w_path"]
        else:
            answer, payload = self.script["r_mode"], self.script["w_mode"]
        if answer:
            for unit, ch in enumerate(payload + "\0"):
                machine.w32(dst + 2 * unit, ord(ch))   # one UTF-16 unit per write
        return (answer, 6)

    def on_fopen(self, machine):
        """The CRT's fopen wrapper: log both strings decoded from the stack
        buffers and answer the scripted FILE *."""
        self.events.append(("fopen", (wide_string(machine, machine.arg(0)),
                                      wide_string(machine, machine.arg(1)))))
        return self.script["file"] & MASK

    def setup(self, case):
        """Zero the arena, plant this case's path bytes and script."""
        machine = self.machine
        self.events = []
        self.script = case
        for offset in range(0, ARENA_SIZE, 4):
            machine.w32(self.base + offset, 0)
        data = case["text"].encode("ascii") + b"\0"
        machine.mu.mem_write(case["path"], data)
        self.machine.slots[MBWC_SLOT] = ("MultiByteToWideChar", self.on_mbwc)

    def run(self, case):
        """Call FUN_004043C0 with the path in its one stack word and check it
        returns cleanly; the answer is a FILE * or 0."""
        machine = self.machine
        eax = machine.call(FUNC, case["path"], limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return {"events": tuple(self.events), "ret": eax & MASK}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.base)
    while len(cases) < count:
        cases.append(random_case(rng, rig.base))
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} report_file_wopen")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()