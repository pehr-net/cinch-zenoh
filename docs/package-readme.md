# cinch-zenoh

Checks and rewrites the messages two [Zenoh](https://zenoh.io) nodes exchange to open, keep and
close a session: Init, Open, Close and KeepAlive. The library is written in
[Cinch](https://github.com/iand675/cinch) and called from Python or Rust as an ordinary package.
The package carries the compiled library, so calling it needs no Cinch compiler. There is no
networking in it.

Each function takes one byte string.

## Python

```python
import cinch_zenoh

cinch_zenoh.validate(batch)            # None, or raises when it is not a batch of those messages
same = cinch_zenoh.normalize(batch)    # bytes
need = cinch_zenoh.stream_batch_len(received)   # int
```

A refusal raises `cinch_zenoh.CinchError`, whose `code` says why.

## Rust

```rust
cinch_zenoh::validate(&batch)?;
let same: Vec<u8> = cinch_zenoh::normalize(&batch)?;
let need: i64 = cinch_zenoh::stream_batch_len(&received);
```

The same functions with the same `code` in `Error`.

## What each does

- `validate` accepts a batch in which every message is one of the four, whole and well formed.
- `normalize` reads the batch and writes it again: integers and identifiers in their shortest
  form, reserved bits 0, and sizes left out where they are the defaults.
- `stream_batch_len` is for a link that is a stream, such as TCP, where two bytes before each
  batch hold its length. It says how many bytes must have come for the first batch to be whole,
  those two included, and 2 until those two are there. It refuses nothing.

**Known fault: `stream_batch_len` copies everything it is given to read two bytes.** Called once for each batch on one
large buffer of short batches, it costs far more than the buffer's size: walking 1 MiB of 3-byte batches would
copy some 180 GB in all (calculated, not timed). A sender can bring this about, so until it is repaired, pass only the
first two bytes of the batch, or as many as have come: `stream_batch_len(received[at:at + 2])` in Python,
`stream_batch_len(&received[at..received.len().min(at + 2)])` in Rust, `at` being where the batch begins. The answer is the same. A program in Cinch, which calls `batch-need`, is not affected.

## Codes

| code | why the call was refused |
| --- | --- |
| 1 | the input ends early |
| 2 | a message number Zenoh does not define |
| 3 | a message this library does not read, such as Frame, Fragment or Join; the bytes may be good |
| 4 | the reserved role |
| 5 | an identifier of zeros only |
| 6 | an extension's body of the reserved kind |
| 7 | an extension that must be understood, and is not known |
| 8 | a cookie or an output longer than 65535 bytes |
| 9 | a batch with no message in it |

## Limits

Session messages only: what carries data once a session is open is not read yet. Scout and Hello
have the same numbers as Init and Open and come by another socket, so never pass one here. A
message's fields cannot be read from Python or Rust yet. The built library is for Linux on x86-64.

Not affiliated with or endorsed by the Eclipse Foundation, the Eclipse Zenoh project or ZettaScale.
