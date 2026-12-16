# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004dbb80 on game.exe 1.14d, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python cof_lit_params.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004dbb80

`cof_lit_params` (0x4dbb80..0x4dbcef, cdecl-shaped with four stack
arguments and inputs in EAX, EDX and ESI; the only caller FUN_004dbcf0
passes the output struct in ECX/ESI) fills an output block from a record
table and returns 1, or 0 when the record holds no entries. gfx.md:136
lists it among the pieces of the cel request build (FUN_004db7b0
cof_build_params); the "lit " fourcc default at +0x20 is the piece this
function sets.

Inputs: EAX a dword kept at out+0x28 until the token overwrites it;
EDX a holder whose +0x14 is the record pointer; ESI the output block;
stack: A1 a small index, A3 a buffer whose first word is sign-extended
into out+0xc (bytes from +4 feed a data byte), A2 a struct whose +0x10
goes to out+0x18, A4 a small index.

    EAX == 0 runs the assert chain (FUN_00408090 with 0x3e2,
    FUN_00408a60 with the string at 0x6cc837, FUN_00681e09 with -1) and
    falls through into the body; the EDX == 0 variant (0x3e3) would loop
    and the fixtures keep EDX non-null.
    out+0xc = (short)A3 sign-extended; out+0x10 = A1; out+0x8 = 1;
    out+0x1c = table 0x7c8920[out+5]; out+0x20 = "lit ";
    out+0x18 = [A2+0x10]; out+0x28 = EAX.
    record scan: count = record byte 0; entries at record+0x1c with a
    9-byte stride; an entry byte at or above 0x10 runs the assert
    (0x3fb, avoided); the first entry equal to out+5 matches. No match
    (or count 0): return 0 with the fields written so far.
    on a match: out+0x24 = table 0x7c8980[A1]; the data byte at
    A4*16 + out+5 + A3 + 4 is saved; A1 of 0 or 0xc takes the default
    path (query FUN_004638a0 with out+0xc; when it answers 0 the param
    call is skipped and out+0x20 keeps "lit "), else the saved byte is
    the value; FUN_00664930(out+0xc, out+5, value) answers into
    out+0x20. Then token_pad FUN_004da720 copies from the match +5 into
    a stack slot whose dword lands in out+0x28; out+0x1c, out+0x18 and
    the token must be non-null (asserts 0x425/0x426/0x427, avoided);
    out+0x20 and out+0x24 of 0 become "xxx "; return 1.

Fixtures per case: the output block (byte +5 the type byte, +4 a decoy),
the holder and record (count byte plus entries), the A3 buffer (a byte
pattern with the word at +0), the A2 struct, and the two tables at
0x7c8920/0x7c8980 seeded per case (zero-initialized .data at load).
The six callees are hooked as recorders; the token hook writes the
scripted dword to its out pointer. The observables are the logged calls,
the eight output fields and the return value.

The fixed cases take the plain match, both default-path arms, count 0,
no match, the null EAX assert chain, a null param answer, both "xxx "
defaults, the sign-extended word, and the index and type-byte variants.
`--mutation-check` plants one defect per run; a mutant must be caught by
a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DBB80                  # cof_lit_params
FN_ASSERT_ADDR = 0x408090        # FUN_00408090 assert_caller_address (ret 4)
FN_ASSERT_FMT = 0x408A60         # FUN_00408a60 (ret 8)
FN_ABORT = 0x681E09              # FUN_00681e09 (ret 4)
FN_QUERY = 0x4638A0              # FUN_004638a0, ECX in (ret 4)
FN_PARAM = 0x664930             # FUN_00664930, three stack args (ret 0xc)
FN_TOKEN = 0x4DA720              # FUN_004da720 token_pad (ret 4, EDX/EAX in)
TAB1 = 0x7C8920                  # indexed by out+5
TAB2 = 0x7C8980                  # indexed by A1
ASSERT_STR = 0x6CC837
LIT = 0x2074696C                 # "lit "
XXX = 0x20787878                 # "xxx "
ENTRY_OFF = 0x1C
STRIDE = 9
MASK32 = 0xFFFFFFFF
DECOY4 = 0x33333333              # seeded at out+4 (byte +4 read by one mutant)
CALL_LIMIT = 100000
PAT_LEN = 0x40


def u32(v):
    return v & MASK32


def pat_bytes(case):
    """The A3 buffer the fixture builds: the byte pattern with the
    scripted word's dword over its first four bytes."""
    data = bytearray((0x40 + 3 * i) & 0xFF for i in range(PAT_LEN))
    word = case["word"] & 0xFFFF
    data[0] = word & 0xFF
    data[1] = (word >> 8) & 0xFF
    return data


