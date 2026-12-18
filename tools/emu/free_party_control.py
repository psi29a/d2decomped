# SPDX-License-Identifier: GPL-3.0-or-later
r"""free_party_control against game.exe (FUN_00540000).

    cd tools/emu && .venv/bin/python free_party_control.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00540000

FUN_00540000 (0x540000..0x5400aa, no stack words, plain RET) is the
FreePartyControl party.md:20 documents for the host's game block in ECX: it
frees every member node, every party sub, then the control block itself, over
".\UNIT\Party.cpp" lines 0x3f / 0x43 / 0x47. A null game block asserts id
0x2e through FUN_00408090 / FUN_00408a60 and then hands -1 to the fatal exit
FUN_00681e09. The control pointer lives at game +0x1d2c (net-host.md, cited by
party.md); a null one is skipped without touching anything.

The walks (trace: /tmp/t548_main.txt):

- subs start at [control+4]; each sub's member chain head sits at +4 and its
  next sub at +8. A sub with a non-null chain frees every member through the
  wrapper FUN_0040b480 at line 0x3f (the pool in ECX is [game+0x1c], the block
  in EDX, then the file pointer 0x6e0b88, the line and 0 on the stack); the
  chain runs through member +4. The sub itself is freed next at line 0x43 and
  the walk continues at the saved +8 word, so every link is read before its
  block goes.
- after the last sub, the control block is freed at line 0x47 and
  [game+0x1d2c] takes 0. A control with no subs skips straight to that free.

## Oracle

The wrapper and the fatal exit are hooked stand-ins: the wrapper records
(pool, block, file pointer, line, flag) and answers 0x33 without touching
memory; the fatal exit records its argument and returns a sentinel, which lets
the null-block case run to its RET with page 0 mapped so the post-exit reads
stay observable. The model replays both walks over a word store - machine words
in a real run, a seeded dict in the fixed-case self-check - and compares the
recorded calls against it plus every word of the game block (its final +0x1d2c
included). Four fixed cases: a sub with two members followed by an empty one,
a control whose sub list is empty, a null game block and a null control slot.
Seven planted defects - `frees_sub_before_members`, `members_walk_via_plus_zero`,
`outer_next_via_plus_four`, `line_ids_shifted`, `skips_control_free`,
`slot_not_cleared` and `pool_from_control` - diverge on a fixed case (the
self-check proves it), so each is caught at the default count and at
`--count 1`. Random cases re-roll sub and member counts with distinct guid
words.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn import UC_PROT_ALL, UcError
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x540000            # free_party_control: the game block in ECX, plain RET
WRAPPER = 0x40B480         # FUN_0040b480, the free wrapper: pool in ECX, ret 0xc
FATAL_EXIT = 0x681E09      # FUN_00681e09, the fatal exit, ret 4
ADDRESS_CALL = 0x408090    # the assert helper that hands back a call site
REPORT = 0x408A60          # the diagnostic, which imports WSACleanup for real
SLOT = 0x1D2C              # game +0x1d2c: the D2UnitPartyControl pointer
POOL_FIELD = 0x1C          # game +0x1c: the pool handed to the wrapper
FILE_PTR = 0x6E0B88        # ".\UNIT\Party.cpp"
LINE_MEMBERS = 0x3F        # Party.cpp line 0x3f, each member node
LINE_SUB = 0x43            # line 0x43, each party sub
LINE_CONTROL = 0x47        # line 0x47, the control block
GAME_SIZE = 0x1D40         # covers the +0x1d2c slot at a word boundary
FILL = 0xEE
POOL = 0x51515151          # the pool sentinel at game+0x1c, as in inactive_unit_lists_free.py
FREE_ANSWER = 0x33         # what the wrapper stand-in answers (the function ignores it)
FATAL_RETURN = 0xF00DBEEF  # what the fatal-exit stand-in hands back
NULL_FATAL_WORD = 0xFFFFFFFF   # the -1 the null path pushes
ESP_AFTER_RET = emu.STACK + emu.STACK_SIZE - 0x1000   # plain RET answer, constant
LIMIT_INSTR = 2000


class CaseFailure(Exception):
    pass


def free_walk(get, game, claim=None):
    """The faithful transcription of 0x540000..0x5400aa over one word store.

    Returns (calls, slot_after): calls carries the full wrapper tuples and the
    fatal record; slot_after is what [game+0x1d2c] must hold once the function
    has run (None when there is no game block)."""
    if game == 0:
        return [("fatal", NULL_FATAL_WORD)], None
    calls = []
    control = get(game + SLOT)
    pool = control if claim == "pool_from_control" else get(game + POOL_FIELD)
    line_shift = 1 if claim == "line_ids_shifted" else 0

    def freed(line, block):
        calls.append(("free", pool, block, FILE_PTR, line, 0))

    slot_after = control
    if control != 0:
        sub_first = claim == "frees_sub_before_members"
        member_next_field = 0 if claim == "members_walk_via_plus_zero" else 4
        sub_next_field = 4 if claim == "outer_next_via_plus_four" else 8
        try:
            sub = get(control + 4)
            while sub != 0:
                members = []
                member = get(sub + 4)
                while member != 0:
                    members.append(member)
                    member = get(member + member_next_field)
                if not sub_first:
                    for block in members:
                        freed(LINE_MEMBERS + line_shift, block)
                    freed(LINE_SUB + line_shift, sub)
                else:
                    freed(LINE_SUB + line_shift, sub)
                    for block in members:
                        freed(LINE_MEMBERS + line_shift, block)
                sub = get(sub + sub_next_field)
        except KeyError as err:
            raise CaseFailure(f"read at {err.args[0]:#x} leaves the seeded words") from None
        if claim != "skips_control_free":
            freed(LINE_CONTROL + line_shift, control)
        if claim != "slot_not_cleared":
            slot_after = 0
    return calls, slot_after


def build_fake(spec):
    """A dict-world stand-in for one fixed spec with the pointer shape the real
    layout gives: nodes 16 bytes apart, member blocks 8 apart, guids distinct
    words that are not addresses. Returns (words, game)."""
    words = {}
    base = 0x30000000
    game = base
    words[game + POOL_FIELD] = POOL
    if spec.get("game_null"):
        return words, 0
    subs = spec["subs"]
    control_null = spec.get("control_null", False)
    control = base + 0x100
    words[game + SLOT] = 0 if control_null else control
    if not control_null:
        sub_addrs = [base + 0x200 + 0x40 * i for i in range(len(subs))]
        member_base = base + 0x800
        words[control + 4] = sub_addrs[0] if subs else 0
        for index, members in enumerate(subs):
            sub = sub_addrs[index]
            words[sub + 4] = member_base if members else 0
            words[sub + 8] = sub_addrs[index + 1] if index + 1 < len(subs) else 0
            for offset in range(len(members)):
                block = member_base + 8 * offset
                words[block] = 0x13579BDF + 0x111 * (index * 8 + offset)
                words[block + 4] = (member_base + 8 * (offset + 1)
                                    if offset + 1 < len(members) else 0)
    return words, game


FIXED = [
    ("sub_with_members_then_an_empty_one", {"subs": [[1, 2], []]},
     "a sub with two members followed by an empty one"),
    ("control_without_subs", {"subs": []}, "a control whose sub list is empty"),
    ("null_game_block", {"game_null": True, "subs": []}, "the null game block asserts and exits"),
    ("null_control_slot", {"subs": [], "control_null": True}, "a null control slot frees nothing"),
]

CLAIMS = ("frees_sub_before_members", "members_walk_via_plus_zero",
          "outer_next_via_plus_four", "line_ids_shifted", "skips_control_free",
          "slot_not_cleared", "pool_from_control")


def _self_check():
    """Every claim must diverge from the baseline walk on a fixed case."""
    caught = set()
    for _name, spec, _label in FIXED:
        if spec.get("game_null"):
            continue
        words, game = build_fake(spec)
        baseline = free_walk(words.__getitem__, game)
        for claim in CLAIMS:
            try:
                mutant = free_walk(words.__getitem__, game, claim=claim)
            except CaseFailure:
                mutant = None
            if mutant != baseline:
                caught.add(claim)
    return caught


_missing = [c for c in CLAIMS if c not in _self_check()]
if _missing:
    raise AssertionError(f"the fixed cases do not catch {_missing}")


def random_case(rng):
    if rng.random() < 0.1:
        return {"game_null": True, "subs": []}
    subs = []
    for _ in range(rng.randrange(3)):            # 0 to 2 subs
        members = [rng.choice((1, 2, 3)) if rng.random() < 0.8 else rng.randrange(4)
                   for _ in range(rng.randrange(4))]
        subs.append(members)
    spec = {"subs": subs}
    if not subs and rng.random() < 0.3:
        spec["control_null"] = True
    return spec


def struct_pack_guid(seed):
    return (0x13579BDF + 0x111 * seed).to_bytes(4, "little")


def layout(machine, spec):
    """Build the real graph for one spec; returns the game block or 0."""
    if spec.get("game_null"):
        return 0
    game = machine.alloc(GAME_SIZE, zero=False)
    machine.mu.mem_write(game, bytes([FILL]) * GAME_SIZE)
    machine.w32(game + POOL_FIELD, POOL)
    subs = spec["subs"]
    if not subs or spec.get("control_null"):
        machine.w32(game + SLOT, 0)
        return game
    control = machine.alloc(0x40, zero=False)
    machine.mu.mem_write(control, bytes([FILL]) * 0x40)
    machine.w32(game + SLOT, control)
    sub_addrs = [machine.alloc(0x10, zero=False) for _ in subs]
    member_blocks = []
    for members in subs:
        blocks = []
        for seed in members:
            block = machine.alloc(8, zero=False)
            machine.mu.mem_write(block, struct_pack_guid(seed))
            blocks.append(block)
        member_blocks.append(blocks)
    machine.w32(control + 4, sub_addrs[0] if sub_addrs else 0)
    for index, sub in enumerate(sub_addrs):
        machine.mu.mem_write(sub, bytes([FILL]) * 0x10)
        blocks = member_blocks[index]
        machine.w32(sub + 4, blocks[0] if blocks else 0)
        machine.w32(sub + 8, sub_addrs[index + 1] if index + 1 < len(sub_addrs) else 0)
        for offset, block in enumerate(blocks):
            pnext = blocks[offset + 1] if offset + 1 < len(blocks) else 0
            machine.w32(block + 4, pnext)
    return game


class Recorder:
    def __init__(self, machine):
        self.calls = []
        machine.hook(WRAPPER, self.on_wrapper, 3)
        machine.hook(FATAL_EXIT, self.on_fatal, 1)
        # the null path's diagnostic pair: real FUN_00408a60 reaches an import
        # (WSACleanup); neither return value is used and the tail normalises
        # ESP through EBP, so both stand in with a plain RET (account_list_entry_add hooks REPORT at 0 too)
        machine.hook(ADDRESS_CALL, self.on_nothing, 0)
        machine.hook(REPORT, self.on_nothing, 0)

    def on_nothing(self, _e):
        return 0

    def on_wrapper(self, e):
        self.calls.append(("free", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           e.arg(0), e.arg(1), e.arg(2)))
        return FREE_ANSWER

    def on_fatal(self, e):
        self.calls.append(("fatal", e.arg(0) & 0xFFFFFFFF))
        return FATAL_RETURN


def verify(machine, recorder, spec, claim=None):
    recorder.calls.clear()
    game = layout(machine, spec)
    if game == 0:
        machine.call(FUNC, ecx=0, limit=LIMIT_INSTR)
        want_calls, _slot = free_walk(lambda _addr: 0, 0, claim=claim)
        got_esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if recorder.calls != want_calls:
            raise CaseFailure(f"calls: got {recorder.calls!r}, expected {want_calls!r}")
        if got_esp != ESP_AFTER_RET:
            raise CaseFailure(f"ESP {got_esp:#x}, expected {ESP_AFTER_RET:#x}")
        return

    snapshot = {addr: machine.r32(addr) for addr in range(game, game + GAME_SIZE, 4)}

    def get(addr):
        try:
            return machine.r32(addr)
        except UcError:
            raise CaseFailure(f"read at {addr:#x} leaves the mapped words") from None

    want_calls, slot_after = free_walk(get, game, claim=claim)

    machine.call(FUNC, ecx=game, limit=LIMIT_INSTR)

    got_esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if got_esp != ESP_AFTER_RET:
        raise CaseFailure(f"ESP {got_esp:#x}, expected {ESP_AFTER_RET:#x}")
    if recorder.calls != want_calls:
        raise CaseFailure(f"calls: got {recorder.calls!r}, expected {want_calls!r}")
    for addr, before in snapshot.items():
        expected = slot_after if addr == game + SLOT else before
        got = machine.r32(addr)
        if got != expected:
            raise CaseFailure(f"[{addr:#x}] is {got:#010x}, expected {expected:#010x}")


def run_case(machine, recorder, spec, label, claim=None):
    try:
        verify(machine, recorder, spec, claim=claim)
    except CaseFailure as err:
        return str(err)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe under the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=20261218)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    machine.mu.mem_map(0, 0x4000, UC_PROT_ALL)   # the post-fatal reads of the null path
    recorder = Recorder(machine)

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                _name, spec, label = FIXED[number]
            else:
                spec = random_case(rng)
                label = f"random {spec!r}"
            failed = run_case(machine, recorder, spec, label, claim=claim)
            if failed:
                return f"case {number} ({label}): {failed}"
        return None

    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x} free_party_control")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()