# Joining an open TCP/IP game (1.14d game.exe)

This is what d2d's client must do to join a game hosted by an unmodified
1.14d game.exe through "Other Multiplayer → TCP/IP Game → Host Game".
It covers the transport, the framing and compression, the join sequence
packet by packet, the character upload and save-back, and leaving.
network.md already covers the server loop, the C->S table and the S->C
table. This document fills in the parts that come before the world.

Every address below was read in game.exe. Community names (D2GS "SrvJoinGame",
etc.) appear only where game.exe itself logs them.

## Game types

The front end writes a game type into config +0x19. `FUN_0044d5f0` copies
it to `DAT_007a0610`, which the game-start dispatch at 0x44bc30 switches on.

| Type | Set at | What |
|---|---|---|
| 0 | | single player: a local server (`FUN_0052b7a0(1,1)`) and a local client, mode 1 |
| 8 | 0x435d85 (Host Game button, address in the UI table at 0x70be50) | **TCP host**. Config +0x37 gets the host's own IP (`FUN_0040df60`: gethostname → gethostbyname, first address; if that fails, getsockname after a UDP connect to 24.105.29.30:7). `DAT_007795ec` = 2, game flags +0x209 = 4 |
| 9 | 0x434927 (`FUN_00434790`, Join dialog) | **TCP join**. Config +0x37 = the IP typed in (saved as registry `Diablo II\LastTcpIp`), +0x1d = 1 |
| 6 | 0x43ff5f (`FUN_0043fe40`) | another open-game host, reached from the Battle.net front end (`DAT_0077bbd8`). Not needed here |

On types 6 and 8, the dispatch starts a listen server (`FUN_0052b7a0(0,1)`,
`FUN_0052b250(8)`, `FUN_0052b280(0)`). The host's own client then connects to
it **over TCP**, to its own IP on port 4000, exactly like a remote joiner.
Every other remote type, 9 included, only starts the client (`FUN_0052a750(0, 0x70ef20)`).

`FUN_0044db30` (6 bytes, `mov eax, [0x7a0610]`) is the getter of that game type. Callers
read it two ways: as "not 0" (the handler at 0x468960 (the Party key, apps/d2d/session/update.cpp:259) opens
UI 0x16 only for a nonzero type; `FUN_004b4380` at 0x4b44f2) and, in the action throttle
`FUN_00486d10` (0x486d10, 0x486d19), as 0 or 1 (both pass without the time check). Where a
type of 1 is set was not traced: the store at 0x44d630 (in `FUN_0044d5f0`, the copy from
config +0x19) is the only write to the word in the code.

## Transport

### Client side (0x52a000..0x52b900)

- **Init** (`FUN_0052a750(mode, host)`) sets up the following:
  - a critical section at 0x882ce8;
  - a 0x7bc-byte receive buffer at `DAT_00882b34`, with its fill count at +0x7b8.

  The mode goes to `DAT_00882d10`. Modes 1 and 2 are local (`FUN_0052b7e0`). Mode 0 is TCP: it
  starts the connect thread.
- **Connect thread** (`FUN_0052a680`) runs these calls in order:
  - `WSAStartup(0x101)` and `socket(AF_INET, SOCK_STREAM, 0)`;
  - `htons(4000)`;
  - `inet_addr(FUN_0040e0d0(host))`. `FUN_0040e0d0` accepts a dotted quad, or resolves a name through gethostbyname into a static buffer at 0x75d040;
  - a blocking `connect`. On failure the socket (`DAT_00730ae0`) is set to -1.

  **The port is fixed at 4000.** No option changes it.

  `FUN_0040e0d0` (the `host_address_string` row of `names.tsv`) takes the host in **ECX**. The sscanf-like
  `FUN_00684bd5` runs it against `"%d.%d.%d.%d"` at 0x6cdea4; a return of 4 means the host was already a
  dotted quad and that same pointer comes back (0x40e0ff). Otherwise the name goes to the resolver thunk
  0x6b0192, whose result carries an address list at +0xc: when the list and its first entry are both
  present, the entry's word goes to 0x6b013e and the text it returns is copied, NUL included, into the
  static buffer at 0x75d040, which is the answer. A result with no address falls back (0x40e11f): the
  error thunk 0x6b0168 must report 0x276d (10093), `FUN_0040d890` — the `WSAStartup(0x101)` wrapper (winsock-startup.md),
  `NEG EAX; SBB EAX,EAX; ADD EAX,1` — must return non-zero, and the resolver runs a second time; that
  second result sets a flag which makes the teardown thunk 0x6b0138 follow the copy, and the thunk is
  also taken when the second result has no address. The other ways out return 0. The two thunks 0x6b013e and 0x6b0138 are
  unnamed here: the delay-import slots at 0x6cc5xx hold 0x800000xx markers, so `game-functions.tsv` lists
  them as `Ordinal_1260` and `Ordinal_11660`. Callers: `FUN_00434790` (0x434828) and `FUN_0052a680`
  (0x52a6e8). `tools/emu/host_address_string.py` hooks the scan, the resolver, the error, the startup
  wrapper, the text call and the teardown, seeds a host with two resolver results and compares the call
  log, the answer, the registers, the teardown order and the buffer against a model written from the
  disassembly; each planted defect diverges on one fixed case (29 of them on 2026-12-15).
  Run: `cd tools/emu && .venv/bin/python host_address_string.py --exe ../../../deps/bin/game.exe --mutation-check`
- **Connect wait** (`FUN_0052b050`) waits 100 ms for the connect thread. On success it sets `DAT_00882d04` = 1 and starts the receive thread
  (`FUN_0052ab00`, priority 1). It returns 2 for success, 0 for failure and 1 while still pending.
  `FUN_0044bad0` gives up after 10000 ms (0x2711) and calls `FUN_0044e380`, the disconnect.
- **Receive thread** (`FUN_0052ab00`) calls `select` with a 100 ms timeout, then `recv` of up to 0x5b4 bytes. It has two phases:
  1. **Raw.** Bytes go straight into the buffer and `FUN_0052a8d0` splits them. The splitter
     returns 1 once it has seen an 0xAF packet with byte[1] ≠ 0. From then on the thread is in phase 2.
  2. **Framed.** Data collects in a 2496-byte stack buffer. For each complete frame:
     - `len = b0 < 0xF0 ? b0 : (b0 & 0x0F) << 8 | b1`, where len counts the header too;
     - `hdr = len < 0xF0 ? 1 : 2`;
     - `FUN_0040b260(buf + fill, 0x7b8 - fill, frame + hdr, len - hdr)` decompresses the frame. The ECX and EDX arguments are read from the disassembly at 0x52ac79;
     - `FUN_0052a8d0` splits the decompressed stream.

     A partial frame is moved to the front of the buffer (memmove at 0x52acc7).
  `recv` returning 0 or -1 clears `DAT_00882d04`. The debug strings are
  "Client thread close #2/#3/#5/#6".
- **Splitter** (`FUN_0052a8d0`) takes each packet's size from `FUN_0052b920` (the table at `DAT_00730ae8`, one u32 per id 0..0xb4). The variable-size rules:

  | Id | Size |
  |---|---|
  | 0x16 | u16 at +1 |
  | 0x26 | depends on its strings |
  | 0x3e | b[1] |
  | 0x5b | u16 at +1 |
  | 0x94 | (b[1]+2)*3 |
  | 0x9c, 0x9d | b[2] |
  | 0xa6 | u16 at +2 |
  | 0xa8, 0xaa | b[6] |
  | 0xac | b[0xc] |
  | 0xae | u16 at +1, plus 3 |
  | 0xaf | b[1]+1, or 2 when b[1] = 0 |
  | 0xb3 | b[1]+7 |

  The largest packet is 0x204 bytes. Each packet is copied into a 0x210-byte node, with its size at +0x204, a tick at +0x208 and the next pointer at +0x20c.
  Ids ≥ 0xAF go to the system queue `DAT_00882cdc`, and the rest go to the game queue
  `DAT_00882ce4`. Two ids get extra handling:
  - `AF 81` carries a new Huffman table: 128 bytes of nibbles, each nibble plus 1 giving one bit length. It is installed with `FUN_0040adb0`.
  - 0x8F (pong) gets `GetTickCount()` stamped at +0xd.
- **Queue readers**. `FUN_0052a8b0` reads the system queue and `FUN_0052a890` the game queue. Both go through `FUN_0052b820`. In mode 2 a node is held back until it is 500 ms old, which is a lag simulator.
- **Send** (`FUN_0052ae50(len, flag, buf)`, named `net_send_raw`). Three stack words and
  `ret 0xc`. A null word at `DAT_00882b34` answers 0 without sending. The local-mode test
  `FUN_0052b7e0` (the mode word at `DAT_00882d10`: 1 for modes 1 and 2, 0 otherwise) picks
  the path: a local mode checks the length against `0x204` — the internal error at line
  `0x1c6` otherwise — and delivers through `FUN_0052b690` with the buffer in ECX and the
  length in DX; a remote mode goes to `FUN_0052ae00`, a single `send` on the socket at
  `DAT_00730ae0`. **C->S traffic has no length header and is not compressed.** The server
  frames it by id and size. `XrefsTo 0x52ae50` on 2026-12-22 lists nine call sites in eight
  functions: `FUN_00477ee0`, `FUN_00478350` (the C->S packet sender net-packets.md
  describes), the sites `0x477ebc` and `0x477fea` inside `d2d_c2s_ping` and
  `d2d_c2s_join_request`, `FUN_00477ca0`, `FUN_004781d0` twice, `FUN_00477da0` and
  `FUN_00478010` (`net_send_0x6a`, net-send-one-byte.md). `tools/emu/net_send_raw.py` hooks
  the three helpers and the three diagnostic callees, seeds the mode word, the buffer word,
  the socket word and the server handle per case, and compares the ordered helper call log,
  EAX, ESP and EIP against a model written from the disassembly; each planted defect
  diverges on a fixed case (13 of them). Run:
  `cd tools/emu && .venv/bin/python net_send_raw.py --exe /path/to/game.exe --mutation-check`.
- **Close** (`FUN_0052a7e0`, no arguments, plain `RET`) sets `DAT_00882d00`, waits 6 s for the thread, frees the
  queues and closes the socket. Under the lock at `0x882ce8` it frees `DAT_00882b34` (`.\SRC\Client.cpp` line
  0xda) when that word is not null, zeroes it and sets `DAT_00882d00` to 1 before leaving the lock. Then
  `WaitForSingleObject(DAT_00882cd8, 6000)`, the two queue frees with the lock in ECX and the list heads in EDX
  (system first), `DeleteCriticalSection`, and the local-mode test `FUN_0052b7e0`: when it answers 0 the socket
  word `DAT_00730ae0` goes to `FUN_0040d880` (`closesocket`, safesock.md) and is set to -1, after which the tail
  jump at `0x52a882` calls `WSAGetLastError` (import `0x6cc598` through the thunk at `0x6b0168`).
  `tools/emu/net_close_sequence.py` replaces the five import stubs by name and hooks the four local helpers, and
  compares the event log, the three global words, EAX, ESP and EIP against a model written from the
  disassembly; each planted defect diverges on one fixed case (30 of them on 2026-12-15).
  Run: `cd tools/emu && .venv/bin/python net_close_sequence.py --exe ../../../deps/bin/game.exe --mutation-check`
- **Queue free** (`FUN_0052b8b0`, ECX a lock, EDX the list head; called twice by `FUN_0052a7e0`, `0x52a840` and
  `0x52a84f`): under the lock, frees each node (next at +0x20c; `.\SRC\D2Net.cpp` line 0x5d); returns 1.
- **A checked local send** (`FUN_0052adc0`, DX the length, one stack argument): the length above 0x204 is the internal
  error (line 0x1c6); else `FUN_0052b690` with the stack argument in ECX. No call, jump or pointer reaches it.
- **Its own address** (`FUN_0052afe0`, the output; `ret 4`): `getsockname` (ws2_32 ordinal 6) on the socket
  `DAT_00730ae0`, `inet_ntoa` (ordinal 12) of it, copied to the output (`FUN_004135d0`, no limit). No caller.
- `FUN_0052a610` (ECX a value): outside the local modes (`FUN_0052b7e0` 0), sets `DAT_00882d04` (the connected flag
  the connect wait sets) to it under the lock `0x882ce8`. No caller.

### Server side

- **Setup** (`FUN_0052b7a0`) stores `FUN_006bf760(mode, 3, 4000, b, FUN_0052b100, FUN_0052b720, FUN_0052b750, FUN_0052b0e0)` in `DAT_00882d08`. The callbacks:
  - `FUN_0052b100` parses C->S frames;
  - `FUN_0052b720` runs when a client connects;
  - `FUN_0052b750` runs when a client disconnects;
  - `FUN_0052b0e0` is the local delivery.

  In a TCP mode `FUN_006bf760` calls
  `WSAStartup`, then `FUN_006c3b50` (never `FUN_006c3360`: the 98 path is always forced, qserver.md). `FUN_006c3b50` makes the listening socket:
  - `socket(2,1,0)`;
  - `TCP_NODELAY`, `SO_KEEPALIVE` and `SO_REUSEADDR` all on, and `FIONBIO` (non-blocking);
  - `bind(INADDR_ANY:4000)` and `listen(backlog 25)`;
  - the select thread `FUN_006c3470`, which handles 64 sockets per `select` and reads 1460-byte chunks.
- **On connect** (`FUN_0052b720`) sends `[AF 01]` with `FUN_0052b330(0, client, buf, 2)`. Mode 0
  with an 0xAF id is sent **raw**: 2 bytes, no header, no compression. Verified against a model
  (2026-12-29): `tools/emu/net_server_on_connect.py` pins the send's four arguments.
- **On disconnect** (`FUN_0052b750`) injects a 1-byte C->S packet `[70]` for that client
  through the local path. `FUN_0053f100` handles 0x70 by setting the flag at client +0x504 (`FUN_005377a0`).
  The injection is verified against a model (2026-12-29): `tools/emu/net_server_on_disconnect.py`
  pins the handle read from `DAT_00882d08`, the length and the client handed to `FUN_006bf370`.
- **Frame parser** (`FUN_0052b100`) sizes each packet with `FUN_0052bc20` (the table at `DAT_00730dc0`). The special cases:
  - 0xff is 16 bytes;
  - 0x14 and 0x15 are sized by their strings;
  - 0x66 is u16+3;
  - 0x6c is b[1]+7.

  An id over 0x70 other than 0xff, or a size over 0x204, is refused. The packet class sets which queue it goes to:
  - id < 0x67 is class 1 (game);
  - 0x67..0x70 is class 0 (system);
  - anything else is class 2 (the Battle.net game-server link, only with the GS interface).
- **Pump** (`FUN_0052cfe0`) routes each class:
  - class 0 → `FUN_0053f100`;
  - class 1 → `FUN_0053f3d0`, which sets client +0x3d8 = now and then calls `FUN_0054d750`;
  - class 2 → `FUN_0052cc20`.
- **Send** (`FUN_0052b330(mode, client, buf, len)`):
  - len > 0x204 is fatal;
  - mode 2 and local delivery go through `FUN_0052aeb0`;
  - otherwise it calls `FUN_0040b130` (statistics only);
  - unless mode is 2 or the packet is `[AF ..]` in mode 0, it compresses with `FUN_0040b1b0(local+2, 0x408, buf, len)`;
  - the header is 1 byte (`c+1`) if `c+1 < 0xF0`, else 2 bytes `[0xF0 | n>>8, n & 0xFF]` with `n = c+2`.
  It is sent with `FUN_006c03a0`. Mode 0 means a system packet sent now, and mode 1 a game packet.
- **Game packets are bundled.** `FUN_0053b280` appends each packet to the client's
  current node (`FUN_005392d0`) while the total stays ≤ 0x200 bytes. Otherwise it starts a new
  0x208-byte node (`FUN_00539240`). The flush (`FUN_0052e320`) sends **one compressed frame per
  node**, so one frame usually holds several S->C packets. In an open game (game +0x6a
  = 1 or 2) the flush sends at most 3 nodes per client per pass. It runs every 40 ms or more (`FUN_0052fd90`).
  Three send failures in a row drop the client (`FUN_0052caf0`).
- **QServer forwarders.** Each passes the server `DAT_00882d08` and its own arguments on (qserver.md):

  | Function | Calls | Reached from |
  |---|---|---|
  | `FUN_0052b1f0` (x) | `qs_wait_event` | none |
  | `FUN_0052b210` (a, b) | `FUN_006be390`: returns the dword at server +0xba8 + a × 4 and stores b there when b ≠ 0 | none |
  | `FUN_0052b230` (a, b) | `qs_exempt_add` (ECX the server, EDX b, a on the stack) | none |
  | `FUN_0052b2a0` | `qs_shutdown(server, [B0], 1)`, then `DAT_00882d08` = 0 | `0x44bdc2` |
  | `FUN_0052b2d0`, `FUN_0052b2f0`, `FUN_0052b310` (a, b) | `qs_queue_pop` for class 1, 0 and 2 | the pump `FUN_0052cfe0` (`0x52d02c`, `0x52cfff`, `0x52d05c`) |
  | `FUN_0052b490` (a, b, c) | `qs_client_ip_text` | `FUN_0052cc20` (three calls) |
  | `FUN_0052b4b0`, `FUN_0052b4d0` (a) | `qs_client_ip`, `qs_client_socket` | none |
  | `FUN_0052b510`, `FUN_0052b530`, `FUN_0052b550` (a, b, c) | `qs_hack_list_ip`, `qs_hack_unlist_ip`, `qs_disconnect_ip` | none |
  | `FUN_0052b5a0` (x) | `qs_set_hack_callback`, only with a server | none |
  | `FUN_0052b5e0` (client, v) | `qs_client_set_value`; for client 0 it keeps v at `DAT_00882d0c` instead | `0x52fad1`, `0x530dac` |
  | `FUN_0052b610` (client) | `qs_client_value`; for client 0, `DAT_00882d0c` | six handlers (`0x52fee5` .. `0x5303e8`) |
  | `FUN_0052b640` (ECX data, DX length, client) | `qs_inject`; a length above 0x204 is the internal error (line 0x209) | none |
  | `FUN_0052b6d0`, `FUN_0052b700` (x) | `qs_wait`, `qs_stub_6bf600` | none |

  "None" is no call, jump or pointer (byte scan).

### The GS interface is never set