def model(case, mutation=None):
    """What the function should do, from the case spec."""
    events = []
    eax_arg = case["eax"]
    b5 = case["b5"] if mutation != "b5_from_wrong" else 0x33
    f = {}
    if eax_arg == 0 and mutation != "eax_assert_skipped":
        events += [("408090", 0x3E2), ("408a60", ASSERT_STR, 0),
                   ("681e09", MASK32)]
    word = case["word"] & 0xFFFF
    if word >= 0x8000 and mutation != "word_zero_ext":
        word -= 0x10000
    f[0x8] = 1
    f[0xC] = u32(word)
    f[0x10] = case["arg1"]
    f[0x18] = case["arg2_val"]
    f[0x1C] = case["tab1"]
    f[0x20] = XXX if mutation == "lit_init_wrong" else LIT
    f[0x28] = eax_arg
    entries = case["entries"]
    stride = STRIDE - 1 if mutation == "stride_8" else STRIDE
    base = ENTRY_OFF + 1 if mutation == "entry_off_1d" else ENTRY_OFF
    match = -1
    if entries:
        for i in range(len(entries)):
            if entries[i] == b5:
                match = i
                break
    if match < 0:
        if mutation == "tab2_early":
            f[0x24] = case["tab2"]
        else:
            f[0x24] = 0
        return {"events": events, "fields": fields(f), "ret": 0}
    f[0x24] = case["tab2"]
    mptr = case["record"] + base + stride * match
    if mutation == "match_off_by_one":
        mptr += stride
    idx = case["arg4"] * 16 + b5 + 4
    if mutation == "shift4_dropped":
        idx = case["arg4"] + b5 + 4
    elif mutation == "plus4_dropped":
        idx = case["arg4"] * 16 + b5
    data = pat_bytes(case)[idx]
    default = case["arg1"] == 0 or (case["arg1"] == 0xC
                                    and mutation != "default_only_zero")
    if default:
        events.append(("4638a0", f[0xC]))
        called = case["q"] != 0 or mutation == "q_zero_still_calls"
        if called:
            events.append(("664930", f[0xC], b5, data))
            f[0x20] = u32(case["param"])
    else:
        called = True
        events.append(("664930", f[0xC], b5, data))
        f[0x20] = u32(case["param"])
    events.append(("4da720", mptr + 5))
    f[0x28] = u32(case["token"]) if mutation != "token_out_ignored" \
        else eax_arg
    if f[0x20] == 0 and mutation != "lit_default_dropped":
        f[0x20] = XXX
    if f[0x24] == 0 and mutation != "xxx_default_dropped":
        f[0x24] = XXX
    ret = 0 if mutation == "ret_zero" else 1
    return {"events": events, "fields": fields(f), "ret": ret}


def fields(f):
    return tuple(u32(f.get(off, 0)) for off in
                 (0x8, 0xC, 0x10, 0x18, 0x1C, 0x20, 0x24, 0x28))


MUTATIONS = ("eax_assert_skipped", "word_zero_ext", "stride_8",
             "entry_off_1d", "match_off_by_one", "shift4_dropped",
             "plus4_dropped", "default_only_zero", "q_zero_still_calls",
             "token_out_ignored", "lit_default_dropped",
             "xxx_default_dropped", "ret_zero", "b5_from_wrong",
             "tab2_early", "lit_init_wrong")

OBSERVABLES = ("events", "fields", "ret")


