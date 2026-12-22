# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00413b80 on game.exe 1.14d, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python str_token.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00413b80

`str_token` (0x413b80..0x413cdb, stdcall RET 0x14, five stack arguments:
A0 the cursor slot, A1 the output buffer, A2 the buffer size, A3 the
separator string, A4 an optional quoted-flag out) splits *A0 at a
separator, keeps a quoted span whole when the separator string holds a
quote character, and advances *A0. This is the str_token row in
names.tsv:91; the separator set `" ,;\"\t\n\r\x1a` is used by storm-cmd.md:87.

The entry mask (0x413b8b..0x413bb7) requires A0, *A0, A3 non-null and
(A1 != 0 or A2 == 0); when a mask bit is missing the function calls the
error reporter FUN_0041c340(0x57) and returns without writing. On the
split path:

    quote mode f = str_find_char(A3, '"') non-null (0x413bce;
    FUN_00413490 runs natively, stdcall RET 8).
    leading scan (0x413be3..): while *cursor is a separator, step; in
    quote mode a '"' sets S = Q = 1, steps past the quote and breaks.
    main loop (0x413c1d..): per character c at the cursor,
      quote mode and c == '"': with C (copied count) non-zero and S
        zero, stop (cursor stays on the quote); else toggle S, set
        Q = 1, step past the quote, stop when S becomes 0.
      S zero and c a separator (str_find_char(A3, c)): step past it
        and stop (0x413cb2).
      copy: when (buffer offset + 1) >= A2 the character is dropped
        (0x413c8e bounds check, C unchanged); else buffer[offset] = c,
        offset += 1, C += 1.
    end (0x413cb5..): when C < A2, buffer[C] = 0; *A0 = the final
    cursor (past the separator or quote the token stopped on); A4
    non-null: *A4 = Q. EAX on return is A4, not a result.

Fixtures per case: the cursor slot (or a null string pointer), the
separator string, an output buffer seeded with 0x5a decoy bytes, and an
optional out slot seeded with a decoy. The error reporter is hooked as a
recorder; str_find_char runs as game.exe's own code. The observables are
the logged calls, the cursor slot, the buffer bytes and the out slot.

The fixed cases take the plain token, leading separators, the empty
string, quote start/end with separators inside the span, a quote after
text, separators without a quote character, size-bound drops, the
size-0 buffer, the null out slot, the three error-mask variants and the
empty quoted pair. `--mutation-check` plants one defect per run; a mutant
must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x413B80                  # str_token
FN_ERR = 0x41C340                # FUN_0041c340 error reporter (ret 4)
QUOTE = 0x22                     # '"'
DECOY = 0x5A5A5A5A
Q_INIT = 0x51515151
FILL = 0x5A
CALL_LIMIT = 100000


def model(case, mutation=None):
    """What the function should do, from the case spec."""
    events = []
    s = case["s"]
    delims = case["delims"]
    size = case["size"]
    slot_val = 0 if case["str_null"] else case["s_addr"]
    a1 = 0 if case["a1_null"] else case["buf"]
    a3 = 0 if case["err_a3"] else case["d_addr"]
    buf = bytearray([FILL]) * size
    q_out = case["q_init"] if case["qslot"] else None
    # entry mask: A0 and *A0 non-null (fixtures), A3 non-null, A1/A2 pair
    ok = slot_val != 0 and a3 != 0 and (a1 != 0 or size == 0)
    if not ok:
        if mutation != "err_no_call":
            events.append(("41c340", 0x57))
        return {"events": events, "cursor": slot_val, "buf_bytes": bytes(buf),
                "q": q_out}
    f = (0 if QUOTE in delims else 1) if mutation == "f_quote_ne" \
        else (1 if QUOTE in delims else 0)
    s_mode = 1 if mutation == "s_init_one" else 0
    quoted = 0
    copied = 0
    off = 0
    i = 0
    # leading scan over separators
    while i < len(s) and s[i] in delims:
        if mutation == "first_scan_stop":
            break
        if f and s[i] == QUOTE:
            if mutation != "lead_quote_no_s":
                s_mode = 1
            quoted = 1
            if mutation != "quote_no_skip":
                i += 1
            break
        i += 1
    # main loop
    while i < len(s):
        c = s[i]
        if f and c == QUOTE and mutation != "f_quote_ne":
            if copied != 0 and s_mode == 0:
                if mutation != "quote_break_never":
                    break
            if mutation != "toggle_keep_s":
                s_mode = 0 if s_mode != 0 else 1
            quoted = 1
            if mutation != "quote_end_no_advance":
                i += 1
            if s_mode == 0:
                break
            continue
        if s_mode == 0 and c in delims:
            i += 1
            break
        if mutation == "copy_on_full":
            drop = off + 1 > size
        elif mutation == "bounds_no_plus_one":
            drop = off >= size
        else:
            drop = off + 1 >= size
        if not drop:
            if mutation != "c_not_incremented":
                copied += 1
            buf[off] = c
            off += 1
        i += 1
    # end
    if mutation != "nul_never" and copied < size:
        buf[copied] = 0
    cursor = case["s_addr"] + i if mutation != "cursor_not_updated" \
        else slot_val
    if case["qslot"] and mutation != "q_never":
        q_out = s_mode if mutation == "q_value_s" else quoted
    return {"events": events, "cursor": cursor, "buf_bytes": bytes(buf),
            "q": q_out}


