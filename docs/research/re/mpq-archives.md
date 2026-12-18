# MPQ archive management — `.\Src\D2WinArchive.cpp` + statically-linked Storm

D2 1.14d bundles Storm (`.\SOURCE\SFILE.CPP` in the strings dump, plus the
full `SMemAlloc`/`SMemFree`/`SMemHeapCreate`… symbol set at
`0x006ced04–0x006cee1c`) statically inside `game.exe`. Every MPQ call is
therefore an inlined Storm function — matching the disassembly against
public StormLib source is the cheapest port for this whole subsystem.

## The MPQ list

Filename constants live at `0x006dc728–0x006dc7b4`:

| pos | filename        | notes                                                  |
|----:|-----------------|--------------------------------------------------------|
|   0 | `patch_d2.mpq`  | 1.14d patch — overrides everything below it            |
|   1 | `d2kfixup.mpq`  | Korean-locale fixup patch                              |
|   2 | `d2delta.mpq`   | delta / incremental patch (only present on some builds) |
|   3 | `d2speech.mpq`  | voice-over base                                        |
|   4 | `d2sfx.mpq`     | sound effects                                          |
|   5 | `d2data.mpq`    | non-character game data (levels, items, monsters, txt) |
|   6 | `d2char.mpq`    | sprite / animation                                     |
|   7 | `d2Xvideo.mpq`  | LoD Bink cinematics                                    |
|   8 | `d2Xtalk.mpq`   | LoD voice-over                                         |
|   9 | `d2Xmusic.mpq`  | LoD music                                              |
|  10 | `d2music.mpq`   | classic music                                          |
|   — | `d2exp.mpq`     | LoD marker archive                                     |

The list-order in memory is a strong hint at load-priority order but not
proof; confirm by walking `FUN_004fab90` (main init) with real breakpoints
if it matters. StormLib's priority-based lookup will pick the highest
priority MPQ that contains a given filename, so `patch_d2.mpq` always wins.

The three "expansion" archives (`d2X*.mpq`) are conditionally loaded when
LoD is installed — the check is a `GetFileAttributesA` on `d2exp.mpq` at
one of the callers.

## Function map — `D2WinArchive.cpp`

Range `0x004fa9b0–0x004fb100` (thin C++ wrappers around Storm).

| addr       | signature                                                        | notes                                                                                                    |
|------------|------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------|
| `0x4fa9b0` | `HSFILE OpenFile(const char* localName, HANDLE mpq)`             | Copies name to stack, calls `FUN_00517079(0, ".\\Src\\D2WinArchive.cpp", 0x41)` (Storm read wrapper) then `FUN_00601340(handle, &out, __FILE__, __LINE__, -1, 0)`. Returns `out`. This is `SFileOpenFileEx`-shaped. |
| `0x4faa40` | `HSFILE OpenFileWithFlags(const char* name, DWORD flags, HANDLE)` | Same shape as above, extra flags arg forwarded — matches `SFILE_OPEN_FROM_MPQ`/`SFILE_OPEN_PATCHED_FILE`. |
| `0x4faae0` | `void CloseFile(HSFILE)`                                         | `FUN_00601a50(h)`; then `SMemFree` (`FUN_0040b3c0(0x5c, 0)`) if handle non-null.                         |
| `0x4fab90` | `int InitPrimaryMpqs()`                                          | Opens the 7 primary archives via `FUN_00517332`: d2data, d2sfx, d2speech, d2delta, d2kfixup at priority `1000`, patch_d2 at `5000`, d2exp at `3000` (names in ECX: `0x6dc770`, `0x6dc764`, `0x6dc754`, `0x6dc748`, `0x6dc738`, `0x6dc728`, `0x6cd3a0`). Stores handles at globals `0x007d561c/5608/5624/560c/5620/5630/5634`. |
| `0x4fac90` | `bool IsInstallMissing()`                                        | Probes for `d2char.mpq` via `GetFileAttributesA`, with one fallback path attempt. Returns `true` when missing. |
| `0x4fad10` | `int OpenExpansionMpq(...)`                                      | Opens `d2exp.mpq` under one of two priority slots (`DAT_007d5614` or `DAT_007d562c`) depending on a flag. |
| `0x4fad70` | `void CloseExpansionMpqs()`                                      | Walks 6 handles, closes each via `FUN_005173ac` (Storm close wrapper), then zeroes the global; a null handle skips both. Verified by `tools/emu/close_expansion_mpqs.py` (close-expansion-mpqs.md).                                   |
| `0x4fae00` | `void CloseAllMpqs()`                                            | Closes the 8 primary handles + calls `CloseExpansionMpqs`. Full teardown.                                |
| `0x4faec0` | `int game_data_archives_open(ECX key, EDX handle, path, table)`  | Opens five archives into the globals `0x7d5610/5628/5604/5618/562c`; the `table` pointer's `+0x211` entry decides the short road. See "The optional archives". |
| `0x4fb010` | `void InitFilePools()`                                           | Sets up an array of 49 × 256-byte and 13 × 256-byte scratch buffers — used by `SFileReadFile` chunked reads. |
| `0x4fb0c0` | `void* SlotAt(int)`                                              | `return &DAT_007d6468 + i * 256;` — 256-byte slot lookup into the read-pool array.                       |
| `0x4fb0d0` | `void MaybeReleasePool()`                                        | Timed pool release: if 0x7d1 (2001 ms) since last use, decrement refcount and free.                     |

