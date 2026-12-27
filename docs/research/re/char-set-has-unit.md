# The character set membership — FUN_00527090

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly
of `0x527090..0x52718f`, measured 2026-12-23. tbl-strings.md:120 lists this as "ECX narrow set of
at most 20 characters, stack a 16-bit unit pointer; `ret 4`: 1 when the unit is one of the set's
characters (widened byte by byte)". That reading holds up to nineteen characters; this page says
what the twentieth does and ties it to `tools/emu/char_set_has_unit.py`.

## Reading

ECX is the narrow set, one stack word is a pointer to the 16-bit unit asked about, and the
function ends `ret 4`. Its frame holds a twenty-unit wide buffer at `[ebp-0x2c]` and the stack
cookie at `[ebp-4]`, directly above it.

```asm
00527093  sub esp, 0x2c / [ebp-4] = [0x749de0] ^ ebp   ; __security_check_cookie's word
005270a2..005270bd  the ten words at [ebp-0x2c] .. [ebp-8] zeroed     ; 20 units, and nothing more
005270c0  dl = [ecx + eax] / test dl, dl / je done       ; widened five characters at a time
005270cb  mov word ptr [ebp + eax*2 - 0x2c], dx         ; `movzx`, so a byte above 0x80 keeps itself
          ... four more pairs of loads and stores, each ending the copy on its own NUL ...
00527114  add eax, 5 / cmp eax, 0x14 / jl loop         ; twenty characters end it too
00527130  cmp byte ptr [eax + ecx], 0                  ; is another character left?
00527136  mov word ptr [ebp + eax*2 - 0x2e], 0         ; yes: the zero goes one unit below it ...
0052713f  mov word ptr [ebp + eax*2 - 0x2c], 0         ; no: at it
00527146  lea ecx, [ebp - 0x2c] / call 0x526800         ; wide_length of the buffer itself
0052714e  xor ecx, ecx / test eax, eax / jle not_member ; an empty set holds nothing
00527154  mov edx, [ebp + 8] / movzx edx, word ptr [edx]
00527160  cmp dx, word ptr [ebp + ecx*2 - 0x2c] / je member   ; over wide_length's count only
          not_member: xor al, al -> __security_check_cookie -> ret 4
          member:     mov al, 1     -> the same check   -> ret 4
```

The two terminating stores are `66 c7 44 45 d2` and `66 c7 44 45 d4`, read out of the image at
those addresses: the same index scaled the same way, one of them two bytes lower. Measured in the
emulator for sets of 0 to 40 characters:

| The set | Units kept | Where the zero lands | The cookie |
|---|---|---|---|
| under 20 characters | each of them, widened with `movzx` | at unit `len`, inside the buffer | intact |
| exactly 20 | its 20 characters | at unit 20 — the cookie word's low half | **mismatch** |
| over 20 | the first 19 only | at unit 19 | intact |

A set of exactly 20 characters writes two bytes past its own buffer, so the comparison
`__security_check_cookie` (`FUN_00681a48`, which compares ECX with `[0x749de0]`) fails on the way
out and game.exe runs the stack-buffer-overrun handler at `0x6889d6` (measured: without that path
stubbed, `IsDebuggerPresent` is reached from `0x688a95`). bugs.md row 170 has it. A longer set
loses its twentieth character instead, so membership is decided against 19 of them and that
character cannot match.

XrefsTo (measured 2026-12-23) finds one caller, `FUN_005272b0` (`label_compose`, names.tsv), at
`0x52745e`; it passes the table at `0x6e038c` ("aeiou"), so neither of those two rows is reached
from there. tbl-strings.md's own note is what this page corrects: "at most 20 characters" leaves
open which of the two above a twenty-character set takes.

Not traced: what the source declares the buffer's length as, which decides whether the
twenty-character row is an off-by-one or a clamp written badly.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00527090` | `char_set_has_unit` | ECX a narrow set, one stack word a pointer to the 16-bit unit asked about, `ret 4`. Widens the set byte by byte into a twenty-unit buffer at `[ebp-0x2c]` with `movzx`, stops at twenty characters, then writes its terminating zero one unit below the index when the set was longer than that (so a longer set keeps 19 units) and at the index otherwise — which for exactly twenty characters is the cookie word above the buffer. `wide_length` (`FUN_00526800`) on the buffer decides how far the comparison runs, an empty set holds nothing, and the answer in EAX goes out through `__security_check_cookie`. Only caller `FUN_005272b0`, at 0x52745e. Run: `cd tools/emu && .venv/bin/python char_set_has_unit.py --exe /path/to/game.exe --mutation-check` | not ported |

## What the oracle checks

Each case plants the frame with a pattern — including the two bytes under the buffer, which an
overrun would reach — hands game.exe its set and its unit word, and calls it. `wide_length` runs
as game.exe wrote it; only `__security_check_cookie` is hooked, to record whether ECX matched
`[0x749de0]` and carry EAX back unchanged. A case compares the twenty units and the cookie word's
halves read out of the frame afterwards with the model's, the answer in EAX and what that check
reported; EBX, ESI and EDI are kept.

Fixed cases cover a member, a non-member, an empty set, one character, a byte above `0x80`, sets
of nineteen, twenty and twenty-one characters, a longer set whose dropped twentieth character is
the one asked about, a unit whose high byte is not in the set and a unit of zero. The planted
defects cover a byte widened through a signed load, the copy bound one lower, a longer set keeping
its twentieth character, the terminating zero going where the index says instead of one below it,
the buffer's ten words left as they were found, an empty set answering one, the comparison run to
the buffer's end rather than to `wide_length`'s count, the asked-about unit narrowed to its low
byte, the scan stopping after one comparison, membership inverted, the answer one whatever the set, and the
twenty-character case not reaching a mismatch. Each is caught:

```sh
cd tools/emu && .venv/bin/python char_set_has_unit.py --exe /path/to/game.exe --mutation-check
python3 tools/gaps.py            # 00527090 as oracle
```