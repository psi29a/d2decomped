# Storm SLog: Decode record frame (`FUN_0041f9e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`0041f9e0` (82 bytes; cited in docs/research/re/source-bits.md, docs/research/re/source-slog-record.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041f9e0` | `slog_record_decode_frame` | 82 bytes (0x0041f9e0..0x0041fa31), fastcall ECX dst, EDX len_ptr, 3 stack args (RET 0xc): probes 0x3a80 stack frame, calls storm_bits_read_init(&bits, src), slog_record_ctor_clear(&rec), FUN_0041f740(&rec, dst, *len_ptr, &bits), writes decoded length to *len_ptr, and calls FUN_0041f6a0(&rec). Verified by `tools/emu/slog_record_decode_frame.py --mutation-check` | not ported |

## `FUN_0041f9e0` (`slog_record_decode_frame`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0041f9e0..0x0041f9fe` | `chkstk(0x3a80); call storm_bits_read_init([ebp-0xc], src)` | init bitstream reader |
| `0x0041f9ff..0x0041fa1c` | `call slog_record_ctor_clear; call 0x41f740` | init record and decode frame |
| `0x0041fa1d..0x0041fa31` | `mov [esi], eax; call 0x41f6a0; ret 0xc` | store decoded length and destroy record |

## Verification

```sh
cd tools/emu
.venv/bin/python slog_record_decode_frame.py --exe /path/to/game.exe --mutation-check
```
