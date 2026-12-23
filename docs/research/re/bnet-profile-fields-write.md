# CHATDLG: Write Battle.net profile fields (`FUN_0043f5f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0043f5f0` (51 bytes; cited in
`docs/research/re/chatdlg.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043f5f0` | `bnet_profile_fields_write` | 51 bytes (`0x0043f5f0..0x0043f622`), fastcall `ECX` account, `EDX` sex, stack `location` and `description` (`RET 8`): packs `[sex, location, description]` on the stack and invokes Battle.net interface (`DAT_0077b09c`) slot `+0x74` with `ECX=account, EDX=3, keys=0x70cd54, &values`. Verified by `tools/emu/bnet_profile_fields_write.py --mutation-check` | not ported |

## `FUN_0043f5f0` (`bnet_profile_fields_write`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0043f5f0..0x0043f60d` | build `[ebp-0xc] = edx, [ebp-8] = [ebp+8], [ebp-4] = [ebp+0xc]` | assemble 3-pointer profile value array |
| `0x0043f60e..0x0043f61c` | `call [[0x77b09c]+0x74](ecx=account, edx=3, 0x70cd54, &vals)` | write `profile\sex`, `profile\location`, `profile\description` |
| `0x0043f61d..0x0043f622` | `mov esp, ebp; pop ebp; ret 8` | return slot result |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_profile_fields_write.py --exe /path/to/game.exe --mutation-check
```
