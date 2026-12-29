# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00503410 (cof_cache_release) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python cof_cache_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00503410

`FUN_00503410` (`0x503410..0x5034a9`, `RET 0x4`; the gap map lists it as 156
bytes) takes one cache entry out of the COF cache and frees it. ESI is the entry,
the stack word its flag; the fields come from `cof_cache_get` (`FUN_00503340`,
names.tsv:1856), which puts a new entry first in `DAT_0087e83c` with 0x20 bytes:
+0 references, +4 mode, +8 token, +0xc weapon class, +0x10 the sub-object it
passes to `FUN_00503250`, +0x14 that call's answer (the COF), +0x18 next and
+0x1c previous. From `Disasm.java 0x503410..0x5034b0` on 2026-12-22:

    00503413  a null entry is fatal at line 0x455 through the assert trio
              (0x408090, 0x408a60 with the empty file name at 0x6cc837,
              FUN_00681e09(-1))
    00503436  `CMP dword ptr [0x0087e83c],0 / JZ` — an empty cache leaves the run:
              nothing is freed and no link is touched, whatever the entry holds
    0050343f  one reference less (`ADD dword ptr [ESI],-1`) and a signed test:
              while the count is above zero the run stops there, the write kept
    00503447  with the flag word non-zero the COF at `+0x14` goes through the debug
              free (".\\Src\\D2Comp.cpp" line 0x461) and that field is zeroed
    00503472  the entry then leaves its cache: no previous means it was first, so
              the head becomes its next and that next loses its previous; no next
              means it was last, so its previous loses its next; otherwise the two
              neighbours point at each other
    0050349f  finally the entry itself goes through the same debug free with line
              0x47a

`XrefsTo 0x503410` lists one call site, `0x5041fe` in `composite_release`
(`FUN_005041b0`, composite-release.md), which passes flag 1 for every node of a
composite's chain. src-frontier.md:124 describes this as "one reference less; at
none, the COF freed when the flag is set". What that release does to the cache —
including the entry it does not free while the cache reads empty, and a reference
count already below zero — is what this reads.

## The oracle

Every callee is hooked: the debug free records each block with its tag and both of
its words, and the fatal trio records the assert line, the report pair and the
`-1`, diverting so the run ends where the real exit would not return. The entry
graph is built in game.exe from the case — a chain of entries plus an optional
entry that belongs to no chain — and after the call the whole allocation and the
cache head are read back. The observables are therefore the ordered frees together
with every word of the cache, which is where the link surgery shows. Eleven fixed
cases cover a middle release, the first and the last entry, a single one, an entry
kept by its second reference, a negative count, the flag off, an entry that no
chain holds, an empty cache with work waiting on it, a count that only another
field disagrees with and the null entry. Random cases draw chain lengths up to
three, counts from below zero upwards, both flags and both COF states.
`--mutation-check` plants twelve model defects and requires a run to catch one:
`the_reference_test_is_unsigned`, `the_reference_count_comes_from_another_field`,
`the_reference_count_keeps_its_value`, `the_empty_cache_check_is_dropped`,
`the_previous_and_next_are_swapped`, `the_head_case_clears_nothing_after_it`,
`the_tail_case_leaves_the_previous_entry_pointing_at_it`,
`the_global_takes_the_previous_entry`, `the_cof_is_freed_whatever_the_flag`,
`the_cof_field_keeps_its_pointer`, `the_cof_free_takes_the_entry_itself` and
`the_cof_and_the_entry_are_freed_in_the_other_order`.

