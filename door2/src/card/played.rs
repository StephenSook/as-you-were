// SPDX-License-Identifier: Apache-2.0
use super::*;

#[derive(Clone, Copy, PartialEq)]
pub enum Fault {
    LateWrite,
    TornRead,
    LostCompletion,
    Reset,
    WrongGeneration,
}
struct Write(Region, Lane, usize, Vec<u8>);
pub struct Played {
    inner: Local,
    next: Option<Fault>,
    pending: Option<Write>,
    before: Option<Write>,
    reset: bool,
}
impl Played {
    pub fn new(inner: Local) -> Self {
        Self {
            inner,
            next: None,
            pending: None,
            before: None,
            reset: false,
        }
    }
    pub fn inject(&mut self, f: Fault) {
        self.next = Some(f)
    }
    pub fn release(&mut self) -> Result<(), Gone> {
        let Write(r, l, off, b) = self.pending.take().ok_or(Gone::Refused)?;
        self.write(r, l, off, &b)
    }
    fn begin(&mut self, r: &mut Region) -> Result<Option<Fault>, Gone> {
        let f = self.next.take();
        self.reset |= f == Some(Fault::Reset);
        if self.reset {
            return Err(Gone::Reset);
        }
        if f == Some(Fault::WrongGeneration) {
            r.generation ^= 1;
        }
        Ok(f)
    }
}
impl Card for Played {
    fn read(&mut self, mut r: Region, l: Lane, off: usize, n: usize) -> Result<Vec<u8>, Gone> {
        let f = self.begin(&mut r)?;
        if f == Some(Fault::LateWrite) {
            self.next = f;
        }
        let mut b = self.inner.read(r, l, off, n)?;
        if f == Some(Fault::TornRead) {
            let Write(slot, _, start, old) = self.before.as_ref().ok_or(Gone::Refused)?;
            let at = start.checked_sub(off).ok_or(Gone::Refused)?;
            if *slot != r || old.len() < 2 || at > n || old.len() > n - at {
                return Err(Gone::Refused);
            }
            let half = old.len() / 2;
            b[at..at + half].copy_from_slice(&old[..half]);
        }
        if f == Some(Fault::LostCompletion) {
            return Err(Gone::Uncertain);
        }
        Ok(b)
    }
    fn write(&mut self, mut r: Region, l: Lane, off: usize, b: &[u8]) -> Result<(), Gone> {
        let f = self.begin(&mut r)?;
        let old = self.inner.read(r, l, off, b.len())?;
        if f == Some(Fault::LateWrite) {
            if self.pending.is_some() {
                return Err(Gone::Refused);
            }
            self.pending = Some(Write(r, l, off, b.to_vec()));
            return Err(Gone::Uncertain);
        }
        self.inner.write(r, l, off, b)?;
        self.before = Some(Write(r, l, off, old));
        if f == Some(Fault::LostCompletion) {
            return Err(Gone::Uncertain);
        }
        Ok(())
    }
    fn close(&mut self, w: u64, b: u64) -> Result<(), Gone> {
        if self.reset {
            return Err(Gone::Reset);
        }
        self.inner.close(w, b)
    }
}
