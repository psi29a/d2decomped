#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Turn gidbinn_pack.py's lines into the lines test_gidbinn_pack reads:
    python3 gidbinn_pack_expect.py game_d0.txt game_d1.txt game_d2.txt > gidbinn_pack.expect
Line: `game SEED DIFF KIND MODIDS PACK GLO GHI`: KIND c when the guardian's flags word has bit 4 (champion) else u; MODIDS the mod bytes
in order, comma separated; PACK the minions made; GLO and GHI the game's seed {low, high} just before FUN_005b9930 (the unit's seed
is one step of it)."""
import re
import sys

for path in sys.argv[1:]:
    for line in open(path):
        m = re.match(r"seed (\d+) diff (\d+) altar .* leaders (\d+) minions (\d+) .* flags (0x[0-9a-f]+) mods \[(.*?)\] .* gamestream (0x[0-9a-f]+),(0x[0-9a-f]+)", line)
        if not m:
            if line.startswith("seed"):
                sys.exit(f"gidbinn_pack_expect: unparsed line: {line.strip()}")
            continue
        seed, diff, leaders, minions, flags, mods, glo, ghi = m.groups()
        if leaders != "1":
            sys.exit(f"gidbinn_pack_expect: not one leader: {line.strip()}")
        ids = ",".join(x.strip() for x in mods.split(",") if x.strip())
        print(f"game {seed} {diff} {'c' if int(flags, 16) & 4 else 'u'} {ids or '-'} {minions} {int(glo, 16)} {int(ghi, 16)}")