## The optional archives (`FUN_004faec0`)

`game_data_archives_open` takes `ECX` a key and `EDX` a handle plus two stack
words, a path and a pointer, and `RET 8`. `FUN_00406d20` (`get_74c82c`)
nonzero clears the key and the handle, and the global `0x7d562c` is cleared
before anything else runs.

- `FUN_00408f20`, the expansion check, answering 0 sends the body down the
  short road: two opens of the path with the key and the `0x3e8` timeout into
  `0x7d5610` and `0x7d5628`, `0x7d5604` and `0x7d5618` cleared, and 1 when both
  handles came back.
- The pointer's `+0x211` entry runs when the pointer is nonzero; an answer of 0
  takes that same short road, and the pointer being 0 skips the call.
- The long road opens five: `0x6dc77c` and `0x6dc7b4` of a null path with the
  key and `0x3e8`, then `0x6dc7a4`, `0x6dc798` and `0x6dc788` of the path with
  the handle and `0xbb8`. The handles land in `0x7d5610`, `0x7d5628`,
  `0x7d5604`, `0x7d5618` and `0x7d562c`.
- The five are then weighed in that order, the last one by the open's own
  return: a zero anywhere runs `FUN_004fad70` (`CloseExpansionMpqs`) and
  answers 0, and a clean set answers 1.

