# Battle.net: SID 0x15 ad-banner handler — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00521150` (120 bytes; cited in
`docs/design/battlenet.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00521150` | `bnet_sid_15_ad_banner` | 120 bytes (`0x00521150..0x005211c7`), fastcall (`ECX=payload`, `EDX=length`), plain `RET`, one callee (`FUN_0051f910`). Returns `1` immediately when `length < 0x11` (unsigned) or `[ECX] == [0x88252c]`. Otherwise updates `[0x88252c] = [ECX]`, finds `str1 = ECX+0x10` and `str2 = str1 + strlen(str1) + 1`, and if both are non-empty calls `FUN_0051f910(ECX=0x80000003, EDX=5, ad_id, [ECX+4], ECX+8, str1, str2)`. Returns `1` on both the early-exit and dispatch paths. Verified by `tools/emu/bnet_sid_15_ad_banner.py --mutation-check` | not ported |

## `FUN_00521150` (`bnet_sid_15_ad_banner`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00521150..0x00521165` | `CMP EDX,0x11` / `JB` / `CMP EAX,[0x88252c]` / `JE` | reject short payloads or duplicate ad IDs |
| `0x00521166..0x00521199` | `MOV [0x88252c],EAX` / inline `strlen(ECX+0x10)` / empty checks on `str1` and `str2` | record new ad ID and verify both NUL-terminated strings are non-empty |
| `0x0052119a..0x005211c7` | push 5 args / `MOV EDX,5` / `MOV ECX,0x80000003` / `CALL 0x51f910` / `MOV EAX,1` / `RET` | dispatch ad event and return `1` |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_sid_15_ad_banner.py --exe /path/to/game.exe --mutation-check
```
