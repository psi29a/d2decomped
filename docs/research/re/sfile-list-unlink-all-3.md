# Storm SFile: List unlink-all (`FUN_004189c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004189c0` (61 bytes; cited in
`docs/research/re/storm-file.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004189c0` | `sfile_list_unlink_all_3` | 61 bytes (`0x004189c0..0x004189fc`), `__thiscall void(ECX=list)`, `RET`, leaf function. Loops while `[list+8]` is signed-positive, unlinking the head node from the Storm `TSList` (decoding negative `m_next` via bitwise NOT and non-negative via link-offset adjustment) and zeroing each unlinked node's `[+0..+7]` link fields until the list head holds the negative terminator sentinel. Verified by `tools/emu/sfile_list_unlink_all_3.py --mutation-check` | replaced (StormLib) |

## `FUN_004189c0` (`sfile_list_unlink_all_3`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004189c0..0x004189c8` | `mov eax, [ecx+8]; test eax, eax; jle exit` | stop when head's m_next is null or negative terminator |
| `0x004189c9..0x004189e8` | `decode [eax+4], patch successor and predecessor links` | unlink head node from the intrusive list |
| `0x004189eb..0x004189fc` | `zero [eax] and [eax+4], loop back` | clear unlinked node links and continue |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_list_unlink_all_3.py --exe /path/to/game.exe --mutation-check
```
