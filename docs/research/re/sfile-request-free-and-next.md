# Storm SFile request free-and-next (`FUN_0041a2c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0041a2c0` (64 bytes; cited in `docs/research/re/storm-file.md`, `docs/research/re/names.tsv`, and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041a2c0` | `sfile_request_free_and_next` | 64 bytes (`0x0041a2c0..0x0041a2ff`), `__thiscall` (`ECX = list`, stack `rec`, `ret 4`). Selects `node = rec ? rec : list + 4`, reads `next = [node + 4]`, clamps `next <= 0` (signed) to `0`, calls `sfile_request_release` (`FUN_0041a020`, `ECX = rec`), frees `rec` via `FUN_00412650(rec, 0x007083f0, -2, 0)`, and returns the clamped next pointer in `EAX`. Verified by `tools/emu/sfile_request_free_and_next.py --mutation-check` | not ported |

## `FUN_0041a2c0` (`sfile_request_free_and_next`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0041a2c0..0x0041a2d3` | `esi = [ebp+8]`; `eax = esi ? esi : ecx+4`; `eax = [eax+4]` | read next link from `rec+4` or list head `list+8` |
| `0x0041a2d4..0x0041a2e1` | `setle cl; sub ecx, 1; and ecx, eax; mov edi, ecx` | clamp non-positive signed link values to 0 |
| `0x0041a2e2..0x0041a2ff` | `call FUN_0041a020(ecx=esi)`; `call FUN_00412650(esi, 0x7083f0, -2, 0)`; `return edi` | release request references, free record, return next |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_request_free_and_next.py --exe /path/to/game.exe --mutation-check
```
