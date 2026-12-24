# PARTY: Two-unit same-party check (`FUN_004c5910`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004c5910` (74 bytes; cited in
`docs/research/re/party.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004c5910` | `units_same_party_check` | 74 bytes (`0x004c5910..0x004c5959`), fastcall (`ECX = unit_a`, `EDX = unit_b`). Resolves `unit_b` roster ID (`-1` if null, else `[unit_b+0xc]`, passing through `FUN_00479150` when `[unit_b] == 1` and returning `0` immediately if that yields `-1`), resolves `unit_a` roster ID (`-1` if null, else `[unit_a+0xc]`), calls `roster_same_party_pair` (`FUN_0047a520`), and normalizes the result to `0` or `1`. Verified by `tools/emu/units_same_party_check.py --mutation-check` | not ported |

## `FUN_004c5910` (`units_same_party_check`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004c5910..0x004c5919` | `test edx, edx`; null -> `eax = -1` | default `unit_b` ID when null |
| `0x004c5930..0x004c5947` | if `[edx] == 1`: `eax = FUN_00479150([edx+0xc])`; if `eax == -1` return `0` | monster owner lookup |
| `0x004c591a..0x004c592f` | if `unit_a == 0`: `roster_same_party_pair(-1, eax) != 0` | null `unit_a` path |
| `0x004c5948..0x004c5959` | else: `roster_same_party_pair([unit_a+0xc], eax) != 0` | non-null `unit_a` path |

## Verification

```sh
cd tools/emu
.venv/bin/python units_same_party_check.py --exe /path/to/game.exe --mutation-check
```
