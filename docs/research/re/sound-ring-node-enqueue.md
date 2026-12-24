# Sound/Ring: Enqueue node under CS (`FUN_005177b2`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`005177b2` (82 bytes; cited in docs/research/re/frontier-ring.md, docs/research/re/names.tsv).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005177b2` | `sound_ring_node_enqueue` | 82 bytes (0x005177b2..0x00517803), fastcall ECX value, plain RET: lazily initializes CS 0x881818 + atexit(0x51775a) + DAT_00881830=1, enters CS, calls node_create(0x72fa14, 1, 0, 0), stores value at [node+8], leaves CS. Verified by `tools/emu/sound_ring_node_enqueue.py --mutation-check` | not ported |

## `FUN_005177b2` (`sound_ring_node_enqueue`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005177b2..0x005177df` | `if [0x881830]==0: InitializeCriticalSection; atexit(0x51775a); [0x881830]=1` | one-time CS init |
| `0x005177e0..0x005177f6` | `EnterCriticalSection(0x881818); call node_create(0x72fa14, 1, 0, 0)` | allocate ring node |
| `0x005177f7..0x00517803` | `mov [eax+8], edi; LeaveCriticalSection(0x881818); ret` | store payload and unlock |

## Verification

```sh
cd tools/emu
.venv/bin/python sound_ring_node_enqueue.py --exe /path/to/game.exe --mutation-check
```