The game-server interface `DAT_00883d50` (with its flag `DAT_00883d54`) that combat.md, party.md and this page
test is stored only by `FUN_0052c0e0` (x; `ret 4`: the pointer = x and the flag 1, or both 0 for a null x;
`0x52c0ec`, `0x52c0ff`, `0x52c0f1`, `0x52c105`), and nothing calls, jumps to or points at `FUN_0052c0e0`. A scan of
every store encoding (`A3`, `89 /r`, `C7 05`, `87 /r`) to the four bytes finds only those, nothing takes its
address, and it is zero in the image (`.data` past its raw end). So in game.exe it stays 0: every "with a GS
interface" branch is dead. The TCP host itself runs, always on the path without one: stage 1 of the
join, the `[02]` send and no idle timeout (below). `FUN_0052c3e0` (x; `ret 4`) is the same for
`DAT_00883d3c` (= x) and `DAT_00883d40` (= 0), also with no caller; nothing reads those two (the immediate
0x883d3c at `0x52c025` and `0x52db75` is the end of a 16-byte-record array in two loops).

The client module's start `FUN_0044b400` (ECX kept at `DAT_007a0318`; returns `0x70ee0c`) calls `FUN_0052bda0`
after the call at `0x44b403`, and its stop at `0x44b420` (no entry in `game-functions.tsv`) calls `FUN_0052bdb0`
before its tail jump: both are a bare `ret`.

## Client record accessors

These small GAME functions define the corresponding parts of a server client
record. The direct field accessors assert on a null client; the two flag-mask
operations at `+0xa` and the room-membership test do not.

| Function | Field and operation | Caller evidence |
|---|---|---|
| `FUN_005382b0` | byte `+0x1ac`: the client's current act | `FUN_005394a0` and `FUN_0053abe0` use it to index the game's per-act pointers at `game + 0xbc + act * 4` |
| `FUN_00538590` | u32 `+0`: the client id | `FUN_0052caf0` reads it for the disconnect path |
| `FUN_005385f0` | byte `+8`: the player class | `FUN_00532590` passes it as the class to `FUN_00555230`; `FUN_00538620` is its setter |
| `FUN_00538650` | u16 `+0xa`: set mask `DX` when its stack argument is nonzero, else clear that mask | `FUN_00580ec0` (`00580f7c`) and `FUN_0057fca0` (`0057fd3f`) set 8, the save's died bit (status `+0x24`), with EDX = 8 |
| `FUN_00538670` | return `u16 +0xa & DX` | `FUN_0052d350` pushes mask 4 at 0x52d396, so its client-timeout check reads bit 2 (host-idle-timeout.md); other callers supply their own masks |
| `FUN_00538700` | u32 `+0x484`: store the restored unit id in `EDX` | `FUN_0056ae50` stores the unit made from the save's `0x666b` subsection, or `-1` for a null unit; `FUN_005394a0` later resolves values other than 0 and `-1` |
| `FUN_00538760` | u32 `+0x488`: store `EDX` | `FUN_0056a090` copies save header `+0x2c` here at `0056a1ca..0056a1cf`; `FUN_00538790` reads it back for the save written by `FUN_00568f20`. What those four save bytes mean is not traced |
| `FUN_005387c0` | u32 `+0x1a8`: the client's **game pointer** (corrected: it is not a unit id) | `FUN_00539a30` stores its ECX there; `FUN_00538ce0` and `FUN_00538f10` read `[+0x1a8] + 0x1c` as the pool id; `0053c54b..0053c554` passes the result as ECX (the game) to `FUN_00552f60`, the unit lookup by type and id |
| `FUN_005387f0` | test whether client `EDX` is in the room of unit `ECX` | `FUN_00620bb0` gets the unit's room1; the function scans its `+0x48` array of client pointers, count `+0x78`. Player and monster packet paths use a room-specific position only when this succeeds |
| `FUN_00538830` | return `client + 0xd`, the character-name buffer | `FUN_0056a090` compares it with save header `+0x14`; packet builders also read the name through it |
| `FUN_00538860` | set or clear client `+0x3d4` bit 2 from `EDX` | The first enable also calls `FUN_0053fc70(game at +0x1a8, client)`. No call, jump or pointer references this function; see stubs.md |
| `FUN_005388c0` | return client `+0x3d4` bit 2 as 0 or 1 | `FUN_0053fc20` tests it before calling `FUN_0053fb90` |
| `FUN_00538e00` | u32 `+0x17c`: the uploaded character-save buffer | `FUN_00534520` passes it with the size below to `FUN_00534330`; `FUN_00531eb0` compares it with the returning save |
| `FUN_00538e30` | u32 `+0x180`: the uploaded save's byte count | The same two callers use it as the buffer size; a zero size makes `FUN_00534520` return `0xe` |

d2d keeps a joined client in `Host::Client` (`components/net/lan.hpp`) and
the player's act, class and name in the World, so the accessors above (but
`FUN_00538650` / `FUN_00538670`, which d2d ports, and the orphan
`FUN_00538860`), the
setters `FUN_005382e0` (act), `FUN_00538620` (class), `FUN_00538630` (the
`+0xa` word), the `+0x488` getter `FUN_00538790`, the packet bundle's
`FUN_00539240` / `FUN_005392d0` and the lookups `FUN_00538930`,
`FUN_00538b70`, `FUN_00538c60` below are listed in replaced.tsv. Not
`FUN_005387f0` (who sees a room) or the save hand-off's `FUN_00538f80` /
`FUN_00538fc0`, which decide what a client is sent.

### Client lookup tables

Four helpers wrap the client tables in critical sections. The id table has
256 buckets at `0x8842a8`, selected by `id & 0xff`, with the next pointer at
client `+0x4ac`; it is guarded by `0x8846a8` and enabled by `0x8846d8`.

- `FUN_00537760(id)` (ECX) enters `0x8846a8` and walks the id's bucket;
  a record whose `+0` is the id comes back **with the section still held**,
  and none leaves it and returns 0. It does not test `0x8846d8`. Its only
  caller, C->S 0x70 in `FUN_0053f100` (`0x53f36b`), sets the record's
  `+0x504` to 1 and leaves the section through `FUN_005377a0`.
- `FUN_00538930(id, state)` returns whether the id's record has that state.
  `FUN_0052c550` uses state 1 and `FUN_0052c8e0` state 4. A disabled table
  returns false.
- `FUN_00538b70(id, destination)` returns 0 when found and 1 when absent or
  disabled. A non-null destination receives the 16-byte name at client `+0xd`.

The separate name table has 256 buckets at `0x883ea8`, selected by the low
byte of `FUN_004112c0`'s case-insensitive name hash, with links at `+0x4b0`;
its critical section is `0x8846c0`. Comparisons are `FUN_00413590`, a
case-insensitive 16-byte `strnicmp`.

- `FUN_00538bf0(name)` returns the matching client id, or 0 when absent.
- `FUN_00538c60(name, destination)` returns 0 when found and 1 when absent.
  A non-null destination receives the record's canonical 16-byte name.

### More client record accessors and list helpers

Read from the disassembly of each function (ECX is the client unless noted).
Rows run in address order. "Fatal" is the assert report `0x408a60` followed by
exit, with the `Clients.cpp` line shown; the other functions do not check for
a null client. Field meanings are given only where a caller read shows them.

| Function | Field and operation | Caller evidence |
|---|---|---|
| `FUN_00537ac0` | ECX game: walk the game's client list (head `+0x88`, next `+0x4a8`, next read before the free) and release each 0x518-byte record to the game pool (`[game + 0x1c]`, line 0x617) | `FUN_0052c7f0`. It does not touch the id table (`0x8842a8`), the name table (`0x883ea8`), `+0x88` or `+0x8c`, and does not free a record's `+0x17c` buffer |
| `FUN_005381c0` | ECX game, EDX id: 1 when a record on the game list (`+0x88`, next `+0x4a8`) has `+0` equal to the id, else 0. No lock, no null check | seven callers in the join and game-flow code: `FUN_0052c570`, `FUN_0052fee0`, `FUN_005300f0`, `FUN_00530190`, `FUN_00530270`, `FUN_00530300`, `FUN_005303d0` |
| `FUN_00538260` | EDX unit or null. Null clears `+0x3d4` mask 2. Otherwise `+0x198` := unit `+0` (its type), `+0x19c` := unit `+0xc` (its id), and mask 2 is set. Fatal line 0x7ce on a null client | `FUN_0057f330` (the player-death mode change) calls it with EDX = 0 at `0057f35b..0057f35f`; no static caller passes a unit |
| `FUN_00538320` | `+0x178` := 1 (the save tag that `FUN_00538ce0` also stores). Fatal line 0x7f5 | `FUN_0052fa50` after the join callback of the GS interface (`DAT_00883d50 + 8`) |
| `FUN_00538350` | return `+0x18c`, the value `FUN_00538ce0` stores from `FUN_00531e30` when the count reaches the total. Fatal line 0x7ff | `FUN_00531eb0` |
| `FUN_00538380` | EDX: `+0x18c` := EDX. Fatal line 0x80a | `FUN_00531eb0` |
| `FUN_005385c0` | returns `0xffffffff` (`or eax, -1; ret`) | `FUN_00568f20` stores it in the save header at `+0x34`; see stubs.md |
| `FUN_005385d0` | `ret 4`, no work | `FUN_00569f80` calls it with 1; see stubs.md |
| `FUN_00538640` | return the word `+0xa` whole (the mask the getter at `FUN_00538670` tests). No null check | `FUN_00568f20` stores it in the save header image at `+0x24` (the status byte) and ORs 0x20 when the dword `+0x70` of its first argument is nonzero; `FUN_0052c900` and `FUN_0052ca10` |
| `FUN_00538e60` | ECX client, EDX data, stack size (`ret 4`): when `+0x180` equals the size and `+0x17c` is nonnull it reuses the buffer; otherwise it frees `+0x17c` if nonnull (pool `[[+0x1a8] + 0x1c]`, line 0xb6e), allocates `size` bytes (line 0xb70) and stores the block at `+0x17c` and the size at `+0x180`. It then copies `size` bytes of EDX into the buffer. Fatal line 0xb69 on a null client; the size is not checked | `FUN_00531eb0` |
| `FUN_00539000` | `+0x3d4` \|= 0x20. Fatal line 0xbaf | `FUN_00530bf0` (host game creation) calls it for the host's own client, after `FUN_00539a30`, when `game + 0x6a` is 1 |
| `FUN_00539030` | return `+0x3d4` bit 5 (mask 0x20) as 0 or 1. Fatal line 0xbba | `LAB_0052cbb0` (stores the client in `*EDX` when it is set) and `FUN_005303d0` |
| `FUN_00539070` | ECX game: return `+0x88`, the head of the client list | `FUN_005303d0`, `FUN_0053eff0`, `FUN_00543a30`, `FUN_00588e10` |
| `FUN_00539080` | return `+0x4a8`, the next client on the game list | `FUN_0053eff0` |
| `FUN_005390a0` | EDX slot, stack word, byte, dword (`ret 0xc`): when the client is nonnull, slot `+0x3dc + slot * 8` word := the word, `+0x3de` byte := the byte, `+0x3e0` dword := the dword. A null client does nothing; the slot index is not checked | `FUN_00532690` (join), `FUN_00533f70`, `FUN_005356b0`, `FUN_0056a090`, `FUN_0056af80`. `FUN_00539a30` creates the 16 slots as word 0xffff, byte 0, dword 0xffffffff, and the getter is `FUN_005390d0` |
| `FUN_00539110` | return the word `+0x45e` | `FUN_0053c940` puts it in the S->C 0x5b packet at `+0x20`, the word net-packets.md leaves open |
| `FUN_00539120` | EDX word: `+0x45e` := the word | `FUN_00532690` |
| `FUN_00539130` | EDX pointer: `*EDX` := the dword `+0x460` | `FUN_0053c940` stores it at S->C 0x5b `+0x22`, and the packet code then measures a NUL-terminated string from there, so the dword is read as text |
| `FUN_00539140` | EDX pointer: `+0x460` := `*EDX` | `FUN_00532690` |
| `FUN_00539150` | EDX destination: copy the NUL-terminated string at `+0x464` to it, unbounded | `FUN_0053c940` appends it after the first string in S->C 0x5b |
| `FUN_00539170` | EDX source: copy a NUL-terminated string to `+0x464`, unbounded | `FUN_00532690` |
| `FUN_00539190` | EDX, stack, stack: the bytes `+0x480`, `+0x481`, `+0x482` go to the three byte pointers (`ret 8`) | `FUN_00568f20` (save writer), `FUN_0052c900`, `FUN_0052ca10` |
| `FUN_005391c0` | EDX, stack, stack: `+0x480` := DL, `+0x481` := the first stack byte, `+0x482` := the second (`ret 8`) | `FUN_00532690`, `FUN_0056a090` |
| `FUN_005391e0` | EDX: `+0x508` := EDX. A negative value is fatal (line 0xc5e); the null client is not checked | `FUN_005359f0` and `FUN_0057f700` (the death path: it reads it with `FUN_00539210`, scales it by 0x4b / 100, then calls this setter) |
| `FUN_00539210` | return `+0x508`, no check | `FUN_0057f700` |
| `FUN_00539230` | DL: byte `+0x45c` := DL, no check | `FUN_00532690`, `FUN_005616a0`, `FUN_0056a090`; the getter is `FUN_00539220` |
| `FUN_00539270` | EDX queue node: node `+0x204` := 0; with `+0x1b8` zero it becomes the head and `+0x1bc` is left alone, otherwise `+0x1bc` and `+0x1b8` both become the node | `FUN_0052e320` |
| `FUN_005392a0` | pop the head of the packet queue: when `+0x1bc` equals `+0x1b8` both are cleared; then, when the old head was nonnull, `+0x1b8` := old head `+0x204` | `FUN_0052e320` |
| `FUN_005392e0` | return `+0x1b8`, the head of the packet queue, no check | `FUN_0052d980`, `FUN_0052da00`, `FUN_0053e130` |
| `FUN_005392f0` | EDX destination: `FUN_004135d0(EDX, client + 0x1d, 0x32)`, the string `FUN_00539a30` stored there from its fifth argument | `FUN_0052caf0`, `FUN_0052d440`, `FUN_005303d0`, `FUN_00532400` |
| `FUN_00539300` | EDX pointer: `*EDX` := the dword `+0x60` (the `+0x60` argument of `FUN_00539a30`) | `FUN_00532400` |
| `FUN_00539310` | EDX pointer: `*EDX` := the dword `+0x68` | `FUN_00532400` |
| `FUN_00539320` | EDX: `+0x68` := EDX | `FUN_00531eb0` |
| `FUN_00539330` | return `client + 0x48c`, a block that holds the life last sent (a word at `+4` of it). Fatal line 0xd10 on a null client | `FUN_00548760` compares that word with the unit's life in whole points (char-panel.md) |
| `FUN_0053ab80` | ECX a room (fatal line 0x14e when null), EDX the client: for each room near it (`d2d_act5_rooms_near`), `FUN_0061a700(room, client)` takes the client out of that room's sorted set (`+0x48`, count `+0x78`; drlg.md "Node list, unit lists, teardown") | `FUN_00539da0`, the client's removal, at `0x53a1c9` when the client's room `+0x1b4` is set |
| `FUN_0053afb0` | ECX game, DL act: when `game + 0xbc + act * 4` is 0, `FUN_0053ac70` builds the act (act1-end.md) | `FUN_0052c210`, the join's state 2, with the client's act byte `+0x1ac`, before `FUN_0053abe0` and the state store |
| `FUN_0053efc0` | ECX text, EDX n: 1 when one of its first n bytes is NUL, else 0 (and 0 for n ≤ 0). No null check | stage 2's name (`FUN_0052c690`, `0x52c6d5`, n 0x10) and the create-game record's two strings (`FUN_0052c330`, `0x52c383` and `0x52c399`, n 0x10): the "terminated" tests of stage 2 and of the game creation below |
| `FUN_0053fb00` | EAX a player: its player data's (`FUN_006221a0`) `+0x34` record (fatal line 0xdb when null), whose `+4` it returns | `FUN_0053fc20`: a nonzero answer runs `FUN_0053fb30`, which sends the same record's word `+0` (S->C 0x65) |

`FUN_00539270` as read does not set the tail when the queue is empty, unlike
`FUN_00539240`; its only caller `FUN_0052e320` was not read for how the list
is used, so whether that matters is not traced.

### The nearby-player list (S->C 0x16)

`FUN_0052da00` is the sender. With the client's queue head nonnull
(`FUN_005392e0`), its player unit (`FUN_00537860`) a unit of type 0 and
`+0x1b0` at least 10 (the count `FUN_005380d0` adds one to), it computes
`limit = (0x1f3 - used) / 9`, where `used` is the first dword of the queue
head node. A limit under 1 sends nothing; 0x38 or more is fatal (line 0xf23;
a nonzero unit type is line 0xf19). Otherwise `FUN_00537fd0(client, limit)` fills the
client's `+0x1cc` buffer and `+0x3bc` count, and `FUN_0053e130` appends the packet:
id 0x16, a u16 length of `count * 9 + 0xd`, the count byte, then the entries.
net-packets.md lists the packet.

- `FUN_00537fd0` (ECX client, EDX limit): fatal line 0x70b when `+0x1b4` (the
  area) is null; the area's room array pointer (`+0`) and count (`+0x24`) come
  from `FUN_00619790`, and a null array is fatal line 0x70d. A null player unit
  (`FUN_00537860(client, 0)`) returns. It reads the player's x and y (`FUN_0045adf0`,
  `FUN_0045ae20`), zeroes `+0x3bc`, a distance cell and the table's `+4` and `+8`
  words, and for each room in the array walks the room's unit chain (head `+0x74`,
  next `+0xe8`) through `FUN_00537d10`. It ends with `FUN_00537ee0`.
- `FUN_00537d10` (EAX player x, ESI the table, stack unit, player y, pointer to the
  maximum distance, client, limit; `ret 0x14`) keeps the nearest units in a table of
  12-byte entries `{unit, distance, next index}`. Slot 0 holds the first (nearest)
  entry and its `+8` is the index of the next one, 0 ending the chain. It returns for a
  null unit or a unit type other than 0. The distance is `|x - ux| + |y - uy|` using the
  unit's path x and y (`FUN_006488c0`, `FUN_00648900`; 0 for a null path). With the
  count (`client + 0x3bc`) below the limit the unit is added in sorted position, the
  count goes up and a displaced slot 0 moves to the new slot. At the limit, a unit
  at or past the current maximum distance is skipped; a nearer one replaces the last
  chain entry and the maximum is set to the new last distance. The maximum is also
  raised to the unit's distance when that is larger.
