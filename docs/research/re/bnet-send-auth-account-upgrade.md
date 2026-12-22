# BNCLIENT: Battle.net AUTH_ACCOUNTUPGRADE sender (`FUN_005223a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005223a0` (72 bytes; cited in
`docs/design/battlenet.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005223a0` | `bnet_send_auth_account_upgrade` | 72 bytes (`0x005223a0..0x005223e7`), fastcall (`ECX=is_retry`), plain `RET`, two callees (`FUN_00528660`, `FUN_0051c5c0`). When `is_retry != 0`, increments `DAT_00882538` and returns 0 if the updated unsigned counter exceeds 1. Otherwise initializes SRP/upgrade buffers via `FUN_00528660(ECX=0x88273c, 0x882680, 0x8826a0, 0x882640, 0x882660)`, sends packet `0x57` via `FUN_0051c5c0(CL=0x57, EDX=0, 0)`, and returns 1. Verified by `tools/emu/bnet_send_auth_account_upgrade.py --mutation-check` | not ported |

## `FUN_005223a0` (`bnet_send_auth_account_upgrade`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005223a0..0x005223b8` | if `ECX != 0`: increment `DAT_00882538`; return 0 when unsigned `> 1` | retry guard (at most one retry) |
| `0x005223b9..0x005223d6` | `CALL 0x528660(ECX=0x88273c, 0x882680, 0x8826a0, 0x882640, 0x882660)` | prepare account upgrade crypto state |
| `0x005223d7..0x005223e7` | `CALL 0x51c5c0(CL=0x57, EDX=0, 0)`; return 1; `RET` | transmit SID_AUTH_ACCOUNTUPGRADE (0x57) |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_send_auth_account_upgrade.py --exe /path/to/game.exe --mutation-check
```
