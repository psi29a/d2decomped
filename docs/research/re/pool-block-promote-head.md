# Pool block promote to head (`FUN_00409a60`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`00409a60` (67 bytes; cited in `docs/research/re/replaced.tsv` and `docs/research/re/src-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00409a60` | `pool_block_promote_head` | 67 bytes (`0x00409a60..0x00409aa2`), custom `(EAX=block, EDX=pool)`, plain `RET`. Pure leaf doubly-linked list helper: when `prev = [block+0xc]` is non-null and `signed [prev+8] >= signed [pool+0x1c]`, unlinks `block` (updating `[pool+0x2c]` tail if `next == 0`) and inserts it at head `[pool+0x28]`. Verified by `tools/emu/pool_block_promote_head.py --mutation-check` | replaced |

## `FUN_00409a60` (`pool_block_promote_head`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00409a60..0x00409a6f` | guard `prev != 0` and `s32([prev+8]) >= s32([pool+0x1c])` | check promotion eligibility |
| `0x00409a70..0x00409a8a` | unlink `block` from `prev`/`next` (or update `pool+0x2c` tail) | remove block from current position |
| `0x00409a8b..0x00409aa2` | insert `block` before `[pool+0x28]`; zero `[block+0xc]`; `ret` | promote block to list head |

## Verification

```sh
cd tools/emu
.venv/bin/python pool_block_promote_head.py --exe /path/to/game.exe --mutation-check
```