class Rig:
    """One emulator; each case seeds the output block, the holder and
    record, the A3 pattern buffer, the A2 struct and the two table
    slots, and hooks the six callees so they log the call and answer from
    the case spec (the token hook writes its scripted dword to the out
    pointer)."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        self.ret = None
        m = self.machine
        # the two assert helpers are cdecl here: the caller cleans up its
        # three pushed words with one ADD ESP after both calls
        m.hook(FN_ASSERT_ADDR, self.on_assert_addr, 0)
        m.hook(FN_ASSERT_FMT, self.on_assert_fmt, 0)
        m.hook(FN_ABORT, self.on_abort, 1)
        m.hook(FN_QUERY, self.on_query, 0)
        m.hook(FN_PARAM, self.on_param, 3)
        m.hook(FN_TOKEN, self.on_token, 0)

    def on_assert_addr(self, e):
        self.events.append(("408090", e.arg(0)))
        return 0

    def on_assert_fmt(self, e):
        self.events.append(("408a60", e.arg(0), e.arg(1)))
        return 0

    def on_abort(self, e):
        self.events.append(("681e09", e.arg(0)))
        return 0

    def on_query(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("4638a0", ecx))
        return self.answers["q"]

    def on_param(self, e):
        self.events.append(("664930", e.arg(0), e.arg(1), e.arg(2)))
        return self.answers["param"]

    def on_token(self, e):
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        eax = e.mu.reg_read(UC_X86_REG_EAX)
        self.events.append(("4da720", edx))
        e.mu.mem_write(eax, (self.answers["token"] & MASK32).to_bytes(4, "little"))
        return 0

    def setup(self, spec):
        """A spec: the type byte, the entries, the four stack arguments'
        values and the scripted callee answers. The tables get the case's
        values at the two indices used."""
        m = self.machine
        self.events = []
        out = m.alloc(0x48)
        m.w32(out + 4, (DECOY4 & 0xFF) | (spec["b5"] << 8))
        holder = m.alloc(0x20)
        record = m.alloc(0x40)
        m.w32(holder + 0x14, record)
        m.w32(record, len(spec["entries"]) | 0xEEEE0000)
        for k, entry in enumerate(spec["entries"]):
            m.w32(record + ENTRY_OFF + STRIDE * k, entry | 0xEE000000)
        pat = m.put(bytes((0x40 + 3 * i) & 0xFF for i in range(PAT_LEN)))
        m.w32(pat, spec["word"])
        arg2 = m.alloc(0x20)
        m.w32(arg2 + 0x10, spec["arg2_val"])
        m.w32(TAB1 + 4 * spec["b5"], spec["tab1"])
        m.w32(TAB2 + 4 * spec["arg1"], spec["tab2"])
        self.answers = {"q": spec["q"], "param": spec["param"],
                        "token": spec["token"]}
        return dict(spec, out=out, holder=holder, record=record, pat=pat,
                    arg2=arg2)

    def run(self, case):
        m = self.machine
        self.ret = m.call(FUNC, case["arg1"], case["pat"], case["arg2"],
                          case["arg4"], regs={"eax": case["eax"],
                                              "edx": case["holder"],
                                              "esi": case["out"]},
                          limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self, case):
        m = self.machine
        out = case["out"]
        return {"events": list(self.events),
                "fields": tuple(m.r32(out + off) for off in
                                (0x8, 0xC, 0x10, 0x18, 0x1C, 0x20, 0x24,
                                 0x28)),
                "ret": self.ret}


def case(b5=2, entries=(3, 2), arg1=1, word=7, arg4=1, tab1=0x77000000,
         tab2=0x88000000, q=0x12345678, param=0x55440011,
         token=0x20747474, eax=0x11223344, arg2_val=0x56780000):
    return {"b5": b5, "entries": list(entries), "arg1": arg1, "word": word,
            "arg4": arg4, "tab1": tab1, "tab2": tab2, "q": q,
            "param": param, "token": token, "eax": eax,
            "arg2_val": arg2_val}


def fixed_cases():
    """The plain match, both default-path arms, count 0, no match, the
    null EAX assert chain, the null param answer, both "xxx " defaults,
    the sign-extended word, and the index and type-byte variants."""
    return [
        case(),                                            # f1 plain match
        case(arg1=0),                                      # f2 default, q set
        case(arg1=0xC, q=0),                               # f3 default, q 0
        case(entries=()),                                  # f4 count 0
        case(b5=5, entries=(1, 2, 3)),                     # f5 no match
        case(eax=0),                                       # f6 null EAX chain
        case(param=0),                                     # f7 "xxx " at +0x20
        case(tab2=0),                                      # f8 "xxx " at +0x24
        case(word=0x8001),                                 # f9 sign extend
        case(arg4=2),                                      # f10 index 2
        case(b5=15, entries=(15, 3)),                      # f11 match first
        case(b5=9, entries=(9,)),                          # f12 single entry
        case(word=0xFFFF, b5=0xF, entries=(4, 15)),        # f13 negative word
        case(entries=(1, 2, 7), b5=7),                     # f14 match last
    ]


def random_case(rng):
    """A small entry list over bytes below 0x10 (the type byte among
    them half the time), random small indices, word, table values and
    callee answers."""
    n = rng.randrange(0, 4)
    entries = [rng.randrange(0, 0x10) for _ in range(n)]
    b5 = rng.randrange(0, 0x10)
    if entries and rng.randrange(2):
        entries[rng.randrange(len(entries))] = b5
    # tab1, the token and arg2_val stay non-null: a null one runs an
    # assert chain the function re-enters, which the fixtures avoid
    return case(b5=b5, entries=entries, arg1=rng.choice([0, 0xC,
                       rng.randrange(1, 24)]), word=rng.getrandbits(16),
                arg4=rng.randrange(0, 3),
                tab1=rng.choice([0x77000000, rng.getrandbits(32)]) or 1,
                tab2=rng.choice([0x88000000, 0, rng.getrandbits(32)]),
                q=rng.choice([0, rng.getrandbits(32)]),
                param=rng.choice([0, rng.getrandbits(32)]),
                token=rng.choice([0x20747474, rng.getrandbits(32)]) or 1,
                eax=rng.choice([0x11223344, rng.getrandbits(32)]),
                arg2_val=rng.choice([0x56780000, rng.getrandbits(32)]) or 1)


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
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            rig.run(case)
            got = rig.observe(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} cof_lit_params")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()