- `FUN_00537ee0` (ESI client, stack the table; `ret 4`) writes the chain to the
  client's `+0x1cc` buffer as 9-byte entries: type byte (6 for a null unit),
  id dword (unit `+0xc`, -1 for null), x word and y word, and counts them at
  `+0x3bc`. The loop tests the next entry's link before using that entry
  (`00537fb1..00537fc3`), so the last entry of a chain of two or more is not
  written: a chain of n entries yields n - 1, a chain of one yields one. Nothing in the
  function says this is deliberate. bugs.md #111. `FUN_00537fd0` stores 0 at the table's `+4` and
  `+8` and nothing at `+0`; with no unit added, the first entry written comes from
  that unwritten slot 0.

By default no host sends it: the flush `FUN_0052e320` calls `FUN_0052da00` only with `DAT_00883d4c` set
(0x52e365), and only `FUN_00530690` writes that, from the registry value `Diablo II` / `PlayerPos`.

The client's handler (0x45d2e0; a count of 0 is fatal, line 0x855) looks each entry's unit up
(`FUN_00463990`) and corrects it with `FUN_004804e0(unit, x, y, 0, 0, 0)`: nothing for a zero x
or y or a dying or dead unit (`FUN_00464820`); another player is moved when more than 15 subtiles off
on either axis, or nearer but walled off from the spot, and a walk goes on from there
(`FUN_00463180`). With two players near, #111 leaves only the client's own in the list, so the
others are corrected from three players on. d2d: `near_positions` and `drifted`
(components/net/d2gs/near_positions.hpp), `NetGame::handle` case 0x16; the walled-off case isn't done (a
`ponytail:` note). `tools/emu/near_player_packet.py` (--mutation-check, 2026-12-30) builds packets with
the host's code and gives them to the client's; tests/test_near_positions.cpp reads the same ones.

### Adding and removing a unit for a client

