//! The memory a machine grew into, with the last request that changed it and
//! the answer it was given, as one record.

use prost::Message;

use super::record::Record;
use crate::proto::{kept, saved};

pub struct Kept {
    record: Record,
    last: Option<kept::MemoryRequest>,
    /// The request the machine may ask again first after a comeback: it was
    /// carried out, and its answer may not have reached the machine.
    again: Option<kept::MemoryRequest>,
    written: Option<kept::PluggedMemory>,
}

impl Kept {
    pub fn new(record: Record, before: Option<kept::PluggedMemory>) -> Self {
        let last = before.as_ref().and_then(|before| before.last.clone());
        Self {
            record,
            again: last.clone(),
            last,
            written: before,
        }
    }

    /// Writes `plugged`, unless it is what was written last.
    pub fn changed(&mut self, plugged: saved::Plugged) {
        let now = kept::PluggedMemory {
            plugged: Some(plugged),
            last: self.last.clone(),
        };
        if self.written.as_ref() != Some(&now) {
            self.record.put(&now.encode_to_vec());
            self.written = Some(now);
        }
    }

    /// Writes `plugged` and `request`, which changed it, with its answer.
    pub fn answered(&mut self, plugged: saved::Plugged, request: kept::MemoryRequest) {
        self.last = Some(request);
        self.changed(plugged);
    }

    /// The machine comes back with its queue at `position`, and asks `first`
    /// there: a descriptor and a request. That is the place of the request
    /// recorded when its answer did not reach the machine, and then it is that
    /// request: another one there would be answered as if nothing was changed.
    pub fn owes(&mut self, position: u16, first: Option<(u16, &[u8])>) -> anyhow::Result<()> {
        let Some(before) = &self.again else {
            return Ok(());
        };
        if before.position != u32::from(position) {
            self.again = None;
            return Ok(());
        }
        let same = first.is_some_and(|(head, request)| {
            before.head == u32::from(head) && before.request == request
        });
        anyhow::ensure!(
            same,
            "the request for memory that was carried out last is not the one the machine waits for"
        );
        Ok(())
    }

    /// The answer the request at `position` was given by the vmm before, if
    /// it is the one recorded: only the first request after a comeback is
    /// one that may have been carried out already.
    pub fn again(&mut self, position: u16, head: u16, request: &[u8]) -> Option<Vec<u8>> {
        let before = self.again.take()?;
        (before.position == u32::from(position)
            && before.head == u32::from(head)
            && before.request == request)
            .then_some(before.answer)
    }

    /// The machine reset the device: its requests are counted from 0 again,
    /// and the last one it had is none of them. That is written before the
    /// machine can ask the next one.
    pub fn anew(&mut self) {
        (self.again, self.last) = (None, None);
        let written = self.written.as_ref();
        if let Some(plugged) = written.and_then(|written| written.plugged.clone()) {
            self.changed(plugged);
        }
    }
}
