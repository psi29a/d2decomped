# BNET: Battle.net SRP context initializer (`FUN_00521b50`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00521b50` (51 bytes; cited in `docs/research/re/srp-sha.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00521b50` | `srp_context_init` | 51 bytes (`0x00521b50..0x00521b82`), `void()`, `RET`. Calls `FUN_005285a0(ECX=0x88273c, [0x730168], 0x730164, [0x73018c], 0x73016c)` (`RET 0x10`) to load generator `g` and modulus `N` into the SRP context, then calls IAT `[0x6cc260]()` and passes the return value to `FUN_00528620(ECX=0x88273c, seed)` (`RET 4`). Verified by `tools/emu/srp_context_init.py --mutation-check` | not ported |

## `FUN_00521b50` (`srp_context_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00521b50..0x00521b70` | `FUN_005285a0(0x88273c, [0x730168], 0x730164, [0x73018c], 0x73016c)` | initialize SRP `g` and `N` parameters |
| `0x00521b71..0x00521b82` | `eax = [0x6cc260]()`; `FUN_00528620(0x88273c, eax)` | seed SRP context RNG |

## Verification

```sh
cd tools/emu
.venv/bin/python srp_context_init.py --exe /path/to/game.exe --mutation-check
```
