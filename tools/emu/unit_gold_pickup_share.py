# SPDX-License-Identifier: GPL-3.0-or-later
"""Split of a gold share under a unit's purse limit on local game.exe 1.14d, against Python integers.

Run: uv run python unit_gold_pickup_share.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: FUN_00540650

FUN_00540650 (unit_gold_pickup_share) is the capped split the party gold
pickup loop in FUN_00540900 uses: ECX carries the unit, EAX the amount, and
the two stack arguments are output dwords. It writes to out1 how much of the
amount fits into the purse — cap (stat 12 x 10000, wrapping in 32 bits) minus
current gold (stat 14) — and to out2 the rest. The caller adds out1 to the
unit's stat-14 gold through FUN_0053ff00 and keeps the remainder for the next
picker. Each case drives it with scripted stat values through a hook of
unit_stat_value (FUN_00625480) — arguments asserted, layer 0 only — and
compares both outputs against a masked Python model, including the wraps the
32-bit compares admit (amount + gold above 2^32, or current gold already
above the cap). `--mutation-check` plants defects in the model and requires
each to be caught. d2d's split is Loot::take's min(share, room) (party.md
"FUN_00540650 — the capped split"); it agrees at or under the cap.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CORE, STAT_VALUE = 0x540650, 0x625480
M32 = 0xFFFFFFFF


def predict(stat12, stat14, amount):
    """The split the function performs: (into purse, overflow), all masked to 32 bits."""
    limit = (stat12 * 10000) & M32
    if (stat14 + amount) & M32 <= limit:
        return amount & M32, 0
    room = (limit - stat14) & M32
    return room, (amount - room) & M32


MUTATIONS = {   # model defects the oracle must catch
    "outputs_swapped": lambda s12, s14, n: predict(s12, s14, n)[::-1],       # believes out2 takes the fit
    "limit_without_current": lambda s12, s14, n: (((n & M32), 0) if (n & M32) <= ((s12 * 10000) & M32)
                                                   else ((s12 * 10000) & M32, (n - (s12 * 10000)) & M32)),
    "overflow_ignored": lambda s12, s14, n: (predict(s12, s14, n)[0], 0),     # forgets the overflow it sends back
    "stat_ids_swapped": lambda s12, s14, n: predict(s14, s12, n),            # reads 14 where it wants the cap field 12
}


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.stats = {}          # (unit pointer, stat id) -> value for the hooked getter
        self.calls = []
        self.machine.hook(STAT_VALUE, self.stat_value, 3)   # unit, stat id, layer: three stack dwords

    def stat_value(self, machine):
        unit, stat, layer = machine.arg(0), machine.arg(1), machine.arg(2)
        if unit == 0:            # the real getter returns 0 for a null unit
            return 0
        if stat not in (12, 14) or layer != 0:
            raise SystemExit(f"FUN_{STAT_VALUE:08x} unexpected args: unit={unit:#x} stat={stat} layer={layer}")
        self.calls.append((unit, stat))
        return self.stats.get((unit, stat), 0)

    def share(self, stat12, stat14, amount):
        """Runs FUN_00540650 as the caller does; returns (out1, out2)."""
        machine = self.machine
        unit = machine.alloc(8)
        self.stats[(unit, 12)], self.stats[(unit, 14)] = stat12, stat14
        out1, out2 = machine.alloc(4), machine.alloc(4)
        for slot in (out1, out2):
            machine.w32(slot, 0x5A5A5A5A)   # a sentinel the body must overwrite
        machine.call(CORE, out1, out2, ecx=unit, regs={"eax": amount}, limit=5_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{CORE:08x} did not return within the budget")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise SystemExit(f"FUN_{CORE:08x} popped the wrong number of arguments")
        return machine.r32(out1), machine.r32(out2)


FIXED_CASES = [   # stat12, stat14, amount: fit, overflow, and a purse above the cap
    (5, 30000, 25000),
    (5, 49990, 10),
    (1, 70000, 1000),
]


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and the model; returns the first difference or None."""
    rng = random.Random(seed)
    count = max(count, len(FIXED_CASES))
    for number in range(count):
        if number < len(FIXED_CASES):
            stat12, stat14, amount = FIXED_CASES[number]
        else:
            stat12, amount = rng.randint(0, 500), rng.choice((0, 1, rng.randrange(0, 60_000)))
            if rng.random() < 0.3 and amount:                    # exact fit at the cap
                stat14 = ((stat12 * 10000) & M32) - amount
            else:                                                # purse sometimes above the cap
                stat14 = rng.choice((rng.randrange(0, (stat12 * 10000) + 1), (stat12 * 10000) + rng.randrange(0, 50_000)))
        got = rig.share(stat12, stat14, amount)
        want = MUTATIONS.get(mutation, predict)(stat12, stat14, amount)
        if got != want:
            return (f"case {number} FUN_{CORE:08x} s12={stat12} s14={stat14:#x} n={amount}: "
                    f"got {tuple(map(hex, got))} != expected {tuple(map(hex, want))}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{CORE:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()