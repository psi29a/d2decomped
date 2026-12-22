# TEXT: UTF-8 sequence byte-length validator (`FUN_00526200`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00526200` (146 bytes; cited in
`names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00526200` | `utf8_char_len` | 146 bytes (`0x00526200..0x00526291`), custom register calling convention (`EAX=text`, stack arg `max_bytes`), `RET 4`, leaf function. Returns `-1` (`0xffffffff`) when `max_bytes <= 0`. Otherwise walks the 6-entry UTF-8 descriptor table at `0x7309b8` (`mask`, `tag`, `shift`, `cp_mask`, `cp_min`; zero-terminated), matching the lead byte and verifying `10xxxxxx` continuation bytes within `max_bytes`. Rejects overlong sequences (`(acc & cp_mask) < cp_min`) with `-1` and returns the sequence length `1..6` on a valid sequence. Verified by `tools/emu/utf8_char_len.py --mutation-check` | not ported |

## `FUN_00526200` (`utf8_char_len`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00526200..0x00526217` | check `max_bytes > 0`; return `-1` (`RET 4`) when `<= 0` | reject empty or negative buffer length |
| `0x00526218..0x0052626f` | walk 16-byte rows at `0x7309b8`; match `(b0 & mask) == tag`; accumulate `10xxxxxx` continuations | decode sequence length and code point |
| `0x00526270..0x00526291` | check `(acc & cp_mask) >= cp_min`; return byte length or `-1` (`RET 4`) | reject overlong encodings and return length |

## Verification

```sh
cd tools/emu
.venv/bin/python utf8_char_len.py --exe /path/to/game.exe --mutation-check
```
