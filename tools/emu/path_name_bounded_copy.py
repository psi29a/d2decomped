# SPDX-License-Identifier: GPL-3.0-or-later
r"""path_name_bounded_copy against game.exe (FUN_00404010).

    cd tools/emu && .venv/bin/python path_name_bounded_copy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00404010

FUN_00404010 (`0x404010..0x4040a8`, 150 body bytes plus the `RET 4` at
`0x4040a6`, one stack word the function pops) copies the name part of a path and answers whether it fit: crash-
report.md:99 documents it as "the part after the last `/`, `\` or `:`, copied
with a bound; returns whether it fitted", used by the crash report's attachment
builder FUN_00401220 (its only caller, at 0x4012cb). The inputs are EAX the
path, EBX the bound and the stack word the destination. The function asks the
library `_strrchr` (0x682990, the VS2005 CRT search) for the last '/' , '\\'
and ':' in turn and keeps whichever answer lies furthest into the string; a
path without any of them copies from its start — the whole path (crash-report.md
notes the sister FUN_00403fa0 answers empty there instead). The copy takes at
most bound-1 characters, NUL-terminates what it wrote and leaves the rest of
the destination alone; the answer is 1 when the name is shorter than the bound
(the `CMP`/`SETC` pair) and EAX's bits above the low byte carry the name
length's upper bits through.

## Oracle

No hooks: `_strrchr` runs as game.exe's own code over the planted string, so
the library search itself is part of what gets verified. The path (NUL-terminated),
the bound and a destination filled with 0xaa are planted per case; the model
replays the search (last occurrence of each separator, furthest wins) and the
copy's regimes — a short name copies it plus its NUL, a name of at least
bound-1 characters truncates to bound-1 characters plus a NUL written by the
truncation tail, bound 0 leaves the destination untouched, bound 1 writes only
a NUL — and predicts the whole destination afterwards. The answer prediction
keeps EAX's upper bits: `(len & ~0xFF) | fit`. Fixed cases cover a path with no
separator, a ':' after an earlier '/', a trailing separator (an empty name),
the exact bound-1 length, one character past it and a name exactly as long as
the bound, a 300-character name whose
length has upper EAX bits, bound 0 and bound 1; random cases re-roll the path
from a separator-carrying alphabet with bounds around its length. Nine planted
defects — `separator_set_incomplete`, `first_separator_wins`,
`no_separator_copies_nothing`, `start_off_by_one`, `off_by_one_bound`,
`tail_nul_skipped`, `fits_uses_le`, `zero_limit_writes_nul` and
`eax_upper_bits_zeroed` — diverge on a fixed case, so each is caught at the
default count and at `--count 1`. The observables are the destination bytes,
EAX, the two callee-saved registers ESI/EDI (restored on the single exit) and
ESP.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x404010            # path_name_bounded_copy: EAX path, EBX bound, stack dest; RET 4
SEPS = b"/\\:"             # the three separators asked of _strrchr, in the function's order
FILL = 0xAA                # the destination filler the model predicts around the writes
CALL_LIMIT = 1_000_000
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0


class Rig:
    """Runs FUN_00404010 on game.exe; no hooks — the search runs as library code."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def plan(self, case):
        """Plant the path, the bound and a 0xaa-filled destination."""
        m = self.machine
        data = case["path"] + b"\x00"
        path = m.put(data)                      # 64 zero bytes past the end come with it
        size = max(case["limit"], len(data)) + 16
        dest = m.alloc(size)
        m.mu.mem_write(dest, bytes([FILL]) * size)
        case["_path"] = path
        case["_dest"] = dest
        case["_dest_size"] = size


def last_offsets(path, seps):
    """The furthest _strrchr answer among the separators, as an index into path."""
    found = [path.rfind(bytes([c])) for c in seps]
    hits = [i for i in found if i >= 0]
    return max(hits) if hits else None


def model_call(case, mutation=None):
    """Replays the search and the copy from the planted inputs; returns expected observables."""
    path = case["path"]
    limit = case["limit"]
    seps = SEPS if mutation != "separator_set_incomplete" else b"/\\"
    hit = last_offsets(path, seps)
    if mutation == "first_separator_wins" and hit is not None:
        found = [i for i in (path.rfind(bytes([c])) for c in seps) if i >= 0]
        hit = min(found)
    if hit is None:
        start = len(path) if mutation == "no_separator_copies_nothing" else 0
    elif mutation == "start_off_by_one":
        start = hit                          # the copy starts at the separator itself
    else:
        start = hit + 1
    sub = path[start:]
    length = len(sub)

    writes = []
    if limit == 0 and mutation != "zero_limit_writes_nul":
        pass                                   # bound 0 leaves the destination untouched
    elif limit <= 0:
        writes.append((0, 0))
    else:
        count = min(length, limit - 1) if mutation != "off_by_one_bound" else min(length, limit)
        writes.extend((i, sub[i]) for i in range(count))
        if mutation == "tail_nul_skipped" and count < length:
            pass                             # the truncation tail forgets its NUL store
        else:
            writes.append((count, 0))        # the NUL, copied by the loop or written by the tail

    fit = 1 if (length <= limit if mutation == "fits_uses_le" else length < limit) else 0
    eax = fit if mutation == "eax_upper_bits_zeroed" else (length & ~0xFF) | fit
    return {"writes": writes, "eax": eax}


