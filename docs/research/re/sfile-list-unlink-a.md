# Storm SFile intrusive list unlink A (`FUN_00418560`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00418560` (66 bytes; cited in `docs/research/re/storm-file.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418560` | `sfile_list_unlink_a` | 66 bytes (`0x00418560..0x004185a1`), `__thiscall` (`ECX = list`, stack `node`, `ret 4`). Selects `eax = node ? node : list + 4`; if `next = [eax] != 0`, resolves the predecessor link slot as `~prev` when signed `prev < 0` or `prev + (eax - [next + 4])` otherwise, stores `next` into that slot, updates `[next + 4] = prev`, and zeroes `[eax]` and `[eax + 4]`. Verified by `tools/emu/sfile_list_unlink_a.py --mutation-check` | not ported |

## `FUN_00418560` (`sfile_list_unlink_a`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00418560..0x00418573` | `eax = [ebp+8] ? [ebp+8] : ecx+4`; `esi = [eax]; test esi, esi; je done` | pick target link and bail out if unlinked |
| `0x00418574..0x00418587` | `edx = [eax+4]`; if `edx < 0` `not edx` else `edx += eax - [esi+4]`; `[edx] = esi` | stitch predecessor link to `next` |
| `0x00418588..0x004185a1` | `[[eax]+4] = [eax+4]; [eax] = 0; [eax+4] = 0; ret 4` | update `next.prev` and clear unlinked node |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_list_unlink_a.py --exe /path/to/game.exe --mutation-check
```
