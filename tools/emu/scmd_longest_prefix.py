# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006c42e0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python scmd_longest_prefix.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c42e0

`scmd_longest_prefix` (0x6c42e0..0x6c4354, 115 bytes, EAX the first record,
EDI the text, one stack word a minimum length, RET 4; storm-cmd.md: "returns
the record whose name is the longest prefix of the text. The name must be at
least the minimum and at most the text's length"):

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX ; PUSH EBX ; PUSH ESI ; PUSH EDI
    MOV ESI,EAX                      ; ESI = the first record
    CALL 0x413750                    ; the game's strlen (per its exe_folder_set
                                     ; names.tsv row) - and here it takes NO pushed
                                     ; argument: with ESP at [EBP-0x10] the call
                                     ; leaves that word under the return address,
                                     ; so the callee reads the saved EDI slot -
                                     ; the text itself. Its RET 4 pops that slot,
                                     ; which shifts ESP by +4; every access below
                                     ; is EBP-relative and the epilogue's MOV
                                     ; ESP,EBP repairs it (measured, not assumed)
    MOV EBX,[EBP+0x8]                ; the minimum length (the argument slot)
    MOV [EBP-0x4],EAX                ; r = strlen(text), over saved ECX
    XOR EAX,EAX ; ADD EBX,-1
    TEST ESI,ESI ; MOV [EBP+0x8],EAX ; JZ done      ; result starts at 0
  loop: MOV EAX,[ESI+0x20]           ; the record's name length
    CMP EAX,EBX ; JLE next           ; kept only when length >= minimum (signed)
    CMP EAX,[EBP-0x4] ; JG next      ; and at most r = strlen(text)
    TEST dword ptr [ESI+0x8],0x100   ; the record's case-sensitive flag
    PUSH EAX ; PUSH EDI              ; length, then the text...
    JZ insensitive:
      LEA EAX,[ESI+0x10] ; PUSH EAX ; CALL 0x682591     ; ...then the name:
                                    ; strncmp(name, text, length) (reads
                                    ; [EBP+8],[EBP+0xc],[EBP+0x10])
      JMP compare
    insensitive:
      LEA ECX,[ESI+0x10] ; PUSH ECX ; CALL 0x686040     ; _strnicmp, same order
    compare:
      ADD ESP,0xc ; NEG EAX ; SBB EAX,EAX ; ADD EAX,1
      TEST EAX,EAX ; JZ next         ; only a zero answer (equal) is kept
      MOV EBX,[ESI+0x20]             ; the effective minimum becomes this length
      MOV [EBP+0x8],ESI              ; and this record becomes the result
  next: MOV ESI,[ESI+0x4]            ; the next link; a negative terminator ends
    TEST ESI,ESI ; JLE done          ; the walk (signed <= 0)
    JNZ loop
  done: MOV EAX,[EBP+0x8] ; POP ESI ; POP EBX ; MOV ESP,EBP ; POP EBP ; RET 4