Oracle: `cd tools/emu && .venv/bin/python game_data_archives_open.py --exe
<game.exe> --mutation-check` (the four helpers and the `+0x211` entry are the
oracle's, and the five globals are poisoned before each run).

## The client's DC6 loaders — `.\CORE\ARCHIVE.CPP`

Three helpers, the file string at `0x6d723c`, in address order:

| addr | in | does |
|---|---|---|
| `0x4788b0` | name ECX, flag EDX | Copies the name to a 260-byte stack buffer, appends `FUN_005fe1f0(flag)`'s extension, reads the file with `FUN_00517079(FUN_004fac80(), name, NULL, ARCHIVE.CPP, 0x53)`, builds the cel file with `FUN_00601340(bytes, &out, ARCHIVE.CPP, 0x56, -1, name)` and returns `out`. |
| `0x478950` | name ECX, size pointer EDX, flag on the stack (`ret 4`) | The same, passing the caller's size pointer to the read; lines 0x68 / 0x6b. Only `FUN_00472890`'s weather overlays call it (8 calls). |
| `0x478a00` | cel file ECX | `FUN_00601a50(cel)`, which runs for null too; then, when non-null, the debug free `FUN_0040b3c0(cel, ARCHIVE.CPP, 0x7a, 0)`. |

`FUN_005fe1f0` gives `".dcc"` (`0x6e3598`) when the flag and `DAT_00741efc`
are both set, else `".dc6"` (`0x6e3590`); `DAT_00741efc` is written only
by `FUN_005fe280`, the registry setter (the store is at `0x5fe29f`). Every call to the two loaders passes
flag 0 (68 calls `xor edx, edx`, the 8 weather calls `push 0`), so stock
always loads `<name>.dc6`. d2d does the same where it loads these files: it
appends `.dc6` itself (`apps/d2d/load.cpp`, `apps/d2d/scene.cpp`), reads
through `Mpqs::try_read` and parses with `d2d::dc6::Sprite`, which frees
with its owner; there is no one-to-one function. What `FUN_00517079` and
`FUN_00601340` do with a missing or bad file isn't traced here.

Verified by `tools/emu/archive_dc6.py` against stock 1.14d: the file read, cel build and free are captured, not run.

The formatter and the extension append, in address order:

| addr | in | does |
|---|---|---|
| `0x5fe210` | buffer, flag, format word and argument word (`ret 0x10`) | Three words to `FUN_00682da1` (the detail formatter [source-error-detail.md](source-error-detail.md) reads), then it appends the pointer at `DAT_00741f00` (`".dcc"`) when its flag and `DAT_00741efc` are both set and the one at `DAT_00741f04` (`".dc6"`) otherwise, moving `strlen + 1` bytes past the buffer's own terminator with `MOVSD.REP` and `MOVSB.REP`. No call site in `XrefsTo 0x5fe210` on 2026-12-10; `tools/emu/cel_extension_append.py` is the transcription. |

## Storm entry points (already recovered by name)

Grep `game-strings.tsv` around `0x006ced04–0x006cee1c` for the full set.
The ones that matter for a port:

- `SFileOpenArchive`  ≡ `FUN_00601340` (called by MPQ open wrappers)
- `SFileCloseArchive` ≡ `FUN_00601a50`
- `SFileOpenFileEx`   — reached via the file-open wrapper chain
- `SMemAlloc(size, __FILE__, __LINE__, 0)` ≡ `FUN_00413020` (already seen in Gateway walk)
- `SMemFree(ptr, __FILE__, __LINE__, 0)`   ≡ `FUN_00412650`
- `SMemHeapCreate`, `SMemGetSize` etc. — full Storm memory API is present but unused in the paths we've read so far.

## Priority scheme

Storm assigns each opened MPQ a priority; `SFileOpenFileEx` searches
higher-priority MPQs first. `InitPrimaryMpqs` uses:

| priority | archive(s)                    |
|---------:|-------------------------------|
| 5000     | `patch_d2.mpq`                |
| 3000     | `d2exp.mpq`                   |
| 1000     | `d2data.mpq`, `d2sfx.mpq`, `d2speech.mpq`, `d2delta.mpq`, `d2kfixup.mpq` |

From the names `FUN_004fab90` passes in ECX (`0x4fab99`..`0x4fac24`) and
the priorities it pushes. The patch is a plain archive at the top
priority, opened like the rest (`FUN_00517332` → `FUN_00517299` →
`FUN_0041ba60`), not a patch-archive layer. The other archives
(`FUN_004fad10`, `FUN_004faec0`) aren't placed here.

## Would we port this?

Yes — this is core. Every other subsystem opens files through Storm. Our
port already links StormLib (used by the launcher), so the port is mostly
adapter code: pick a priority order, open the archives, and expose a
`file_from_mpq(path) -> std::vector<std::byte>` helper. Keep an ordered
`fallback stack` of archives the way Blizzard does, not a monolithic
"patched view", so failures are legible.

## Open threads

- ~~Identify `FUN_00517332`'s exact signature~~ Resolved 2026-12-14: it is a
  D2-side wrapper (`archive_open_with_retry`, archive-open-with-retry.md) that
  allocates the tracking block, opens through `FUN_00517299` and retries via a
  caller-supplied callback plus `Sleep(100)` on failure.
- The read pool at `FUN_004fb010` looks like a chunked-read optimization
  for large sequential reads. Confirm before porting (may be avoidable
  with modern IO).

## The 1.14d patch installer as the patch layer

`LODPatch_114d.exe` is an MPQ-appended installer (StormLib opens it). Its
215 payload files sit flat in the archive; `patch.lst` maps each target
game path to one (`data\global\excel\armor.txt;armor.txt;0x0`, per-language
`data\local\LNG\ENG\patchstring.tbl;patchstring~01.tbl;0x0`), `hdfiles.lst`
the binaries, `delete.lst` files to remove, `prepatch.lst`/`patch.cmd` the
install script. Every payload file has a 24-byte header:

```
u16 header size (24)   u8 4   u8 stored: 1 raw, 0 delta
u32 CRC-32 of the base file   u32 base size (0 when raw)
u32 output size        u64 FILETIME (2005 for data, 2016+ for binaries)
```

129 of 215 are raw — every patchstring.tbl (1.14d ENG: 1062 entries vs
the CD's 826), most UI DC6s, compcode/monster/skill tables, the binaries.
The other 86 (armor/weapons/misc/charstats/ItemTypes/levels .txt/.bin,
the Act 1 wing/town DS1s…) are **binary deltas against the same file in
d2data/d2exp.mpq** — which every 1.07+ install has, so one patch serves
them all. The base is checked by size and standard CRC-32 first.

### Delta format (BNUpdate.exe, `bnupdate\ptc.cpp`, FUN_004072d0)

After the header: `u32 len1, u32 len2`, then stream 1 (ops, `len1`
bytes) and stream 2 (fixups, `len2` bytes).

Stream 1 is a list of `u16` ops, kind = top two bits, n = low 14. A
cursor walks the base; every op advances it by n:

| kind     | op                                                             |
|----------|----------------------------------------------------------------|
| `0x4000` | cursor += signed varint; copy n base bytes                     |
| `0x8000` | cursor += signed varint; n/2 words: `out[o] = fbase[cursor] + out[o-2]` |
| `0x0000` | n literal bytes follow                                         |
| `0xC000` | n zero bytes                                                   |

`fbase` is the base with each 16-bit word (walked from the end, 2-byte
steps) minus the word before it — so a `0x8000` op re-integrates base
data whose words all shifted by a constant (record IDs, offsets in .bin
tables).

Stream 2 then adds 16-bit values at output positions: a signed varint
`v`; if nonzero, a position and then position deltas until 0, each
getting `+v`. After that, groups of `{value delta, position, position
deltas…, 0}` (the value accumulates) until a 0 value delta.

Varints are 1–4 bytes by the first byte's top bits: `0xxxxxxx` 7 bits,
`10xxxxxx` +1 byte (14 bits), `110xxxxx` +2 (21), `111xxxxx` +3 (29),
little-end first; the signed form sign-extends from that width.

Implemented in `components/mpq/bnpatch.hpp`; all 86 deltas rebuild to
their stated size (armor.txt: 82472-byte CD file → 76370-byte 1.14d file
with the `namestr` column).

`mpq::Stack::push_installer()` layers the installer on top the way
patch_d2.mpq would be: raw entries by game path; deltas are applied to
the file from the archives below, falling through to it if the base
doesn't match. d2d uses a real patch_d2.mpq if the data dir has one, else the
installer from d2d.cfg `patch = …` or `<data dir>/LODPatch_114d.exe`.
Without either, patchstring IDs (10000..19999) aren't trusted: the CD's
patchstring numbers don't match 1.14d's (10832 is "CREATE NEW" in 1.14d,
"Bonus to Attack Rating" on the CD).
