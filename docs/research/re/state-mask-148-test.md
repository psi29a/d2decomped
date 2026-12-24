# STATES: State bitset `+0x148` membership test (`FUN_0063a710`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0063a710` (57 bytes; cited in
`docs/research/re/drops.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0063a710` | `state_mask_148_test` | 57 bytes (`0x0063a710..0x0063a748`), `__stdcall u32(state_id)`, `RET 4`, leaf function. Returns `0` if `state_id < 0` or `state_id >= [DAT_00744304 + 0xc4]` (signed). Otherwise indexes the dword array at `[DAT_00744304 + 0x148]` by `state_id >> 5` and masks with the single-bit table `[0x006ce268 + (state_id & 0x1f)*4]`, returning the masked bit (`0` or `1 << (state_id & 31)`). Verified by `tools/emu/state_mask_148_test.py --mutation-check` | not ported |

## `FUN_0063a710` (`state_mask_148_test`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0063a710..0x0063a726` | `state_id < 0` or `state_id >= [tbl+0xc4]` -> return `0` | signed bounds check against state count |
| `0x0063a727..0x0063a748` | `word = [bitset + (id>>5)*4]`; `word & [0x6ce268 + (id&31)*4]` | return masked state bit |

## Verification

```sh
cd tools/emu
.venv/bin/python state_mask_148_test.py --exe /path/to/game.exe --mutation-check
```
