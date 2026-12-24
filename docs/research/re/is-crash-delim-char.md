# CRASH: Crash-report delimiter character predicate (`FUN_004055d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004055d0` (51 bytes; cited in `docs/research/re/crash-report.md`
and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004055d0` | `is_crash_delim_char` | 51 bytes (`0x004055d0..0x00405602`), `__fastcall int(CL=ch)`, `RET`. Compares `CL` against the 4-byte stack table `{0x20, 0x09, 0x0a, 0x3a}` (space, tab, newline, colon) and returns `1` on match, `0` otherwise. Verified by `tools/emu/is_crash_delim_char.py --mutation-check` | not ported |

## `FUN_004055d0` (`is_crash_delim_char`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004055d0..0x004055e3` | populate `[ebp-4..ebp-1]` with `0x20, 0x09, 0x0a, 0x3a` | build 4-byte delimiter set on stack |
| `0x004055e4..0x00405602` | loop `0..3` comparing `[ebp+eax-4]` with `CL` | return `1` if matched, `0` otherwise |

## Verification

```sh
cd tools/emu
.venv/bin/python is_crash_delim_char.py --exe /path/to/game.exe --mutation-check
```