MUTATIONS = ("f_quote_ne", "lead_quote_no_s", "quote_no_skip",
             "toggle_keep_s", "quote_end_no_advance", "quote_break_never",
             "copy_on_full", "bounds_no_plus_one", "nul_never",
             "cursor_not_updated", "q_never", "q_value_s",
             "c_not_incremented", "err_no_call", "s_init_one")

OBSERVABLES = ("events", "cursor", "buf_bytes", "q")


class Rig:
    """One emulator; each case seeds the cursor slot, the separator string
    and the decoy buffer, and hooks the error reporter so it logs the call
    and answers 0. str_find_char (FUN_00413490) runs natively."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        m = self.machine
        m.hook(FN_ERR, self.on_err, 1)

    def on_err(self, e):
        self.events.append(("41c340", e.arg(0)))
        return 0

    def setup(self, spec):
        """A spec: the string bytes, the separator bytes, the buffer size
        and the flag switches. The cursor slot takes the string address
        (or 0 for the null-string variant); the buffer takes 0x5a decoy
        bytes; the out slot takes a decoy or is passed as null."""
        m = self.machine
        self.events = []
        s_addr = m.put(spec["s"])
        d_addr = 0 if spec["err_a3"] else m.put(spec["delims"])
        buf = m.put(bytes([FILL]) * spec["size"])
        slot_val = 0 if spec["str_null"] else s_addr
        a0 = m.alloc(4)
        m.w32(a0, slot_val)
        qslot = m.alloc(4)
        m.w32(qslot, Q_INIT)
        return dict(spec, s_addr=s_addr, d_addr=d_addr, buf=buf, a0=a0,
                    slot_val=slot_val, qslot=qslot if spec["q"] else 0,
                    q_init=Q_INIT)

    def run(self, case):
        m = self.machine
        a1 = 0 if case["a1_null"] else case["buf"]
        a3 = 0 if case["err_a3"] else case["d_addr"]
        m.call(FUNC, case["a0"], a1, case["size"], a3, case["qslot"],
               limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self, case):
        m = self.machine
        return {"events": list(self.events), "cursor": m.r32(case["a0"]),
                "buf_bytes": m.read(case["buf"], case["size"]),
                "q": m.r32(case["qslot"]) if case["qslot"] else None}


def case(s=b"abc", delims=b",", size=8, q=True, err_a3=False,
         a1_null=False, str_null=False):
    return {"s": s, "delims": delims, "size": size, "q": q,
            "err_a3": err_a3, "a1_null": a1_null,
            "str_null": str_null}


def fixed_cases():
    """The plain token, leading separators, the empty string, the quote
    start/end paths, a quote after text, separators without a quote
    character, size-bound drops, the size-0 buffer, the null out
    slot, the three entry-mask failures and the empty quoted pair."""
    return [
        case(),                                                # f1 plain
        case(s=b", ,ab", delims=b", "),                        # f2 leading
        case(s=b""),                                           # f3 empty
        case(s=b'"cd",ef', delims=b',"', size=8),              # f4 quoted
        case(s=b'"a,b"c,d', delims=b',"', size=8),             # f5 sep inside
        case(s=b'ab"cd",ef', delims=b',"', size=8),            # f6 quote after
        case(s=b'a"b"c', delims=b","),                         # f7 no quote ch
        case(s=b"abcdef", delims=b" ", size=3),                # f8 size bound drops
        case(s=b"abc", delims=b",", size=2),                   # f9 size 2
        case(s=b"ab", delims=b"", size=0),                     # f10 size 0
        case(q=False),                                         # f11 null out
        case(err_a3=True),                                     # f12 null A3
        case(a1_null=True),                                    # f13 A1 null, A2 set
        case(str_null=True),                                   # f14 null string
        case(s=b'""x', delims=b',"', size=8),                  # f15 empty quote
        case(s=b"a,,b,", delims=b","),                         # f16 stop at sep
        case(a1_null=True, size=0),                            # f17 null buffer, size 0
    ]


def random_case(rng):
    """Strings and separator sets over a small alphabet (the quote
    character included sometimes), a random buffer size, and the out
    slot on half the runs."""
    alphabet = b'ab,"; '
    n = rng.randrange(0, 11)
    s = bytes(rng.choice(alphabet) for _ in range(n))
    pool = b'," ;\t'
    k = rng.randrange(0, 5)
    delims = bytes(sorted({rng.choice(pool) for _ in range(k)}))
    return case(s=s, delims=delims, size=rng.randrange(0, 10),
                q=rng.randrange(2) == 0)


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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} str_token")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()