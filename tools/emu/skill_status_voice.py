# SPDX-License-Identifier: GPL-3.0-or-later
r"""The refused-skill voice, on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python skill_status_voice.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00461070

FUN_00461070 (`0x461070..0x4610af`, 67 bytes, EAX the status, one stack
argument, plain `RET 4`) is called from `FUN_004610c0` when a skill is
refused:

- The status is compared as a signed dword against the count at
  `0x711ef0`: when the count is at or below the status it takes the fatal
  error path, line `0x2cb`.
- Otherwise the word at `0x711ddc + status * 4` (a dword-stride word
  table) is loaded with `MOVZX EDX`: when it is non-zero, `FUN_004cb9c0`
  is called with ECX the stack argument and EDX the word.

skills.md reads the table as status 1 = `0x15` (needmana), 2..4 = `0x13`
(impossible), the rest 0. This oracle sets the table itself, so it checks
the bounds, the word width and the voice arguments, not those values.

## The oracle

The function runs as game.exe wrote it. Only the fatal path
(`FUN_00408a60`, recording its line) and the voice callee
`FUN_004cb9c0` are hooked. Fixed cases cover the count bound from both
sides, a zero and a negative count, a negative status, a zero word and a
word with its high half set; random cases re-roll all of it.
`--mutation-check` plants defects in the model: `bound_inclusive`,
`bound_unsigned`, `dword_not_word`, `voice_ctx_wrong` and
`voice_gate_dropped`.

No MPQs are read. `skill_status.py client` runs `FUN_00461070` inside
`FUN_004610c0` against the booted tables; this oracle runs it on its own.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x461070                  # the refused-skill voice
VOICE = 0x4CB9C0                  # the voice callee, plain RET
GET_IP = 0x408090                 # the fatal path's first call
ERR_HALT = 0x408A60               # the fatal path's halt, arg 2 is the line
TABLE = 0x711DDC                  # word per status, dword stride
COUNT = 0x711EF0                  # the status count (signed)
HIGH = 0xABCD                     # high half of every table entry


class Halt(Exception):
    """The fatal error path, with the source line it was given."""

    def __init__(self, line):
        super().__init__(line)
        self.line = line


def _u32(value):
    return value & 0xFFFFFFFF


def _s32(value):
    return value - 0x100000000 if value & 0x80000000 else value


def expected(case, mutation=None):
    """("halt", line) or ("voice", (ctx, word)) or ("quiet",)."""
    count, status, words, ctx = case["count"], case["status"], case["words"], case["ctx"]
    if mutation == "bound_unsigned":
        in_range = _u32(count) > _u32(status)
    elif mutation == "bound_inclusive":
        in_range = status < count or status == count
    else:
        in_range = _s32(count) > _s32(status)
    if not in_range:
        return ("halt", 0x2CB)
    word = case["neg_word"] if status == -1 else (words[status] if 0 <= status < len(words) else 0)
    if mutation == "dword_not_word":
        word = (HIGH << 16) | word
    if word == 0 and mutation != "voice_gate_dropped":
        return ("quiet",)
    return ("voice", (status if mutation == "voice_ctx_wrong" else ctx, word))


class Rig:
    """Runs FUN_00461070 on game.exe with only the fatal path and voice hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.log = []
        machine = self.machine
        machine.hook(GET_IP, self.on_get_ip, 0)
        machine.hook(ERR_HALT, self.on_halt, 0)
        machine.hook(VOICE, self.on_voice, 0)

    def on_get_ip(self, current):
        return 0

    def on_halt(self, current):
        raise Halt(current.arg(2))

    def on_voice(self, current):
        self.log.append(("voice", _u32(current.mu.reg_read(UC_X86_REG_ECX)),
                         _u32(current.mu.reg_read(UC_X86_REG_EDX))))
        return 0


def fixed_cases():
    """The count bound from both sides, and words zero and non-zero."""
    def case(count, status, words, ctx=0x6000, neg_word=0):
        return {"count": count, "status": status, "words": words, "ctx": ctx, "neg_word": neg_word}

    return [
        case(9, 1, [0] * 9, 0x6000),                    # word 0: quiet
        case(9, 1, [0x15] + [0] * 8),                   # needmana word
        case(9, 8, [0] * 8 + [0x13]),                   # last valid status
        case(9, 9, [0x13] * 9),                         # at the count: halt
        case(9, 10, [0x13] * 9),                        # above the count: halt
        case(9, -1, [0x13] * 9, neg_word=0x13),         # negative passes: word before the table
        case(9, -1, [0x13] * 9, neg_word=0),            # negative, zero word: quiet
        case(0, 0, []),                                 # zero count: halt
        case(-1, 0, [0x13]),                            # negative count: halt
        case(9, 2, [0, 0, 0xFFFF] + [0] * 6, 0x7000),   # word 0xffff, other ctx
        case(9, 0, [0x8000] + [0] * 8),                 # word with the top bit
    ]


def random_case(rng):
    count = rng.choice((0, 1, 8, 9, 16, -1, rng.randrange(-2, 20)))
    width = max(0, count) if count > 0 else 0
    status = rng.choice((count - 1, count, count + 1, -1, 0, 1, 8, 255,
                         rng.randrange(0, max(2, count + 3))))
    status = max(status, -1)          # only the word before the table is set up
    return {"count": count, "status": status,
            "words": [rng.randrange(0x10000) for _ in range(width)],
            "neg_word": rng.randrange(0x10000),
            "ctx": rng.choice((0, 0x6000, rng.randrange(0x10000)))}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        machine.w32(COUNT, _u32(one["count"]))
        for slot in range(-1, 32):
            word = one["neg_word"] if slot == -1 else (one["words"][slot] if slot < len(one["words"]) else 0)
            machine.w32(TABLE + slot * 4, (HIGH << 16) | word)
        rig.log = []
        want = expected(one, mutation)
        try:
            machine.call(FUNC, _u32(one["ctx"]), regs={"eax": _u32(one["status"])})
            got = ("voice", rig.log[0][1:]) if rig.log else ("quiet",)
        except Halt as halt:
            got = ("halt", halt.line)
        if got != want:
            return (f"case {number}: status {one['status']} with count {one['count']} gives "
                    f"{got}, the model says {want}")
    return None


MUTATIONS = [
    "bound_inclusive",   # the status at the count is accepted
    "bound_unsigned",    # the count comparison is unsigned, so negatives pass
    "dword_not_word",    # the whole dword is voiced, not the low word
    "voice_ctx_wrong",   # the voice gets the status in ECX, not the stack argument
    "voice_gate_dropped",  # the voice runs for a zero word
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} refused-skill voice cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
