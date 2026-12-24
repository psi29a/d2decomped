# CLIENT: Signed-above-0x80 byte delta pair apply (`FUN_0045d8c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045d8c0` (58 bytes; cited in
`docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045d8c0` | `scmd_delta_pair_apply` | 58 bytes (`0x0045d8c0..0x0045d8f9`), custom register convention (`AL`, `CL`, `EDX=base_x`, stack `(base_y, out_x, out_y)`), `RET 0xc`, leaf function. Zero-extends `AL` and `CL`, subtracts `0x100` from each iff strictly greater than `0x80` (`0x80` remains `+128`), adds `AL` to `EDX` and `CL` to `base_y`, and writes the low 16-bit results to `[out_x]` and `[out_y]`. Verified by `tools/emu/scmd_delta_pair_apply.py --mutation-check` | not ported |

## `FUN_0045d8c0` (`scmd_delta_pair_apply`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045d8c0..0x0045d8e2` | `movzx eax, al`; if `> 0x80` sub `0x100`; same for `cl` | decode byte deltas with strict `> 0x80` threshold |
| `0x0045d8e3..0x0045d8f9` | `word [out_x] = eax + edx`; `word [out_y] = ecx + base_y`; `ret 0xc` | store updated 16-bit coordinate pair |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_delta_pair_apply.py --exe /path/to/game.exe --mutation-check
```
