# SOURCE: Zero network statistics block 0x75b7a0..0x75bfb7 and tail-jump 0x40adb0 (`FUN_0040b0c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0040b0c0` (73 bytes; cited in docs/research/re/net-join.md:701).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040b0c0` | `net_stats_init` | 73 bytes (0x0040b0c0..0x0040b108), no args (tail-jump). Zeroes 0x818 bytes from 0x75b7a0 through 0x75bfb7 (first two dwords, overlapping rep movsd of 0x1fe dwords, plus six trailing dwords), sets ECX = 0x7076c0, and tail-jumps to FUN_0040adb0. Verified by `tools/emu/net_stats_init.py --mutation-check` | not ported |

## Verification

```sh
cd tools/emu
.venv/bin/python net_stats_init.py --exe /path/to/game.exe --mutation-check
```
