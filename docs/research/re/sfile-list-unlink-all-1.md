# Storm SFile: List unlink-all (`FUN_00418940`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00418940` (61 bytes; cited in
`docs/research/re/storm-file.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418940` | `sfile_list_unlink_all_1` | 61 bytes (`0x00418940..0x0041897c`), `__thiscall void(ECX=list)`, `RET`, leaf function. Loops while `[list+8]` is signed-positive, unlinking the head node from the Storm `TSList` (decoding negative `m_next` via bitwise NOT and non-negative via link-offset adjustment) and zeroing each unlinked node's `[+0..+7]` link fields until the list head holds the negative terminator sentinel. Verified by `tools/emu/sfile_list_unlink_all_1.py --mutation-check` | replaced (StormLib) |

## `FUN_00418940` (`sfile_list_unlink_all_1`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00418940..0x00418948` | `mov eax, [ecx+8]; test eax, eax; jle exit` | stop when head's m_next is null or negative terminator |
| `0x00418949..0x00418968` | `decode [eax+4], patch successor and predecessor links` | unlink head node from the intrusive list |
| `0x0041896b..0x0041897c` | `zero [eax] and [eax+4], loop back` | clear unlinked node links and continue |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_list_unlink_all_1.py --exe /path/to/game.exe --mutation-check
```
