# STORM: SBig decimal string parser core (`FUN_004234b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004234b0` (53 bytes; cited in
`docs/research/re/names.tsv`, `docs/research/re/source-frontier.md`,
and `docs/research/re/source-sbig-api.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004234b0` | `sbig_from_str_core` | 53 bytes (`0x004234b0..0x004234e4`), `ECX` destination SBig, `EAX` NUL-terminated ASCII decimal string, plain `RET`: zeroes `dst` via `sbig_zero_used_count` (`FUN_00422cc0`, `EDI=dst`), then for each byte `ch` calls `sbig_mul_qword_core` (`FUN_004227a0(esi=dst, dst, 10, 0)`) and `FUN_004221f0(esi=dst, ecx=sign_extend(ch)-0x30, dst)`. Verified by `tools/emu/sbig_from_str_core.py --mutation-check` | not ported |

## `FUN_004234b0` (`sbig_from_str_core`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004234b0..0x004234bd` | save `ebx/esi/edi`, `edi = esi = ecx; ebx = eax; call 0x422cc0` | reset destination bignum to 0 |
| `0x004234be..0x004234e0` | while `[ebx] != 0`: `call 0x4227a0(dst, 10, 0); call 0x4221f0(ecx=sx([ebx])-0x30, dst); ebx++` | base-10 accumulate each ASCII digit |
| `0x004234e1..0x004234e4` | `pop edi; pop esi; pop ebx; ret` | return |

## Verification

```sh
cd tools/emu
.venv/bin/python sbig_from_str_core.py --exe /path/to/game.exe --mutation-check
```
