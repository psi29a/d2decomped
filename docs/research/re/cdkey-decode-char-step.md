# CD-key decode character step (`FUN_004497f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004497f0` (65 bytes; cited in `docs/research/re/mcp-connect.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004497f0` | `cdkey_decode_char_step` | 65 bytes (`0x004497f0..0x00449830`), `__fastcall` (`ECX = char_ptr`, `EDX = index`, stack `key_ptr`, `ret 4`). Calls `_toupper` (`FUN_00685385`) on `sign_extend(*char_ptr)` and stores `AL` back. If signed `AL <= 0x37` (`'7'`), XORs `*char_ptr` with `(*key_ptr) & 7` and shifts `*key_ptr >>= 3` (unsigned). Else if signed `AL < 0x41` (`'A'`), XORs `*char_ptr` with `index & 1`. Verified by `tools/emu/cdkey_decode_char_step.py --mutation-check` | not ported |

## `FUN_004497f0` (`cdkey_decode_char_step`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004497f0..0x0044980a` | `movsx eax, byte [esi]`; `call FUN_00685385`; `mov [esi], al`; `cmp al, 0x37; jg` | uppercase character and branch on signed `<= '7'` |
| `0x0044980b..0x0044981f` | `dl = [ecx] & 7; [esi] = al ^ dl; shr dword [ecx], 3; ret 4` | mix 3 key bits and consume them |
| `0x00449820..0x00449830` | `cmp al, 0x41; jge done; [esi] = al ^ (bl & 1); ret 4` | mix index LSB for characters between `'8'` and `'@'` |

## Verification

```sh
cd tools/emu
.venv/bin/python cdkey_decode_char_step.py --exe /path/to/game.exe --mutation-check
```
