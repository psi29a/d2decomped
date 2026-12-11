#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""pn2: turn pn2_gidpack.py's lines into the `game SEED DIFF KIND MODS MINIONS` lines test_gidbinn_pack reads.
    python3 pn2_expect.py game_d0.txt game_d1.txt game_d2.txt > gidbinn_pack.expect
KIND is c when the guardian's flags word has bit 4 (champion), else u."""
import re
import sys

for path in sys.argv[1:]:
    for line in open(path):
        m = re.match(r"seed (\d+) diff (\d+) altar .* leaders (\d+) minions (\d+) .* flags (0x[0-9a-f]+) mods \[(.*?)\]", line)
        if not m:
            if line.startswith("seed"):
                sys.exit(f"pn2_expect: unparsed line: {line.strip()}")
            continue
        seed, diff, leaders, minions, flags, mods = m.groups()
        if leaders != "1":
            sys.exit(f"pn2_expect: not one leader: {line.strip()}")
        nmods = len([x for x in mods.split(",") if x.strip()])
        print(f"game {seed} {diff} {'c' if int(flags, 16) & 4 else 'u'} {nmods} {minions}")
