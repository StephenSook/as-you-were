//! Disks open here that the cluster gave to another worker meanwhile, as
//! after a crash of this server's Linux.

use std::sync::Arc;
use std::time::{Duration, Instant};

use super::super::EngineError;
use super::super::cluster::{AnyLayer, Asking, Use, VolumeName};
use super::super::layer::{Layer, Phase};
use super::Engine;

impl Engine {
    /// Ends what goes to the pool of `volume`, which the cluster's record has
    /// with another worker though it takes writes here: that worker writes
    /// its live layer, in the same places. Before its blocks are let go of,
    /// so that nothing is begun in the pool after. What is on its way lands.
    /// One frozen here can be that live layer too: it waits, until
    /// [`Self::give_up_elsewhere`] has asked.
    pub fn mark_elsewhere(&self, volume: &VolumeName) {
        if let Some(disk) = self.disk(volume) {
            disk.hold();
            if let Some(live) = &disk.chain().live {
                live.removed();
            }
        }
        for layer in self.frozen_here(volume) {
            layer.doubt(true);
        }
    }

    /// The layers of `volume` that were frozen here and are not whole yet: of
    /// one whose opening failed as well, which leaves them to their pushes.
    pub(super) fn frozen_here(&self, volume: &VolumeName) -> Vec<Arc<Layer>> {
        let mut layers = match self.disk(volume) {
            Some(disk) => disk.chain().frozen.clone(),
            None => {
                let kept = self.kept().map(|keep| keep.layers_of(volume));
                let known = kept.iter().flatten().filter_map(|name| self.known(name));
                known.collect()
            }
        };
        layers.retain(|layer| !matches!(layer.phase(), Phase::Live | Phase::Whole));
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
        self.end_pushes_elsewhere(volume, within)?;
        self.give_up_volume(volume)
    }

    pub(super) fn end_pushes_elsewhere(
        &self,
        volume: &VolumeName,
        within: Duration,
    ) -> Result<(), EngineError> {
        let until = Instant::now() + within;
        self.mark_elsewhere(volume);
        let disk = self.disk(volume);
        let live = disk.as_ref().and_then(|disk| disk.chain().live.clone());
        let frozen = self.frozen_here(volume);
        // Not answered, they go on waiting: this is ordered again.
        let theirs_too = self.frozen_by_another(volume, &frozen)?;
        for layer in &theirs_too {
            layer.removed();
        }
        for layer in &frozen {
            layer.doubt(false);
        }
        let theirs: Vec<Arc<Layer>> = live.iter().chain(&theirs_too).cloned().collect();
        for layer in &theirs {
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
        let names: Vec<AnyLayer> = theirs
            .iter()
            .map(|layer| AnyLayer::Disk(layer.name.clone()))
            .collect();
        // Till here one may still be tried again. Only a bucket keeps any: a
        // pool on a file or a drive lets go at once.
        self.shared.forget_give_backs(&names);
        if disk.is_none() && !theirs_too.is_empty() {
            self.give_up_unused(&theirs_too)?;
        }
        if let Some(live) = &live {
            tracing::warn!(%volume, live = %live.name, unpushed = live.unpushed(), "a volume that takes writes here is another worker's: its live layer is let go as it is, and what the pool lacks of it goes with it");
        }
        Ok(())
    }

    /// Those of the `frozen` layers whose places are not this worker's to
    /// write: the record has them live yet, or whole, or another worker holds
    /// a place of them.
    fn frozen_by_another(
        &self,
        volume: &VolumeName,
        frozen: &[Arc<Layer>],
    ) -> Result<Vec<Arc<Layer>>, EngineError> {
        if frozen.is_empty() {
            return Ok(Vec::new());
        }
        let (record, segments) = match self.shared.cluster.volume(volume) {
            Ok(found) => found,
            Err(Asking::No(_)) => return Ok(Vec::new()),
            Err(Asking::Unanswered(why)) => return Err(EngineError::Unanswered(why)),
        };
        let here = &self.shared.pools.node;
        let ours = |layer: &Arc<Layer>| {
            let any = AnyLayer::Disk(layer.name.clone());
            record.chain.frozen.contains(&layer.name)
                && !segments.iter().any(|segment| match &segment.usage {
                    Use::Held { by, layer } => *layer == any && by != here,
                    Use::Sealed { layer } => *layer == any,
                    Use::Free => false,
                })
        };
        Ok(frozen
            .iter()
            .filter(|layer| !ours(layer))
            .cloned()
            .collect())
    }

    /// Whether another worker has `volume`, or had it since what is here of it
    /// was open here, by the cluster's record. Asked of a disk that can have
    /// been kept through a crash alone.
    pub(super) fn is_anothers(&self, volume: &VolumeName) -> Result<bool, EngineError> {
        let Some(keep) = self.kept() else {
            return Ok(false);
        };
        if keep.is_old(volume) || self.still_ours(volume).is_err() {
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
        let Some(keep) = self.kept() else {
            return Ok(false);
        };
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
        self.end_pushes_elsewhere(volume, within)?;
        self.put_away_released(volume)?;
        if let Some(keep) = self.kept() {
            keep.forget_old(volume);
        }
        Ok(())
    }
}
