//! This library judged by Zenoh's own codec, zenoh-codec.
//!
//!     zenoh-judge make FIXED BATCHES            the batches to read: FIXED's, then random ones
//!     zenoh-judge check BATCHES ANSWERS RESULT  the testee's answers judged; the counts to RESULT
//!
//! A file of batches is records of a little-endian `u32` length and that many bytes. The testee
//! (testee.cinch) answers each with a record whose first two bytes are its codes: whether it
//! accepts the batch, and whether it writes it again; the rest is what it wrote.
//!
//! The codec gives no reason for a refusal, so only this library's code for "not read here" is
//! judged. It drops an extension it does not know, and chooses the unit of a lease itself, so two
//! forms of a batch are compared by reading both with the codec: they must give equal messages. An
//! extension it drops is therefore not compared.

use std::collections::BTreeMap;
use std::error::Error;
use std::fs;

use zenoh_codec::{RCodec, WCodec, Zenoh080};
use zenoh_protocol::transport::TransportMessage;

const NOT_READ_HERE: u8 = 3;
const TOO_LONG: u8 = 8;
const LONGEST: usize = 65535;

/// The kinds this library reads: Init, Open, Close and KeepAlive.
fn session(header: u8) -> bool {
    (1..=4).contains(&(header & 31))
}

/// A kind Zenoh defines that this library does not read: OAM, Frame, Fragment, Join, and the
/// network messages.
fn elsewhere(header: u8) -> bool {
    matches!(header & 31, 0 | 5..=7 | 25..)
}

enum Next {
    Message(Box<TransportMessage>),
    End,
    Elsewhere,
    Refused,
}

fn next(rest: &mut &[u8]) -> Next {
    match rest.first() {
        None => Next::End,
        Some(&h) if elsewhere(h) => Next::Elsewhere,
        Some(_) => match Zenoh080::new().read(rest) {
            Ok(m) => Next::Message(Box::new(m)),
            Err(_) => Next::Refused,
        },
    }
}

/// The messages of a batch, up to its end or to what the codec does not read there.
fn read(mut rest: &[u8]) -> (Vec<TransportMessage>, Next) {
    let mut all = Vec::new();
    loop {
        match next(&mut rest) {
            Next::Message(m) => all.push(*m),
            stop => return (all, stop),
        }
    }
}

/// How the answer fares, by the section of the result it counts in. The codec's verdict is on the
/// whole batch: a good message before a bad one is a batch refused.
fn judge(batch: &[u8], answer: &[u8]) -> Result<&'static str, (&'static str, String)> {
    let (accepts, writes, out) = (answer[0], answer[1], &answer[2..]);
    let (messages, stop) = read(batch);
    match stop {
        Next::Elsewhere if accepts == NOT_READ_HERE => return Ok("not read here"),
        Next::Elsewhere => return Err(("not read here", format!("code {accepts}"))),
        Next::Refused if accepts != 0 => return Ok("refused"),
        Next::Refused => return Err(("refused", "accepted here".into())),
        _ if batch.is_empty() && accepts != 0 => return Ok("refused"),
        _ if accepts != 0 => return Err(("accepted", format!("refused here with {accepts}"))),
        _ if writes == TOO_LONG && batch.len() > LONGEST => return Ok("accepted, too long to write"),
        _ if writes != 0 => return Err(("accepted", format!("not written here: {writes}"))),
        _ => {}
    }
    let (again, stop) = read(out);
    if !matches!(stop, Next::End) {
        return Err(("accepted", "what was written is refused".into()));
    }
    if messages.len() != again.len() {
        return Err(("accepted", format!("{} messages read, {} written", messages.len(), again.len())));
    }
    match messages.iter().zip(&again).find(|(m, w)| m != w) {
        None => Ok("accepted"),
        Some((m, w)) => Err(("accepted", format!("read as {m:?}, written as {w:?}"))),
    }
}

/// xorshift64*, so that the batches made from bytes are the same in every run.
struct Random(u64);

impl Random {
    fn below(&mut self, n: usize) -> usize {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        (self.0.wrapping_mul(0x2545_F491_4F6C_DD1D) >> 33) as usize % n
    }
    fn byte(&mut self) -> u8 {
        self.below(256) as u8
    }
}

fn record(out: &mut Vec<u8>, bytes: &[u8]) {
    out.extend((bytes.len() as u32).to_le_bytes());
    out.extend(bytes);
}

