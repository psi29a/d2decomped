# Command-line option setter runner (`FUN_0044d9f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044d9f0` (49 bytes; cited in `docs/research/re/switches.md`, `docs/research/re/lighting.md`, `docs/research/re/bugs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044d9f0` | `run_option_setters` | 49 bytes (`0x0044d9f0..0x0044da20`), `__fastcall` (`ECX` = options struct), plain `RET`. Sets `DAT_0070f414 = 1`, loops over 52 (`0xd0 / 4`) dword function pointers at `0x0070f488`, calling each non-null entry with `ECX` unchanged, and returns the final value of `DAT_0070f414`. Verified by `tools/emu/run_option_setters.py --mutation-check` | not ported |

## `FUN_0044d9f0` (`run_option_setters`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044d9f0..0x0044d9ff` | save `ECX` in `EDI`; `DAT_0070f414 = 1`; `esi = 0` | initialize flag and table offset |
| `0x0044da00..0x0044da18` | for `esi = 0; esi < 0xd0; esi += 4`: if `[0x70f488+esi] != 0` call with `ECX = edi` | invoke each non-null option setter |
| `0x0044da19..0x0044da20` | `eax = DAT_0070f414`; `ret` | return resulting flag |

## Verification

```sh
cd tools/emu
.venv/bin/python run_option_setters.py --exe /path/to/game.exe --mutation-check
```

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_0044d760` | 52 setters run over the switches' record; the windowed one's copy of the driver | its switches are game.exe's own table, read by components/switches and CLI11; it has no registry default command line |