- `FUN_00538410` (ECX client, EDX unit): returns quietly when the unit is the
  client's own player (`FUN_00537860(client, 0)`) or when `FUN_005545c0(game at +0x1a8,
  unit)` returns 0. That call takes the room from the unit's path and returns it when
  it is in the act's room list at `game + 0xbc + act * 4`, else releases it and
  returns 0 (read from the decompile). Otherwise it looks the room up in the client area's room array
  (`+0x1b4`, null is fatal line 0x83b; a null array entry is line 0x840); when the room is not in
  the array it calls `FUN_00571f90(game, unit, client)`, which switches on the unit type
  to build the add packets. `FUN_005531e0` calls it for a unit that passes
  `FUN_00620f50` and lacks flag `0x10` of `+0xc4`.
- `FUN_005384e0` (ECX client, EDX unit): fatal line 0x853 on a null client. It takes the unit's room
  (`FUN_00620bb0`) and searches the same array (`+0x1b4` null is line 0x859,
  a null entry line 0x85e). When the room is not found it calls `FUN_00571600(unit, client)`,
  which passes the unit's type byte and id (`+0xc`) to `FUN_0053bda0`. No static call, jump or pointer
  reaches it.

### A ring of five stamps on the player record

Two functions keep a ring of five stamps for a player unit, both used by `FUN_0054cc40`
(the server's resync of a player, net-packets.md). Both take ECX game and EDX the unit, and
are fatal (lines 0xd1b, 0xd2d) for a null unit or a unit type other than 0. The slots are an array of five dwords at
`+0x3c0` of the record `FUN_005531c0(unit)` returns (fatal lines 0xd1e, 0xd30 when
null). A slot is in use when it is nonzero and `game + 0xa8 - slot` is at most 0x8ca.

- `FUN_00539360` stores `game + 0xa8` in the first slot that is not in use, and does
  nothing when the five slots are in use.
- `FUN_005393f0` returns 1 when the five slots are in use, else 0.

`FUN_0054cc40` calls the first and then the second. When the second returns nonzero and
`game + 0x6a` is 0, the decompile picks a value with a seeded draw over the table at
`DAT_006e1064` instead of the default 0x7d, and adds it to `game + 0xa8`. What that value
is used for beyond the time handed to `FUN_006251f0` is not traced.

### The 0x25-byte record `FUN_00539be0` fills

ECX client, EDX a 0x25-byte buffer. `FUN_00539da0` (its only caller) passes the buffer at
`record + 0x6c` of the client it finds by id (`FUN_00537810`, a lookup on the game list). The
function writes, in this order:

| Offset | Content |
|---|---|
| `+0`, `+1` | the two bytes `FUN_006bbf40` makes of 0xe: `0x8e`, `0x80` (`v \| 0x80`, `(v >> 7) \| 0x80`) |
| `+2..+0xc` | 11 bytes from the first `FUN_0063e510(player, ...)` result, a 16-byte array that starts at 0xff |
| `+0xd` | the player unit's `+4` plus 1 when it is below 7, else 1 |
| `+0xe..+0x18` | 11 bytes from the second `FUN_0063e510` result, zero bytes replaced with 0xff |
| `+0x19` | unit stat 0xc (`FUN_00625480(unit, 0xc, 0)`) when it is 1..99, else 1 |
| `+0x1a`, `+0x1b` | `FUN_006bbf40` of the client's `+0xa` word, with mask 8 set when unit `+0x10` is 0x11 or 0 and mask 4 is set, else mask 8 cleared |
| `+0x1c`, `+0x1d` | `FUN_006bbf40` of the word `+0x45e` |
| `+0x1e..+0x20` | the bytes `+0x480..+0x482`, each 0 replaced with 0xff |
| `+0x21..+0x24` | the dword `+0x460` |

A null player unit (`FUN_00537860`) leaves only the first two bytes. After the
fill, the first byte is set to 0 (an empty string) when the level was 0 or over 99, the
class was 7 or more, the adjusted flag word has a bit of mask 0x13 set, or the string length of
the buffer (`FUN_00413750`) is not 0x21. What the consumer of the summary does is not traced.

### More Game.cpp functions

Read from each function's disassembly, with the callers from
`game-calls.tsv`. The first row is run in `tools/emu` (`threshold_count.py`,
measured 2026-12-16); the rest are not. Rows run in address order.

| Function | Operation | Callers |
|---|---|---|
| `FUN_0044cca0` | `threshold_count`: ECX n, stack m (`ret 4`): returns the count of the tests (m < 7), (n > 1), (n > 9), (n > 0x13), (n > 0x1d), signed compares, as a byte. Verified by `tools/emu/threshold_count.py` (measured 2026-12-16) | `FUN_0044efa0` (the main loop, `0x44f1c5`, with a scaled counter as n and `DAT_007a04a8` as m) |
| `FUN_0044cd70` | `ping_throttle`: no args: `now` = `GetTickCount` (import at `0x6cc260`). When `DAT_007a049c` is below `now`: calls `FUN_00477dd0` (a C->S sender, its packet not traced here), `DAT_007a04a0` := now, `DAT_007a049c` := now + 5000. The bit test of `[[0x7a0438] + 0x1ef]` sets flags and nothing branches on it. Verified by `tools/emu/ping_throttle.py` (measured 2026-12-16) | `FUN_004565e0` (`0x456600`) |
| `FUN_0044ce90` | no args: `DAT_007a0664` := 1 when, first pass, `FUN_00469d90` (ECX 0x24, EDX 1) is nonzero and the key from `FUN_00469aa0` (ECX 0x24, EDX 1; 0xffff means none) is down in `GetAsyncKeyState` (the import at `0x6cc460`; the high bit of the 16-bit result). Otherwise the same pass with EDX 0; otherwise `DAT_007a0664` := 0. The two callees are not read beyond these arguments | `FUN_0044efa0` |
| `FUN_0044d080` | no args: when `DAT_0070ef18` is 5, `FUN_0044b440` with ECX 2. Returns `DAT_0070ef18` | `FUN_0044b8a0` (call); `0070ee60` is a data reference |
| `FUN_0044d390` | ECX: a text pointer, EDX: a centre x. Named `text_center_x`. Zeroes a 0xc8-byte buffer; `FUN_00524a30(ECX)` gives the value that `FUN_005267e0(buffer, EDX)` takes; `FUN_00501820(buffer)` gives a width W. Returns EDX minus W/2 with the sign added before the shift, so W/2 rounds toward zero. The three callees are not read beyond these arguments. **Verified**: `tools/emu/text_center_x.py --mutation-check` | `FUN_0044d3e0`, `FUN_0044e770` |
| `FUN_0044d510` | `DAT_007a062c` := 1 | `FUN_00482ef0` |
| `FUN_0044d530` | ECX: `DAT_007a0628` := ECX | `FUN_00482ef0`, `FUN_004a2cb0` |
| `FUN_0044d540` | returns `DAT_007a05f4` | `FUN_00477f70` |
| `FUN_0044db60` | `lvltypes_names_by_act`: stack a0, whose **low byte** is bumped in place first (`ADD byte ptr [EBP + 0x8],0x1`) and only then read into EBX; `ret 4`. For i = 0 to 0x23: when `FUN_0061eae0(i, word)` is nonzero, for j = 0 to 0x1f: `FUN_0061eb40(i, j, buf)` fills the 0x3c-byte buffer at `[EBP - 0x3c]`, and when the byte it left there is neither '0' nor NUL, `FUN_00600790(&a0, buf)`. Then the same call with the two fixed strings `data\global\tiles\act1\acts\wrap.dt1` (0x6d5d94) and `data\global\tiles\act1\outdoors\blank.dt1` (0x6d5d68), in that order (`DumpBytes 0x6d5d60..0x6d5de0`). Every one of the three takes its words on the stack and pops them itself (`ret 8`, `ret 0xc`, `ret 8`); EBX, ESI and EDI come back from their pops as they were given | `FUN_0044e100` (`0x44e10b`, pushing ECX). **Verified**: `tools/emu/lvltypes_names_by_act.py --mutation-check` (below) |
| `FUN_0044dce0` | no args: for the three pairs (index 1, table `0x70f2c4`), (2, `0x70f348`), (2, `0x70f360`): `FUN_004f59a0(index)` gives ECX, then `FUN_00451e10(ECX, EDX = table)`. The callees are not traced | `FUN_0044f360`, `FUN_004a5200` |
| `FUN_0044dd20` | as `FUN_0044dce0` with `FUN_00451db0` for the call | `FUN_004a5200`, `FUN_004a5de0` |
| `FUN_0044c930` | ECX n: `DAT_007a0480` := n, `DAT_007a0484` := the n-th entry of the table at `0x70ef0c` (0 `0x44c990`, 1 `0x45fde0`, 2 `0x460190`): the step the client's frame calls to draw (menu.md "The pause") | the calls at `0x460550` and `0x460587` (ECX 1), `0x4605f0`, `0x460627`, `0x4606de` (ECX esi + 1) and `0x460720`, in code after `FUN_00460480` that Ghidra has no function for |
| `FUN_0044d0a0` | (message; `ret 4`): `DAT_007a060d` + 1, the index of the beta screen `FUN_0044d100` shows (frontier-ring.md); message +0x18 := 1, +0x1c := 0; `FUN_00420290(message)`. So a click moves on to the next screen. Verified against a model (2026-12-29): `tools/emu/beta_screen_click_next.py` pins the bump, the two message words and the notify's argument | none: the input table at `0x70f3c0` ({kind, message, handler}, 12 bytes each) gives it kind 0 messages 0x201 and 0x204 (left and right button down); `FUN_0044f360` registers the table (`0x44f612`) with the step `0x44d100` |
| `FUN_0044d0d0` | (message; `ret 4`): as `FUN_0044d0a0`, but adds 1 only when bit 30 of message +0xc (the key's repeat bit) is clear, then message +0x18 := 1, +0x1c := 0 and `FUN_00420290`. **Verified**: `tools/emu/beta_screens_next_on_key.py --mutation-check` | none: the same table, message 0x100 (key down) |
| `FUN_0044d320` | EAX left, EBX bottom, stack width, height (`ret 8`): 1 when the mouse (`FUN_00468730`, `FUN_00468740`) is in left..left + width, bottom − height..bottom, inclusive. The same code as store.md's coin box test `FUN_00486820` | orphan (stubs.md) |
| `FUN_0044d360` | (message; `ret 4`): when bit 30 of message +0xc is clear, `DAT_007a0608` := 1, the flag the OK button's release (`FUN_0044e4f0`, `0x44e543`) sets and `FUN_0044e770` tests at `0x44ebf5` to end the classic endgame screen (quests-act4.md); then message +0x18 := 1, +0x1c := 0 and `FUN_00420290`. So any key down that isn't a repeat ends the screen. d2d's `Screen::Endgame` (apps/d2d/main.cpp) ends only on OK | none: the endgame screen's input table at `0x70f418` gives it message 0x100; `FUN_0044f360` registers that table (`0x44f662`) with the step `0x44e770` when `DAT_007a0604` is set |
| `FUN_0044daf0` | returns `DAT_007a04b0`, which `0x44cd24` (in `FUN_0044cce0`) sets to `DAT_007a04b4` / 3 and `FUN_0044efa0` clears (`0x44f10a`) | `FUN_00477980` (`0x4779f5`), after its frames-per-second count, when `DAT_007bb3a4` is set |
| `FUN_0044dd90`, `FUN_0044de60` | the same code as storm-file.md's `FUN_00416770` (a link from a link offset) | orphan (stubs.md) |
| `FUN_0044de10` | the same code as celcmp.md's `FUN_00601cc0`: ECX array, stack index, data (`+8`) + index × 12 | orphan (stubs.md) |
| `FUN_0044df30` | the same code as celcmp.md's `FUN_00601e20`: the array's growth step | `FUN_00450040` (`0x450061`), `FUN_00450110` (`0x450131`) |
| `FUN_0044df70` | the same code as celcmp.md's `FUN_00601e60`: n rounded up to a multiple of m | orphan (stubs.md) |
| `FUN_0044df90` | the same code as celcmp.md's `FUN_00601e80`: a list set up with a link offset and an empty head | orphan (stubs.md) |
| `FUN_0044dfb0` | ECX: the pair `FUN_0044dff0` takes. The milliseconds left (`base + length − GetTickCount`); 0 when the time has run out, and then both dwords are cleared | orphan (stubs.md) |
| `FUN_0044dff0` | ECX: a pair of dwords `{+0 base, +4 length}`. Returns 1 when the length is 0 (without clearing the pair) or when a nonzero-length deadline has expired (`base + length` at or below `GetTickCount`, unsigned; then both dwords are cleared). Otherwise returns 0 | `FUN_00455510` |
| `FUN_0044e040` | ECX: the same pair. Returns 0 when the length is 0 or the time has run out (then cleared); otherwise 1 | `FUN_0044e380`, `FUN_0044f360` |
| `FUN_004512c0` | (code, buffer, size): the language DLL's error text. Fatal (line 0x81) while `DAT_007a070c` is 0; then the Storm `FormatMessage` wrapper `FUN_0041c430`; when that gives no text, copies "Stupid Lng.cpp error." into the buffer and returns 0, else 1 | none: `lng_dll_load` (`FUN_00451330`, game-frontier.md) hands it to `FUN_005177b2` in ECX (`0x4513e9`); that registration is not traced |
| `FUN_00451920` | no args: saves the recording (`FUN_00451620`, game-frontier.md), then jumps to `DAT_007a2764` when it is set | none: `record_start` (`FUN_00451940`, `0x451940`) installs it through `FUN_005173d3`, which swaps the hook at `DAT_00881834` (read at `0x517436`, not traced) and returns the old one into `DAT_007a2764`, so the old hook still runs after it |
| `FUN_00451e70` | ECX window: fatal (line 0x178) when null; registers the four message handler rows at `0x70f7e4` on it (`FUN_00451db0`, count 4), pushes a handler level (`FUN_00420360`), returns 1 | orphan (stubs.md) |
| `FUN_0052da90` | ECX: a record. Null: fatal line 0x1063. When `+0x18` (a `CRITICAL_SECTION` pointer) is null: fatal line 0x1064. Else `LeaveCriticalSection(+0x18)` | `FUN_0052fa50`, `FUN_0052fd90`, `FUN_0052fee0`, `FUN_005300f0`, `FUN_00530190`, `FUN_00530270`, `FUN_00530300`, `FUN_005303d0`, `FUN_005306e0`, `FUN_005389a0`, `FUN_0053eff0`, `FUN_0053f3d0`, `FUN_005645e0` |
| `FUN_0052e050` | ECX: a record, EDX: a value. Calls `FUN_0052ded0` (table `0x52dfb0`, the record on the stack) and then tail-jumps to `FUN_00555600` with ECX = the value, EDX = the record. Both callees are not traced, so only the call shape is written | `FUN_0059ef70`, `FUN_0059f0c0` |
| `FUN_0052e6d0` | ECX: a record. `+0x48` is a counter that is incremented each pass; when it wraps to 0, `+0x4c` := 1. While `+0x4c` is nonzero, `FUN_0052e650(counter, +0x44)` runs; a 0 result returns the counter. Returns the counter when `+0x4c` is 0 | `FUN_005308c0`, `FUN_005308f0`, `FUN_00530930`, `FUN_00530bf0` |
| `FUN_0052f940` | ECX: a record, EDX: a name. When the probe `FUN_0052f8b0(EDX)` is nonzero, the name is copied as it is to `+0x2a` (`FUN_004135d0`, bound 0x7fffffff). Otherwise the name is copied into a 16-byte buffer, cut to 11 bytes when its length is 13 to 15 (a longer name is copied whole), and the candidates are tried in order: name + `~%d` with EDX itself (the pointer, not a count; the format at `0x6e0754` is `~%d`), then `name~1` to `name~98` (format `%s~%d` at `0x6e074c`). The first candidate the probe accepts (nonzero) is copied to `+0x2a`. `name~99` is not copied: the fatal report (line 0x263) follows it either way. A name of 16 or more bytes is copied past the 16-byte buffer, and the first candidate can run past it too (bugs.md #112) | `FUN_00530930`, `FUN_00530bf0` |
| `FUN_00530820` | ECX: a table object (mask at `+0x24`, bucket base at `+0x1c`, a list head at `+8`, a node base at `+4`); stack a0 (the key), a2, a3 (`ret 0x10`; a1 is not read). The bucket is `a0 & mask` (`FUN_00530600` is called on it, but both branches use the same index). Its address (`[+0x1c] + bucket * 12`) goes to vtable slot 1 (`[*ECX + 4]`) with a2 and a3, which returns a record's address. The record's link is at the record plus the dword at `+4` (the link's offset in a record); a result of 0 takes the head at `+8` as the link. A link already in a list is taken out first, then it is put in the list at `+8` (the pointers at +0 and +4 of the link), and a0 is stored at the record's first dword (`mov [eax], ecx` at `0x5308ad`). The result is not tested before that store | `FUN_005308c0`, `FUN_005308f0`, `FUN_00530930`, `FUN_00530bf0` |

### `FUN_0044db60` (`lvltypes_names_by_act`) gathers one act's file names

Traced 2026-12-22 with tools/emu/lvltypes_names_by_act.py; the body is `Disasm 0044DB60..0044DBE0`.
The word the caller pushes is bumped **in place, one byte**, at `ADD byte ptr [EBP + 0x8],0x1` before
anything reads it, and `MOV EBX,[EBP + 0x8]` then keeps that bumped value: a word whose low byte is
0xff comes out of the bump as 0x…00 rather than carrying. Both loops read only EBX and their own
counters — `CMP EDI,0x24` for the rows, `CMP ESI,0x20` for the file names inside one — and the three
callees take their words on the stack and pop them (`FUN_0061EAE0` takes two at `RET 0x8`,
`FUN_0061EB40` takes three at `RET 0xc`, `FUN_00600790` takes two at `RET 0x8`), which is why no
loop body has an `ADD ESP`.

What decides whether a name goes anywhere is one byte: the copy leaves its first byte at `[EBP - 0x3c]`
and `CMP AL,0x30` / `TEST AL,AL` drop it when that byte is '0' or NUL and nothing else. Everything past
that two tests is left alone, so an over-long name is not cut here.

    cd tools/emu && ./.venv/bin/python lvltypes_names_by_act.py --exe /path/to/game.exe --mutation-check

The oracle hooks the three callees, has the name copy write the byte its case planted plus a NUL, and
compares the call stream in order, the caller's word after the return and the eight registers. Run
2026-12-22: 1000 cases, twelve bent decisions each caught by a fixed case, and 4000 random cases at
`--seed 7` agreeing. The lvltypes table itself is not loaded there, so the row data behind those three
callees is traced rather than run.

### `FUN_0052fee0` (`client_current_game`) borrows a client's game, locked

ECX a client id — its three call sites pass one: `FUN_0053f3d0`, the class-1 pump handler described above,
passes the dword at its argument's start and logs "[ProcessClientMessage] Client %d is not in any game" when
the answer is 0; `FUN_005389a0`, which keeps a latency average on the pong path, compares the id with the
records on its game's client list; `FUN_005306e0` logs it as the clientid of a `[JOIN 3]` character received
from CS. The id goes to `FUN_0052b610` (`qs_client_value`, one pushed word) and its answer is looked up by
`FUN_0052e860`, which answers with the game record whose lock `+0x18` it entered, or 0 ("The server's game
list" below). The record comes back in EAX only when its client list carries this id (`FUN_005381c0`,
`game_has_client_id`: ECX the record, EDX the id) — locked, for its caller to release with `FUN_0052da90`,
whose caller list includes these three handlers. A membership miss unlocks that record first; a zero lookup
answer runs no test and no unlock; either failure leaves 0 in EAX.

`tools/emu/client_current_game.py` hooks the four callees with scripted replies and compares the run — call
order, the key of the lookup, which record and id reach the membership test and the unlock, and EAX — with a
model written from the disassembly; each planted defect diverges on one fixed case.

Run: `cd tools/emu && .venv/bin/python client_current_game.py --exe ../../../deps/bin/game.exe --mutation-check`

### `FUN_0052da90` (`server_record_unlock`) releases a record's lock

ECX a record; `+0x18` holds its `CRITICAL_SECTION` pointer (the table above).
A null record reports line 0x1063, and a record whose `+0x18` is null reports
0x1064 — both through the shared fatal tail (formatter, report, exit(-1), no
return). A held lock goes to `LeaveCriticalSection` through the import at
`0x6cc214` and the function returns. Its thirteen callers are listed in that table's row; `client_current_game`
above names three of them — the pump handlers that release a borrowed game
with this unlock.

Its twin is `server_game_unlock` (`FUN_0052df40`, frontier-ring.md): the same
body shape with the record taken from `DAT_00882d34` instead of ECX, and the
same two fatal lines. This entry is the generic one: it releases whatever
record its callers hold.

`tools/emu/server_record_unlock.py` watches an event log — the formatter's
line constant, the report's text and site, exit's code, and the pointer
`LeaveCriticalSection` receives (its import slot replaced by name) — against a
model written from the disassembly; each planted defect diverges on one fixed
case.

Run: `cd tools/emu && .venv/bin/python server_record_unlock.py --exe ../../../deps/bin/game.exe --mutation-check`

### The server's game list

A host keeps its games in two places. The slot array at `0x882d38`
holds 0x400 dwords, cleared by `FUN_00530690`; a game id (a u16, game
`+0x28`) picks slot `[0x882d34 + id × 4]`, so ids run from 1, and a slot of 0
or −1 is empty. The value in a slot is the key for the table object at
`DAT_00883d38`: a hash table whose lock is at `+0x50` and whose lookup
`FUN_0052e650` runs on `+0x44`. Its records are tagged
`.?AUSGAMEDATA@@` (`0x70f56c`). `FUN_0052e860` (`server_game_find_locked`) looks a key up and returns the
game with its own lock (`+0x18`) held, or 0 on a miss; checked directly by
`cd tools/emu && .venv/bin/python server_game_find_locked.py --exe <game.exe> --mutation-check`. Most of the table's helpers are
the same code as the `CELLIST` table's in celcmp.md, call targets aside
(`tools/emu`, an instruction-by-instruction compare). The lookup itself is
named `hash_table_lookup` (names.tsv): ECX the table, the stack key and a
second word the body skips (`RET 8`); the bucket `key & +0x24` in
`[ECX+0x1c]` is 12 bytes with the link offset at +0, a skipped word at +4
and the record head at +8; a head that is 0 or negative (signed) answers 0,
records compare `+0` against the key and chain through
`[offset + record + 4]` while positive, and the answer is the record or 0
(EDX carries the last offset sum, -1 on a first-record hit). XrefsTo
measured 5 call sites (2026-12-17): `FUN_0052e6b0`, `FUN_0052e710`,
`FUN_0052e770`, `FUN_0052e860` (`server_game_find_locked`) and
`FUN_0052e6d0`. **Verified**: `tools/emu/hash_table_lookup.py --mutation-check`.

The template's
own copies for this table, `0x44ed20..0x451220`, come first below: the
four vtables are `TSHashTable` `0x6d5e5c`, `TSHashTableReuse` `0x6d5e70`,
`TSExportTableSimple` `0x6d5e84` and `TSExportTableSync` `0x6d5e98`, four
slots each, and a record is 0x1df4 bytes. Their "same code" rows were
checked with an instruction compare that masks call targets and addresses. The routines that
lock `0x882d18` and read a slot by game id are unused in 1.14d, except
`FUN_0052eff0`.

Read from each function's disassembly and decompile, with callers from
`game-calls.tsv` and a byte scan of game.exe for rel32 calls and raw
pointers. Not run in `tools/emu`. Rows run in address order.

| Function | Operation | Callers |
|---|---|---|
| `FUN_0044ed20`, `FUN_0044eda0` | the same code as celcmp.md's `FUN_00602110` (an item's link, or list + 4 when null) | orphan (stubs.md) |
| `FUN_0044edc0`, `FUN_0044f890` | the same code as celcmp.md's `FUN_006022a0` (that link, unlinked) | orphan (stubs.md) |
| `FUN_0044ee10`, `FUN_0044ee30` | the same code as celcmp.md's `FUN_006022f0` (a list set up with an offset and an empty head) | orphan (stubs.md) |
| `FUN_0044ee90`, `FUN_0044fb80` | the same code as celcmp.md's `FUN_006023b0` (the same, the head zeroed first) | orphan (stubs.md) |
| `FUN_0044f8e0`, `FUN_0044f930` | the same code as celcmp.md's `FUN_00602640`: ECX list, unlinks the first item until the head's `+8` is not positive | `FUN_0044f8e0`: the table's helpers below and `FUN_0052ff20`; `FUN_0044f930`: `FUN_0044fad0`, `FUN_0044fc20`, `FUN_00450760` |
| `FUN_0044f980` | the same code as celcmp.md's `FUN_006026e0` (a new offset empties the list and sets it up again) | orphan (stubs.md) |
| `FUN_0044fa00` | the same code as celcmp.md's `FUN_00602800`: ECX table, stack flag; `+0x10` = 0, empties the record list, then each bucket: flag 0 deletes each record (vtable slot 0), else only unlinks it | `FUN_00450210`, `FUN_00450520`, `FUN_004510b0` |
| `FUN_0044fa90`, `FUN_0044fad0`, `FUN_0044fbe0`, `FUN_0044fc20`, `FUN_0044fdd0` | the same code as storm-file.md's `FUN_00418c60` (empty the list, unlink its head) | `FUN_0044fbe0`: the unwind handler `0x6ca010`; the others orphans (stubs.md) |
| `FUN_0044fbb0` | ECX object, stack flags: `FUN_0044f820`, then freed (tag `delete`) with bit 0 | orphan (stubs.md) |
| `FUN_0044fc60` | ECX record list: while its first record (`+8`) is positive, unlinks that record's `+0xc` and `+4` links and frees it (tag `.?AUSGAMEDATA@@`) | `FUN_00450690`, `FUN_00450760`, `FUN_004510b0` |
| `FUN_0044fcf0` | the same code as celcmp.md's `FUN_00602b70` (empty, unlink the head, free with bit 0) | orphan (stubs.md) |
| `FUN_0044fd80` | ECX array `{+4 count, +8 records}`: `FUN_0044f820` on each 0x1df4-byte record, then frees the records (tag `.?AUSGAMEDATA@@`) | `FUN_004500a0` |
| `FUN_0044fe10` | the same code as celcmp.md's `FUN_00602f10` (the bucket array's reallocation), tag `.?AV?$TSExplicitList@USGAMEDATA@@@@` (`0x70f584`) | `FUN_00450040`, `FUN_00450110` |
| `FUN_0044ff60` | the same code as celcmp.md's `FUN_00603060` (each bucket list emptied and its head unlinked, the data freed) | `FUN_00450090`, `FUN_00450210`, `FUN_004504d0`, `FUN_00450500`, `FUN_00450520` |
| `FUN_00450090` | `jmp FUN_0044ff60` | the unwind handler `0x6ca01b` |
| `FUN_004500a0` | the same code as celcmp.md's `FUN_006037e0`: unlinks the object's `+0x10` link, frees its records (`FUN_0044fd80`), frees it (tag `delete`) with bit 0 | orphan (stubs.md) |
| `FUN_00450210` | `TSHashTable<SGAMEDATA,HASHKEY_NONE>`'s destructor, the same code as celcmp.md's `FUN_00603460`: its vtable (`0x6d5e5c`) back, `FUN_0044fa00(1)`, the buckets freed (`FUN_0044ff60`), the record list emptied and its head unlinked | `FUN_00450550`, `FUN_00450760` |
| `FUN_004502a0`, `FUN_004508a0` | the same code as celcmp.md's `FUN_006024e0` (the insert, item and `where` given as items) | `FUN_00450390`; `FUN_00450fa0` |
| `FUN_00450390` | (mode, extra, flags): a record of 0x1df4 + extra bytes (tag `.?AUSGAMEDATA@@`, flags \| 8), its links `+4..+0x10` zeroed, inserted by a non-zero mode (`FUN_004502a0`); celcmp.md's `FUN_006035a0` with this record | orphan (stubs.md) |
| `FUN_004503f0`, `FUN_00450d60` | vtable slot 0: `FUN_0044f820` on the record, then freed (tag `.?AUSGAMEDATA@@`) | `0x6d5e5c`; `0x6d5e70`, `0x6d5e84`, `0x6d5e98` `FUN_004503f0` verified against a model (2026-12-29): `tools/emu/sgamedata_record_delete_a.py` pins the unlink's ECX and SMemFree's four words. `FUN_00450d60` verified against a model (2026-12-29): `tools/emu/sgamedata_record_delete_b.py` pins the unlink's ECX and SMemFree's four words. |
| `FUN_00450420`, `FUN_00451000` | slot 1: a record as `FUN_00450390` makes one, linked at the list's tail (celcmp.md's `FUN_00603610` with this record) | `0x6d5e60`; `0x6d5e74`, `0x6d5e88`, `0x6d5e9c` |
| `FUN_004504d0`, `FUN_00450550`, `FUN_004510d0`, `FUN_004511a0` | deleting destructors, the same code as storm-file.md's `FUN_00418b20` family: `FUN_0044ff60`, `FUN_00450210`, `FUN_00450760` and `FUN_00450760` respectively, then freed (tag `delete`) with bit 0. `FUN_004510d0` verified against a model (2026-12-29): `tools/emu/sgamedata_reuse_dtor.py` pins the guard, the free's arguments and the returned object; `FUN_004511a0` verified against a model (2026-12-29): `tools/emu/sgamedata_reuse_dtor_b.py` pins the guard, the free's arguments and the returned object | `FUN_004504d0` orphan (stubs.md); slot 2 of `0x6d5e5c`, `0x6d5e70`, `0x6d5e84` |
| `FUN_00450500` | the same code as celcmp.md's `FUN_00603760`: `FUN_0044ff60`, then `+0`, `+4`, `+8` = 0 | orphan (stubs.md) |
| `FUN_00450520` | slot 3, the same code as celcmp.md's `FUN_00603780`: `FUN_0044fa00(1)`; `+0x10` and `+0x24` = 0; the buckets freed and `+0x14`, `+0x18`, `+0x1c` = 0. Verified against a model (2026-12-29): `tools/emu/sgamedata_table_empty.py` pins the mode word, both arguments and the five offsets | `0x6d5e68` |
| `FUN_00450580` | ECX chunk list: for each first chunk (`+8` positive), unlinks its `+0x10` link, unlinks the `+0xc` and `+4` links of each of its `+4` records (0x1df4 bytes each, at `+8`), frees the records (tag `.?AUSGAMEDATA@@`) and the chunk (tag `.?AV?$TSHashObjectChunk@USGAMEDATA@@VHASHKEY_NONE@@@@` (`0x70f5f4`)) | `FUN_00450690`, `FUN_00450760`, `FUN_004510b0` |
| `FUN_00450680` | `push ebp; mov ebp, esp; pop ebp; jmp FUN_00450110` | orphan (stubs.md) |
| `FUN_00450690` | `FUN_00450580`, then `FUN_0044fc60` | orphan (stubs.md) |
| `FUN_004506b0` | `TSHashTable<SGAMEDATA,HASHKEY_NONE>`'s constructor: vtable `0x6d5e5c`, the record list (link offset 0xc), `+0x10..+0x20` zeroed, the mask `+0x24` = 3, four buckets (`FUN_00450110(4)`), each bucket list set to link offset 4 | `FUN_00451100` |
| `FUN_00450760` | `TSHashTableReuse<SGAMEDATA,HASHKEY_NONE,0>`'s destructor: vtable `0x6d5e70` back, the chunks freed (`FUN_00450580`), the reuse list (`FUN_0044fc60`), the lists at `+0x3c` and `+0x2c` emptied and their heads unlinked, then `FUN_00450210` | `FUN_004510d0`, `FUN_004511a0`, `FUN_004511d0`, `FUN_00451220`, the static destructor `0x6cb3f0` |
| `FUN_00450810` | the same code as bnclient.md's `FUN_0051d2f0`: the growth step, 8 (stored at `+0xc`) from 8 up, else the highest power of two in n (1 for 0). Measured 2026-12-23: the compare is unsigned (the top bit set still takes the step) and nothing is stored below eight; checked by `tools/emu/capacity_growth_step.py --mutation-check` | `FUN_00450e70`, `FUN_00450ed0` |
| `FUN_00450850` | n rounded up to a multiple of m (as source-sbig.md's `FUN_004210e0`) | orphan (stubs.md) |
| `FUN_00450950` | a 0x1df4-byte `SGAMEDATA` record copied from another: the links `+4..+0x10` zeroed, every field from `+0x18` to `+0x1df0` copied (a 0x1000-byte block at `+0xf0`) | `FUN_00450d90` |
| `FUN_00450d90` | ECX record array, stack n: `FUN_0044f820` on the records from n on, then reallocates to n records (`FUN_004133d0`, tag `.?AUSGAMEDATA@@`, flag 0x10); when that fails, allocates anew, copies each kept record (`FUN_00450950`), unlinks the old one and frees the old block | `FUN_00450e70`, `FUN_00450ed0`, `FUN_00450f50` |
| `FUN_00450e70` | the same code as source-sbig-arrays.md's `FUN_00421630` (reserve n more, rounded up to the step when the flag is set) | orphan (stubs.md) |
| `FUN_00450ed0` | appends one record: reserves one more (rounded up to the step), zeroes the new record's links, counts it, returns it | the `jmp` at `0x450f70` |
| `FUN_00450f50` | the same code as bnclient.md's `FUN_0051d7f0` (reserve exactly n more) | orphan (stubs.md) |
| `FUN_00450fa0` | (mode, extra, flags): a zeroed chunk of 0x18 + extra bytes (tag `0x70f5f4`, flags \| 8), inserted by a non-zero mode (`FUN_004508a0`) | orphan (stubs.md) |
| `FUN_004510b0` | slot 3 of the other three vtables: `FUN_0044fa00(0)`, `FUN_00450580`, `FUN_0044fc60` | `0x6d5e7c`, `0x6d5e90`, `0x6d5ea4` |
| `FUN_00451100` | `TSHashTableReuse<SGAMEDATA,HASHKEY_NONE,0>`'s constructor: `FUN_004506b0`, vtable `0x6d5e70`, the list at `+0x28` (link offset 4), the list at `+0x3c`, `+0x34` and `+0x38` = 0x10 | `FUN_00451170`, `FUN_004511f0`, `0x6ca9c5` |
| `FUN_00451170` | `TSExportTableSimple<SGAMEDATA,HSGAMEDATA__*,0>`'s constructor: `FUN_00451100`, `+0x48` = `~this & 0xfffffff`, vtable `0x6d5e84`, `+0x4c` = 0 | orphan (stubs.md) |
| `FUN_004511d0` | `DeleteCriticalSection(+0x50)`, then `FUN_00450760` | orphan (stubs.md) |
| `FUN_004511f0` | `TSExportTableSync<SGAMEDATA,HSGAMEDATA__*,HSGAMEDATALOCK__*,CCritSect,0>`'s constructor: as `FUN_00451170` with vtable `0x6d5e98`, then `InitializeCriticalSection(+0x50)` (the lock at `+0x50` that the server's game table has) | orphan (stubs.md) |
| `FUN_00451220` | slot 2 of `0x6d5e98`: `DeleteCriticalSection(+0x50)`, `FUN_00450760`, freed (tag `delete`) with bit 0 | `0x6d5ea0` |
| `FUN_0052cbe0` | ECX client id: 1 when `FUN_00538b70` doesn't find the id (or the id table is off), else 0. Measured 2026-12-23: the lookup's 0 or 1 becomes -1 or 0 (`NEG`/`SBB`) and back to 0 or +1 (a second `NEG`), with EDX an out buffer at `[EBP-0x14]` and a `/GS` cookie check through `FUN_00681a48`; checked by `tools/emu/client_id_not_found.py --mutation-check` | `FUN_0053f100`, C->S 0x6e (`0x53f343`): a 1 runs `FUN_00530270(id, 0)`, which reaches `FUN_0052caf0` (the drop) for a client on its game's list |
| `FUN_0052cc10` | ECX x: `FUN_0053b220()`, then `FUN_0052b570(x)`. The callees are not traced | orphan (stubs.md) |
| `FUN_0052daf0`, `FUN_0052db00` | return 1. The same code as `FUN_00564ca0` (frontier-ring.md) | `FUN_0053f100`: C->S 0x6a tests `FUN_0052daf0` (`0x53f2af`) before the game list, C->S 0x6c tests `FUN_0052db00` (`0x53f31b`) before `FUN_0052db10` (the upload) |
| `FUN_0052dba0` | (a, b; `ret 8`): `*a` := `FUN_0040a040(0)`, `*b` := `DAT_00883d48` | orphan (stubs.md) |
| `FUN_0052dbc0` | EBX: 128 unit chains. The count of units in all of them (the next unit: `FUN_00552db0`) | `FUN_0052ed10` (each of the five chain tables, `0x52edaa`..`0x52ede2`), `FUN_0052eff0` (players) |
| `FUN_0052dc00` | returns its argument (`ret 4`) | orphan (stubs.md) |
| `FUN_0052dc20` | EAX list head, EDI class id, stack flag (`ret 4`): a null head is fatal (line 0x139e). Walks the 0x90-byte nodes (next `+0x8c`) for the class id; found, `+4` (flag set) or `+8` (flag 0) + 1. Otherwise a new zeroed node (line 0x13af) with the id and that count at 1 goes in right after the head | orphan's callee (stubs.md): `FUN_0052f160` only |
| `FUN_0052dfa0` | (n; `ret 4`): `DAT_00883d44` := n | the call at `0x44d5dd`, code Ghidra has no function for |
| `FUN_0052e0a0` | the same code as celcmp.md's `FUN_00601b80` (enter `+0x50`, `*out` := 1 or −1) | orphan (stubs.md) |
| `FUN_0052e0d0` | the same code as celcmp.md's `FUN_00601cb0` (1 when the argument is 1) | orphan (stubs.md) |
| `FUN_0052e0e0` | the same code as celcmp.md's `FUN_00601d00` (key & `+0x24`) | orphan (stubs.md) |
| `FUN_0052e440` | ECX game: for each client on the game's list (`+0x88`, next `+0x4a8`), `FUN_0052e320(game, 1)`, the flush. The client isn't passed, so the flush runs once per client; the returned word is 0 off either path (the walk's last `ESI`). Run: `cd tools/emu && .venv/bin/python game_flush_each_client.py --exe /path/to/game.exe --mutation-check` | `FUN_005645e0` (`0x56460c`), right after the frame `FUN_0052d870` |
| `FUN_0052e470`, `FUN_0052e570` | the same code as celcmp.md's `FUN_00602090` (leave `+0x50` when the flag is set) | orphan (stubs.md) |
| `FUN_0052e490` | the same code as celcmp.md's `FUN_006021e0` (unlink a record's two links) | `FUN_0052e590`, `FUN_0052e5b0`, `FUN_0052e5d0` |
| `FUN_0052e510` | the same code as celcmp.md's `FUN_00602260` (an item's next) | orphan (stubs.md) |
| `FUN_0052e530` | the same code as celcmp.md's `FUN_00602310` | orphan (stubs.md) |
| `FUN_0052e590`, `FUN_0052e5b0` | the same code as celcmp.md's `FUN_00602620` (unlink and delete a record) | orphan (stubs.md) |
| `FUN_0052e5d0` | the same code as celcmp.md's `FUN_00602a10` (as `FUN_00602620`, then leave `+0x50` when the flag is set). Measured 2026-12-23: the unlink goes through `FUN_0052e490` (RET 4), the delete is vtable slot 0 with the record word, and while the flag is clear its answer is the function's; checked by `tools/emu/record_drop_and_unlock.py --mutation-check` | `FUN_0052e770` (`0x52e84a`, flag −1) |
| `FUN_0052e600` | ECX list, stack item (`ret 4`): the item's next (0 when not positive), then unlinks the item (`FUN_0044f820`) and frees it (`FUN_00412650`, tag `0x70f56c`, line −2). Returns the next | orphan (stubs.md) |
| `FUN_0052e6b0` | the same code as celcmp.md's `FUN_00603250` (the lookup: `FUN_0052e650(key, +0x44)`) | orphan (stubs.md) |
| `FUN_0052e710` | the same code as celcmp.md's `FUN_00603400` (enter `+0x50`, look up, leave on a miss) | orphan (stubs.md) |
| `FUN_0052e770` | ECX game key: closes the game. With the table set, enters its lock and looks the key up; a miss leaves the lock. With a GS interface (`DAT_00883d50`, its slot 0 set) calls slot 0 (game `+0x90`, frames `+0xa8` / 25); a bad code pointer is fatal (line 0x107c). A game without a lock is fatal (0x108d); else enters it, tears the game down (`FUN_0052c7f0`, act1-end.md) and deletes the record, leaving the table lock (`FUN_0052e5d0`, −1) | `FUN_0052e9c0` (`0x52ea90`), `FUN_0052fd90` (`0x52fe7c`, the empty-game close), `FUN_005645e0` (`0x564671`) |
| `FUN_0052e8e0` | (client; `ret 4`): the game list. For each live slot whose game is found, one S->C 0xB2 (`FUN_0053b1b0`: ECX client, EDX game id `+0x28`, then the u16 `+0x8c` and a copy of the name `+0x2a`); then one with id 0xffff, 0 and an empty string | `FUN_0052e9b0` |
| `FUN_0052e9b0` | ECX client: `FUN_0052e8e0(client)` | `FUN_0053f100`, C->S 0x6a (`0x53f2ba`) |
| `FUN_0052e9c0` | the server's close-everything pass: a task-system teardown (`FUN_00564890`, Task.cpp, its only caller), then each live key of the 1024-slot table at `0x882d38`..`0x883d38` (values 0 and −1 are empty slots): a null `server_game_find_locked` result asserts line 0x1206; per client on the record's list (`+0x88`, next `+0x4a8`) packet B0 and 06 queues, the unit send, and while `client_save_ready` holds at record byte `+0x6a` in {1, 2} a spin over `FUN_0052e110`, then `FUN_00539da0`'s remove-and-save; last a null `+0x18` lock word asserts line 0x1064 instead of the usual leave and `FUN_0052e770`. Returns `0x883d38` | `FUN_0044cf20` (`0x44d04d`), `FUN_0044efa0` (`0x44f2f9`, under a `DAT_007a0610` test) |
| `FUN_0052eb50` | (out, n; `ret 8`): zeroes n + 1 u16; for each live game, `out[min(+0x8c, n)]` + 1 | orphan (stubs.md) |
| `FUN_0052ebe0` | (out, n; `ret 8`): zeroes n u16; for each live game, `out[min(+0xa8 / 7500, n − 1)]` + 1: the games by age in 7500-frame (5-minute) steps | orphan (stubs.md) |
| `FUN_0052ec90` | (game id; `ret 4`): game `+0x8c`. No game: fatal line 0x12c6 | orphan (stubs.md) |
| `FUN_0052ed10` | (game id, out; `ret 8`): 0 without a game; else fills a 0xb0-byte record and returns 1: `+0` id, `+4` game `+0x7c`, `+8` `+0x8c`, `+0xc..+0x1c` the unit counts (players, monsters, objects, items, missiles: `FUN_0052dbc0` on `+0x1120`..`+0x1920`), `+0x28..+0x3c` `+0x90..+0xa4`, `+0x40..+0x50` the five counters `+0x1d78`, `+0x1d84`, `+0x1d88`, `+0x1d74`, `+0x1dac` × 100 / `+0x1db4`, `+0x54` `+0x1db4` (above 200 the 0x48 bytes at `+0x1d70` are cleared), `+0x58` frames / 100, `+0x5c` (GetTickCount − `+0x1dbc`) / 60000, `+0x60` `+0xac`, `+0x64` name (16), `+0x74` `+0x3a` (16), `+0x84` `+0x4a` (32), bytes `+0x6b`, `+0x6c`, `+0x6e` at `+0xa4..+0xa6`, `+0xa8` the game flags (`FUN_0053fd40`), `+0xac` `+0x1c`. `FUN_0052fc20` writes the speed factor to `+0x1dbc` (network.md), so the minutes field reads it as if it were a start tick (bugs.md #133) | orphan (stubs.md) |
| `FUN_0052ef70` | (out, n; `ret 8`): writes the ids (`+0x28`) of up to n live games as u16; returns how many | orphan (stubs.md) |
| `FUN_0052eff0` | (game id; `ret 4`): the number of players in the game (`FUN_0052dbc0` on `+0x1120`); 0 without a game | `FUN_0044cf20` (`0x44cfa2`, id 1) |
| `FUN_0052f160` | (game id, list, type; `ret 0xc`): for unit type 0..4 (chains `+0x1120 + type × 0x200`), counts each unit's class id (unit `+4`) into the list (`FUN_0052dc20`, flag 1); then for each node calls the type's entry in `0x73107c` (`0x52dcf0`, `0x52ddf0`, `0x52de40`, `0x52de80`, `0x52dec0`) with ECX = node + 0xc, EDX = the class id; a bad code pointer is fatal (line 0x1450). A type above 4 leaves the chain base 0 | orphan (stubs.md) |
| `FUN_0052f3e0` | (out; `ret 4`): out[0..3] := 0; for each live game, out[0] + 1, out[1] + its monsters (`+0x1320`), out[3] + its players (`+0x1120`); out[2] stays 0 | orphan (stubs.md) |
| `FUN_0052f720` | (record; `ret 4`): `FUN_0052f4c0(record[0], record[1], record + 8)`; returns 1 | orphan's callee (stubs.md): the thread start `FUN_0052f740` passes it to `CreateThread` (`0x52f78b`) |
| `FUN_0052f740` | ECX a, EDX b, stack text (`ret 4`): a 0x108-byte record (line 0x1621) with a, b and the text (at most 0xff bytes, ended at `+0x107`), then `CreateThread(FUN_0052f720, record)` | orphan (stubs.md) |
| `FUN_0052f7b0` | ECX name: the slot value of the game whose name (`+0x2a`) matches (`FUN_00413590`, no case), else 0 | orphan (stubs.md) |
| `FUN_005302d0` | (name, a1; `ret 8`): the client id by name (`FUN_00538bf0`); 0 when absent, else `FUN_00530270` and 1 | orphan (stubs.md) |
| `FUN_00530690` | the server's start: reads the registry value `Diablo II` / `PlayerPos` into `DAT_00883d4c` (`FUN_00414f10`), clears the 0x400 slots, initializes the lock `0x882d18`, then `FUN_005376c0`, `FUN_0052b5c0(FUN_005300f0)` and `FUN_00536f80`; returns 1 | the call at `0x44bcef`, right after `FUN_0052c0a0` and `DAT_007a0458` := 1; `0x44bb70` (the same store, then a jump here) has no reference |

### Verified in the emulator (`tools/emu/clients_small.py`)

`clients_small.py` runs 30 GAME/Clients.cpp functions and the getter at `0x538230` from game.exe 1.14d on random client
sets (up to six records, the id and name tables built the way `FUN_00539a30` builds them) and
compares the return, the hook log, the critical-section calls and every byte of the arena
with a model written from the disassembly (56,770 calls; `--mutation-check` plants 62
defects). A fatal call is the report to `0x408a60` with the line from the table; the process
would exit. The oracle also requires the report to be called from the function under test (or a callee the
case names), so a callee's fatal with the same line is not taken for the function's own. Hooked, so not claimed: the fatal report, `FUN_00537b50`, `FUN_0053fc70`,
`FUN_00620bb0`, `FUN_00531e30`, `FUN_006657c0`, the pool entries and `GetTickCount`.

- Fatal lines (null client): act get 0x7df, act set 0x7ea (act >= 5: 0x7eb), id 0x870, class 0x8b8,
  `+4` 0x973, `+0x484` 0x97e, `+0x488` 0x994 / 0x99f, game 0x9aa, name 0x9ed, bit 2 0x9f7 / 0xa05,
  area 0x79f (set) / 0x7ae (get, see below), save buffer 0xb55, size 0xb5f, free 0xb7d, start 0xb91, ready 0xb9e.
  `FUN_00538620`, `FUN_00538630`, `FUN_00538670`, `FUN_00539240` and `FUN_005392d0` do not check.
  The getter at `0x538230` (`+0x1b4`, fatal line 0x7ae) follows `FUN_005381f0`'s `ret` with no padding in between,
  so Ghidra has no function entry there and `names.tsv`, which lists functions, has no row for it; the oracle
  runs it by address.
  `FUN_005382b0` and `FUN_005385f0` return a byte in AL (`FUN_005385f0` with `movzx`, `FUN_005382b0` without:
  the rest of EAX is whatever the caller had).
- `FUN_005381f0` calls `FUN_00537b50(area)` (ESI the client) only when the area differs from `+0x1b4`.
- `FUN_00538ce0(id, data, length, total, tag, ...)` (`ret 0x14`, the last two words unused): disabled
  tables or an unknown id give 0. With the count `+0x180` at 0 it allocates `total` bytes from the
  client's game pool (`[[+0x1a8] + 0x1c]`, `GAME\Clients.cpp` line 0xb2a) and stores the block at
  `+0x17c`, otherwise it appends at `+0x17c + count`. `count + length > total` (signed) is the fatal
  line 0xb2f. It stores `tag` at `+0x178`; when the count reaches `total` it sets `+0x3d4` bit 8, stores
  `FUN_00531e30(buffer)` at `+0x18c` and returns 1. **A length-0 chunk leaves the count at 0, so each one
  allocates again and leaks the block (bugs.md 95).**
- `FUN_00538f80` (start) sets `+0x3d4` bit 0x10, state `+0x184` = 5, `+0x188` = 0; `FUN_00538fc0` (ready) is bit
  0x10 and a nonnull `+0x17c`; `FUN_00538f10` (free) releases `+0x17c` (pool free, line 0xb80), clears
  bit 0x10, the count and both state words.
- The packet queue: `FUN_00539240` appends a node (next `+0x204` := 0) after the tail `+0x1bc`, or makes it
  head `+0x1b8` and tail when the queue is empty; `FUN_005392d0` returns the tail.
- `FUN_00539a30(game, id, type, name, name2, +0x60, +0x50c byte, 2 unused words)` (`ret 0x1c`): disabled tables,
  a null game or `game + 0x8c >= 8` (signed) give 0 with no allocation. Otherwise it takes 0x518 bytes from
  the game pool (line 0x347), zeroes them, stores the id, `GetTickCount() + 0x2bf20` (180,000 ms) at `+0x3d8`
  and the game at `+0x1a8`. It then calls `FUN_0053fe70(game)`, which is fatal (line 0x27, reported from
  `FUN_0053fe70`, not from `FUN_00539a30`) when `[game + 0x1d28]` is null, so by then the 0x518-byte block is
  allocated and the id, tick and game stores are done. If bit 8 of the game's info word (`[game + 0x1d28] + 8`) is set the record
  gets the raw type at `+0xc` and the class `FUN_006657c0(type, info byte +0xc)` at `+8`, else the type at
  `+8`. Both names go through `FUN_004135d0(dest, src, 0x7fffffff)`: the copy is unbounded, so a name longer
  than 15 bytes runs into the next field (the TCP join checks the name first, stage 1 and 2 above). A
  null `src` (the host's own client passes no second name) is `FUN_0041c340(0x57)`: the CRT error word
  `0x7790f4` and `SetLastError` get 0x57 and nothing is copied. It then clears the queue, links the record at the head of the game list (`+0x4a8` / game `+0x88`), the id bucket (`+0x4ac`),
  the name bucket (`+0x4b0`, hash of the argument string) and bumps `game + 0x8c`. The 16 slots from `+0x3dc` (8
  bytes each) are set to word 0xffff, byte 0, dword 0xffffffff.
- The lookups take the id-table section `0x8846a8` (the name lookups `0x8846c0`) and leave it before returning (a fatal exit
  does not). A name lookup compares 16 bytes with the case-insensitive `FUN_00413590`, and stops at
  the first record whose id is nonzero (bugs.md 96). The copies use `FUN_004135d0(dest, name, 0x10)`: at most
  15 bytes and a NUL, no padding.
- Not covered here: `FUN_00537b50` (the area-change fan-out, 442 bytes), `FUN_005389a0` (the ping average) and `FUN_00539da0` (1211 bytes).

### The class byte at record `+8`: `FUN_006657c0`

The lookup the record-creation paragraph above names: `tools/emu/class_row_lookup.py`
verifies it against game.exe, scripting its globals. Fastcall (type in ECX, slot
index in EDX), plain `ret`, EAX zero-extended. It reads the dword at
`[0x96d500 + 4*EDX]` as a row base, adds type − 1, compares that index signed
against the count at `[0x96d604]` and returns the byte at `[0x96d600] + idx ×
0xf0 + 0x1e`. A type below 1 aborts on assert id `0xf5`; an index at or past the
count on id `0xf8`, through `assert_caller_address` (argument pushed, function
ignores it), the report to `0x408a60` with the string at `0x6cc837` and exit −1.

The three globals are zero until `d2d_chartemplate_txt_load` runs: it loads
chartemplate.txt into records of 0xf0 (`[0x96d600]`, count `[0x96d604]`) and then
`FUN_00664b10` walks the rows, storing each new key byte's running row count as
the row base for that key. The caller is `d2d_client_create` alone (XrefsTo): at
`0x539abe` it passes the class argument byte (record `+0xc`) as type and the game
info byte `[game + 0x1d28] + 0xc`, via `FUN_0053fea0`, as the slot, and stores AL
at record `+8`.

The oracle scripts the globals with a fake row-base table, count and data block,
so both abort paths run under hooks on `assert_caller_address`, the report and the
exit call, each observed as an event. 50 cases pass; `--mutation-check` plants
four defects (bound check ignored, type minus one forgotten, stride 8 instead of
0xf0, class byte at the row start) and catches each.

## Compression (S->C only)

The compression is canonical Huffman over bytes. Only the 256 code lengths are stored.

- **Default lengths**: 256 bytes of static `.data` at **VA 0x007076c0**. They are all in 1..11, and the Kraft sum is exactly 1. The masks
  are at 0x007077c0, the codes at 0x0075b6a0, and the decode table at 0x0075afa0 (256 pointers,
  with sub-tables at 0x0075b3a0).
- **Init** (`FUN_0040b0c0`, called at startup from `FUN_00405c30`) zeroes the statistics (0x75b7a0,
  0x75bfa0), then runs `ECX = 0x7076c0; JMP FUN_0040adb0`.
- **Build** (`FUN_0040adb0(lengths)`). It refuses a table with a 0 or a length ≥ 16. It copies the lengths into 0x7076c0 and then builds the codes:
  1. Order the symbols by length **descending**. Ties go by symbol value ascending.
  2. The first symbol gets code 0.
  3. Each following symbol gets `code = (prev_code + 1) >> (prev_len - len)`.
- **Compress** (`FUN_0040b1b0(dst=ECX, cap=EDX, src, n)`) writes codes MSB-first and zero-pads the last byte. It returns the byte count, or 0 if `cap` runs out.
- **Decompress** (`FUN_0040b260(dst=ECX, cap=EDX, src, n)`) works through a 32-bit window. It stops when the next code
  would need more bits than were loaded. The padding can never decode as a symbol, because the
  all-zero prefixes belong to the longest (11-bit) codes.
- **Stats** (`FUN_0040b130(buf=ECX, n=EDX)`, statistics only, called from `FUN_0052b330`):
  bumps the per-symbol 64-bit histogram at 0x75b7a0 (stride 8) and sums the code lengths into a
  bit total; the encoded size is `((bits + 7) >> 3) + 1`, plus one more byte when that reaches
  0xf0 (where the header word count becomes 2), and the three 64-bit totals at 0x75bfa0,
  0x75bfa8 and 0x75bfb0 take the raw length, the encoded size and the header count — a zero
  length still adds the encoded byte and the header word. Verified by
  tools/emu/huffman_stats_note.py.
- **Custom table**: the server may send `AF 81 <128 bytes>` at any time (client `FUN_0052a8d0`).
  Unmodified game.exe hosts never send it; no sender was found in the server code.

**Tested:** a Python model of the build, compress and decompress steps, run on the lengths
from the user's game.exe, matches `FUN_0040b1b0` and `FUN_0040b260` byte for byte under
tools/emu. The test covered 300 random buffers of 1..400 bytes.

**Extracting the table.** Don't ship it. Read the 256 bytes at VA 0x7076c0 from the user's own game.exe, for example:

```python
import struct
d = open(path_to_game_exe, 'rb').read()
pe = struct.unpack_from('<I', d, 0x3c)[0]
nsec, optsz = struct.unpack_from('<H', d, pe + 6)[0], struct.unpack_from('<H', d, pe + 20)[0]
base = struct.unpack_from('<I', d, pe + 52)[0]
for i in range(nsec):
    o = pe + 24 + optsz + 40 * i
    vsz, va, rsz, raw = struct.unpack_from('<IIII', d, o + 8)
    if base + va <= 0x7076c0 < base + va + rsz:
        lengths = d[raw + 0x7076c0 - base - va:][:256]
