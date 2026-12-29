# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006c4980 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python scmd_apply_pending_switch.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c4980

`scmd_apply_pending_switch` (the gap map's 123 bytes at 0x6c4980, last
instruction the RET 0x8 at 0x6c49f8; ESI the parse state, stack: the text and
the consumed-count out pointer):

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX ; PUSH EBX ; PUSH EDI
    EDI := [EBP+0xc] (the out pointer) ; *out := 0
    EBX := [ESI] (the state's pending switch) ; [ESI] := 0 (cleared either way)
    TEST EBX ; JZ none                    ; nothing pending: answer 1, *out 0
 loop:                                       (record in EBX, text at [EBP+8])
    EAX := text ; EDX := &[EBP-4] ; CALL FUN_006c4820   ; apply the value
    TEST EAX ; JZ fail                    ; the answer is 0 on a failure
    ECX := [EBP-4] (what the apply consumed)
    *out := max signed of (*out, consumed)  ; CMP/JG else move
    EBX := [EBX+4]                        ; the current record's next link
    EAX := EBX > 0 ? EBX : 0              ; SETLE gate on the next link
    PUSH [ESI+0x14]                       ; the state's name length as minimum
    EDI := ESI+4                          ; the state's name[16]
    CALL FUN_006c42E0                     ; the longest same-name record after it
    TEST EAX ; JNZ loop                   ; found: apply to it and go on
 none/found-none: EAX := EBX + 1 (EBX is 0) -> answer 1 ; RET 0x8
 fail: XOR EAX,EAX -> answer 0            ; RET 0x8

So it takes the pending switch out of the state, applies the text to it, then
fans the text out to every later record registered under the same name (the
longest-prefix lookup from each record's next link, with the state's name and
its matched length as the minimum), keeping the largest consumed count; a
failed apply answers 0 right away. storm-cmd.md:129 documents exactly this;
the callers are FUN_006c4a00 at 0x6c4b52 and FUN_006c4bc0 at 0x6c4c2b (XrefsTo
on 2026-12-24), which is why the state's fields have those meanings.

The oracle hooks both helpers - FUN_006c4820 (the type parse, the callback and
the cross-list value copy, nstack 0) and FUN_006c42e0 (the prefix lookup that
walks the record lists, nstack 1) - and scripts their answers: each scripted
apply writes its consumed count through EDX for real, so the function's own
max logic runs as game.exe code. Each case rebuilds one arena block (a
canary fill, the 0x18-byte state at +0 with a pending cell and a name length,
the text pointer at +0x40, an out word pre-filled with garbage at +0x80 and
six record cells at +0x100 whose +4 words form the canonical chain), calls
the function once and diffs the apply log (record, ok), the lookup log
(first-argument, minimum length), the state's head word, the out word and the
answer. Every mutant is caught by a fixed case, so `--count 1` proves the
same as the full run. The mutants: pending_kept, no_pending_zero_answer,
out_not_prezeroed, keep_first_consumed, last_wins, apply_failure_returns_one,
stop_after_first_match, min_len_off_by_one, name_len_wrong_offset,
unsigned_max.

Re-check: Ghidra headless `Disasm 0x6c4980 0x6c4a00`, `XrefsTo 0x6c4980` and
`Disasm 0x6c4820 0x6c4980`.

`d2d` has no counterpart (storm-cmd.md; replaced.tsv:2419 lists this address);
the module's own list helpers have an oracle (tools/emu/scmd_list_helpers.py).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, \
    UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6C4980                  # scmd_apply_pending_switch
APPLY = 0x6C4820                 # apply a value to one record, hooked here
LOOKUP = 0x6C42E0                # longest same-name lookup, hooked here
ARENA_SIZE = 0x200
ARENA_FILL = 0xC7
STATE_OFF = 0x0                  # the 0x18-byte parse state
STATE_LEN_OFF = 0x14             # its matched-length word (name[16] at +0x4)
TEXT_OFF = 0x40                  # the text pointer's target (never parsed here)
OUT_OFF = 0x80                   # the consumed-count out word
CELL_OFF = 0x100                 # six record cells, their +4 a canonical chain
CELL_SIZE = 0x10
N_CELLS = 5
CALL_LIMIT = 2000

MUTATIONS = ("pending_kept", "no_pending_zero_answer", "out_not_prezeroed",
             "keep_first_consumed", "last_wins", "apply_failure_returns_one",
             "stop_after_first_match", "min_len_off_by_one",
             "name_len_wrong_offset", "unsigned_max")

OBSERVABLES = ("applies", "lookups", "state_head", "out", "answer")


def pattern(size, seed):
    """A canary fill whose every byte differs from its neighbours'."""
    return bytes([(seed + 7 * index) & 0xFF for index in range(size)])


def r32(buf, addr):
    return int.from_bytes(buf[addr:addr + 4], "little")


def w32(buf, addr, value):
    buf[addr:addr + 4] = (value & MASK).to_bytes(4, "little")


def signed32(value):
    """The low 32 bits as an x86 signed integer."""
    value &= MASK
    return value - 0x100000000 if value >= 0x80000000 else value


def cell(base, index):
    return base + CELL_OFF + index * CELL_SIZE


def build(base, spec):
    """The arena bytes for one case: canaries, then the state's pending record
    and name length, the six chain cells and a pre-filled out word."""
    buf = bytearray(pattern(ARENA_SIZE, ARENA_FILL))
    pending = spec.get("pending")
    w32(buf, STATE_OFF, cell(base, pending) if pending is not None else 0)
    w32(buf, STATE_LEN_OFF, spec.get("name_len", 0) & MASK)
    for index in range(N_CELLS):
        w32(buf, CELL_OFF + index * CELL_SIZE + 4, cell(base, index + 1))
    w32(buf, OUT_OFF, spec.get("out_init", 0) & MASK)
    return buf


def model(base, spec, mutation=None):
    """The observables from the case and the disassembly alone. The apply and
    lookup scripts drain exactly as the hooks do: an empty script applies (1, 0)
    and answers the lookup with 0."""
    applies = list(spec.get("applies", []))
    lookups = [0 if r is None else cell(base, r)
               for r in spec.get("lookups", [])]
    apply_log = []
    lookup_log = []
    out_val = (spec.get("out_init", 0) & MASK
               if mutation == "out_not_prezeroed" else 0)
    pending = spec.get("pending")
    record = cell(base, pending) if pending is not None else 0
    head = record if mutation == "pending_kept" else 0

    def finish(answer):
        return {"applies": list(apply_log), "lookups": list(lookup_log),
                "state_head": head, "out": out_val & MASK, "answer": answer}

    if record == 0:                               # nothing pending: answer 1
        return finish(0 if mutation == "no_pending_zero_answer" else 1)
    for iteration in range(N_CELLS + len(applies) + len(lookups) + 4):
        ok, consumed = applies.pop(0) if applies else (1, 0)
        apply_log.append((record, bool(ok)))
        if not ok:                                # a failure answers 0 at once
            return finish(1 if mutation == "apply_failure_returns_one" else 0)
        if mutation == "last_wins":
            out_val = consumed & MASK
        elif mutation == "keep_first_consumed" and iteration > 0:
            pass                                  # only the first apply counts
        else:
            compare = (consumed & MASK) if mutation == "unsigned_max" \
                else signed32(consumed)
            keep = out_val > compare if mutation == "unsigned_max" \
                else signed32(out_val) > signed32(compare)
            if not keep:
                out_val = consumed & MASK
        next_link = cell(base, (record - CELL_OFF - base) // CELL_SIZE + 1)
        first_arg = next_link if signed32(next_link) > 0 else 0
        name_len = spec.get("name_len", 0) & MASK
        if mutation == "min_len_off_by_one":
            min_len = (name_len + 1) & MASK
        elif mutation == "name_len_wrong_offset":
            min_len = r32(pattern(ARENA_SIZE, ARENA_FILL), STATE_LEN_OFF)
        else:
            min_len = name_len
        result = lookups.pop(0) if lookups else 0
        lookup_log.append((first_arg, min_len))
        if result == 0:                           # no further same-name record
            return finish(1)
        record = result
        if mutation == "stop_after_first_match" and iteration > 0:
            return finish(1)
    raise RuntimeError("model loop ran away")     # unreachable with our scripts


class Rig:
    """One emulator; each case rebuilds the arena block and calls the function
    once. Both helpers are hooked; the applies' consumed counts go through EDX
    for real so the function's own max logic runs as game.exe code."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = self.machine.alloc(ARENA_SIZE)
        self.apply_log = []
        self.lookup_log = []
        self.apply_script = []
        self.lookup_script = []
        self.machine.hook(APPLY, self.on_apply, 0)
        self.machine.hook(LOOKUP, self.on_lookup, 1)

    def on_apply(self, c):
        """FUN_006c4820's stand-in: logs the record it was handed, writes the
        scripted consumed count through EDX and answers the scripted ok."""
        ebx = c.mu.reg_read(UC_X86_REG_EBX)
        edx = c.mu.reg_read(UC_X86_REG_EDX)
        ok, consumed = self.apply_script.pop(0) if self.apply_script else (1, 0)
        self.machine.w32(edx, consumed)
        self.apply_log.append((ebx, bool(ok)))
        return ok

    def on_lookup(self, c):
        """FUN_006c42e0's stand-in: logs the first record and the minimum
        length and answers the scripted next record."""
        first = c.mu.reg_read(UC_X86_REG_EAX)
        min_len = c.arg(0)
        result = self.lookup_script.pop(0) if self.lookup_script else 0
        self.lookup_log.append((first, min_len))
        return result

    def setup(self, spec):
        self.machine.mu.mem_write(self.base, bytes(build(self.base, spec)))
        self.apply_log = []
        self.lookup_log = []
        self.apply_script = list(spec.get("applies", []))
        self.lookup_script = [0 if r is None else cell(self.base, r)
                              for r in spec.get("lookups", [])]

    def run(self):
        machine = self.machine
        answer = machine.call(FUNC, self.base + TEXT_OFF, self.base + OUT_OFF,
                              regs={"ESI": self.base + STATE_OFF},
                              limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        # two stack arguments, RET 0x8: the frame unwinds back to m.call's base
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return answer

    def observe(self, answer):
        machine = self.machine
        return {"applies": list(self.apply_log), "lookups": list(self.lookup_log),
                "state_head": machine.r32(self.base + STATE_OFF),
                "out": machine.r32(self.base + OUT_OFF),
                "answer": answer & MASK}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    cases = [
        {"pending": None, "name_len": 3, "out_init": 0x5A5ABA,   # nothing pending:
         "applies": [(1, 7)], "lookups": []},                     # answer 1, out 0
        {"pending": 0, "name_len": 7, "out_init": 0x99,           # one record: the
         "applies": [(1, 4)], "lookups": []},                     # apply and a miss
        {"pending": 0, "name_len": 7, "out_init": 0x11,           # the fan-out to
         "applies": [(1, 3), (1, 9), (1, 1)],                     # same-name records
         "lookups": [1, 2]},                                      # keeps the largest
        {"pending": 0, "name_len": 7, "out_init": 0x22,           # a later apply
         "applies": [(1, 5), (0, 2)], "lookups": [1]},            # fails: answer 0
        {"pending": 2, "name_len": 4, "out_init": 0x77,           # the first apply
         "applies": [(0, 8)], "lookups": []},                     # fails: out stays 0
        {"pending": 4, "name_len": 1, "out_init": 0x33,           # a negative count:
         "applies": [(1, -2)], "lookups": []},                    # signed max keeps 0
        {"pending": 1, "name_len": 9, "out_init": 0x44,           # positive then
         "applies": [(1, 6), (1, -3)], "lookups": [2]},           # negative: max is 6
    ]
    return cases


def random_case(rng):
    """A random pending record, fan-out and consumed counts."""
    case = {"name_len": rng.choice((rng.randrange(0, 17), rng.randrange(16, 40))),
            "out_init": rng.randrange(0, 4294967296)}
    if rng.random() < 0.85:
        case["pending"] = rng.randrange(N_CELLS)
    matches = rng.randrange(0, 4)
    case["lookups"] = [rng.randrange(N_CELLS) if rng.random() < 0.8 else None
                       for _ in range(matches)]
    case["applies"] = [(bool(rng.random() > 0.25),
                        rng.choice((rng.randrange(-6, 40),
                                    signed32(rng.randrange(0, 4294967296)))))
                       for _ in range(matches + 2)]
    return case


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
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            answer = rig.run()
            got = rig.observe(answer)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} {brief(case)}: {err}"
        want = model(rig.base, case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} {name}: "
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} scmd_apply_pending_switch")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()