def random_case(rng):
    """A path from a separator-carrying alphabet and a bound around its length."""
    alphabet = b"abcXYZ./\\: "
    size = rng.randrange(0, 41)
    path = bytes(rng.choice(alphabet) for _ in range(size))
    limit = rng.randrange(0, size + 6) if rng.random() < 0.8 else rng.randrange(0x100, 0x500)
    return {"path": path, "limit": limit}


def fixed_cases():
    """One case per regime the function pins down; the mutants diverge on these."""
    return [
        # no separator at all: the whole path is the name (bound roomy, fits)
        {"path": b"abc", "limit": 0x40},
        # a ':' after an earlier '/': the furthest answer wins, the name is past it
        {"path": b"a/b:c", "limit": 0x40},
        # a trailing separator: the name is empty, one NUL and a fit
        {"path": b"dir\\", "limit": 0x40},
        # exactly bound-1 characters: they all copy and the tail writes the NUL
        {"path": b"abcde", "limit": 6},
        # one character past the bound: truncated to bound-1 characters, does not fit
        {"path": b"abcdefg", "limit": 6},
        # a 300-character name without separators: EAX keeps the length's upper bits
        {"path": b"q" * 300, "limit": 0x400},
        # bound 0: nothing is written and nothing fits
        {"path": b"no-sep-here", "limit": 0},
        # bound 1: a single NUL and the name does not fit (it has length)
        {"path": b"xy", "limit": 1},
        # a name exactly as long as the bound: truncated to bound-1 characters, does not fit
        {"path": b"abcdef", "limit": 6},
    ]


MUTATIONS = [
    "separator_set_incomplete",         # ':' is not searched, so a ':'-last path keeps an earlier cut
    "first_separator_wins",             # the earliest separator wins instead of the furthest
    "no_separator_copies_nothing",      # a path without separators copies nothing instead of all
    "start_off_by_one",                 # the copy starts at the separator instead of after it
    "off_by_one_bound",                 # bound characters are copied instead of bound-1
    "tail_nul_skipped",                 # the truncation tail forgets its NUL store
    "fits_uses_le",                     # a name equal to the bound still counts as fitting
    "zero_limit_writes_nul",            # bound 0 writes a NUL into the untouched destination
    "eax_upper_bits_zeroed",            # the answer loses the name length's upper EAX bits
]


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    m.call(FUNC, case["_dest"], limit=CALL_LIMIT,
           regs={"eax": case["_path"], "ebx": case["limit"], "esi": D_ESI, "edi": D_EDI})
    if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    raw = bytes(m.read(case["_dest"], case["_dest_size"]))
    writes = [(i, b) for i, b in enumerate(raw) if b != FILL]
    return {
        "writes": writes,
        "eax": m.mu.reg_read(emu.UC_X86_REG_EAX) & 0xFFFFFFFF,
        "esi": m.mu.reg_read(emu.UC_X86_REG_ESI) & 0xFFFFFFFF,
        "edi": m.mu.reg_read(emu.UC_X86_REG_EDI) & 0xFFFFFFFF,
        "esp": m.mu.reg_read(emu.UC_X86_REG_ESP) & 0xFFFFFFFF,
    }


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        rig.plan(case)                    # plant first: the model reads only the planted inputs
        want = model_call(case, mutation)
        result = run(rig, case)
        if result["writes"] != want["writes"]:
            return f"case {number}: destination {result['writes']!r}, expected {want['writes']!r}"
        if result["eax"] != want["eax"]:
            return f"case {number}: EAX {result['eax']:#x}, expected {want['eax']:#x}"
        for name, sentinel in (("esi", D_ESI), ("edi", D_EDI)):
            if result[name] != sentinel:
                return f"case {number}: {name.upper()} came back {result[name]:#x}, expected {sentinel:#x}"
        if result["esp"] != emu.STACK + emu.STACK_SIZE - 0x1000:
            return f"case {number}: ESP {result['esp']:#x}"
    return None


FIXED = fixed_cases()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()