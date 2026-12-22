# STORM: SLog record flush helper (`FUN_0041fa40`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0041fa40` (60 bytes; cited in
`docs/research/re/source-frontier.md` and `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041fa40` | `slog_record_flush` | 60 bytes (`0x0041fa40..0x0041fa7b`), custom `void(ESI=record)`, `RET`, two imports (`WriteFile` at `0x6cc1a8`, `FlushFileBuffers` at `0x6cc328`). If `dword [record+0xc] == 0`, returns immediately. Otherwise calls `WriteFile([record+8], record+0x1c, [record+0xc], &written, 0)` and `FlushFileBuffers([record+8])`, then zeroes both `[record+0xc]` (total length) and `[record+0x10]` (committed length). Verified by `tools/emu/slog_record_flush.py --mutation-check` | not ported |

## `FUN_0041fa40` (`slog_record_flush`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0041fa40..0x0041fa4a` | `mov eax, [esi+0xc]; test eax, eax; je` | skip when buffered length is zero |
| `0x0041fa4b..0x0041fa69` | `WriteFile([esi+8], esi+0x1c, [esi+0xc], &[ebp-4], 0)`; `FlushFileBuffers([esi+8])` | write all buffered text (including pending) and flush handle |
| `0x0041fa6a..0x0041fa7b` | `[esi+0xc]=0; [esi+0x10]=0; ret` | reset total and committed lengths |

## Verification

```sh
cd tools/emu
.venv/bin/python slog_record_flush.py --exe /path/to/game.exe --mutation-check
```
