# PLAYER: C2S 0x22 packet handler (`FUN_0054b380`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0054b380` (87 bytes, `PLAYER/PLAYER/PlrMsg.cpp`;
cited in `docs/research/re/itemmode.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0054b380` | `c2s_22_item_stack_stub` | 87 bytes (`0x0054b380..0x0054b3d6`), fastcall (`ECX=game`, `EDX=player`, stack `pkt`, `pkt_len`), `RET 0x8`, two callees (`c2s_check_inv_item`, `c2s_22_body`). Rejects `pkt_len != 5` with `3`. Validates `item_id = u32[pkt+1]` via `c2s_check_inv_item(game, player, item_id)` and forwards nonzero errors. Otherwise calls `c2s_22_body(game, player, item_id, &pkt_len)`: returns `0` when the body returns nonzero or writes `0` to `*out_flag`, else returns `3`. Verified by `tools/emu/c2s_22_item_stack_stub.py --mutation-check` | not ported |

## `FUN_0054b380` (`c2s_22_item_stack_stub`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0054b380..0x0054b399` | check `[ebp+0xc] == 5`; else return `3` | enforce 5-byte C2S 0x22 packet length |
| `0x0054b39a..0x0054b3aa` | load `item_id = [pkt+1]`; `CALL c2s_check_inv_item`; forward nonzero error | verify inventory item ownership |
| `0x0054b3ab..0x0054b3d6` | `CALL c2s_22_body(game, player, item_id, &out_flag)`; return 0 if ret!=0 or *out_flag==0, else 3; `RET 0x8` | dispatch body and map result |

## Verification

```sh
cd tools/emu
.venv/bin/python c2s_22_item_stack_stub.py --exe /path/to/game.exe --mutation-check
```
