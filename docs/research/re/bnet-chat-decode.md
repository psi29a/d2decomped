# The UTF-16 to UTF-8 encoder of the Battle.net chat path — game.exe 1.14d

One function read from the local disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over its own range `0x6c7130..0x6c72d2` (421 bytes, `cd tools/ghidra` project
copy, output to `/tmp/bk668.txt` on 2026-12-16), the two data tables it reads
checked against the raw PE bytes with pefile the same day. The name follows
`names.tsv`, which ties the only caller to `d2d_bnet_chat_command`
(`FUN_0051af40`, the C->S 0x0E command, cp1252 to UTF-16 to UTF-8, 510
characters at most). The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c7130` | `bnet_chat_decode` | cdecl, six stack words removed by the callee (`RET 0x18`), no callees: encodes a UTF-16 code-unit buffer into UTF-8 with a NUL byte at the end; the capacity answer and the window answer below. Verified with `tools/emu/bnet_chat_decode.py`. | no counterpart |

## `FUN_006c7130` (`bnet_chat_decode`)

Frame `PUSH EBP / MOV EBP,ESP / SUB ESP,0xc`, arguments at `[EBP+8..0x1c]`:
arg0 the destination buffer, arg1 its capacity, arg2 the source buffer of
UTF-16 code units, arg3 the unit count (the value `0x7fffffff` walks until a
NUL unit instead — `OR EDI,0xffffffff` builds an unbounded end), arg4 and
arg5 nullable slots. The walk (`0x6c7174..0x6c72a5`) reads one code unit at
the source cursor:

- A high surrogate (`0xD800..0xDBFF`, tested as `unit - 0xD800 <= 0x3ff`)
  peeks the next unit; when that one is a low surrogate (`0xDC00..0xDFFF`)
  the pair joins into `(hi - 0xD800) * 0x400 + (lo - 0xDC00) + 0x10000`
  (the `0xffff2809 / SHL 0xa / ADD` chain at `0x6c71a8`) over two units. A
  next unit at or past the window end answers -1 (`0x6c718f`). Lone
  surrogates and any other unit stand alone.
- The code point picks a length through the bucket chain at `0x6c71ba`:
  `< 0x80` 1, `< 0x800` 2, `< 0x10000` 3, `< 0x200000` 4, `< 0x4000000` 5,
  `<= 0x7fffffff` 6; above that the value becomes `0xfffd` at length 2 (the
  chain is wide because a unit is at most `0xffff`, so the last two buckets
  and the fallback stay out of reach for real input).
- A code point of 0 stores one `0x00` byte at the cursor and stops,
  answering 0; when the capacity is used up it answers 1 with nothing
  stored (`0x6c71cb`).
- Otherwise the character needs `written + length <= capacity` (`JA` at
  `0x6c7231`, so an exact fit writes): short of room the length comes back
  with nothing written (`0x6c72b0`). With room, the bytes go out back to
  front through the jump table at `0x6c72d8` (entries `0x6c728a`, `0x6c727c`,
  `0x6c726e`, `0x6c7260`, `0x6c7252`, `0x6c7244` for length 1..6):
  `length - 1` continuation bytes `0x80 | ((cp >> 6k) & 0x3f)` starting with
  the least significant group, then the lead byte from the stride-4 table at
  `0x6fcda0` (`00 c0 e0 f0 f8 fc`, pefile 2026-12-16) OR'd with
  `cp >> 6*(length - 1)`.
- A window that ends before a NUL unit answers -1 (`OR EAX,0xffffffff` at
  `0x6c72ab`).

The epilogue (`0x6c72b2..0x6c72cd`) runs on path: a non-null arg4 receives
the bytes written (`EDX - dst base`) and a non-null arg5 receives the units
consumed (`(src cursor - src base) >> 1`). The NUL unit itself is not
counted: the walk stops on it before the source cursor advances, so the
counters report the text without its terminator.

The length-only twin `FUN_006c7030` (`utf16_to_utf8_len`,
[frontier-ring.md](frontier-ring.md)) shares the bucket chain and the
surrogate join; this function adds the encoding, the capacity answer and the
two counters.

Run: `cd tools/emu && .venv/bin/python bnet_chat_decode.py --exe /path/to/game.exe
--mutation-check` — 18 fixed cases plus random walks, checked against the
model on the returned EAX, the destination block image (capacity plus watched
padding) and the two counter slots; `--mutation-check` plants 17 defects in
the model (NUL path, capacity answer, surrogate join, bucket chain, lead and
continuation bytes, window answer, counters) and requires each of them to be
caught.