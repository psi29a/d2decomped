# Storm SFile: Allocate ARCHIVEREC (`FUN_00418ec0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00418ec0` (85 bytes; cited in
`docs/research/re/storm-file.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418ec0` | `storm_archive_rec_alloc` | 85 bytes (`0x00418ec0..0x00418f14`), thiscall `ECX` list, stack `(mode, extra, flags)` (`RET 0xc`): calls `storm_mem_alloc(extra + 0x25c, ".?AUARCHIVEREC@SFile@Storm@@", -2, flags \| 8)`; if non-null zeroes link fields `[rec+0]` and `[rec+4]`; if `mode != 0` calls `FUN_004184b0(list, rec, mode, 0)`; returns `rec`. Verified by `tools/emu/storm_archive_rec_alloc.py --mutation-check` | not ported |

## `FUN_00418ec0` (`storm_archive_rec_alloc`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00418ec0..0x00418ee3` | `storm_mem_alloc(extra + 0x25c, 0x708398, -2, flags \| 8)` | allocate `ARCHIVEREC` node |
| `0x00418ee4..0x00418efa` | if non-null, zero `[eax]` and `[eax+4]` | initialize intrusive list links |
| `0x00418efb..0x00418f14` | if `mode != 0`, `call 0x4184b0(edi, esi, mode, 0)`; return `esi` (`ret 0xc`) | optional list insertion |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_archive_rec_alloc.py --exe /path/to/game.exe --mutation-check
```
