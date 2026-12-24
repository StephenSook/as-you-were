// SPDX-License-Identifier: Apache-2.0
//! One request at a time on an already authenticated, grant-bound stream.
//! Integers are little endian. The length excludes its own four bytes.
use crate::card::Lane;
use crate::receiver::{Name, Row, Segment, Session, Sink};
use crate::vote::Owner;
use std::{
    io::{self, Read, Write},
    thread,
};

const MAX: usize = 16 * 1024 * 1024;
const ROWS: u64 = 1;
const ZERO: u64 = 2;
const FLUSH: u64 = 3;
const SEND: u64 = 4;

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    Stale,
    Invalid,
    Storage,
    Uncertain,
}
impl From<io::Error> for Error {
    fn from(_: io::Error) -> Self {
        Self::Uncertain
    }
}
pub type Reply = Result<(), Error>;
pub trait SendFrame {
    fn send(&mut self, owner: u64, queue: u16, place: u64, frame: &[u8]) -> Reply;
}
pub(crate) enum Operation {
    Rows(Vec<Row>),
    Zero(Segment, u64, u64),
    Flush(Segment),
    /// From which save, and what.
    Frame(u64, Name, Vec<u8>),
}
fn put(b: &mut Vec<u8>, numbers: &[u64]) {
    for n in numbers {
        b.extend(n.to_le_bytes());
    }
}
fn segment(b: &mut Vec<u8>, s: Segment) {
    put(b, &[s.machine, s.volume, s.index, s.generation])
}
fn check(n: usize) -> Reply {
    if n > MAX || n == 0 {
        Err(Error::Invalid)
    } else {
        Ok(())
    }
}

struct Input<'a>(&'a [u8]);
impl Input<'_> {
    fn number(&mut self) -> Result<u64, Error> {
        let (v, r) = self.0.split_first_chunk::<8>().ok_or(Error::Invalid)?;
        self.0 = r;
        Ok(u64::from_le_bytes(*v))
    }
    fn segment(&mut self) -> Result<Segment, Error> {
        Ok(Segment {
            machine: self.number()?,
            volume: self.number()?,
            index: self.number()?,
            generation: self.number()?,
        })
    }
    fn bytes(&mut self) -> Result<Vec<u8>, Error> {
        let n = usize::try_from(self.number()?).map_err(|_| Error::Invalid)?;
        check(n)?;
        let (v, r) = self.0.split_at_checked(n).ok_or(Error::Invalid)?;
        self.0 = r;
        Ok(v.to_vec())
    }
}

pub struct Client<F> {
    owner: Owner,
    save: u64,
    exchange: F,
}
impl Client<()> {
    /// A transport error leaves the outcome unknown. Retire that stream.
    pub fn over<S: Read + Write>(
        owner: Owner,
        save: u64,
        mut stream: S,
    ) -> Client<impl FnMut(&[u8]) -> Reply> {
        let mut usable = true;
        Client::new(owner, save, move |b: &[u8]| {
            if !usable {
                return Err(Error::Uncertain);
            }
            usable = false;
            check(b.len())?;
            stream.write_all(&(b.len() as u32).to_le_bytes())?;
            stream.write_all(b)?;
            stream.flush()?;
            let mut r = [0];
            stream.read_exact(&mut r)?;
            usable = true;
            match r[0] {
                0 => Ok(()),
                1 => Err(Error::Stale),
                2 => Err(Error::Invalid),
                3 => Err(Error::Storage),
                _ => {
                    usable = false;
                    Err(Error::Uncertain)
                }
            }
        })
    }
}
impl<F: FnMut(&[u8]) -> Reply> Client<F> {
    pub fn new(owner: Owner, save: u64, exchange: F) -> Self {
        Self {
            owner,
            save,
            exchange,
        }
    }
    fn prefix(&self, kind: u64) -> Vec<u8> {
        let mut b = b"AYW1".to_vec();
        let o = self.owner;
        put(
            &mut b,
            &[o.machine, o.epoch, o.lane.writer, o.lane.boot, kind],
        );
        b
    }
    fn rows(&self, rows: &[Row]) -> Result<Vec<u8>, Error> {
        if rows.is_empty() {
            return Err(Error::Invalid);
        }
        let mut b = self.prefix(ROWS);
        put(&mut b, &[rows.len() as u64]);
        for row in rows {
            segment(&mut b, row.segment);
            put(&mut b, &[row.offset, row.bytes.len() as u64]);
            check(b.len().saturating_add(row.bytes.len()))?;
            b.extend_from_slice(&row.bytes);
        }
        Ok(b)
    }
    pub fn encode_write(&self, row: Row) -> Result<Vec<u8>, Error> {
        self.rows(&[row])
    }
    pub fn write(&mut self, row: Row) -> Reply {
        self.batch(&[row])
    }
    pub fn batch(&mut self, rows: &[Row]) -> Reply {
        let b = self.rows(rows)?;
        (self.exchange)(&b)
    }
    pub fn write_then(mut self, row: Row) -> thread::JoinHandle<Reply>
    where
        F: Send + 'static,
    {
        thread::spawn(move || self.write(row))
    }
    pub fn zero(&mut self, s: Segment, offset: u64, len: u64) -> Reply {
        let mut b = self.prefix(ZERO);
        segment(&mut b, s);
        put(&mut b, &[offset, len]);
        (self.exchange)(&b)
    }
    pub fn flush(&mut self, s: Segment) -> Reply {
        let mut b = self.prefix(FLUSH);
        segment(&mut b, s);
        (self.exchange)(&b)
    }
}
impl<F: FnMut(&[u8]) -> Reply> SendFrame for Client<F> {
    fn send(&mut self, owner: u64, queue: u16, place: u64, frame: &[u8]) -> Reply {
        if owner != self.owner.epoch {
            return Err(Error::Stale);
        }
        let mut b = self.prefix(SEND);
        put(
            &mut b,
            &[self.save, u64::from(queue), place, frame.len() as u64],
        );
        check(b.len().saturating_add(frame.len()))?;
        b.extend_from_slice(frame);
        (self.exchange)(&b)
    }
}

