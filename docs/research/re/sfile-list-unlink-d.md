# Storm SFile intrusive list unlink D (`FUN_00418710`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00418710` (66 bytes; cited in `docs/research/re/storm-file.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418710` | `sfile_list_unlink_d` | 66 bytes (`0x00418710..0x00418751`), `__thiscall` (`ECX = list`, stack `node`, `ret 4`). Selects `eax = node ? node : list + 4`; if `next = [eax] != 0`, resolves the predecessor link slot as `~prev` when signed `prev < 0` or `prev + (eax - [next + 4])` otherwise, stores `next` into that slot, updates `[next + 4] = prev`, and zeroes `[eax]` and `[eax + 4]`. Verified by `tools/emu/sfile_list_unlink_d.py --mutation-check` | not ported |

## `FUN_00418710` (`sfile_list_unlink_d`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00418710..0x00418723` | `eax = [ebp+8] ? [ebp+8] : ecx+4`; `esi = [eax]; test esi, esi; je done` | pick target link and bail out if unlinked |
| `0x00418724..0x00418737` | `edx = [eax+4]`; if `edx < 0` `not edx` else `edx += eax - [esi+4]`; `[edx] = esi` | stitch predecessor link to `next` |
| `0x00418738..0x00418751` | `[[eax]+4] = [eax+4]; [eax] = 0; [eax+4] = 0; ret 4` | update `next.prev` and clear unlinked node |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_list_unlink_d.py --exe /path/to/game.exe --mutation-check
```
