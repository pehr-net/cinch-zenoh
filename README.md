# cinch-zenoh

The messages two [Zenoh](https://zenoh.io) nodes exchange to open a session, keep it and close it, read
and written in Cinch. There is no networking. It ports that part of Eclipse Zenoh 1.10.2's Rust crates
`zenoh-protocol` and `zenoh-codec` (cc8398026, taken under Apache-2.0). It is one of the Cinch Ports.

**An independent port, owned by Pehr Anderson, in deference to the upstream authors.** It is not
affiliated with or endorsed by the Eclipse Foundation, the Eclipse Zenoh project, ZettaScale or the Cinch
project. Where this library misreads a message, the bug is ours.

## Status

As of 2026-12-25 the reader and the writer build with Stage 3, Cinch's self-hosted compiler, and pass their
67 tests. Built as packages, they give the same right answers from Rust and Python in 74 cases, and 16 MiB
in one call does not end a caller's process whose stack is 2 MiB. Proved, over the whole of the reader and
the writer: every byte access is in bounds, no input reaches a trap, and every loop ends; and that an
integer written reads back as itself. Running out of memory or stack is outside these claims, and whole
messages reading back as written is tested, not proved.

Two other implementations read the same 240,034 batches, and what this library writes of them, and neither
disagrees where the two can be compared (`conformance/result.json`): Zenoh's own codec, the Rust crate
`zenoh-codec` 1.10.2, whose source this library follows, and **zenoh-pico 1.10.2, written apart from it in C**.
zenoh-pico is laxer, and takes messages that this library and the Rust crate refuse; "Where it differs from
others" lists them. Do not depend on this library yet.

## Scope

| Message | Number | What it is for | State |
| --- | --- | --- | --- |
| InitSyn, InitAck | 1 | Say who a node is, what sizes it takes, and hand over a cookie | Read and written, tested |
| OpenSyn, OpenAck | 2 | Return the cookie, and agree a lease and a first frame number | Read and written, tested |
| Close | 3 | End a link or a session, with a reason | Read and written, tested |
| KeepAlive | 4 | Hold a lease when there is nothing else to send | Read and written, tested |
| The length before a batch | | Two bytes, little-endian, where the link is a stream such as TCP | Read and written, tested |

### Not covered

A message in the first three rows is refused as `NotCovered`, never as malformed. The rest is not recognised
at all.

| Not covered | What it is | Plan |
| --- | --- | --- |
| Frame (5), Fragment (6) | What carries data once a session is open | Next |
| Interest, ResponseFinal, Response, Request, Push, Declare, OAM (25 to 31) | Network messages, inside a Frame, or bare on a low-latency link | As soon as Frame reads |
| Join (7), OAM (0) | Joining a multicast group; maintenance | Later |
| Put, Del, Query, Reply, Err | What a network message carries | After the network messages |
| Scout, Hello | Finding nodes, outside any session. **They share the numbers 1 and 2 with Init and Open**, and only the socket a message came by tells them apart, so never hand one to this reader | Later |
| What is inside an extension: authentication, multilink, shared memory, region names | Given as bytes or a number, unread | Later |
| The byte before a batch when compression was agreed, and LZ4 | | Later |
| Serial links' framing and checksum | | Not planned |
| Networking, TLS, QUIC, the exchange itself (which message may follow which) | | Not planned |

`zenoh/read` and `zenoh/write` are what a program imports, with `zenoh/message` for the messages.

## Reading

`read-batch` takes a span of bytes and gives its messages in order, or the reason it refused the batch.
`read-message` gives the first message and what follows it. For a stream, `batch-need` says how many bytes
must have come for the first batch to be whole, and `stream-batch` finds it.

- **Nothing is copied.** An identifier, a cookie and an extension's bytes are spans of the input, good until
  it changes.
- **A length in a message takes no memory.** It is tested against the bytes left before a span is made of it.
  What a call keeps grows with the bytes there are: one small record for each message and each extension,
  and each of those is a byte at least.
- **Extensions are kept in order, unknown ones too.** Upstream marks none of the extensions of these messages
  as one a reader must understand, so one so marked is unknown, and the message is refused.

Writing refuses a message that would not read back as it was: a field out of its range, a cookie where the
message has no place for one, an identifier ending in 0, more than 65535 bytes.

## Where it differs from others

Read from the two sources at their pins, and run beside this library (`run.py conformance`).

| Input | Here | zenoh 1.10.2 (Rust) | zenoh-pico 1.10.2 (C) |
| --- | --- | --- | --- |
| A first frame number above 32 bits | Kept whole | Cut to 32 bits | Kept, where a size has 64 bits |
| Extensions after a Close | Read | Read, and dropped | Not read: they are left where the next message would start |
| An extension of the reserved kind | Refused | Refused | Taken as one without a body |
| An identifier of zeros only | Refused | Refused | Accepted |
| A role of 3 | Refused | Refused | Accepted |
| A cookie above 65535 bytes in an InitAck | Refused | Refused | Accepted |
| An extension sent twice | Both kept; `find-ext` gives the last | The last | The last, of the one kind it keeps |
| The patch version, above 255 | Kept whole | Cut to 8 bits | Cut to 8 bits |
| A lease in milliseconds that is whole seconds | Written as it is | Written in seconds | Written as it is |

Zeros at an identifier's end are no part of it: zenoh-codec reads `ff 00` as the identifier this library does.

## Checks

- `tests/session.cinch`: each message's bytes by hand from upstream's layouts, each refusal by its code,
  integers at both edges of every length, and messages built, written and compared.
- `conformance/routes/`: the cases both packages are called with, written by `conformance/route-cases.py`.
- `run.py conformance`: this library against `zenoh-codec` and zenoh-pico, over the cases above, batches of the
  crate's own random messages (new ones in each run), the same with one byte changed, added, taken out or cut
  off, and 200,000 of random bytes that begin as a session message does. Each judge must agree on whether a
  batch is good, and must read the same messages in what this library writes again. zenoh-pico's reading is
  compared with every extension's header and body, and with frame numbers whole.
- **Each judge is judged.** It is given false answers: a field, an extension or a message changed or left out, a
  good batch refused, a bad one accepted. The run fails when a judge takes one it can see (22 of 22 refused).
- **Not compared, and counted as skipped:** batches that hold a kind this library does not read; for zenoh-pico,
  a batch from its first Close with extensions, which it does not read, and a batch it takes and this library
  refuses, for a role of 3, an identifier of zeros, a reserved extension body or a cookie above 65535 bytes. The
  Rust crate refuses the batches of that last sort too, and reads the Closes as this library does. The reason for any other refusal is not compared.
- Both judges come from one project, so a mistake in the layout they share would pass both. The Python package
  `eclipse-zenoh` runs the Rust crates, so it is no judge, and only something to compare speed with.

## Claims proved

1. **No message, however malformed, makes the reader read out of bounds, trap or fail to end**
   (`parser/bounds`, `parser/no-fault`, `parser/terminates`, checked by `proofs/parser-check.cinch`).
2. **An integer reads back as the number written**, at every length from 1 to 9 bytes
   (`parser/round-trip`, `proofs/round-trip-check.cinch`). Whole messages are tested, not proved.

That a length in a message sets no memory is read from the source and tested, not proved: Cinch's types do
not say what a function allocates. Running out of memory or stack is outside every claim. `port.json` has
each claim in full, and what each one rests on. `proofs/false/` has versions that must be refused.

## From Rust and Python

`validate`, `normalize` and `stream_batch_len` ([docs/package-readme.md](docs/package-readme.md)). Reading a
message's fields from either language is not offered yet.

## Licence

Apache-2.0 (`LICENSE`). `NOTICE` credits Eclipse Zenoh and names what was copied from our own ports.