impl Session<'_> {
    pub fn channel<'a>(&'a self, sink: &'a mut Sink<'a>) -> impl FnMut(&[u8]) -> Reply + 'a {
        move |b| self.accept(b, sink)
    }
    pub fn accept(&self, b: &[u8], sink: &mut Sink<'_>) -> Reply {
        check(b.len())?;
        let mut input = Input(b.strip_prefix(b"AYW1").ok_or(Error::Invalid)?);
        let o = Owner {
            machine: input.number()?,
            epoch: input.number()?,
            lane: Lane {
                writer: input.number()?,
                boot: input.number()?,
            },
        };
        if o != self.owner() {
            return Err(Error::Stale);
        }
        let op = match input.number()? {
            ROWS => {
                let n = input.number()?;
                if n == 0 || n > input.0.len() as u64 / 49 {
                    return Err(Error::Invalid);
                }
                let mut rows = Vec::new();
                for _ in 0..n {
                    rows.push(Row {
                        segment: input.segment()?,
                        offset: input.number()?,
                        bytes: input.bytes()?,
                    })
                }
                Operation::Rows(rows)
            }
            ZERO => Operation::Zero(input.segment()?, input.number()?, input.number()?),
            FLUSH => Operation::Flush(input.segment()?),
            SEND => Operation::Frame(
                input.number()?,
                Name {
                    machine: o.machine,
                    queue: input.number()?.try_into().map_err(|_| Error::Invalid)?,
                    place: input.number()?,
                },
                input.bytes()?,
            ),
            _ => return Err(Error::Invalid),
        };
        if !input.0.is_empty() {
            return Err(Error::Invalid);
        }
        self.land(op, sink)
    }
    pub fn serve_one(&self, io: &mut (impl Read + Write), sink: &mut Sink<'_>) -> Reply {
        let mut n = [0; 4];
        io.read_exact(&mut n)?;
        self.serve_body(io, u32::from_le_bytes(n), sink)
    }
    pub fn serve_body(&self, io: &mut (impl Read + Write), n: u32, sink: &mut Sink<'_>) -> Reply {
        check(n as usize)?;
        let mut b = vec![0; n as usize];
        io.read_exact(&mut b)?;
        let status = match self.accept(&b, sink) {
            Ok(()) => 0,
            Err(Error::Stale) => 1,
            Err(Error::Invalid) => 2,
            Err(Error::Storage) => 3,
            Err(Error::Uncertain) => 4,
        };
        io.write_all(&[status])?;
        io.flush()?;
        Ok(())
    }
}
