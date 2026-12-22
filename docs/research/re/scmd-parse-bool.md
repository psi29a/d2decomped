# SOURCE: Storm command-line boolean switch parser — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006c3cb0` (97 bytes; cited in `storm-cmd.md` as the
boolean parser called by `FUN_006c4820` in `SCMD.CPP`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c3cb0` | `scmd_parse_bool` | 97 bytes (`0x006c3cb0..0x006c3d10`), plain `RET`, no calls. Takes `EAX` = `CMDDEF` record, `ECX` = input byte pointer, `EDX` = consumed-count output pointer. Byte `'-'` sets `on = 0` and `*EDX = 1`; `'+'` sets `on = 1` and `*EDX = 1`; other bytes set `on = ((byte[EAX+8] & 1) == 0)` without writing `*EDX`. Updates `[EAX+0x3c]` and (if `[EAX+0x2c]` is non-null) `*[EAX+0x2c]` to `(cur & ~[EAX+0x28]) \| (on ? [EAX+0x24] : 0)`. Verified by `tools/emu/scmd_parse_bool.py --mutation-check` | not ported |

## `FUN_006c3cb0` (`scmd_parse_bool`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006c3cb0..0x006c3cc3` | `MOV CL,[ECX]` / `CMP CL,0x2d` / `XOR EDX,EDX` / `MOV DWORD PTR [ESI],1` | `'-'` disables switch and reports 1 consumed byte |
| `0x006c3cc4..0x006c3cd1` | `CMP CL,0x2b` / `MOV EDX,1` / `MOV [ESI],EDX` | `'+'` enables switch and reports 1 consumed byte |
| `0x006c3cd2..0x006c3ce0` | `MOV DL,[EAX+8]` / `AND DL,1` / `SUB DL,1` / `NEG DL` / `SBB EDX,EDX` / `NEG EDX` | default polarity is `1` when bit 0 of `[EAX+8]` is clear, `0` when set; `*out` untouched |
| `0x006c3ce1..0x006c3cf9` | `MOV ECX,[EAX+0x28]` / `NOT ECX` / `AND [EAX+0x3c],ECX` / optional `OR [EAX+0x3c],[EAX+0x24]` | clear mask and conditionally OR set value into record value at `+0x3c` |
| `0x006c3cfa..0x006c3d10` | `MOV ESI,[EAX+0x2c]` / `TEST ESI,ESI` / `AND [ESI],ECX` / optional `OR [ECX],EDX` / `POP ESI` / `RET` | mirror clear/set into target dword when `[EAX+0x2c]` is non-null |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_parse_bool.py --exe /path/to/game.exe --mutation-check
```
