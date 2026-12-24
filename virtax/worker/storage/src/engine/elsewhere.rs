//! Disks open here that the cluster gave to another worker meanwhile, as
//! after a crash of this server's Linux.

use std::collections::{BTreeSet, HashMap};
use std::sync::{Arc, MutexGuard, PoisonError};
use std::time::{Duration, Instant};

use super::super::EngineError;
use super::super::cluster::{AnyLayer, Asking, LayerName, Segment, Use, Volume, VolumeName};
use super::super::layer::{Layer, Phase};
use super::Engine;

impl Engine {
    /// Ends what goes to the pool of `volume`, which the cluster's record has
    /// with another worker though it takes writes here: that worker writes
    /// its live layer, in the same places. Before its blocks are let go of,
    /// so that nothing is begun in the pool after. What is on its way lands.
    /// One frozen here can be that live layer too: it waits, until an order
    /// about the volume has asked. Till it is let go here, `volume` is not
    /// opened again.
    pub fn mark_elsewhere(&self, volume: &VolumeName) {
        self.given_away().insert(volume.clone());
        if let Some(disk) = self.disk(volume) {
            disk.hold();
            if let Some(live) = &disk.chain().live {
                live.given_away();
            }
        }
        for layer in self.frozen_here(volume) {
            layer.doubt(true);
        }
    }