```

d2d already locates game.exe for the MPQs. It can pull these bytes at startup, check that
the Kraft sum is 1, and refuse to start networking otherwise.

## The join, packet by packet

The joiner is game type 9, and the host runs types 8 + 0. "C" is the client, "S" the host's
server. `[..]` is one packet; sizes include the id byte. All fields are little-endian.

### 0. The probe (Join dialog)

`FUN_00434790` connects (`FUN_0052a750(0, ip)`, then `FUN_0052b050`), and
`FUN_00431c90` waits for a system packet:
- 0xAF means success (`DAT_00779990` = 1);
- 0xB0 means failure.

Then it **closes the connection** (`FUN_0052a7e0`). So the host sees a connection that
receives `AF 01` and hangs up. Only after character select does the real connection
start. d2d doesn't need the probe.

### 1. Connect

| Dir | Packet | Where |
|---|---|---|
| C | TCP connect to host:4000 | `FUN_0052a680` |
| S | `[AF 01]`, 2 bytes, **raw** (no header, not compressed) | `FUN_0052b720` |

**Seen on the wire (2026-09-30):** a real 1.14d host, running an open TCP/IP game on the
LAN, accepted a connection on port 4000 and sent exactly the 2 bytes `af 01`, unframed. That
matches `FUN_0052b720`. Nothing past this point has been checked against a live host yet.

Everything after this is compressed and framed, in both phases of the client.
The client's connect loop (`FUN_0044bad0`) pops system packets through `FUN_0045c850`:
0xAF sets `DAT_007a0618` = 1, and 0xB0 clears it.

### 2. Join request (C->S 0x68, 37 bytes)

`FUN_0044f360` sends it when the game type is 3, 7 or 9. The builder is `FUN_00477f70`, and the layout comes from the disassembly at 0x477f76.

| Off | Size | Field |
|---|---|---|
| 0 | 1 | 0x68 |
| 1 | 4 | `DAT_007a05c0` (config +0x229); not checked in TCP |
| 5 | 2 | game token: low half of `DAT_007a0520` (config +0x1d = **1** for TCP join) |
| 7 | 1 | character class (`FUN_0047aa20`, or byte 2 of `DAT_007a0520`) |
| 8 | 4 | version: vtable slot 0x5c of the front-end interface (`0x72faa0`, from `FUN_00518c00`, in config +0x225) = `FUN_0051ca10` = **0x0e** |
| 0xc | 4 | `0x2185edd6`, or `0xed5dcc50` when `FUN_00408f20` ≠ 0; not checked in TCP |
| 0x10 | 4 | `0x91a519b6`; not checked in TCP |
| 0x14 | 1 | language (`FUN_00525150`, strtable index 0..13) |
| 0x15 | 16 | character name, NUL-terminated |

The host (`FUN_0053f100`, case 0x68; log "[JOIN 1] %d clientid - Begin") checks the packet in three stages.

**Stage 1**, with no GS interface (`DAT_00883d50` = 0): `FUN_0053eff0(token, version)`. Each failure has a reason code:
- token ≠ 1, or game 1 doesn't exist → 6
- version ≠ **0x0e** → 0x10
- 8 players already (game +0x8c > 7) → 0xf
- fewer than 2 or more than 15 characters, or no NUL in the 16-byte field → error
- the name is already in use in the game → 6

A failure is sent as `[B4, u32 reason]` (5 bytes, `FUN_0053b260`), and then `FUN_0052b4f0` is called, which does nothing (the hacklist is off, qserver.md).

**Stage 2**: `FUN_0052c690` checks that the name is terminated and the class is < 7. At `0052c726` it sets EDI to 0x10 for `FUN_0052c5b0`, which checks the name in EDX. The jump table at `0052c600` / `0052c610` accepts ASCII letters and apostrophe (`'`), hyphen (`-`) and underscore (`_`); spaces, digits and non-ASCII bytes are rejected. At `0052c5d9`..`0052c5e6`, a mark is rejected if another mark was seen, if it is first, or if the next byte is NUL.

