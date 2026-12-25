# Chat: the Battle.net `/w` command (`FUN_0047c1f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `oracle` on 2026-12-25 (`python3 tools/gaps.py`):
`0047c1f0` (500 bytes). It had no oracle: `tools/emu/chat_parse.py` hooks it as the parser's `/w`
helper (its `WHISPER_COMMAND`) and only records that the parser called it.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047c1f0` | `bnet_whisper_command` | 500 bytes (`0x0047c1f0..0x0047c3e1`), `RET 4` with the caller's flag, EAX the typed line and EBX the command word. Checks the line really is that command, splits it into tokens, and either sends a whisper packet for a roster name it finds or reformats the line for the Battle.net layer; a short line prints a usage notice instead. Verified by `tools/emu/bnet_whisper_command.py --mutation-check` | no counterpart (chat-commands.md) |

## `FUN_0047c1f0` (`bnet_whisper_command`)

The four call sites in the parser `FUN_0047c420` pass 1 and the strings at `0x6d7350`, `0x6d734c`,
`0x6d7340` and `0x6d733c` — "/msg", "/m", "/whisper", "/w" (`0x47c7d9..0x47c82b`). Rows in address
order.

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047c1fd..0x0047c20d` | walk EBX to its NUL, ESI = that length | the command word's length |
| `0x0047c20f..0x0047c219` | `chat_prefix_compare(EAX = EBX, the line pushed)`; a non-zero answer returns 0 | `FUN_0047b3b0`, `RET 4`; chat-commands.md:191 calls it the parser's command check |
| `0x0047c21f..0x0047c228` | the line's byte at `[EDI + ESI]` must be a space or the NUL, else return 0 | the command has to end the word: "/wxyz" is not "/w" |
| `0x0047c22e..0x0047c24a` | the line copied to `[ebp-0x104]`, then `strtok(line, " ")` — the delimiter string is the single space at `0x712ffc` | each token counted; more than three does not stop it |
| `0x0047c260..0x0047c274` | the second token copied to `[ebp-0x214]`, straight from the token pointer | the name, cut at its own delimiter because strtok NUL-terminated it in the line |
| `0x0047c2e1..0x0047c2fc` | the third's source recomputed as `[ebp-0x104] + (token - EDI)` and copied to `[ebp-0x430]` | that copy was made before strtok ran, so it holds no internal NULs: **the message is everything from the third token to the line's end**, spaces included |
| `0x0047c293..0x0047c2cf` | with fewer than three tokens: `sprintf("[ebp-0x104]", "<BattleNet>: Correct usage is: %s (name) (message)", EBX)`, 0x40 dwords to `[ebp-0x316]`, then `FUN_0049f490([ebp-0x330])` | the notice's argument is a struct in that frame: a byte 4 at +1, a byte 3 at +8, the text at +0x1a (`0x0047c2a0`, `0x0047c2a7`). `FUN_0049f490` is notice_set's only caller (names.tsv) |
| `0x0047c304..0x0047c337` | with three tokens and a non-zero flag: `roster_next` (`FUN_004795a0`) and `roster_name` (`FUN_004795c0`, entry + 0x66) per entry, compared by `__stricmp` against the name | the walk ends on a null entry, one call past the last |
| `0x0047c373..0x0047c3d2` | a match: `strncpy([ebp-0x111], [ebp-0x430], 0xff)`, a NUL at `[ebp-0x12]` and the name copied to `[ebp-0x11]`, then `[ebp-0x114] = 0x15`, `[ebp-0x113] = 2`, `[ebp-0x112] = DAT_007bb5dc` and `FUN_004787b0` with ECX that struct | the packet is kind 0x15, type 2, the language byte, then the message. The name written to `[ebp-0x11]` is not read again in this function |
| `0x0047c339..0x0047c364` | no match, or a zero flag: `sprintf(EDI, "%s %s %s" at 0x6d72f0, EBX, [ebp-0x214], [ebp-0x430])`, then `FUN_0044b7b0()` and its virtual slot at +0x14 called with ECX that line | the command word, the name and the message go back out as one line to the Battle.net layer (`FUN_0044b7b0` is chat_parse.py's BNET_STATE) |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_whisper_command.py --exe /path/to/game.exe --mutation-check
```

The CRT is not initialised for these runs (that needs MPQs), so `strtok`, `sprintf`, `__stricmp` and
`strncpy` are hooked and implemented in the oracle: strtok keeps a save pointer and writes its
terminating NUL into emulated memory as the real one does — which is what separates the token buffer
from the line copy and makes the message's whole claim observable. game.exe's own code runs for the
two length computations, the token counting and copies, the roster walk and the packet struct.

Recorded per case: each hooked call with the strings it was given, the notice struct's two marker
bytes and its text, the packet struct's bytes, and the returned EAX. Six fixed cases (a match on a
later entry with a fourth token on the line, no match, a zero flag, a two-token line, a command word
followed by a letter, a match sent in another language) plus random cases; nine mutants plant a
skipped gate, traded name and message, a message from the first token, a usage text naming the whole
line, a skipped notice, a wrong packet type, a zeroed language byte, a message cut at its delimiter
and a dropped virtual call. Each was caught at 200 cases and at `--count 1` on seeds 777 and 4242.