    fn given_away(&self) -> MutexGuard<'_, BTreeSet<VolumeName>> {
        self.given_away
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
    }

    pub(super) fn is_given_away(&self, volume: &VolumeName) -> bool {
        self.given_away().contains(volume)
    }

    pub(super) fn not_given_away(&self, volume: &VolumeName) -> Result<(), EngineError> {
        match self.is_given_away(volume) {
            true => Err(EngineError::Refused {
                volume: volume.clone(),
                why: crate::keep::Refusal::Old,
            }),
            false => Ok(()),
        }
    }

    /// Nothing of `volume` is open here any more.
    pub(super) fn has_gone(&self, volume: &VolumeName) {
        self.opened_with().remove(volume);
        self.given_away().remove(volume);
    }

    fn opened_with(&self) -> MutexGuard<'_, HashMap<VolumeName, Vec<LayerName>>> {
        self.opened_with
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
    }

    /// `volume` is about to be opened here on the layers `frozen`. What an
    /// opening before this one left behind is not forgotten.
    pub(super) fn opens_with(&self, volume: &VolumeName, frozen: &[LayerName]) {
        let mut opened = self.opened_with();
        let names = opened.entry(volume.clone()).or_default();
        names.retain(|name| !frozen.contains(name) && self.known(name).is_some());
        names.extend_from_slice(frozen);
    }

    /// The layers of `volume` that were frozen here and are not whole yet: of
    /// one whose opening failed as well, which leaves them to their pushes.
    fn frozen_here(&self, volume: &VolumeName) -> Vec<Arc<Layer>> {
        let mut layers = match self.disk(volume) {
            Some(disk) => disk.chain().frozen.clone(),
            None => {
                let names = self.opened_with().get(volume).cloned();
                let known = names.iter().flatten().filter_map(|name| self.known(name));
                known.collect()
            }
        };
        layers.retain(|layer| layer.phase() != Phase::Whole);
        layers
    }

    /// Gives up `volume`, which the cluster's record has with another worker
    /// though it takes writes here: nothing of its live layer is frozen,
    /// pushed or given back, and what the pool lacks of it goes with it. A
    /// write on its way to the pool is waited for, for `within`; an error
    /// after that, and the volume stays held here, to be given up again.
    pub fn give_up_elsewhere(
        &self,
        volume: &VolumeName,
        within: Duration,
    ) -> Result<(), EngineError> {
        self.mark_elsewhere(volume);
        self.end_what_is_gone(volume, within)?;
        self.put_away_released(volume)?;
        self.tell_dropped(volume)
    }

    /// Asks whose the layers of `volume` are that wait for it, and ends those
    /// that are gone, with its live one if it was marked: returns once nothing
    /// of them is on its way to the pool. An error if that takes longer than
    /// `within`, or if there is no answer: then the order comes again. Of a
    /// volume open here that never went, there is nothing to ask or to end.
    pub(super) fn end_what_is_gone(
        &self,
        volume: &VolumeName,
        within: Duration,
    ) -> Result<(), EngineError> {
        let until = Instant::now() + within;
        let disk = self.disk(volume);
        let mut asked = self.frozen_here(volume);
        asked.retain(|layer| !layer.is_removed());
        if disk.is_none() && self.kept().is_some() {
            // Left behind by an opening that failed: the volume can have been
            // another worker's since, and nothing here was marked.
            for layer in &asked {
                layer.doubt(true);
            }
        } else {
            asked.retain(|layer| layer.is_doubted());
        }
        if !asked.is_empty() {
            let answer = match self.shared.cluster.volume(volume) {
                Ok(found) => Some(found),
                Err(Asking::No(_)) => None,
                Err(Asking::Unanswered(why)) => return Err(EngineError::Unanswered(why)),
            };
            self.ends_the_doubt(volume, &asked, answer.as_ref());
        }
        let live = disk.as_ref().and_then(|disk| disk.chain().live.clone());
        let mut gone = self.frozen_here(volume);
        gone.extend(live.clone());
        gone.retain(|layer| layer.is_given_away());
        for layer in &gone {
            while !layer.pushes_ended() {
                if Instant::now() >= until {
                    return Err(EngineError::Invalid(format!(
                        "volume {volume} is another worker's, and a write of layer {} to the pool has not answered within {within:?}: it stays held here",
                        layer.name
                    )));
                }
                layer.wait_changed(Duration::from_millis(20));
            }
        }
        // Till here one may still be tried again. Only a bucket keeps any: a
        // pool on a file or a drive lets go at once.
        let names = gone.iter().map(|layer| AnyLayer::Disk(layer.name.clone()));
        self.shared.forget_give_backs(&names.collect::<Vec<_>>());
        if disk.is_none() && !gone.is_empty() {
            self.give_up_unused(&gone)?;
        }
        if let Some(live) = live.filter(|live| live.is_given_away()) {
            tracing::warn!(%volume, live = %live.name, unpushed = live.unpushed(), "a volume that takes writes here is another worker's: its live layer is let go as it is, and what the pool lacks of it goes with it");
        }
        Ok(())
    }

    /// The cluster's `answer` about `volume` came for an opening: it ends the
    /// doubt about the layers that are open here already. An error if one is
    /// another worker's: what is here of it is not what that one wrote, and an
    /// order lets it go first.
    pub(super) fn answered_for(
        &self,
        volume: &VolumeName,
        answer: &(Volume, Vec<Segment>),
    ) -> Result<(), EngineError> {
        let frozen = answer.0.chain.frozen.iter();
        let mut layers: Vec<Arc<Layer>> = frozen.filter_map(|name| self.known(name)).collect();
        layers.retain(|layer| layer.is_doubted() || layer.is_given_away());
        self.ends_the_doubt(volume, &layers, Some(answer));
        layers.retain(|layer| layer.is_doubted() || layer.is_given_away());
        match layers.first() {
            Some(layer) => Err(EngineError::Unanswered(format!(
                "layer {} is open here as it was before another worker had it",
                layer.name
            ))),
            None => Ok(()),
        }
    }

    /// Ends the doubt about `layers` of `volume` by the cluster's `answer`;
    /// none if it has no such volume. What it says of a volume that is open
    /// here and never went shows only that one is this worker's.
    fn ends_the_doubt(
        &self,
        volume: &VolumeName,
        layers: &[Arc<Layer>],
        answer: Option<&(Volume, Vec<Segment>)>,
    ) {
        let went = self.is_given_away(volume) || self.disk(volume).is_none();
        for layer in layers {
            let ours = answer.map_or_else(
                || self.is_under_another(volume, layer),
                |(record, segments)| self.is_frozen_for_here(volume, layer, record, segments),
            );
            if ours {
                layer.doubt(false);
            } else if went {
                tracing::warn!(%volume, layer = %layer.name, "a layer frozen here is not this worker's to bring to the pool: its push ends as it is");
                layer.given_away();
            }
        }
    }

    /// Whether `layer` of `volume`, frozen here, is this worker's to bring to
    /// the pool by the `record`.
    fn is_frozen_for_here(
        &self,
        volume: &VolumeName,
        layer: &Layer,
        record: &Volume,
        segments: &[Segment],
    ) -> bool {
        let here = &self.shared.pools.node;
        let any = AnyLayer::Disk(layer.name.clone());
        let is_anothers = segments.iter().any(|segment| match &segment.usage {
            Use::Held { by, layer } => *layer == any && by != here,
            Use::Sealed { layer } => *layer == any,
            Use::Free => false,
        });
        if is_anothers {
            return false;
        }
        if record.chain.live.as_ref() == Some(&layer.name) {
            // The cluster did not hear of the freeze: no other worker wrote it
            // if the volume never went.
            return !self.is_given_away(volume)
                && record.open.as_ref().is_none_or(|open| open == here);
        }
        record.chain.frozen.contains(&layer.name) || self.is_under_another(volume, layer)
    }

    /// Whether another volume that was opened here, and not given away, stands
    /// on `layer`: a place of it is given to another layer only once none does.
    fn is_under_another(&self, volume: &VolumeName, layer: &Layer) -> bool {
        let mut others: BTreeSet<VolumeName> = self.opened_with().keys().cloned().collect();
        if let Ok(volumes) = self.volumes.lock() {
            others.extend(volumes.keys().cloned());
        }
        others.retain(|other| other != volume && !self.is_given_away(other));
        others.iter().any(|other| {
            let frozen = self.frozen_here(other);
            frozen.iter().any(|under| under.name == layer.name)
        })
    }

    /// Whether another worker has `volume`, or had it since what is here of it
    /// was open here, by the cluster's record. Asked of a disk that can have
    /// been kept through a crash alone.
    pub(super) fn is_anothers(&self, volume: &VolumeName) -> Result<bool, EngineError> {
        if self.still_ours(volume).is_err() {
            return Ok(true);
        }
        let Some(keep) = self.kept() else {
            return Ok(false);
        };
        if keep.is_old(volume) {
            return Ok(true);
        }
        if self.disk(volume).is_none() {
            return Ok(false);
        }
        let (record, segments) = match self.shared.cluster.volume(volume) {
            Ok(answer) => answer,
            Err(Asking::No(_)) => return Ok(false),
            Err(Asking::Unanswered(why)) => return Err(EngineError::Unanswered(why)),
        };
        match &record.open {
            Some(on) if *on != self.shared.pools.node => Ok(true),
            _ => keep
                .had_since(volume, record, segments)
                .map_err(EngineError::Unanswered),
        }
    }

    /// Asks whose `volume` is when that is not known yet since a crash.
    /// Answers whether what is here of it is old: another worker had it since,
    /// though it is this one's again.
    pub fn agree_or_old(&self, volume: &VolumeName) -> Result<bool, EngineError> {
        if self.is_given_away(volume) {
            return Ok(true);
        }
        let Some(keep) = self.kept() else {
            return Ok(false);
        };
        if self.disk(volume).is_none() {
            self.end_what_is_gone(volume, super::ELSEWHERE)?;
        }
        if keep.unsure(volume) && !keep.raised() {
            match self.agree(volume) {
                Err(EngineError::Refused { .. }) => {}
                word => drop(word?),
            }
        }
        Ok(keep.is_old(volume))
    }

    /// Forgets what is here of `volume`, which is old, so that the worker has
    /// it opened as for the first time: from the pool, as a copy from before
    /// another one wrote the layer is never read (`local_store_fits`). It is
    /// told nothing: it has the volume here.
    pub fn forget_old(&self, volume: &VolumeName, within: Duration) -> Result<(), EngineError> {
        self.mark_elsewhere(volume);
        self.end_what_is_gone(volume, within)?;
        self.put_away_released(volume)?;
        if let Some(keep) = self.kept() {
            keep.forget_old(volume);
        }
        Ok(())
    }
}