Both call sites match storm-cmd.md's table and Ghidra XrefsTo: FUN_006c4980
at 0x6c49db (the pending switch's later same-name records) and FUN_006c4a00
at 0x6c4ac4 (the longest-prefix switch-name search).

The oracle hooks the strlen at 0x413750 (nstack 1: its argument arrives in
the saved-EDI slot, so c.arg(0) reads it; the handler answers Python's own
length of that C string and logs it), which both proves the implicit argument
and records how many times and with what pointer it runs. The two comparison
thunks are left as game.exe's own code. Each case builds 0x40-byte record
blocks (link at +0, next at +4, flags at +8, name bytes from +0x10 zero-padded
to 16, the length at +0x20, a distinct value at +0x24) plus a text buffer;
the observables are the returned record (mapped back to its index, -1 for
none) and the strlen log.

The fixed cases cover a null start, both bound equalities (length == minimum,
length == r), longest-beats-later in one order, two equal matches (the
first is kept), case
routing by flag bit 0x100 and by another bit 0x200, a wrong length field at
+0x24, walking the +0 link instead of +4, no match with a non-null start, and
a text longer than every name. Every mutant is caught by a fixed case, so
`--count 1` proves the same as the full run. The mutants:
min_bound_off_by_one, max_bound_strict, case_flag_inverted, flags_bit_wrong,
longest_not_enforced, first_match_wins, walk_via_prev, key_field_offset,
name_offset_wrong, result_starts_at_first, compare_for_text_length.

`d2d` has no port of this yet (0 porté); storm-cmd.md traces the module.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6C42E0                   # scmd_longest_prefix
STRLEN = 0x413750                 # the game's strlen, hooked here
RECORD_SIZE = 0x40                # a CMDDEF record (storm-cmd.md)
NAME_OFF = 0x10                   # its 16 name bytes
KEY_OFF = 0x20                    # the name length field
SETVAL_OFF = 0x24                 # the set-value field, unused by the function
CASE_FLAG = 0x100                 # the case-sensitive name flag (record +8)
SENTINEL = -1 & 0xFFFFFFFF        # a negative link ends the walk
CALL_LIMIT = 20000

MUTATIONS = ("min_bound_off_by_one", "max_bound_strict", "case_flag_inverted",
             "flags_bit_wrong", "longest_not_enforced", "first_match_wins",
             "walk_via_prev", "key_field_offset", "name_offset_wrong",
             "result_starts_at_first", "compare_for_text_length")

OBSERVABLES = ("answer", "lens")


def cstring(data):
    """The bytes up to the first NUL."""
    return data.split(b"\0")[0]


class Rig:
    """One emulator; each case builds its text buffer and record blocks, and
    the strlen hook logs the pointer it is handed and answers that length."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.lens = []
        self.index_of = {}
        m = self.machine
        m.hook(STRLEN, self.on_strlen, 1)

    def on_strlen(self, c):
        length = len(c.cstr(c.arg(0)))
        self.lens.append(length)
        return length

    def setup(self, case):
        """Materialize the case; returns (start address or 0, text pointer)."""
        m = self.machine
        self.lens = []
        self.index_of = {}
        text_ptr = m.alloc(64)
        m.mu.mem_write(text_ptr, case["text"].encode() + b"\0" + bytes(60))
        blocks = [m.alloc(RECORD_SIZE) for _ in case["records"]]
        for number, record in enumerate(case["records"]):
            block = blocks[number]
            prev = blocks[record["prev"]] if record["prev"] is not None else 0
            nxt = (blocks[record["next"]] if record["next"] is not None
                   else (SENTINEL if case["term"] < 0 else 0))
            m.w32(block + 0x0, prev)
            m.w32(block + 0x4, nxt)
            m.w32(block + 0x8, record["flags"])
            name = record["name"].encode()[:16].ljust(16, b"\0")
            m.mu.mem_write(block + NAME_OFF, name)
            m.w32(block + KEY_OFF, record["key"])
            m.w32(block + SETVAL_OFF, record["setval"])
            self.index_of[block] = number
        start = blocks[case["start"]] if case["start"] is not None else 0
        return start, text_ptr

    def run(self, start, text_ptr, minimum):
        m = self.machine
        answer = m.call(FUNC, minimum, regs={"eax": start, "edi": text_ptr},
                        limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000       # its RET 4 drops the word
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        answer &= 0xFFFFFFFF
        if answer == 0:
            return -1
        if answer in self.index_of:
            return self.index_of[answer]
        raise RuntimeError(f"FUN_{FUNC:08x} returned unknown address 0x{answer:08x}")

    def observe(self):
        return {"answer": self.answer, "lens": list(self.lens)}


def record(name, flags=0, key=None, setval=0x5A5A5A5A, prev=None, nxt=None):
    """One record description: prev/next are indices, None for unset."""
    return {"name": name, "key": len(name) if key is None else key,
            "flags": flags, "setval": setval, "prev": prev, "next": nxt}


def chain(case, records, term=-1, start=0):
    """Link the records in order; the last one's next is the terminator."""
    for index in range(len(records)):
        records[index]["next"] = index + 1 if index + 1 < len(records) else None
        if records[index]["prev"] is None:
            records[index]["prev"] = index - 1 if index > 0 else None
    case["records"] = records
    case["term"] = term
    case["start"] = start
    return case


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    text = case["text"].encode()
    lens = [len(cstring(text))]              # one strlen call, on the text

    def length_of(rec):
        if mutation == "key_field_offset":
            return rec["setval"]
        return rec["key"]

    def region(rec):
        """The bytes at record +0x10 onwards: the name field, then the two
        following fields as they sit in memory."""
        area = bytearray(16)
        raw = rec["name"].encode()[:16]
        area[:len(raw)] = raw
        out = bytearray(area)
        for value in (rec["key"], rec["setval"]):
            out += (value & 0xFFFFFFFF).to_bytes(4, "little")
        return bytes(out)

    def equal(rec):
        size = lens[0] if mutation == "compare_for_text_length" else length_of(rec)
        offset = 4 if mutation == "name_offset_wrong" else 0
        area = region(rec) + bytes(size)
        mine, theirs = area[offset:offset + size], text[:size]
        bit = 0x200 if mutation == "flags_bit_wrong" else CASE_FLAG
        sensitive = bool(rec["flags"] & bit) ^ (mutation == "case_flag_inverted")
        return (mine == theirs) if sensitive else (mine.lower() == theirs.lower())

    floor = case["min"] - 1                      # the ADD EBX,-1 at 0x6c42f6;
    if mutation == "min_bound_off_by_one":
        floor = case["min"]                     # this mutant drops that minus one
    bound = lens[0]                             # the CMP against r at 0x6c4307
    result = -1
    if mutation == "result_starts_at_first" and case["start"] is not None:
        result = case["start"]                  # this mutant seeds with the start
    records = case["records"]
    walker = case["start"]
    while walker is not None:
        rec = records[walker]
        key = length_of(rec)
        upper = bound - 1 if mutation == "max_bound_strict" else bound
        if floor < key <= upper and equal(rec):
            if mutation != "longest_not_enforced":
                floor = key                     # the reload at 0x6c4339 makes later
                                                # matches need a strictly longer name
                                                # (JLE skips equal keys at 0x6c4305),
                                                # so the first equal-length one stays
            result = walker
            if mutation == "first_match_wins":
                break
        walker = rec["prev"] if mutation == "walk_via_prev" else rec["next"]
    return {"answer": result, "lens": lens}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    cases = []
    cases.append(chain({"text": "ab", "min": 0}, [record("ab")], start=None))
    cases.append(chain({"text": "ab", "min": 2},                  # length == minimum:
                       [record("ab", flags=CASE_FLAG)]))          # kept, and only then
    cases.append(chain({"text": "abcd", "min": 0},                # length == r:
                       [record("abcd", flags=CASE_FLAG)]))        # kept
    cases.append(chain({"text": "abcd", "min": 0},                # longest first, the
                       [record("abcd"), record("ab")]))           # shorter after it:
                                                                  # the reload skips it
    cases.append(chain({"text": "abc", "min": 0},                 # two matches of the
                       [record("ab", flags=CASE_FLAG),            # same length: the
                        record("ab", flags=CASE_FLAG)]))          # earlier one wins
    cases.append(chain({"text": "mode", "min": 0}, [record("Mode")]))           # insens.
    cases.append(chain({"text": "mode", "min": 0},                                  # sens.
                       [record("Mode", flags=CASE_FLAG)]))                          # misses
    cases.append(chain({"text": "ab", "min": 0},                  # bit 0x200 set, so
                       [record("Ab", flags=0x200)]))              # _strnicmp matches
    cases.append(chain({"text": "abcd", "min": 0},                # +0x24 = 9 would be
                       [record("abcd", setval=9)]))               # taken as the length
    cases.append(chain({"text": "ab", "min": 0},                  # walking the +0 link
                       [record("a"), record("ab")]))              # stops at record 0
    cases.append(chain({"text": "xy", "min": 0},                  # no match with a
                       [record("ab")], start=0))                  # non-null start
    cases.append(chain({"text": "abcd", "min": 0},                # text longer than the
                       [record("ab", flags=CASE_FLAG)]))          # name still matches
    return cases


def random_case(rng):
    """A random record chain, text and minimum."""
    names = ["a", "ab", "abc", "abcd", "Mode", "mode", "Mode", "XY"]
    records = []
    for _ in range(rng.randrange(1, 4)):
        name = rng.choice(names)
        flags = rng.choice((0, CASE_FLAG, 0x200, CASE_FLAG | 0x30000))
        records.append(record(name, flags=flags, setval=rng.randrange(0, 12)))
    base = rng.choice(names)
    text = base + (rng.choice(("", "x", "yz")) if rng.random() < 0.5 else "")
    return chain({"text": text, "min": rng.randrange(-1, 5)}, records,
                 term=rng.choice((-1, 0)), start=rng.choice((0, 0, 0, None)))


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
            start, text_ptr = rig.setup(case)
            answer = rig.run(start, text_ptr, case["min"])
            rig.answer = answer
            got = rig.observe()
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} {brief(case)}: {err}"
        want = model(case, mutation)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} scmd_longest_prefix")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()