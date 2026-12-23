# NET: S->C 0x9d action 0x17 weapon-switch item handler (`FUN_004c3b00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004c3b00` (48 bytes; cited in
`docs/research/re/weapon-switch.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004c3b00` | `weapon_switch_item_packet` | 48 bytes (`0x004c3b00..0x004c3b2f`), fastcall `ECX` packet pointer, plain `RET`: allocates a 0x18-byte stack buffer, calls `saved_item_header_60` (`FUN_0062e410(pkt + 0xd, byte[pkt + 2] - 0xd, 0, &buf)`), then passes `EAX = pkt` and `&buf` to `FUN_004c3980` and returns its result. Verified by `tools/emu/weapon_switch_item_packet.py --mutation-check` | not ported |

## `FUN_004c3b00` (`weapon_switch_item_packet`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004c3b00..0x004c3b0c` | `push ebp; mov ebp, esp; sub esp, 0x18; push esi; mov esi, ecx; movzx ecx, byte [esi+2]` | save packet pointer and read packet length byte |
| `0x004c3b0d..0x004c3b1f` | `lea eax, [ebp-0x18]; push eax; push 0; sub ecx, 0xd; push ecx; lea edx, [esi+0xd]; push edx; call 0x62e410` | parse item header payload starting at `+0xd` into stack buffer |
| `0x004c3b20..0x004c3b2f` | `lea eax, [ebp-0x18]; push eax; mov eax, esi; call 0x4c3980; pop esi; mov esp, ebp; pop ebp; ret` | apply parsed item to unit and return |

## Verification

```sh
cd tools/emu
.venv/bin/python weapon_switch_item_packet.py --exe /path/to/game.exe --mutation-check
```
