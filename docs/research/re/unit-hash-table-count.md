# Unit hash table count (`FUN_0052dbc0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`0052dbc0` (62 bytes; cited in `docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052dbc0` | `unit_hash_table_count` | 62 bytes (`0x0052dbc0..0x0052dbfd`), custom `EBX=table` (128 dwords), plain `RET`. Walks the 128 bucket chains via `unit_hash_next` (`FUN_00552db0`) and returns the total unit count in `EAX`. Verified by `tools/emu/unit_hash_table_count.py --mutation-check` | not ported |

## `FUN_0052dbc0` (`unit_hash_table_count`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052dbc0..0x0052dbcb` | `xor esi, esi; xor edi, edi; mov ecx, [ebx+edi*4]; test ecx, ecx` | initialize total and bucket index; skip empty bucket |
| `0x0052dbcd..0x0052dbec` | `add esi, 1; call unit_hash_next; test eax, eax; jne ...` | count head and each chained node |
| `0x0052dbee..0x0052dbfd` | `add edi, 1; cmp edi, 0x80; jl ...; mov eax, esi; ret` | iterate the 128 buckets and return total |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_hash_table_count.py --exe /path/to/game.exe --mutation-check
```
