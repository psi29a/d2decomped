# SKILLS: Nearest target search wrapper (`FUN_004c5eb0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004c5eb0` (115 bytes, `SKILLS/SKILLS/Skills.cpp`;
cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004c5eb0` | `missile_find_nearest_target` | 115 bytes (`0x004c5eb0..0x004c5f22`), fastcall (`ECX=owner`, `EDX=x`, stack `y`, `radius`, `flags`, `exclude_guid`, `out_count`), `RET 0x14`, one callee (`FUN_004c5c40`). Initializes a 24-byte stack context `[0, -1, 0, exclude_guid, exclude_guid, 0]`, replaces `flags == 0` with `0x583` and ORs `0xa280`, then calls `FUN_004c5c40(owner, x, y, radius, flags, 0x4c5e70, &ctx, 0)`. Returns `ctx[0]` when nonzero else `ctx[2]`, and stores `ctx[5]` into `*out_count` when non-null. Verified by `tools/emu/missile_find_nearest_target.py --mutation-check` | not ported |

## `FUN_004c5eb0` (`missile_find_nearest_target`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004c5eb0..0x004c5ee6` | init 6-dword stack context at `[ebp-0x18]`; default `flags` to `0x583` if zero | prepare search context and filter mask |
| `0x004c5ee7..0x004c5f05` | `flags |= 0xa280`; `CALL 0x4c5c40(owner, x, y, radius, flags, 0x4c5e70, &ctx, 0)` | run spatial unit search with callback |
| `0x004c5f06..0x004c5f22` | select `ctx[0] ? ctx[0] : ctx[2]`; if `out_count != 0` store `ctx[5]`; `RET 0x14` | return best or fallback unit and count |

## Verification

```sh
cd tools/emu
.venv/bin/python missile_find_nearest_target.py --exe /path/to/game.exe --mutation-check
```