In isolation `FUN_0052c5b0` accepts 1..15 bytes: its NUL case at `0052c5f6` accepts whenever at least one character was seen. The `tools/emu` oracle confirms that it accepts `X`. A TCP join still requires 2..15 because stage 1's `FUN_0053eff0` rejects a NUL in either of the first two bytes before stage 2 runs. d2d's `valid_join_name` follows that combined TCP rule.

**Stage 3**: `FUN_0052fa50` (SrvJoinGame). `FUN_00539a30` adds the client. That fails if the game already has 8 players, and the failure sends 1 byte and drops the client. It makes a 0x518-byte client record, sets its timeout to now + 180000, links it into game +0x88, and hashes it by client id into `DAT_008842a8` and by name into `DAT_00883ea8`.
There is **no game password and no level limit check in the TCP path.** The 0x67 create
packet has fields that look like them (+0x2b, +0x2c), but no check was found.

### 3. Accepted

`FUN_0052c260` then `FUN_0052fa50` queue the following (game queue, compressed, one frame):

| Dir | Packet | Layout |
|---|---|---|
| S | `[01]` 8 bytes, game flags | +1 difficulty (game +0x6d), +2 u32 game flags (`FUN_0053fd40`: 0x800 hardcore, 0x100000 expansion, 0x200000 ladder), +6 expansion (game +0x70 ≠ 0), +7 ladder (game +0x74 ≠ 0) (`FUN_0053b340`, id in DL = 1) |
| S | `[00]` 1 byte, "loading" | `FUN_0053b320`, DL = 0 |
| S | `[02]` 1 byte | 0x52fc08, sent only with no GS interface (TCP) |

The client record's state (+4) is 1 after `FUN_005386d0(client, 1)`.

The client handles these as follows:
- S->C table `DAT_007114d0`, 0x01 → `0x45c8b0`: stores b[1] (difficulty), the u32 at +2, b[6] and b[7] (`FUN_0044dc70`/`dc80`/`dc90`, `FUN_0047a9a0`).
- `FUN_0044dca0` (24 bytes, no arguments, `ret`) reads that ladder byte back, and only when the game type at `0x7a0610` is 2 or 3. It subtracts 2 and, if the unsigned result is at most 1, returns the dword at `0x7a04f8`. Every other type returns 1. `FUN_0044dc90` is `mov dword [0x7a04f8], ecx` then `ret`. `FUN_0045c8b0` calls it at `0045c8cb` with ECX equal to the zero-extended byte at packet +7. This function has no assert. The source-file rows on either side are `GAME/Game.cpp` (`FUN_0044c890`, `FUN_0044e200`; `.\GAME\Game.cpp` is at `0x6d5d1c`). The dispatch at `0x44bc30` does not give types 2 and 3 a branch of their own. They fall through with the other client types. `tools/emu` on this binary: types 0, 1, 4, 6, 8 and 9 return 1 with the flag 0 or 1. Types 2 and 3 return the flag. The decompiler prints stack arguments here. The asm does not read them. At `004ec0e9` (`FUN_004ec090`) and `004a73e1` (`FUN_004a7354`) those pushes stay up, EAX is pushed next, then EDI, and `FUN_006538a0` takes all six (`ret 0x18`). The other calls are `004a7551`, `004a7583` and `004a75b8` in `FUN_004a74a0`, `004ecd5e` in `FUN_004eccf0`, `004ecfe4` in `FUN_004ecf50`, and `004ed1bf` in `FUN_004ed150`. `FUN_004ec090` sits between the `UI/SkillDesc.cpp` rows `FUN_004eb940` and `FUN_004ed570` (`.\UI\SkillDesc.cpp` at `0x6dbf24`).
- 0x02 → `0x45c910`: `JMP 0x477da0`, which **sends C->S `[6B]`** (1 byte).

### 4. Character upload (C->S 0x6c)

The client sends its save **right after 0x68, without waiting for a reply**. The call path is
`FUN_0044f360` → `FUN_0044e200` → `FUN_004781d0` (for game types 6, 7, 8 and 9).

| Off | Size | Field |
|---|---|---|
| 0 | 1 | 0x6c |
| 1 | 1 | chunk length n (0xff for every chunk but the last) |
| 2 | 4 | total save size |
| 6 | n | data |
| 6+n | 1 | one unused byte: the packet is n+7 bytes (0x106 for a full chunk) |

On the host (`FUN_0053f100`, case 0x6c):
- the total must be < 0x2000;
- the data goes to `FUN_0052db10` → `FUN_00538ce0(client id, data, n, total, 0)`.

`FUN_00538ce0` appends to client +0x17c. **If a chunk would run past the total, it's a fatal error in game.exe, and the whole host process dies.**
When the buffer reaches the total, it sets client flag +0x3d4 |= 8 and computes a checksum (`FUN_00531e30`).

### 5. Join act (C->S 0x6b)

On the host, `FUN_00530190` (SrvJoinAct) creates the player from the upload through `FUN_00539760`. That calls
`FUN_005345a0`, then `FUN_00534520`, then `FUN_00534330`. The checks:

- `FUN_00534330`: the save is at least 8 bytes, starts with magic 0xaa55aa55, and has a version of 0x5c or more (`FUN_0056b180`). Older versions go to `FUN_00534020`.
- `FUN_0056a090` checks the header:
  - size ≥ 0x14f;
  - the checksum at +0xc matches `FUN_00411130`;
  - the size at +8 equals the upload;
  - the version is 0x5c..0x60;
  - **the name at +0x14 equals the name in 0x68** (stricmp);
  - byte +0x28 ≤ 7; `FUN_00538620` then stores that class byte at client +0x8
    (`MOV [ECX+8],DL`; the save byte is loaded at `0056a16f` and passed in
    EDX at `0056a17a`).
  - client +0xa starts at 0; `FUN_00538630` copies the low word from save
    +0x24 into client +0xa. If bit 0 is set, game.exe clears it in both the
    save field and client +0xa, then returns 2 (`0056a187`..`0056a1a8`).
  Parse errors are mapped to a client reason through `DAT_006e1208`.
- `FUN_00539760` compares the character with the game:
  - a classic character in an expansion game → 0x17;
  - an expansion character in a classic game, or class > 4 in a classic game → 0x18;
  - a softcore character in a hardcore game → 0x13;
  - a dead hardcore character → 0x15;
  - a hardcore character in a softcore game → 0x14.

Any failure sends `[B4, u32 reason]` and drops the client.

No difficulty-access check turned up. `FUN_0056a090` reads bit 0x80 of save byte
0xa8+difficulty, but doesn't refuse on it. See the open questions.

On success, the host queues:

| Dir | Packet | Layout |
|---|---|---|
| S | `[03]` 12 bytes, load act | +1 act, +2 u32 game +0x7c (map seed), +6 u16 area (`FUN_0061ae80`), +8 u32 game +0x80 (`FUN_0053abe0` → `FUN_0053b390`, DL = 3) |
| S | `[53]` 10 bytes | three values from the act (`FUN_0061c330`), sent by `FUN_0053c900` from 0x53ac4f |

The state goes to 2 (`FUN_0052c210`). Then `FUN_005394a0` places the player in the act, and the state goes to 3
(0x53023c). Log: "[JOIN 5] %d clientid, SrvJoinAct: Added to game."

### 6. Start act

On a later server frame, `FUN_0052d440` handles each client in state 3 whose act is ready (`FUN_0061a460`). Log: "[JOIN 6] ... SCMD_STARTACT":

| Dir | Packet | |
|---|---|---|
| S | `[04]` 1 byte, "load complete" | DL = 4 at 0x52d510. Then the state goes to 4, and `FUN_0055df00`, `FUN_0052c410` and `FUN_0055b620` run |
| S | `[5A 02 04 ...]` event message, player joined, to everyone | built at 0x52d440 (id 0x5a, type 2, color 4, then the names) |

From state 4 on, the flush also runs `FUN_0052d980` and `FUN_0052da00`, which send the world updates. From here the stream is
the normal S->C game traffic: assign player 0x59, units, items and so on (network.md, and the S->C
packet research).

`FUN_0052c410` (`joined_act_corpse_sync`, names.tsv) runs on this path and walks the joined clients: for each client other than the one passed in EDX it builds two 0x5b packets with `FUN_0053c940` and, when the client's unit holds a corpse list at `+0x60`, sends scmd 0x8e per corpse entry whose id is not -1. Verified directly by `tools/emu/joined_act_corpse_sync.py` (--mutation-check, 2026-12-14).

### Summary

```
C: connect :4000
S: AF 01                 (raw)
C: 68 (37)               (raw, unframed from here on for all C->S)
C: 6C (262) x k, 6C (n+7)
S: [01 (8)][00][02]      (one compressed frame)
C: 6B
S: [03 (12)][53 (10)]...
S: [04] [5A ...] ...     (world)
C: 6D (13) every 5 s
```

## Live check (2026-09-30, a real 1.14d host on the LAN)

A stale-version join against an open TCP/IP game hosted by an unmodified
1.14d game.exe (the host in the Rogue Encampment):

| Step | Bytes |
|---|---|
| connect | `af 01` raw |
| C `[68]`, version 0x0d, token 1, class 0, name "Probe" | 37 bytes |
| S frame 1 | `04 05 46 9c` → decompressed `b4 10 00 00 00` |
| S frame 2 | `06 7a 09 a5 f5 c0` → decompressed `01 00 04 00 10 00 01 00` `00` `02` |

Confirmed: the 1-byte frame header (length including itself), the Huffman
table read from the user's game.exe, and B4 reason 0x10 for a bad version.
Not expected: after the B4 the host still flushed `[01] [00] [02]` before
closing (game flags 0x00100004: expansion 0x100000 plus bit 0x4, unexplained;
difficulty 0, expansion 1, ladder 0). So the refusal doesn't stop the game
queue's accept packets; a client must act on B4 and ignore what follows.
No character entered the host's game.

### Full join (same day, same host)

`tools/emu/join_live.py <save.d2s> [host]` joined with a real level-99 save
(`Mule_abcd.d2s`, 2516 bytes), stayed 15 s, left with `[69]`, and saved the
returned B3 chunks.

- In the world (`[04]`) 0.28 s after connect; socket closed by the host at 15.3 s.
- 295 packets, all split by game.exe's own size table (VA 0x730ae8) plus the
  variable rules: no desync, no unknown id.
- Order: `01 00 02`, C answers `6b`, then `59` (assign player) **before**
  `03`/`04`, then `aa 76 94 22 27 23 5e 28 29 0b 5f`, stats `1d/1e/1f`, items `9c/9d`.
- Histogram (id x count): 00x1 01x1 02x1 03x1 04x1 05x1 06x1 07x10 0bx1 0dx1
  15x2 1cx1 1dx19 1ex6 1fx9 20x5 22x2 23x4 27x1 28x1 29x1 48x3 51x24 53x1
  59x2 5ax1 5bx2 5ex1 5fx1 65x2 67x12 6dx19 75x1 76x2 7bx5 7ex1 7fx1 81x1
  8bx1 8cx2 8dx2 8fx3 94x1 95x1 96x1 9cx40 9dx26 9ex18 9fx2 a0x10 a8x4 aax13
  acx11 b0x1 b3x10.
- Leave: 10 B3 chunks (2516/2516 bytes), `B0`, then `05 06`, then close, as
  `FUN_005303d0` predicts.
