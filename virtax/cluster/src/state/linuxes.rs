// SPDX-License-Identifier: Apache-2.0
//! Which start of a server's Linux each worker program runs on.

use super::kinds::Feeds;
use super::table::{Field, Kind, NoIndexes, Table};
use crate::proto;

/// What each worker last said of the Linux under it, by worker: a restarted
/// worker writes its row in place, and a worker that leaves takes it out.
pub struct Linuxes;

impl Field for Linuxes {
    const FIELD: &'static str = "linuxes";
    type Key = String;
    type Row = proto::RunsOn;
}

impl Kind for Linuxes {
    type Indexes = NoIndexes;

    fn key(row: &proto::RunsOn) -> String {
        row.node.clone()
    }
}

impl Feeds for Linuxes {}

impl Table<Linuxes> {
    /// The Linux under the program that `node` runs with this incarnation.
    pub fn under(&self, node: &str, incarnation: u64) -> Option<u64> {
        self.get(&node.to_owned())
            .filter(|known| known.incarnation == incarnation)
            .map(|known| known.linux)
    }

    /// The Linux that `node` said last.
    pub fn now(&self, node: &str) -> Option<u64> {
        self.get(&node.to_owned()).map(|known| known.linux)
    }
}
