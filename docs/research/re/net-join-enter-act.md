# Net join: state 2 act entry (`FUN_0052c210`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052c210` (75 bytes; cited in
`docs/research/re/net-join.md` and `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052c210` | `net_join_enter_act` | 75 bytes (`0x0052c210..0x0052c25a`), `__fastcall(ECX=game, EDX=client)`, tail-jumps `FUN_005386d0`. Aborts with fatal line `0x1c4` and `exit(-1)` when `client == 0`. Otherwise calls `game_act_ensure(game, byte [client+0x1ac])` (`FUN_0053afb0`), `FUN_0053abe0(game, client)`, and tail-calls `FUN_005386d0(client, 2)`. Verified by `tools/emu/net_join_enter_act.py --mutation-check` | not ported |

## `FUN_0052c210` (`net_join_enter_act`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052c210..0x0052c238` | `if !client: fatal(0x1c4); exit(-1)` | null-client assertion |
| `0x0052c239..0x0052c24c` | `FUN_0053afb0(game, [client+0x1ac])`, `FUN_0053abe0(game, client)` | ensure act is built and attach client |
| `0x0052c24d..0x0052c25a` | `jmp FUN_005386d0(client, 2)` | advance join state to 2 |

## Verification

```sh
cd tools/emu
.venv/bin/python net_join_enter_act.py --exe /path/to/game.exe --mutation-check
```