d2d's frontend has no COF cache of its own (src-frontier.md), so nothing here is
ported; run it with `cd tools/emu && ./.venv/bin/python cof_cache_release.py --exe
/path/to/game.exe`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x503410            # cof_cache_release: ESI an entry, one stack flag word, RET 4
SMEM_FREE = 0x40B3C0       # the debug free: its block in ECX and two words it pops
ASSERT_CALL = 0x408090     # hands back its [ESP]: the caller's return address
REPORT = 0x408A60          # the diagnostic pair (file name and call site)
FATAL_EXIT = 0x681E09      # FUN_00681e09; the stand-in diverts to RET_MAGIC
CACHE_HEAD = 0x87E83C      # DAT_0087e83c: the head of the COF cache
FILE_TAG = 0x6DCC20        # ".\Src\D2Comp.cpp"
EMPTY_FILE_ARG = 0x6CC837  # the empty file name the report pair carries
RET_SITE = 0x503421        # the assert helper's answer: its caller calls the report from here
REFS = 0                   # +0: how many composites hold this entry
MODE = 4                   # +4: the mode the cache is keyed by
COF_FIELD = 0x14           # +0x14: the COF FUN_00503250 gave for this entry
NEXT = 0x18                # +0x18: the next entry, or none when this one is last
PREV = 0x1C                # +0x1c: the previous entry, or none when this one is first
ENTRY_SIZE = 0x20          # what cof_cache_get allocates per entry
LINE_COF = 0x461           # D2Comp.cpp line of the COF free
LINE_ENTRY = 0x47A         # and of the entry's own
FATAL_LINE = 0x455         # a null entry
CALL_LIMIT = 2000
NEG1 = 0xFFFF_FFFF         # what -1 looks like once recorded through a word


class CaseFailure(RuntimeError):
    """A run could not produce its words."""


def _u32(value):
    return value & 0xFFFFFFFF


def s32(value):
    plain = _u32(value)
    return plain - 0x1_0000_0000 if plain >> 31 else plain