- Save-back differs from the sent save in 13 bytes, all header:
  | Offset | Sent | Returned | Meaning |
  |---|---|---|---|
  | 0x0c | `8ee003a5` | `4e5607a5` | checksum |
  | 0x30 | `bba6e660` | `b642bd6a` | save timestamp |
  | 0xa8..0xaa | `00 00 84` | `80 00 00` | difficulty bytes: Hell act 5 → Normal act 1 (the host's game) |
  | 0xab | `7543c724` | `f221f26c` | map id → the host game's seed 0x6cf221f2 |

  Items, stats, skills, quests and waypoints came back byte-identical: the
  host rewrites only where the character last was.

## Keep-alive and timeouts

- **Ping** (C->S 0x6d, 13 bytes; `FUN_00477dd0`). The main loop (`FUN_0044efa0`) calls it, and it sends at most once every 5000 ms. Layout:
  - +1 u32 `GetTickCount()`;
  - +5 u32 `FUN_0044ce70() >> 1`;
  - +9 u32, a value read from a module's memory multiplied by 0xb640de41, i.e. an anti-cheat probe (the code multiplies by -0x49bf21bf). A zero there is fine for TCP.
- **Pong** (S->C 0x8f, 33 bytes: the id, then 32 zero bytes; `FUN_0053e020`). The host answers every ping
  (`FUN_0052c400` → `FUN_005389a0`), keeps a latency average, and stamps client +0x3d8.
- **The host has no idle timeout in TCP.** `FUN_0052d350` would drop a client after 45 s without packets, or 10 s in some states (its three rules and their fields: host-idle-timeout.md). But its condition requires `DAT_00883d50` ≠ 0, i.e. a realm. A TCP host drops a client only when 3 sends in a row fail (`FUN_0052e320`, `FUN_0052e110`), or when the client leaves.
- **Client timeouts** (`FUN_0044eec0`, only for remote types):
  - disconnect if the socket closes (`FUN_0052a640` = 0);
  - disconnect after 300000 ms from start when `DAT_007a0624` is set;
  - disconnect after 30000 ms from start (`DAT_007a05f8`, written only in `FUN_0044e200`) while `DAT_007a061c`, `DAT_007a0620` and `DAT_007a0624` are all 0 (S→C 0x04 sets `DAT_007a061c`, LAB_0045c9a3, so the game coming up ends this);
  - for types 7 and 9, disconnect as soon as `DAT_007a0618` = 0 (a `B0` or a failed connect).
- A game with nobody in it closes after 300000 ms (`FUN_0052fd90`).

## Leaving

- **Client**: sends C->S `[69]` (1 byte, `FUN_00477ee0`), from several callers (the menu, death, etc.).
- **Host** (`FUN_005303d0`):
  1. `FUN_0052ca10` (`host_save_each_player`, thiscall ECX the host): in an open game,
     saves each player. It walks the client list at `[param_1 + 0x88]` through the `+0x4a8`
     link and, for each client whose `client_player_unit` yields a live unit, calls
     `serialize`; with no GS interface (`DAT_00883d50` = 0) it stops at that save per client.
     The oracle `tools/emu/host_save_each_player.py` checks the walk and this dispatch; the
     broadcast branch behind `+0x28` awaits its own pass with that interface traced.
  2. Queue `[05]` (DL = 5).
  3. Send all remaining B3 save chunks (below).
  4. Queue `[06]` (DL = 6).
  5. Send `[B0]` right away (`FUN_0053b220`, mode 0: compressed, its own frame).
  6. Flush the game queue.
  7. `FUN_00539da0` removes the client and saves it again.
  8. `Sleep(100)` in open games.
  9. `FUN_0052b570` closes the socket.

  On the wire the order is: B3 chunks, then B0, then a frame with [05][06].
- **Socket loss**: the lib's disconnect callback injects `[70]`. The client record stays until
  sends fail 3 times. `FUN_0052caf0` then calls `FUN_00539da0`, which saves and removes it.
- **What the others read.** 0x5a, gold: event 3 after a leave, string 0xe3a "%s left our world..."; event 0 from
  `FUN_0052caf0`, the name and string 0xe37 " dropped due to timeout.". d2d's LAN host says the same
  (apps/d2d/session/lan_left.hpp): a joiner who said goodbye left, any other was dropped. The lines are
  checked by `tools/emu/host_session.py`.

### The client's leave flags

When the client leaves a game it runs one fixed sequence: send C->S 0x69
(`FUN_00477ee0`), clear the quit flag (`FUN_0044b880`, ECX 0), set the "we left"
flag (`FUN_0044c860`, ECX 1), set the leave flag (`FUN_0044d520`). Read at
`FUN_004b9210` subtype 0x17 (0x4b924b..0x4b9261), `FUN_004b4380` (0x4b4522..0x4b4539)
and `FUN_004b9180` (0x4b91be..0x4b91d4). `FUN_0044dd60` does the same
four steps inline, in another order (quit flag, we-left flag, 0x69, leave flag).

| Address | What | Evidence |
|---|---|---|
| `DAT_0070ee8c` (`FUN_0044b880`, `mov [0x70ee8c], ecx`) | The quit-program flag. `FUN_0044b8a0` (the game's run function) sets it to 1 at 0x44b946 before its state loop. After state 1 (shutdown: `FUN_004fa550` .. `FUN_0044bb80`) it tests it at 0x44b98a: nonzero returns 0 (and `DAT_007a0440` = 0); zero returns 3 for config +0x19 of 2, 3, 6 or 7, else 4, so the front end comes back up. Every caller read here passes 0 (0x4b91c3, 0x4b4527, 0x4b9250, 0x44dd60, 0x44e3f3): leaving a game goes back to the menus, it doesn't quit. | `python3 tools/ghidra/fn.py 0044b880`, `fn.py 0044b8a0`, `uv run --project tools/emu python tools/emu/disasm.py 4b9180` |
| `DAT_007a0674` (`FUN_0044c860`, `mov [0x7a0674], ecx`) | The "we left" flag: the client's own leave (C->S 0x69) has gone out. Set to 1 by the leave sequence (ECX 1 at 0x4b91cf, 0x4b4533, 0x4b9257), by `FUN_0044dd60` (0x44dd67) and by the message handler at 0x44e0b0 right after its `FUN_00477ee0` (0x44e0eb); set to 0 with `DAT_007a061c` at 0x44e366. Its getter (0x44c870, not a Ghidra function) has one caller, the code at 0x45ca60 (follows the S->C handler at 0x45ca30): in game types 7 and 9 with the flag clear it calls the disconnect `FUN_0044e380` with reason 8, i.e. a host-side end of the game that we didn't ask for is a disconnect with reason 8, and one we asked for isn't. | `python3 tools/ghidra/fn.py 0044c860`, `fn.py 0044e380`, `uv run --project tools/emu python tools/emu/disasm.py 45ca60 25` |

`FUN_0044dd60` (33 bytes, GAME/Game.cpp) runs that sequence inline: `xor
ecx, ecx`, then `FUN_0044b880` (ECX 0), `mov [0x7a0674], 1`, `FUN_00477ee0`,
`mov [0x7a0620], 1`, plain RET. Its one caller is `FUN_00482ef0` at 0x4832ca,
in the `[EBP-8] == 7` branch. Verified directly by
`tools/emu/leave_game_inline.py` (--mutation-check, 2026-12-16): the oracle
runs `set_quit_program` stock, hooks the send with a per-case answer, seeds the
three flag neighborhoods with decoy dwords and compares the call log (ECX, ESP
and the quit flag at the send), the echoed EAX and the final memory images
against a model. Seven mutants, each caught by the fixed cases.

### D2Win shutdown (`FUN_004fa550`)

The tail of both front-end runs and of the game's run function (callers
`FUN_004359d0` at its end, `FUN_00442150`, `FUN_0044b8a0` after state 1).
It takes no arguments and always returns 1. Its calls, in order (0x4fa550..0x4fa581):

| Address | What | Evidence |
|---|---|---|
| `FUN_004f9290` | Frees the leading nodes of the list at `DAT_007d55c0`. Does nothing, returns 1, when `DAT_007d55c4` is above 0 (signed, `jg`) or the head is null; `FUN_004fa550` zeroes `DAT_007d55c4` first. A node has its flags at +8 and its next link at +0x3c (the link `FUN_004f98e0` follows from `DAT_007d55bc`). Pass 1: while the head's flags lack bit 1 (mask dword 0x6ce268, value 1), save the next link, free the head with the debug free `FUN_0040b3c0(node, ".\Src\D2WinMain.cpp", 0x25a, 0)`, make the next link the head; a null head ends it. Pass 2 from the node that stopped pass 1: the same with bit 2 (mask dword 0x6ce26c, value 2) and line 0x263. It stops at the first node holding bit 2. Always returns 1. Also called at the end of `FUN_004f98e0` (the per-frame draw) when `DAT_007d55d8` is 0. | `python3 tools/ghidra/fn.py 004f9290`, `uv run --project tools/emu python tools/emu/disasm.py 4f9290` |
| `FUN_00507140` | Closes the front end's pentspin sprite: `FUN_004faae0` (CloseFile, mpq-archives.md) on the dword `DAT_0087e96c` (menu.md says `FUN_005070d0` loads it), then stores 0 there. No arguments, no return value. | `python3 tools/ghidra/fn.py 00507140`, `uv run --project tools/emu python tools/emu/disasm.py 507140` |
| `FUN_005015f0` | Releases the font table (`Src/D2WinFont.cpp` in `game-srcfiles.tsv`). Entries are 0x14 bytes, 14 of them: dword +0 at 0x841da8 + 0x14 * n, dword +4 at 0x841dac + 0x14 * n, until the pointer reaches 0x841ec4. Per entry: a non-zero +0 is closed with `FUN_004faae0` (CloseFile, mpq-archives.md) and zeroed; a non-zero +4 is freed with the debug free `FUN_0040b3c0(ptr, ".\Src\D2WinFont.cpp", 0x135, 0)` and zeroed. Then one more `FUN_004faae0` on the dword `DAT_00841da4`, set to 0. The other three dwords of an entry are not touched. Also called by `FUN_00456d80`. What loads the entries is not traced. | `python3 tools/ghidra/fn.py 005015f0`, `uv run --project tools/emu python tools/emu/disasm.py 5015f0` |
| `FUN_004f59a0` | A getter: `mov eax, [0x7c8cbc]`, no arguments. `FUN_004fa550` pushes 0x21 before the call and never pops it: the 0x21 is the count argument of `FUN_00506e00` (`ret 4`), and the getter's result goes to that function's ECX. It is the window handle: `FUN_004f90a0` passes the getter's result to `GetWindowRect` as the HWND. | `python3 tools/ghidra/fn.py 004f59a0`, `uv run --project tools/emu python tools/emu/disasm.py 4fa550` |
| `FUN_00506e00` | Removes a table of message handlers. ECX = the owner (a null ECX raises internal-error line 0x5a), EDX = the table, one stack dword = the count (`ret 4`); `FUN_004fa550` passes `DAT_007c8cbc`, 0x72dc48 and 0x21. The table is 33 entries of 12 bytes (kind, code, handler address). Per entry it calls `FUN_00506cf0(owner, kind, code, handler)`, which for a null owner raises line 0x30 and by kind calls `FUN_00420ab0` with a tag: kind 0 tag 0x534d5347, kind 1 0x534d5348, kind 3 0x534d5349, kind 2 0x534d534a (any other kind does nothing). `FUN_00420ab0` ends in `FUN_00426720(tag, object, code, handler)`, which looks the (tag, object) pair up in a hash (`DAT_00779300`) and unlinks the entry with that code, and that handler when non-zero, from its list (a critical section around it). Kind 0 with code 0x111, 0x101 or 0x100 raises lines 0x34, 0x35, 0x36 instead; the table has none. Entries of 0x72dc48 in order: kind 0 codes 0x200, 0xa0, 0x2a3, 0x201, 0x202, 0x204, 0x205, 0x102; kind 3 codes 0x8, 0x25, 0x27, 0x24, 0x23, 0x2e, 0x26, 0x28, 0x21, 0x22, 0xd, 0x52, 0x4e, 0x48, 0x1b, 0x9, 0x20, 0x11, 0x70, 0x4d; kind 0 codes 0x1c, 0x112; kind 2 codes 0x2c, 0x11; kind 0 code 0x20a. The mirror is `FUN_00506da0` (same arguments; null owner line 0x4d) calling `FUN_00506c40` (null owner line 0x13, lines 0x17..0x19 for the three window messages) per entry, which goes to `FUN_00420bf0`/`00420c10`/`00420c30`/`00420c50`; `FUN_004f8fe0` calls it with `FUN_004f59a0`, 0x72dc48 and 0x21 (0x4f8ff9..0x4f9011). That the 420bf0 family adds to the hash `FUN_00426720` removes from is not read. Verified directly by `tools/emu/handler_table_unlink.py` (--mutation-check, 2026-12-14). | `python3 tools/ghidra/fn.py 00506e00 00506cf0 00426720`, `uv run --project tools/emu python tools/emu/disasm.py 506e00`, table: `uv run --project tools/emu python -c "import sys; sys.path.insert(0,'tools/emu'); import emu; e=emu.Emu(); print([hex(e.r32(0x72dc48+4*i)) for i in range(99)])"` |

`FUN_004fa550` itself (0x4fa550..0x4fa581): store 0 in `DAT_007d55c4`; `FUN_004f9290`; `FUN_00507140`; `FUN_005015f0`; push 0x21; `FUN_004f59a0` (result to ECX); `mov edx, 0x72dc48`; `FUN_00506e00`; return 1. So it frees the D2Win list's leading nodes, closes the pentspin and the font table, then removes the 33 handlers. It reads no argument, and `FUN_00442150` and `FUN_004359d0` return other globals after it (`DAT_0077bda0`, `DAT_007795e8`). d2d: not ported (`git grep -n 004fa550 components apps tests` finds nothing); d2d has no handler registry to unwind.

### Who calls the shutdown and the window-handle getter

| Address | What | Evidence |
|---|---|---|
| `FUN_004359d0` | The front-end screen run (d2d: `apps/d2d/frontend/frontend.hpp:23` calls it the character-select init; only its tail is read here, and that reads the same, cited from the decompile, no oracle run). ECX = the record, kept in `DAT_007795d4`. Same frame as `FUN_00442150`: `FUN_004f8fe0` first, `FUN_004f90a0(1)` on each path, then the screen. The tail (0x4359d0 C lines after `LAB_00435c4a`): `FUN_004f9180(&LAB_004309b0)`, `FUN_004fa590(&LAB_00430bb0)`, `FUN_00515020`, a `Sleep(0)` loop while `FUN_00514fb0` is non-zero, `FUN_00515070`, `FUN_0042f480`, `FUN_0042ef50`, `FUN_00524e40`; it zeroes the six dwords at record +0xa5, +0xa9, +0xad, +0xb1, +0xb5, +0xb9; `FUN_004fa550`; returns `DAT_007795e8`. Its only reference is a data word at 0x70896c. d2d: it ports the screen's layout, not this shutdown (`frontend.hpp:23`, `scene.hpp:60` cite it for the init and the background draw). | `python3 tools/ghidra/fn.py 004359d0`, `python3 tools/ghidra/calls.py 004359d0` |
| `FUN_00442150` | ECX = a record pointer, kept in `DAT_0077bbd8`. Calls `FUN_004f8fe0` (the D2Win setup: font 1, pentspin load `FUN_005070d0`, the handler table `FUN_00506da0` on 0x72dc48 x 0x21), `FUN_004f90a0(1)` (resizes the window; failure prints "Failed to resize window... this is fatal!" and exits -1), `FUN_00441b70` (the screen itself: it clears `DAT_0077bda0`, reads the screen object at record +0x225 into `DAT_0077b09c`, null raises line 0xce7, and sets `DAT_0077bda0` to 4 when that object's method +0x68 returns 0), then `FUN_004fa550`. Returns `DAT_0077bda0`. Its only reference is a data word at 0x70cd14. The same shape as `FUN_004359d0`, which keeps ECX in `DAT_007795d4`, ends in `FUN_004fa550` and returns `DAT_007795e8`. | `python3 tools/ghidra/fn.py 00442150 004f8fe0 004f90a0`, `python3 tools/ghidra/calls.py 00442150` |
| `FUN_00451880` | ECX = a 0x10-byte window-message record: +0 a frame stamp, +4 the message, +8 wParam, +0xc lParam. Raises internal-error line 0x12a unless +0 equals the frame clock `FUN_0044da90` (`DAT_007a0498`). Then `FUN_00420b00(hwnd, message, wParam, lParam, &0, &0)` with the window handle from `FUN_004f59a0`: that dispatches through the handler hash. It looks up tag 0x534d5347 with (hwnd, message), and then, by message, tag 0x534d5348 with the low word of wParam for 0x111 (WM_COMMAND), 0x534d5349 with wParam for 0x100 (key down), 0x534d534a with wParam for 0x101 (key up); if the window is not `DAT_007792f4` it repeats once with window 0; message 0x82 also calls `FUN_00420a10`. So the kinds of the 0x72dc48 table (above) are: 0 any message, 1 a command id, 3 a key down, 2 a key up. The only caller, `FUN_004519c0`, walks a queue (`PTR_DAT_0070f7a0`: chunks of 500 records of 0x10 bytes, index at chunk +0x1f44, end index at +8000, next chunk at +0x1f48; line 0x189 if the index passes 499) and plays the records in order while their stamp is due, stopping at the first one that is not (none at all once the clock `FUN_0044da90` reaches `DAT_007a2774`, which also clears `DAT_007a2788`); who fills the queue is not traced. | `python3 tools/ghidra/fn.py 00451880 00420b00 004519c0`, `uv run --project tools/emu python tools/emu/disasm.py 451880` |
| `FUN_004519c0` | Void, no arguments: with `DAT_007a2788` set and `PTR_DAT_0070f7a0` pointing at a chunk, it reads the frame clock `FUN_0044da90`; once that reaches `DAT_007a2774` (signed) it clears `DAT_007a2788` and returns. Otherwise it walks the chunk's records in order, calling `FUN_00451880` on each whose stamp is due (`<=` clock), advancing the index at +0x1f44 per record and stopping at the first that is not; a chunk holds 500 records of 0x10 bytes (stamp at +0, end index at +0x1f40, next chunk at +0x1f48), and once the index reaches 500 with a next chunk present it points `PTR_DAT_0070f7a0` there. Only caller `FUN_0044efa0`. tools/emu/message_record_play.py walks it (names message_record_play) | `python3 tools/ghidra/fn.py 004519c0`, tools/emu/message_record_play.py |
| `FUN_00451f10` | No arguments, 12 bytes: `FUN_004f59a0`, then `FUN_00420360(hwnd)`, which calls `FUN_00426370(tag, hwnd)` for tags 0x534d5348, 0x534d5349, 0x534d534a, 0x534d5347 and returns 1. `FUN_00426370` finds the (tag, window) node in the handler hash and, under the critical section, pushes a new level on it: a 0x10-byte record allocated at `.\SOURCE\SEVT.CPP` line 0x11c, whose +0xc holds the node's previous list (`node[3]`), becomes `node[3]`; it sets `DAT_007792f8`. So handlers added from now on sit above the existing ones. Its only caller is `FUN_0044f360` (the game's run function), at line 46 of the C: after `GetVersionEx`, `FUN_00475df0` and `FUN_00483310`, before `FUN_004680b0`. | `python3 tools/ghidra/fn.py 00451f10 00420360 00426370`, `python3 tools/ghidra/calls.py 00451f10` |
| `FUN_00451f20` | The pair of `FUN_00451f10`: `FUN_004f59a0`, then `FUN_00420320(hwnd)`, which calls `FUN_004269c0(tag, hwnd)` for the same four tags. `FUN_004269c0` finds the node and reads the top level's +0xc (the level below): when it is 0 it calls `FUN_00426810(tag, window)`; otherwise it calls `FUN_00426210` and makes that lower level `node[3]` again. It sets `DAT_007792f8`. Its caller is the call at 0x44d569, in the unlisted function at 0x44d550 (`FUN_00475ef0`, `FUN_00468170`, `FUN_00451850`, `FUN_004794b0`, `FUN_00478a50`, `FUN_00451f20`, return 1), which is not in `game-functions.tsv`. What `FUN_00426210` and `FUN_00426810` do is not read. | `python3 tools/ghidra/fn.py 00451f20 00420320 004269c0`, `uv run --project tools/emu python tools/emu/disasm.py 44d550` |
| call at 0x460557 (`FUN_004f59a0`; inside a function whose start is not in `game-functions.tsv`, between `FUN_00460480` and `FUN_00460730`) | The getter's result goes to ECX of `FUN_00451db0` with EDX 0x711d40 and a pushed count of 4 (0x460555..0x460563). `FUN_00451db0` is the register side of the same shape as `FUN_00506da0` (null ECX line 0x153; per 12-byte entry `FUN_00451c70(code, handler)`); `FUN_00451e10` (null line 0x166) takes the same arguments to undo it, and the code runs `FUN_00451bb0(0x460490)` between the two (0x460568..0x460580). The table at 0x711d40: kind 0 code 0x201 handler 0x45fe30; kind 0 code 0x202 handler 0x45fed0; kind 3 code 0x1b handler 0x45ffb0; kind 3 code 0xd handler 0x45ff70, i.e. with the tags above a mouse-down, a mouse-up, and key-down 0x1b and 0xd for the span of that call. That `FUN_00451e10` undoes `FUN_00451db0` is by its shape; its body past the first entry is not read. | `uv run --project tools/emu python tools/emu/disasm.py 460540`, `python3 tools/ghidra/fn.py 00451db0 00451e10` |

### A whole stay, run

`tools/emu/host_session.py` (--mutation-check, 2026-12-30) gives a d2d client's bytes to the server's
packet handler `FUN_0053f100` with the join, the upload, the ping, the flush, the autosave and the leave
under it stock, and tests/test_host_session.cpp plays the same stays with `JoinSession`. Read there:

- The 0x69 counts only in client state 4 (`FUN_0052c8e0`): a leave sent while the game loads is ignored,
  and the client stays until its sends fail.
- `[70]`'s sibling 0x6e reaches `FUN_00530270` (a drop, 0x5a type 0) only when `FUN_0052cbe0` does *not* find
  the client's id, so it never drops one that is in the table.
- A leave saves everyone when the client is the host's own or game `+0x6a` isn't 0
  (`FUN_0052ca10`), so the leaver's save chunks are fresh.
- `FUN_0052e320` puts a frame that didn't go back at the queue's head and counts the failure at client
  `+0x1c4`; the third in a row runs `FUN_0052caf0` with type 0. In an open game at most three queued
  frames go out a flush.

## Save-back (S->C 0xb3)

In an open game the **host** writes the joiner's save and sends it back. The joiner stores it
on its own disk.

- **Serialize** (`FUN_00532400`). For game +0x6a = 1 or 2 it calls `FUN_00532340`:
  1. `FUN_00569ad0` writes the .d2s into an 8 KB buffer.
  2. `FUN_00538ce0` stores it in client +0x17c.
  3. `FUN_00538f80` sets flag +0x3d4 |= 0x10.

  Single player (type 3) writes the file straight away instead (`FUN_00532240`). The callers are:
  - leaving (`FUN_00539da0` → `FUN_0052c900`, the player and everyone else);
  - `FUN_0052ca10`;
  - `FUN_0052e2a0` (every player; drains the chunks at once);
  - `FUN_0052e9c0`, `FUN_00534630`, `FUN_0057fca0`.

  The callers' events: `FUN_0052ca10` is the autosave (below), the first step of a leave
  (`FUN_005303d0`) and the end of the idle sweep; `FUN_0057fca0` is a player's death. The rest is not
  traced.
- **The autosave.** The server's frame `FUN_0052d440` tests game `+0xa8`, the game's frame, before
  anything else (0x52d453..0x52d4bd): on every multiple of 0x2000 (327.68 s), unless the idle sweep
  `FUN_0052d350` dropped a client that frame, `FUN_0052ca10` saves every client's player, in single
  player too. d2d: `autosave_due` (apps/d2d/session/autosave.hpp) after the frame's ticks, then
  `ClientSession::save`, which sends each LAN joiner's. Oracle `tools/emu/autosave_frames.py`
  (--mutation-check, 2026-12-30), test tests/test_autosave.cpp on its frames.
- **Send** (`FUN_0052e110`, from each flush when `FUN_00538fc0` finds flag 0x10 set and a buffer):
  one chunk every 6th call. The counter is at client +0x184 and reloads to 5. Each chunk is sent with `FUN_0052b330(0, ...)`:

  | Off | Size | Field |
  |---|---|---|
  | 0 | 1 | 0xb3 |
  | 1 | 1 | n (≤ 0xff) |
  | 2 | 1 | 1 on the first chunk (offset 0), else 0 |
  | 3 | 4 | total size |
  | 7 | n | data |

  When the whole buffer has gone out, `FUN_00538f10` clears it. After three send failures the client is dropped.
- **Client** (`FUN_0045c850`, case 0xb3 → `FUN_0045c620`):
  - reassembles the chunks in `DAT_007a5224`, starting over on a first-chunk flag;
  - when the byte count reaches the total, calls `FUN_0045c520`.

  `FUN_0045c520` checks that the magic is 0xaa55aa55 and that there are ≥ 0x82 bytes (≥ 0x14f for version ≥ 0x5c). It copies the status word into the client's character. Then it writes `<save dir><name>.d2s` with fopen "wb".
  There is no checksum check on the client side.

## Other system packets (S->C, client `FUN_0045c850`)

| Id | What |
|---|---|
| AF | connect accepted (`DAT_007a0618` = 1); `AF 81` is the custom Huffman table |
| B0 | refused, or leave done (`DAT_007a0618` = 0, which leads to a disconnect) |
| B2 | 0x35 bytes (`FUN_0053b1b0`: a name and two u16); not traced |
| B3 | save chunk (above) |
| B4 | `[B4, u32 reason]`: every reason 1..0x1a calls `FUN_0044e380` (disconnect, with a message per reason) |

## Create game (C->S 0x67, 46 bytes; the host's own client)

A d2d host needs this later. `FUN_00477ca0` builds it, called from `FUN_0044f360` when the type is not 3, 7 or 9, with ECX = 0x7a05dc
(the game name is the host character's name) and EDX = `FUN_0047a990()`.

`tools/emu/logon_tcpip_packet.py` runs its own code under an emulator against a
model of the disassembly (2026-12-14): the type byte maps from `DAT_007a0610`,
the class/flag byte comes from `FUN_0047aa20` under `game_flags_bit8` or from
`DAT_007a0522`, the language from `FUN_00525150`, the config fields read from the
object at `DAT_007a0438` (+0x209 defaults to 4 then OR 0x100000) and the send is
`FUN_0052ae50(0x2e, 0, buf)` with the two counters at `DAT_007a6af8`/`0x7a6b00`
gaining 0x2e and 1. The builder copies `DAT_007a05c4`'s character name into offset
0x15 last, so a long name overwrites the config fields it spans; the host-side
check in `FUN_0052c330` (terminated strings, +0x29 < 0xf) catches that on arrival.

| Off | Size | Field |
|---|---|---|
| 0 | 1 | 0x67 |
| 1 | 16 | game name |
| 0x11 | 1 | game type: 3 single, 1 for type 6, 2 for type 8 (→ game +0x6a) |
| 0x12 | 1 | class |
| 0x13 | 1 | config +0x20d |
| 0x14 | 1 | difficulty, config +0x210 (→ game +0x6d) |
| 0x15 | 16 | character name |
| 0x25 | 2 | config +0x207 |
| 0x27 | 4 | game flags, config +0x209 (4, plus 0x800 hardcore, plus 0x100000 expansion; `FUN_00434a00`) |
| 0x2b | 1 | config +0x20e |
| 0x2c | 1 | config +0x20f |
| 0x2d | 1 | language |

The host checks it in `FUN_0052c330` (strings terminated, +0x29 < 0xf, flags & 6) and creates the game in `FUN_00530bf0`.
Then the same 01/00/02 sequence follows. The host's own client also uploads its save (type 8 is in
`FUN_0044e200`'s list).

## What d2d needs

Estimates assume the S->C game packet decoders are done separately (see network.md).

1. **TCP client transport** (about 150 lines, half a day):
   - a socket to host:4000 on a thread or a poll loop;
   - phase 1 raw until `AF xx` (xx ≠ 0), then 1-/2-byte length frames;
   - C->S sent raw.

   Use TCP_NODELAY. The packets are small and the server sets it on its side.
2. **Huffman codec** (about 120 lines plus a test, half a day). The build, encode and decode steps as above.
   Load the lengths from game.exe at runtime (VA 0x7076c0) and check that the Kraft sum is 1. Also handle `AF 81`.
   The test is a golden round trip against tools/emu (`FUN_0040b1b0`/`FUN_0040b260`) and needs no game data in the repo.
3. **Splitter** with the S->C size table (about 80 lines, 2 hours). Read the u32 table
   `DAT_00730ae8` from game.exe too, or hand-code the ~180 sizes plus the 13 variable rules
   above. A wrong size desyncs everything after it, so it needs a check that
   decodes a whole captured session.
4. **Join state machine** (about 200 lines, 1 day):
   - send 0x68, with version 0x0e, token 1, the class and the exact save name;
   - stream the .d2s as 0x6c chunks right away (0xff each, total < 0x2000);
   - on `02`, send 0x6b;
   - handle 01/03/04 (difficulty, flags, act, map seed);
   - B4 reasons → UI text;
   - ping 0x6d every 5 s;
   - 0x69 on leave.
5. **Save-back** (done): `JoinSession` reassembles B3 and hands each whole save over once;
   d2d writes it through `CharacterStore::save_bytes` (it must parse as the same character with
   a good +0xc checksum;
   a .bak the first time; temp file + rename). Live: the host sends it on leave, 2531 bytes,
   the 13 header bytes above changed.

Later, for a d2d host:
- the listen side (port 4000, AF 01 raw on accept);
- the C->S size table;
- 0x67 and 0x68 checks that answer with the same B4 codes;
- the 01/00/02 → 6B → 03/53 → 04 sequence;
- saving through B3.

That is roughly 2–3 days on top of the server work in multiplayer.md.

### Risks

- **A mis-sized 0x6c can kill the host process.** A chunk past the declared total is fatal in
  `FUN_00538ce0`, and the whole host dies, the daughter's game included. d2d must send exactly `total`
  bytes.
- **The S->C stream must decode exactly.** One wrong size in the splitter corrupts every
  packet after it. Nothing resynchronizes inside a frame.
- **The save must pass the host's full .d2s loader.** That covers the checksum, the version 0x5c..0x60 and every item.
  A d2d-written .d2s that game.exe can't read gets a B4 and no join.
- **Save ownership.** The host overwrites the joiner's file through B3 at every save. If d2d's
  client doesn't write it back, progress made in her game is lost.

### Open questions

- Is there a difficulty or act access check (Nightmare or Hell for a character that hasn't unlocked it)?
  `FUN_0056a090` reads bit 0x80 of save[0xa8 + difficulty] and doesn't refuse; `FUN_0056b180`'s
  sub-parsers were not read.
- The 30 s client timeout in `FUN_0044eec0`: `DAT_007a05f8` is written only once, and
  `DAT_007a061c` is what keeps a long game alive: S→C 0x04's handler sets it (collision.md,
  "What keeps a walk to a unit going"). `DAT_007a0620` is the leave flag (quests-act4.md).
  Read from the code, not watched live.
- What +0x13, +0x25, +0x2b and +0x2c in 0x67 mean (config +0x20d, +0x207, +0x20e, +0x20f), and what the u32 at +1 of 0x68 means.
- The game events that trigger an in-game save (callers of `FUN_00532400`).
- Where B2 is sent, and whether TCP ever sends it.
- `FUN_006c3360`, the other listen path picked by `FUN_00410960`, is the I/O completion port path: qserver.md "The NT path".

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_0044b7a0` | the launch record's address | starts the picked character from CharSelectUI (apps/d2d/main.cpp): no launch record |
| `FUN_0044bba0`, `FUN_0044da30` | flags of leaving, quitting and the last act's end, and their reads | its own loop runs the game (apps/d2d/main.cpp): no run states |
| `FUN_0044bd20` | the loading screen's step: one packet pumped, done when 0x7a0618 clears or 10,001 ms after the start | reaches a game host through TcpConnection and JoinSession (components/net), single player through LocalTransport: no connect thread, no packet queues |
| `FUN_0044c6e0` | both packet queues emptied once the game's left | its NetGame applies each packet as it arrives (netgame.cpp): no per-unit queue |
| `FUN_0052b780`, `FUN_0052b810` | game.exe's client link: connect thread, socket send, 500 ms lag queue, close | reaches a game host through TcpConnection and JoinSession (components/net), single player through LocalTransport: no connect thread, no packet queues |
| `FUN_0052c030`, `FUN_0052c060`, `FUN_0052c110`, `FUN_0052c170`, `FUN_0052c320` | the 1024 game slots 0x882d34: get, set, allocate, the table pointer, the server's stop | its host runs one game, its World, on one thread: no table of games, no keys, names or locks |
| `FUN_0052f6e0`, `FUN_00534650` | the server's hash table of games (0x883d38): lookup, insert, grow, unlink, next key, lock, close, list; touches no game rule | its host runs one game, its World, on one thread: no table of games, no keys, names or locks |
| `FUN_005378e0`, `FUN_00537970`, `FUN_005379a0` | reads / writes / links one field of the 0x518-byte client record, or walks its lists | its host keeps each joined client in Host::Client (components/net/lan.hpp) and the player's act, class and name in the World: no client record, id or name tables |
| `FUN_0053f4b0`, `FUN_0053f5d0`, `FUN_0053fca0`, `FUN_0053fce0` | makes or reads the game's flag word; difficulty, expansion and hardcore are World fields. Bit 2 (arena) comes only from -arena | its host runs one game, its World, on one thread: no table of games, no keys, names or locks |
| `FUN_00564250`, `FUN_005642e0`, `FUN_00564340`, `FUN_00564400`, `FUN_00564460`, `FUN_00564a00` | Task.cpp: the 32 locked timer queues that share the server's games between worker threads (rings at 0x88c788, locks 0x88c7a8) | its host has one thread |
| `FUN_0061a550`, `FUN_0061a5a0` | a room's client pointer array checked and bubble-sorted | its host keeps each joined client in Host::Client (components/net/lan.hpp) and the player's act, class and name in the World: no client record, id or name tables |

Game.cpp and Clients.cpp, read in game.exe 2026-12-30:

| Functions | What | In d2d |
|---|---|---|
| `FUN_0044ce60`, `FUN_0044ce70` | the last ping's round trip `DAT_007a04a4` (the overlay, and a few subtiles on our own player's tolerance, 0x480574) and its average, halved into the next 0x6d | measures none; its own player goes back to the host's spot by its own rule (session/walk.cpp) |
| `FUN_0044dc80` | `DAT_007a04f4` := ECX, 0x01's expansion byte (0x45c8b0); the end and credits screens read it | the character's save and `NetGame::game_flags` |
| `FUN_0044e040` | whether a (start, length) pair of ticks still runs; `0x7a0684`'s is the time the disconnect message stays up | character select shows the reason (`lan_lost`, NetGame) |
| `FUN_0052c8e0`, `FUN_0052cbe0` | the gates of 0x69 (client state 4) and 0x6e (the id not in the table) | `Host::Client`'s `joined` and `leaving` |
| `FUN_0052d720` | the frame-rate sample | none kept |
| `FUN_0052d7b0` | per act: when the time of day changed (`FUN_0061c040`), 0x53 to each client in state 4 there, and `FUN_0055fde0` for every player | the day in each View. What `FUN_0055fde0` refreshes on the player's items isn't checked against d2d |
| `FUN_0052dfb0`, `FUN_00538410` | a unit's remove (0x0a) and add packets to a client that has its room | whole Views |
| `FUN_0052e320`, `FUN_0052e440`, `FUN_0052fd90` | the flush: every 40 ms each client's queue, three frames at most, the third failed send in a row drops it; a game empty for 300 s closes | `lan_publish` each tick; a failed or silent connection is `Host::Event::Left`; the host plays, so its game is never empty |
| `FUN_0052e9c0` | closes every game: B0 to each client, the save, its chunks, the client off | `ClientSession::save`, then `Host`'s Bye as it closes |
| `FUN_005300f0`, `FUN_00530270` | the library's lost connection: the client saved and off; 0x6e's drop | `Host::Event::Left`, then `lan_remove` |
| `FUN_00530bf0` | the host's own game made: record, name, difficulty, expansion and ladder flags, its client, act and start | `World::new_game` and `lan::Host::listen` |
| `FUN_00537d10`, `FUN_00537fd0` | the nearest players for 0x16 | every View has the players |
| `FUN_005387f0` | whether a client is on a unit's room's list | whole Views |
| `FUN_00538f80`, `FUN_00538fc0` | the save sender's start and whether there is one to send | `Host::send_save`, whole |
| `FUN_00539360`, `FUN_005393f0` | a ring of five frames at which `FUN_0054cc40` resynced a client's walk | the host walks its players from their orders |
| `FUN_00539a30` | a client's record, 8 a game | `Host::poll` seats `kMaxClients` |
| `FUN_00539da0` | a client off: saved with everyone else (`FUN_0052c900`), off the lists, 0x5c to the others, its unit out of the party, its pets, quests, town and trade, then freed | `lan_remove` and `World::leave` |
