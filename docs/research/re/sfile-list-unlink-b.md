# Storm SFile intrusive list unlink B (`FUN_004185f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004185f0` (66 bytes; cited in `docs/research/re/storm-file.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004185f0` | `sfile_list_unlink_b` | 66 bytes (`0x004185f0..0x00418631`), `__thiscall` (`ECX = list`, stack `node`, `ret 4`). Selects `eax = node ? node : list + 4`; if `next = [eax] != 0`, resolves the predecessor link slot as `~prev` when signed `prev < 0` or `prev + (eax - [next + 4])` otherwise, stores `next` into that slot, updates `[next + 4] = prev`, and zeroes `[eax]` and `[eax + 4]`. Verified by `tools/emu/sfile_list_unlink_b.py --mutation-check` | not ported |

## `FUN_004185f0` (`sfile_list_unlink_b`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004185f0..0x00418603` | `eax = [ebp+8] ? [ebp+8] : ecx+4`; `esi = [eax]; test esi, esi; je done` | pick target link and bail out if unlinked |
| `0x00418604..0x00418617` | `edx = [eax+4]`; if `edx < 0` `not edx` else `edx += eax - [esi+4]`; `[edx] = esi` | stitch predecessor link to `next` |
| `0x00418618..0x00418631` | `[[eax]+4] = [eax+4]; [eax] = 0; [eax+4] = 0; ret 4` | update `next.prev` and clear unlinked node |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_list_unlink_b.py --exe /path/to/game.exe --mutation-check
```