class Rig:
    """Runs FUN_00503410 on game.exe with the debug free and the fatal trio recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []

    def install(self):
        machine = self.machine

        def assert_call(e):
            site = e.r32(e.mu.reg_read(emu.UC_X86_REG_ESP))     # the real helper's own answer
            self.events.append(("assert", machine.arg(0)))
            return site

        def report(e):
            self.events.append(("report", machine.arg(0), machine.arg(1)))
            return 0

        def fatal(e):
            self.events.append(("exit", e.arg(0) & 0xFFFF_FFFF))
            e.w32(e.mu.reg_read(emu.UC_X86_REG_ESP), emu.RET_MAGIC)     # the real one never returns
            return 0xF00D_BEEF

        def free(e):
            self.events.append(("free", e.mu.reg_read(UC_X86_REG_ECX),
                                e.mu.reg_read(UC_X86_REG_EDX), machine.arg(0), machine.arg(1)))
            return 1

        machine.hook(ASSERT_CALL, assert_call, 0)
        machine.hook(REPORT, report, 0)
        machine.hook(FATAL_EXIT, fatal, 1)
        machine.hook(SMEM_FREE, free, 2)


def layout(machine, case):
    """Deterministic addresses for the slots this case builds: the chain plus one spare."""
    base = machine.alloc((len(case["chain"]) + 1) * ENTRY_SIZE)
    return [base + index * ENTRY_SIZE for index in range(len(case["chain"]) + 1)]


def build(machine, case):
    """Fill those slots and the cache head, and hand back the words that describes.

    The spare slot is an entry no chain holds when the case asks for one: its two
    links point into the chain either way, which is what a stale entry looks like.
    """
    slots = layout(machine, case)
    machine.mu.mem_write(slots[-1], b"\0" * ENTRY_SIZE)
    words = {CACHE_HEAD: 0}
    for index in range(len(slots)):
        spec = case["chain"][index] if index < len(case["chain"]) else None
        address = slots[index]
        machine.mu.mem_write(address, b"\0" * ENTRY_SIZE)
        refs, cof = spec if spec else (case["spare_refs"], case["spare_cof"])
        values = {REFS: _u32(refs), MODE: 0x100 + index, MODE + 4: 0x200 + index,
                  MODE + 8: 0x300 + index, MODE + 0xC: 0x400 + index,
                  COF_FIELD: _u32(cof), NEXT: 0, PREV: 0}
        if case.get("mode"):
            values[MODE] = case["mode"]
        for offset, value in values.items():
            machine.w32(address + offset, value)
            words[address + offset] = _u32(value)

    chain = slots[:len(case["chain"])]
    for index, address in enumerate(chain):
        nxt = chain[index + 1] if index + 1 < len(chain) else 0
        previous = chain[index - 1] if index else 0
        machine.w32(address + NEXT, nxt)
        machine.w32(address + PREV, previous)
        words[address + NEXT], words[address + PREV] = nxt, previous

    if case["spare_linked"] and len(slots) > 1:
        spare = slots[-1]
        nxt = chain[0] if chain else 0
        previous = chain[-1] if chain else 0
        machine.w32(spare + NEXT, nxt)
        machine.w32(spare + PREV, previous)
        words[spare + NEXT], words[spare + PREV] = nxt, previous

    head = 0 if case["cache_empty"] or not case["chain"] else chain[0]
    machine.w32(CACHE_HEAD, head)
    words[CACHE_HEAD] = head
    return words, slots


def release(words, case, target, claim=None):
    """The faithful transcription of 0x503410..0x5034a9 over one word store.

    ``target`` is the entry's address in game.exe, or none for a null one. Returns
    the ordered calls with what they are handed, the cache words as they should read
    afterwards, and the head the cache should be left at.
    """
    after = dict(words)
    flag = case["flag"]

    if target == 0:
        return ([("assert", FATAL_LINE), ("report", EMPTY_FILE_ARG, RET_SITE), ("exit", NEG1)],
                after, words[CACHE_HEAD])

    head = words[CACHE_HEAD]
    if head == 0 and claim != "the_empty_cache_check_is_dropped":
        return ([], after, head)                          # an empty cache stops the run here

    references = s32(after[target + REFS])
    count = references - (0 if claim == "the_reference_count_keeps_its_value" else 1)
    if claim == "the_reference_count_comes_from_another_field":
        count = s32(after[target + MODE]) - 1
    keeps_it = ((_u32(count) > 0) if claim == "the_reference_test_is_unsigned" else (count > 0))
    if claim != "the_reference_count_keeps_its_value":
        after[target + REFS] = _u32(count)
    if keeps_it:
        return ([], after, head)

    previous = after[target + PREV]
    nxt = after[target + NEXT]
    if claim == "the_previous_and_next_are_swapped":
        previous, nxt = nxt, previous

    events = []
    cof_block = target if claim == "the_cof_free_takes_the_entry_itself" else after[target + COF_FIELD]
    frees_cof = flag != 0 or claim == "the_cof_is_freed_whatever_the_flag"
    swap_order = claim == "the_cof_and_the_entry_are_freed_in_the_other_order"
    cof_free = ("free", cof_block, FILE_TAG, LINE_COF, 0)
    if frees_cof:
        if claim != "the_cof_field_keeps_its_pointer":
            after[target + COF_FIELD] = 0
        if not swap_order:
            events.append(cof_free)

    if previous == 0:
        after[CACHE_HEAD] = previous if claim == "the_global_takes_the_previous_entry" else nxt
        if claim != "the_head_case_clears_nothing_after_it" and nxt != 0:
            after[nxt + PREV] = 0
    elif nxt == 0:
        if claim != "the_tail_case_leaves_the_previous_entry_pointing_at_it":
            after[previous + NEXT] = 0
    else:
        after[previous + NEXT] = nxt
        after[nxt + PREV] = previous

    entry_free = ("free", target, FILE_TAG, LINE_ENTRY, 0)
    if swap_order and frees_cof:
        events.append(entry_free)
        events.append(cof_free)
    else:
        events.append(entry_free)
    return events, after, after[CACHE_HEAD]


def read_back(machine, words):
    """Every word this case owns, as game.exe holds it after the call."""
    image = {address: machine.r32(address) for address in words}
    image[CACHE_HEAD] = machine.r32(CACHE_HEAD)
    return image


def make_case(rng):
    length = rng.randrange(4)                            # a chain of none to three entries
    chain = tuple((rng.choice((2, 1, 1, 0, -1, -3)), rng.choice((0x90_000 + rng.randrange(8), 0)))
                  for _ in range(length))
    case = {"chain": chain, "flag": rng.choice((0, 1)), "cache_empty": rng.random() < 0.12,
            "null_entry": rng.random() < 0.08, "mode": rng.choice((0, 0, 1)),
            "spare_refs": rng.choice((1, 0, -2)), "spare_cof": rng.choice((0x90_010, 0)),
            "spare_linked": rng.random() < 0.5}
    case["entry"] = rng.randrange(length + 1)            # the spare slot is one too many
    return case


def fixed_cases():
    """Cases whose arguments make one model defect show."""

    def case(entry=0, **overrides):
        base = {"chain": ((1, 0x90_000),), "flag": 1, "cache_empty": False, "null_entry": False,
                "mode": 0, "spare_refs": 1, "spare_cof": 0, "spare_linked": False}
        base.update(overrides)
        if not base["null_entry"]:
            base["entry"] = entry
        return base

    return [
        case(entry=1, chain=((2, 0x90_001), (1, 0x90_002), (1, 0x90_003))),
        # a middle entry: both of its neighbours have to be rewired
        case(chain=((1, 0x90_004), (1, 0x90_005))),
        # the first entry of two, so the head takes the one behind it
        case(entry=1, chain=((1, 0x90_006), (1, 0x90_007))),
        # the last entry of two: its neighbour loses its next
        case(),                                          # a single entry, first and last at once
        case(chain=((2, 0x90_008), (1, 0x90_009))),
        # its second reference keeps it in the cache
        case(chain=((-1, 0x90_00A),), flag=0),           # a count already below zero is released
        case(flag=0),                                    # and with the flag off nothing is freed twice
        case(entry=2, chain=((1, 0x90_00B), (1, 0x90_00C)), spare_linked=True),
        # an entry no chain holds still unlinks, with its stale links
        case(cache_empty=True),                          # the head reads empty: nothing at all
        case(chain=((3, 0x90_00F),), mode=1),            # only another field says it is kept
        case(null_entry=True),                            # a null entry is fatal at line 0x455
    ]


def check(rig, machine, case, claim):
    """Runs one case and diffs its words against the model."""
    words, slots = build(machine, case)
    rig.events.clear()
    target = 0 if case["null_entry"] else slots[case["entry"]]
    machine.call(FUNC, case["flag"], regs={"esi": target}, limit=CALL_LIMIT)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")
    want_events, want_words, want_head = release(words, case, target, claim)
    got_image = read_back(machine, words)
    difference = None
    left_head = machine.r32(CACHE_HEAD)
    if got_image != want_words or left_head != _u32(want_head):
        changed = sorted(f"{address:08x}: {got_image[address]:08x} for {want_words[address]:08x}"
                         for address in words if got_image[address] != want_words[address])
        head_word = (f"head {left_head:08x} instead of {_u32(want_head):08x}"
                     if left_head != _u32(want_head) else "a word of an entry wrong")
        difference = f"{head_word}: " + "; ".join(changed[:4])
    elif rig.events != want_events:
        difference = f"freed {rig.events} where the model says {want_events}"
    if difference:
        return (f"chain={case['chain']} entry={case.get('entry')} flag={case['flag']} "
                f"empty={case['cache_empty']}: {difference}")
    return None


MUTATIONS = ("the_reference_test_is_unsigned", "the_reference_count_comes_from_another_field",
             "the_reference_count_keeps_its_value", "the_empty_cache_check_is_dropped",
             "the_previous_and_next_are_swapped", "the_head_case_clears_nothing_after_it",
             "the_tail_case_leaves_the_previous_entry_pointing_at_it",
             "the_global_takes_the_previous_entry", "the_cof_is_freed_whatever_the_flag",
             "the_cof_field_keeps_its_pointer", "the_cof_free_takes_the_entry_itself",
             "the_cof_and_the_entry_are_freed_in_the_other_order")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                difference = check(rig, machine, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (cof_cache_release, {len(fixed)} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()