fn records(mut file: &[u8]) -> Vec<&[u8]> {
    let mut all = Vec::new();
    while let Some((n, rest)) = file.split_first_chunk::<4>() {
        let (one, rest) = rest.split_at(u32::from_le_bytes(*n) as usize);
        all.push(one);
        file = rest;
    }
    all
}

/// Batches of one to four of the crate's random messages, each also with one byte changed, taken out
/// or put in, or cut short; and batches of random bytes that begin as a session message does.
fn make(out: &mut Vec<u8>) -> Result<(), Box<dyn Error>> {
    let mut r = Random(0x5EED);
    for _ in 0..20_000 {
        let mut batch = Vec::new();
        for _ in 0..=r.below(4) {
            let message = loop {
                let mut one = Vec::new();
                let m = TransportMessage::rand();
                Zenoh080::new().write(&mut one, &m).map_err(|_| "the codec does not write its own message")?;
                if session(one[0]) {
                    break one;
                }
            };
            batch.extend(message);
        }
        record(out, &batch);
        let at = r.below(batch.len());
        match r.below(4) {
            0 => batch[at] ^= 1 << r.below(8),
            1 => drop(batch.remove(at)),
            2 => batch.insert(at, r.byte()),
            _ => batch.truncate(at),
        }
        record(out, &batch);
    }
    for _ in 0..200_000 {
        let mut batch = vec![(r.below(8) << 5 | (1 + r.below(4))) as u8];
        for _ in 0..r.below(40) {
            let small = r.below(2) == 0;
            batch.push(if small { r.below(8) as u8 } else { r.byte() });
        }
        record(out, &batch);
    }
    Ok(())
}

fn check(batches: &[&[u8]], answers: &[&[u8]]) -> (bool, String) {
    let mut sections: BTreeMap<&str, (usize, usize)> = BTreeMap::new();
    let mut faults: BTreeMap<String, usize> = BTreeMap::new();
    for (batch, answer) in batches.iter().zip(answers) {
        let (section, fault) = match judge(batch, answer) {
            Ok(section) => (section, None),
            Err((section, why)) => (section, Some(why)),
        };
        let count = sections.entry(section).or_default();
        count.1 += 1;
        match fault {
            None => count.0 += 1,
            Some(why) => {
                // Faults of one kind and one first message are shown three times.
                let seen = faults.entry(format!("{section}, kind {}: {:.24}", batch.first().map_or(0, |h| h & 63), why)).or_default();
                *seen += 1;
                if *seen <= 3 {
                    let hex: String = batch.iter().take(120).map(|b| format!("{b:02x}")).collect();
                    println!("FAULT the codec: {section}; {why:.600}\n  {hex}");
                }
            }
        }
    }
    for (kind, n) in &faults {
        println!("{n} faults: {kind}");
    }
    let (passed, total) = sections.values().fold((0, 0), |a, s| (a.0 + s.0, a.1 + s.1));
    let rows: Vec<String> = sections
        .iter()
        .map(|(name, (passed, total))| format!("  \"{name}\": {{\n   \"passed\": {passed},\n   \"total\": {total}\n  }}"))
        .collect();
    let whole = answers.len() == batches.len();
    if !whole {
        println!("{} batches, {} answers", batches.len(), answers.len());
    }
    (
        whole && passed == total,
        format!(
            "{{\n \"suite\": \"zenoh-codec 1.10.2, Zenoh's own reader and writer, over fixed and random batches\",\n \"passed\": {passed},\n \"total\": {},\n \"date\": \"{}\",\n \"port_commit\": \"{}\",\n \"sections\": {{\n{}\n }}\n}}\n",
            batches.len().max(total),
            std::env::var("JUDGE_DATE").unwrap_or_default(),
            std::env::var("PORT_COMMIT").unwrap_or_default(),
            rows.join(",\n")
        ),
    )
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.iter().map(String::as_str).collect::<Vec<_>>()[..] {
        ["make", fixed, batches] => {
            let mut out = fs::read(fixed)?;
            make(&mut out)?;
            fs::write(batches, &out)?;
            println!("{} batches, {} bytes", records(&out).len(), out.len());
        }
        ["check", batches, answers, result] => {
            let (batches, answers) = (fs::read(batches)?, fs::read(answers)?);
            let (good, text) = check(&records(&batches), &records(&answers));
            fs::write(result, &text)?;
            print!("{text}");
            if !good {
                std::process::exit(1);
            }
        }
        _ => return Err("make FIXED BATCHES, or check BATCHES ANSWERS RESULT".into()),
    }
    Ok(())
}
