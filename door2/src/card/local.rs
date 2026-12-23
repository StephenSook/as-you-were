// SPDX-License-Identifier: Apache-2.0
use super::*;
use std::collections::BTreeMap;

pub struct Local {
    layout: Layout,
    data: [Vec<u8>; 5],
    lanes: BTreeMap<Lane, bool>,
}
impl Local {
    pub fn new(
        machine: u64,
        generation: u64,
        lanes: impl IntoIterator<Item = Lane>,
        memory: &[u8],
        disk: &[u8],
        size: usize,
    ) -> Result<Self, Gone> {
        let mut active = BTreeMap::new();
        for l in lanes {
            if l.writer == 0 || l.boot == 0 || active.insert(l, true).is_some() {
                return Err(Gone::Configuration);
            }
        }
        if machine == 0 || generation == 0 || size == 0 || active.is_empty() {
            return Err(Gone::Configuration);
        }
        Ok(Self {
            layout: Layout {
                machine,
                generation,
                lengths: [memory.len(), disk.len(), size, size, size],
            },
            data: [
                memory.to_vec(),
                disk.to_vec(),
                vec![0; size],
                vec![0; size],
                vec![0; size],
            ],
            lanes: active,
        })
    }
    fn open(&self, l: Lane) -> Result<(), Gone> {
        if self.lanes.get(&l) == Some(&true) {
            Ok(())
        } else {
            Err(Gone::Closed)
        }
    }
}
impl Card for Local {
    fn read(&mut self, r: Region, l: Lane, off: usize, n: usize) -> Result<Vec<u8>, Gone> {
        self.open(l)?;
        let range = self.layout.range(r, off, n, false)?;
        Ok(self.data[r.slot as usize][range].to_vec())
    }
    fn write(&mut self, r: Region, l: Lane, off: usize, b: &[u8]) -> Result<(), Gone> {
        self.open(l)?;
        let range = self.layout.range(r, off, b.len(), true)?;
        self.data[r.slot as usize][range].copy_from_slice(b);
        Ok(())
    }
    fn close(&mut self, writer: u64, boot: u64) -> Result<(), Gone> {
        *self
            .lanes
            .get_mut(&Lane { writer, boot })
            .ok_or(Gone::Closed)? = false;
        Ok(())
    }
}
