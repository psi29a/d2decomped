# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00457420 (cache_end_wrapper) of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python cache_end_wrapper.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00457420

`FUN_00457420` (21 bytes, 0x457420..0x457434) is the cache-end wrapper
client-leave-game-teardown.md:42 calls. The listing below is `Disasm 0x457420
0x457435` of 2026-12-22.

    00457420  PUSH ESI                 ; save the caller's ESI
    00457421  MOV ESI,ECX              ; ECX -> ESI: the value both resets are given
    00457423  PUSH ESI                 ; one argument word for the first call
    00457424  CALL 0x005fde10          ; lru_cache_end (frontier-ring.md:348)
    00457429  PUSH ESI                 ; one argument word for the second call
    0045742a  CALL 0x005ffe30          ; spritecache_reset (frontier-ring.md:166)
    0045742f  POP ESI                  ; restore it from that same slot
    00457430  JMP 0x00470290           ; tail jump, gfx.md

`Disasm 0x5ffe30 0x5ffe40` shows spritecache_reset taking its argument at `[EBP+8]`
and ending `POP EBP; RET 4`, so it cleans the one word the wrapper pushes.
lru_cache_end does something different: its last instructions are `POP ESI; POP EBP;
RET 0xc` (the bytes at 0x5fdf3f..0x5fdf45), which removes twelve bytes above its
return address — three words, while this wrapper hands it one. Nothing sits above the
frame on argument path: `Disasm 0x44c890 0x44c8e0` shows its only caller
`client_leave_game_teardown` (`FUN_0044c890`, names.tsv) running
`xor ecx,ecx; call 0x457420`, so the argument both resets receive is zero on that
path, and a scan of .text for calls to 0x5fde10 finds this single site (2026-12-22).
The measured consequence is what this oracle pins
down: the wrapper's own arithmetic leaves ESP eight bytes higher than the
save/restore pair assumes, so the `POP ESI` restores a word from above the frame
rather than the one it saved, and the tail jump returns into that stale word.

The oracle hooks all three targets and records each one's incoming ESP: registered at
three stack words for lru_cache_end and one for spritecache_reset, those hooks pop
what the real epilogues pop, so the drift shows up in the numbers. The hook standing
for the tail target raises `ReachedTail` instead of returning, which unwinds the call
without letting control fall into the stale word above the frame."""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x457420
NAME = "cache_end_wrapper"
LRU_CACHE_END = 0x5FDE10              # FUN_005fde10, ends POP ESI; POP EBP; RET 0xc
SPRITECACHE_RESET = 0x5FFE30          # FUN_005ffe30, ends POP EBP; RET 4
GFX_TAIL_TARGET = 0x470290            # where the wrapper's tail jump lands

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("568bf1" "56" "e8e7691a00" "56" "e8018a1a00" "5e" "e95b8e0100")

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # no stack arguments: the return word alone
RET_MAGIC = emu.RET_MAGIC

# A hook stub sits four bytes below the true callee entry, so these ESP numbers are
# harness values; what they pin down is the arithmetic between them. The step from the
# first to the second is lru_cache_end removing three words above its return address,
# then the wrapper pushing one word and the call pushing its own.
ESP_LRU = ENTRY_ESP - 12
ESP_SPRITE = ENTRY_ESP - 4
ESP_TAIL = ENTRY_ESP + 8

CALLS = ("lru_cache_end", "spritecache_reset", "gfx_tail_target")


class ReachedTail(Exception):
    """Raised by the tail target's hook: the wrapper reached its JMP and nothing after it
    matters to this oracle."""


class Rig:
    """One emulator with the three targets hooked, so which of them runs, in which
    order, with which argument and at which stack depth is what the oracle observes."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.seen = []                # (label, incoming ESP, argument words)

        def record(label, reads, tail=False):
            def handler(entry):
                arguments = [entry.arg(index) for index in range(reads)]
                self.seen.append((label, entry.mu.reg_read(UC_X86_REG_ESP), arguments))
                if tail:
                    raise ReachedTail()
                return 0x1234
            return handler

        machine.hook(LRU_CACHE_END, record(CALLS[0], 1), 3)   # its real RET 0xc removes three words
        machine.hook(SPRITECACHE_RESET, record(CALLS[1], 1), 1)   # its real RET 4 removes one
        machine.hook(GFX_TAIL_TARGET, record(CALLS[2], 0, tail=True), 0)

    def run(self, argument):
        """Call the wrapper with one value in ECX and read back what ran."""
        machine = self.machine
        self.seen = []
        try:
            machine.call(FUNC, ecx=argument, limit=LIMIT)
        except ReachedTail:
            pass                       # it left through its tail jump; nothing runs after that
        return {"seen": list(self.seen)}


