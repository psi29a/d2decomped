# STORM: Huffman symbol bit-code emitter (`FUN_0041d9e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0041d9e0` (75 bytes; cited in
`docs/research/re/source-bits.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041d9e0` | `huffman_symbol_bits_put` | 75 bytes (`0x0041d9e0..0x0041da2a`), thiscall (`ECX = tree`, `[ebp+8] = bitwriter`, `[ebp+0xc] = symbol`, `ret 8`). Looks up leaf `node = [tree + symbol*4 + 0x306c]`, walks parent links at `+0x10` until null, shifting `([parent+0x14] != child)` into the LSB of `ESI` on each step while counting steps in `EDI`, then emits `(ESI, EDI)` via `storm_bits_put` (`FUN_0041d950`). Verified by `tools/emu/huffman_symbol_bits_put.py --mutation-check` | not ported |

## `FUN_0041d9e0` (`huffman_symbol_bits_put`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0041d9e0..0x0041d9f9` | `node = [ecx + sym*4 + 0x306c]`; `parent = [node+0x10]`; init `esi = edi = 0` | fetch leaf and first parent |
| `0x0041da00..0x0041da1a` | loop while `parent != 0`: `esi = (esi << 1) \| ([parent+0x14] != node)`, `edi++` | accumulate reversed code bits and depth |
| `0x0041da1b..0x0041da2a` | `storm_bits_put(bitwriter, esi, edi)`; `ret 8` | emit code bits to bit writer |

## Verification

```sh
cd tools/emu
.venv/bin/python huffman_symbol_bits_put.py --exe /path/to/game.exe --mutation-check
```