def model(argument, mutation=None):
    """What the wrapper should do from the disassembly and the case inputs only."""
    seen = [(CALLS[0], ESP_LRU, [argument]),
            (CALLS[1], ESP_SPRITE, [argument]),
            (CALLS[2], ESP_TAIL, [])]
    if mutation == "calls_in_the_other_order":
        seen = [seen[1], seen[0], seen[2]]
    elif mutation == "spritecall_dropped":
        seen = [seen[0], seen[2]]
    elif mutation == "tail_jump_missing":
        seen = [seen[0], seen[1]]
    elif mutation == "extra_lru_call":
        seen = [seen[0], seen[0], seen[1], seen[2]]
    elif mutation == "argument_not_from_ecx":              # the calls get zero instead
        seen = [(label, esp, [0] if arguments else arguments) for label, esp, arguments in seen]
    elif mutation == "lru_cleans_only_one_word":           # as if it ended RET 4 like its sibling
        seen = [seen[0], (CALLS[1], ESP_SPRITE + 8, [argument]), (CALLS[2], ESP_TAIL + 8, [])]
    elif mutation == "sprite_cleans_three_words":          # the reverse assumption
        seen = [seen[0], (CALLS[1], ESP_SPRITE, [argument]), (CALLS[2], ESP_TAIL - 8, [])]

    if mutation == "lru_its_frame_shifts_by_four":         # as if it removed one word less
        seen = [seen[0], (CALLS[1], ESP_SPRITE + 4, [argument]), (CALLS[2], ESP_TAIL + 4, [])]
    elif mutation == "wrapper_push_omitted":               # as if the second call took no word
        seen = [seen[0], (CALLS[1], ESP_SPRITE - 4, []), (CALLS[2], ESP_TAIL - 4, [])]
    return {"seen": list(seen)}


OBSERVABLES = ("seen",)

MUTATIONS = ("calls_in_the_other_order", "spritecall_dropped", "tail_jump_missing",
             "extra_lru_call", "argument_not_from_ecx", "lru_cleans_only_one_word",
             "sprite_cleans_three_words", "lru_its_frame_shifts_by_four",
             "wrapper_push_omitted")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, list) and isinstance(want, list):
        if len(got) != len(want):
            return f"call count got={len(got)} want={len(want)}"
        for index, (a, b) in enumerate(zip(got, want)):
            if a == b:
                continue
            left = [a[0], hex(a[2][0]) if a[2] else (), f"0x{a[1]:x}"]
            right = [b[0], hex(b[2][0]) if b[2] else (), f"0x{b[1]:x}"]
            return f"call {index} got={tuple(left)} want={tuple(right)}"
        return None
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the model over repeated calls; the wrapper takes no input beyond the argument
    pointer in ECX, so each case differs only by that pointer."""
    rng = random.Random(seed)
    rig = Rig(exe)
    cases = [rng.randrange(0x1000_0000, 0x4000_0000, 16) or 0x2000_0000
             for _ in range(max(count, 6))]
    for case_index, argument in enumerate(cases):
        got = rig.run(argument)
        want = model(argument, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} ecx=0x{argument:x} "
                        f"{key}: {difference}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    ran = max(args.count, 6)
    print(f"ok: {ran} cases for FUN_{FUNC:08x} {NAME} (ECX values from --seed)", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()
