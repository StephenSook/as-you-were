mod alone;
mod blocks;
pub use virtax_bucket as bucket;
pub mod config;
pub mod engine;
pub mod identity;
/// What outlives a crash of the server, for the engine's tests.
#[doc(hidden)]
pub mod keep;
mod link;
mod mark;
pub mod memory;
mod metered;
mod orders;
mod pools;
pub mod tail;
/// The vhost-user block server, for the vmm's tests to serve a volume as the
/// storage server does.
#[doc(hidden)]
pub mod vhost;
#[cfg(feature = "testing")]
pub use vhost::ending as vhost_ending;
#[cfg(feature = "testing")]
pub use vhost::reserve_for_tests;
mod wire;

/// Reads what the cluster says of a volume as the engine knows it, for a program
/// that reads a volume from the pool itself.
pub use wire::{Unreadable, place_answer, volume_answer};

use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::{Duration, Instant};

use tokio_util::sync::CancellationToken;
use tonic::transport::Server;
use tower::Layer as _;
use virtax_program::telemetry::grpc::{GrpcServerLayer, GrpcTrust, always_traced, metrics_only};

pub use blocks::socket_name as vhost_socket_name;
pub use config::Config;

tonic::include_proto!("virtax.storage");

pub const METHODS: &[(&str, &[&str])] = include!(concat!(env!("OUT_DIR"), "/methods.rs"));

pub const BLOCKS: &str = "/run/virtax/storage/blocks.sock";
pub const LINK: &str = "/run/virtax/storage/link.sock";

pub struct Sockets {
    pub blocks: PathBuf,
    pub link: PathBuf,
}

/// The volume name never becomes a path component.
pub fn kept_disk(root: &Path, volume: &str) -> PathBuf {
    use sha2::{Digest, Sha256};
    use std::fmt::Write as _;
    let mut name = String::with_capacity(64);
    for byte in Sha256::digest(volume.as_bytes()) {
        write!(&mut name, "{byte:02x}").expect("writing a string");
    }
    root.join(name)
}

pub fn vhost_socket(blocks: &Path, volume: &virtax_machine::VolumeName) -> PathBuf {
    blocks::socket(&vhost_directory(blocks), volume)
}

/// The file that allows, by the boot id in it, what was kept when that Linux
/// crashed to be used: written by the Linux the crash started before it
/// starts the storage server whose link is at `link`, and removed by the
/// storage server once a worker opens the link.
pub fn raised_file(link: &Path) -> PathBuf {
    link.with_file_name("raised")
}

/// The file by which this server's system says, by the boot id of the Linux
/// that runs, that a crash of it takes what is kept: then a tmpfs is taken for
/// the folder too. Written before the storage server whose link is at `link`
/// starts.
pub fn unprotected_file(link: &Path) -> PathBuf {
    link.with_file_name("unprotected")
}

fn vhost_directory(blocks: &Path) -> PathBuf {
    blocks
        .parent()
        .map_or_else(|| PathBuf::from("vhost"), |parent| parent.join("vhost"))
}

/// Pushes what the pool lacks until `until`, the end of the time the stop
/// gives the push from its signal, or until no worker can be answered.
fn push_before_stopping(
    engine: &engine::Engine,
    link: &link::Link,
    marks: &engine::Marks,
    until: Instant,
) {
    let started = Instant::now();
    while !engine.settle_to(marks, Duration::from_secs(1)) {
        if Instant::now() >= until || link.unanswerable() {
            tracing::warn!(left = ?engine.left_to_push(), "stopping with layers not yet in the pool; they are on this worker's disk and are pushed when their volume is warm here again");
            return;
        }
    }
    tracing::info!(took = ?started.elapsed(), "everything written is in the pool");
}

#[derive(Debug, thiserror::Error)]
pub enum Error {
    #[error(transparent)]
    Engine(#[from] engine::EngineError),
    #[error(transparent)]
    Pools(#[from] pools::PoolsError),
    #[error(transparent)]
    Serve(#[from] virtax_program::Error),
    #[error("cannot start looking at the room for writes: {0}")]
    Room(#[source] std::io::Error),
    #[error("cannot read or name the local store: {0}")]
    Store(#[source] std::io::Error),
    #[error("cannot keep what a crash of this server's Linux must not lose: {0}")]
    Keep(#[source] std::io::Error),
    #[error("cannot have the local store alone: {0}")]
    Taken(#[source] std::io::Error),
}

type Pools = std::collections::HashMap<engine::PoolName, Arc<dyn engine::PoolIo>>;

/// Each bucket pool volume's requests to its store, bytes sent and received,
/// connections opened, and failed answers by kind, by the volume's name:
/// kept alive as long as what is returned is.
fn bucket_counters(
    meter: &opentelemetry::metrics::Meter,
    pools: &Pools,
) -> Vec<opentelemetry::metrics::ObservableCounter<u64>> {
    use opentelemetry::KeyValue;
    use virtax_program::telemetry::metrics::storage;
    let buckets: Vec<(KeyValue, Arc<dyn engine::PoolIo>)> = pools
        .iter()
        .filter(|(_, pool)| pool.bucket_counts().is_some())
        .map(|(name, pool)| {
            (
                KeyValue::new("virtax.pool.volume", name.as_str().to_owned()),
                Arc::clone(pool),
            )
        })
        .collect();
    if buckets.is_empty() {
        return Vec::new();
    }
    let buckets = Arc::new(buckets);
    let traffic = |name: &'static str, unit: &'static str, of: fn(&bucket::Traffic) -> u64| {
        let buckets = Arc::clone(&buckets);
        meter
            .u64_observable_counter(name)
            .with_unit(unit)
            .with_callback(move |observer| {
                for (volume, pool) in buckets.iter() {
                    if let Some(traffic) = pool.bucket_counts().and_then(|counts| counts.traffic) {
                        observer.observe(of(&traffic), std::slice::from_ref(volume));
                    }
                }
            })
            .build()
    };
    let failed = {
        let buckets = Arc::clone(&buckets);
        meter
            .u64_observable_counter(storage::BUCKET_FAILED)
            .with_unit("{answer}")
            .with_callback(move |observer| {
                for (volume, pool) in buckets.iter() {
                    let Some(counts) = pool.bucket_counts() else {
                        continue;
                    };
                    let failed = counts.failed;
                    for (class, count) in [
                        ("late", failed.late),
                        ("throttled", failed.throttled),
                        ("gone", failed.gone),
                        ("refused", failed.refused),
                        ("denied", failed.denied),
                        ("unsent", failed.unsent),
                    ] {
                        observer.observe(
                            count,
                            &[volume.clone(), KeyValue::new("virtax.failure.class", class)],
                        );
                    }
                }
            })
            .build()
    };
    let retried = {
        let buckets = Arc::clone(&buckets);
        meter
            .u64_observable_counter(storage::BUCKET_RETRIED)
            .with_unit("{request}")
            .with_callback(move |observer| {
                for (volume, pool) in buckets.iter() {
                    let Some(retried) = pool.bucket_counts().and_then(|counts| counts.retried)
                    else {
                        continue;
                    };
                    for (cause, count) in [
                        ("connection", retried.connection),
                        ("timeout", retried.timeout),
                        ("slowed", retried.slowed),
                        ("conflict", retried.conflict),
                        ("server", retried.server),
                        ("other", retried.other),
                    ] {
                        observer.observe(
                            count,
                            &[volume.clone(), KeyValue::new("virtax.retry.cause", cause)],
                        );
                    }
                }
            })
            .build()
    };
    vec![
        traffic(storage::BUCKET_REQUESTS, "{request}", |traffic| {
            traffic.requests
        }),
        traffic(storage::BUCKET_SENT_BYTES, "By", |traffic| traffic.sent),
        traffic(storage::BUCKET_RECEIVED_BYTES, "By", |traffic| {
            traffic.received
        }),
        traffic(
            storage::BUCKET_CONNECTIONS_OPENED,
            "{connection}",
            |traffic| traffic.opened,
        ),
        failed,
        retried,
    ]
}

const SIZES: std::time::Duration = std::time::Duration::from_secs(60);

/// Asks every pool volume for its size again every minute, so that a volume
/// made larger is larger here without a restart.
async fn sizes(
    pools: std::collections::HashMap<engine::PoolName, Arc<dyn engine::PoolIo>>,
    known: Option<pools::Known>,
    link: Arc<link::Link>,
    stop: CancellationToken,
) {
    let mut told = None;
    loop {
        let now: std::collections::BTreeMap<String, (u64, bool)> = pools
            .iter()
            .map(|(name, pool)| {
                (
                    name.as_str().to_owned(),
                    (pool.size(), pool.deletes_given_back()),
                )
            })
            .collect();
        if told.as_ref() != Some(&now) {
            match known.as_ref().map_or(Ok(()), |known| known.grew(&now)) {
                Ok(()) => {
                    link.sizes(now.clone());
                    told = Some(now);
                }
                Err(error) => {
                    tracing::error!(%error, "the pool volumes' new sizes cannot be kept: they are not used yet")
                }
            }
        }
        tokio::select! {
            () = stop.cancelled() => return,
            () = tokio::time::sleep(SIZES) => {}
        }
        for (name, pool) in &pools {
            let pool = Arc::clone(pool);
            match tokio::task::spawn_blocking(move || pool.refresh()).await {
                Ok(Ok(_)) => {}
                Ok(Err(failure)) => {
                    tracing::warn!(pool = %name, %failure, "cannot read the pool volume's size again")
                }
                Err(_) => return,
            }
        }
    }
}

const DISK_EVERY: std::time::Duration = std::time::Duration::from_secs(10);
const WAITING_EVERY: std::time::Duration = std::time::Duration::from_millis(500);
const WAITING_LONG: std::time::Duration = std::time::Duration::from_secs(1);

async fn tell_waiting(engine: Arc<engine::Engine>, link: Arc<link::Link>, stop: CancellationToken) {
    let mut told: Vec<engine::VolumeName> = Vec::new();
    loop {
        tokio::select! {
            () = stop.cancelled() => return,
            () = tokio::time::sleep(WAITING_EVERY) => {}
        }
        let looked = engine.clone();
        let Ok(waiting) =
            tokio::task::spawn_blocking(move || looked.waiting_volumes(WAITING_LONG)).await
        else {
            return;
        };
        if waiting != told {
            link.tell(engine::Told::Waiting(waiting.clone()));
            told = waiting;
        }
    }
}

async fn tell_disk(engine: Arc<engine::Engine>, link: Arc<link::Link>, stop: CancellationToken) {
    loop {
        tokio::select! {
            () = stop.cancelled() => return,
            () = tokio::time::sleep(DISK_EVERY) => {}
        }
        let counted = engine.clone();
        match tokio::task::spawn_blocking(move || counted.disk_usage()).await {
            Ok(usage) => link.tell(engine::Told::Disk(usage)),
            Err(_) => return,
        }
    }
}

/// After a crash the local store is there already, or its disk is not mounted.
fn has_store(local: &std::path::Path) -> Result<(), Error> {
    if local.join("store").exists() {
        return Ok(());
    }
    Err(Error::Keep(std::io::Error::new(
        std::io::ErrorKind::NotFound,
        format!(
            "after a crash of this server's Linux its local store is not at {}: mount its disk and start again",
            local.display()
        ),
    )))
}

/// What a storage server has looked at and opened while another still has the
/// store: all it needs that the other one does not write.
struct Ready {
    known: pools::Known,
    pools: pools::Pools,
}

impl Ready {
    fn look(config: &Config, root: &std::path::Path, sockets: &Sockets) -> Result<Self, Error> {
        let raised = keep::permission(&raised_file(&sockets.link)).map_err(Error::Keep)?;
        if raised.is_some() {
            has_store(&config.local)?;
        }
        keep::is_of_this_build(root).map_err(Error::Keep)?;
        let known = keep::pools(root).map_err(Error::Keep)?;
        // Only read: one that is not named yet is the other's to name.
        let store = match config.local.join("store").exists() {
            true => identity::Identity::open(&config.local)
                .map_err(Error::Store)?
                .0
                .id(),
            false => String::new(),
        };
        keep::serves_the_same(root, raised.as_deref(), &config.node, &store)
            .map_err(Error::Keep)?;
        let after = keep::after(root, raised.is_some(), &store).map_err(Error::Keep)?;
        let pools = pools::look(&config.pools, &known, after)?;
        Ok(Self { known, pools })
    }

    /// The pools, unless the other one saw one of them grow meanwhile.
    fn pools_of(self, known: &pools::Known) -> Option<pools::Pools> {
        (self.known == *known).then_some(self.pools)
    }
}

pub async fn serve(
    config: Config,
    module: Arc<dyn memory::Module>,
    sockets: &Sockets,
    stop: CancellationToken,
) -> Result<(), Error> {
    // Before anything of the store is read: until then it is another's. Had
    // until this process has ended: a thread that still writes can outlast
    // this function.
    let mut before = None;
    let mut lasts = true;
    if let Some(root) = &config.keep {
        lasts = keep::fit(root, &unprotected_file(&sockets.link)).map_err(Error::Keep)?;
        let (store, alone) = alone::open(&config.local).map_err(Error::Taken)?;
        if !alone {
            if !config.takes_over {
                return Err(Error::Taken(alone::taken(&config.local)));
            }
            // The other one serves the disks until this one can.
            before = Some(Ready::look(&config, root, sockets)?);
            let within = config.stopping_at_most();
            let taking = alone::take_over(&store, &config.local, &sockets.blocks, within, &stop);
            if !taking.await.map_err(Error::Taken)? {
                return Ok(());
            }
        }
        std::mem::forget(store);
    } else {
        std::mem::forget(alone::share(&config.local).map_err(Error::Taken)?);
    }
    let link = link::Link::new();
    let keep = config
        .keep
        .as_ref()
        .map(|root| {
            let now = keep::boot_id()?;
            let keep = keep::Keep::open(root, &raised_file(&sockets.link), &config.node, &now)?;
            Ok(Arc::new(keep.that_lasts(lasts)))
        })
        .transpose()
        .map_err(Error::Keep)?;
    if keep.as_ref().is_some_and(|keep| keep.raised()) {
        has_store(&config.local)?;
    }
    let (identity, came) = identity::Identity::open(&config.local).map_err(Error::Store)?;
    let identity = Arc::new(identity);
    match came {
        identity::Came::Had => {
            tracing::info!(
                store = identity.id(),
                fresh = identity.fresh(),
                "the local store is the one this server had"
            );
        }
        identity::Came::Adopted => {
            tracing::info!(
                store = identity.id(),
                "the local store a build before kept is named"
            );
        }
        identity::Came::New => tracing::warn!(
            store = identity.id(),
            local = %config.local.display(),
            "the local store is new to this server: a disk the record has open on this worker whose live layer is not in this store is not served, and its machine is stopped. If a disk is to be mounted at this place and is not, stop this server, mount the disk and start the server again: that store serves its disks again. If this worker is new, or its store was emptied on purpose, there is nothing to do"
        ),
    }
    link.keep_identity(identity.clone());
    if let Some(keep) = &keep {
        keep.with_store(identity.id(), &config.local)
            .map_err(Error::Keep)?;
    }
    let known = keep.as_ref().map(|keep| keep.pools()).transpose();
    let (pools, known) = match known.map_err(Error::Keep)? {
        Some((known, after)) => {
            let opened = before.and_then(|ready| ready.pools_of(&known));
            let pools = pools::open_kept(&config.pools, &known, after, opened)?;
            (pools, Some(known))
        }
        None => (pools::open(&config.pools)?, None),
    };
    tokio::spawn(sizes(pools.clone(), known, link.clone(), stop.clone()));
    let counted_pools = pools.clone();
    let engine = engine::Engine::new(engine::EngineConfig {
        node: engine::NodeName::from(config.node.as_str()),
        local: config.local.clone(),
        pools,
        chunk: config.chunk,
        segment: engine::SEGMENT,
        cluster: match &keep {
            Some(keep) => Arc::new(keep::Kept {
                keep: keep.clone(),
                link: link.clone(),
            }),
            None => link.clone(),
        },
        pieces: engine::PIECES,
    })?;
    engine.keep_identity(identity);
    if let Some(keep) = keep {
        engine.keep_through_crash(keep);
    }
    let watcher = vhost::Watcher::start(
        Arc::new(vhost::FileSystem(config.local.clone())),
        vhost::BUDGET,
    )
    .map_err(Error::Room)?;
    {
        let engine = Arc::downgrade(&engine);
        watcher.tell_room(move |free, reserve| {
            if let Some(engine) = engine.upgrade() {
                engine.room_seen(free.free, reserve, free.total);
            }
        });
    }
    let blocks = Arc::new(blocks::Blocks::new(
        engine.clone(),
        link.clone(),
        watcher.clone(),
        vhost_directory(&sockets.blocks),
        config.queues.get(),
    ));
    if engine.kept().is_some_and(|keep| keep.raised()) {
        engine.warm_kept();
    }
    let storage_meter = opentelemetry::global::meter("virtax-storage");
    let _bucket_counters = bucket_counters(&storage_meter, &counted_pools);
    let _open_volumes = {
        let blocks = blocks.clone();
        storage_meter
            .u64_observable_gauge(virtax_program::telemetry::metrics::storage::VOLUMES_OPEN)
            .with_unit("{volume}")
            .with_callback(move |observer| observer.observe(blocks.open_count(), &[]))
            .build()
    };
    let _unpushed_layers = {
        let engine = engine.clone();
        storage_meter
            .u64_observable_gauge(virtax_program::telemetry::metrics::storage::UNPUSHED_LAYERS)
            .with_unit("{layer}")
            .with_callback(move |observer| {
                observer.observe(engine.left_to_push().len() as u64, &[])
            })
            .build()
    };
    let _local_tight = {
        let engine = engine.clone();
        storage_meter
            .u64_observable_gauge(virtax_program::telemetry::metrics::storage::LOCAL_TIGHT)
            .with_callback(move |observer| observer.observe(u64::from(engine.is_tight()), &[]))
            .build()
    };
    let _writes_waiting = {
        let watcher = watcher.clone();
        storage_meter
            .u64_observable_gauge(virtax_program::telemetry::metrics::storage::WRITES_WAITING)
            .with_unit("{request}")
            .with_callback(move |observer| observer.observe(watcher.stats().writes_waiting, &[]))
            .build()
    };
    let _volumes_waiting = {
        let watcher = watcher.clone();
        storage_meter
            .u64_observable_gauge(virtax_program::telemetry::metrics::storage::VOLUMES_WAITING)
            .with_unit("{volume}")
            .with_callback(move |observer| observer.observe(watcher.stats().volumes_waiting, &[]))
            .build()
    };
    let _local_total = {
        let watcher = watcher.clone();
        storage_meter
            .u64_observable_gauge(virtax_program::telemetry::metrics::storage::LOCAL_TOTAL)
            .with_unit("By")
            .with_callback(move |observer| {
                if let Some(total) = watcher.stats().local_total {
                    observer.observe(total, &[]);
                }
            })
            .build()
    };
    let _local_free = {
        let watcher = watcher.clone();
        storage_meter
            .u64_observable_gauge(virtax_program::telemetry::metrics::storage::LOCAL_FREE)
            .with_unit("By")
            .with_callback(move |observer| {
                if let Some(free) = watcher.stats().local_free {
                    observer.observe(free, &[]);
                }
            })
            .build()
    };
    let orders = orders::Orders::new(engine.clone(), link.clone(), module, blocks.clone());
    tokio::spawn(tell_disk(engine.clone(), link.clone(), stop.clone()));
    tokio::spawn(tell_waiting(engine.clone(), link.clone(), stop.clone()));
    let push_before_stop = config.push_before_stop;
    // When the stop was signalled: both pushes of a stop share its time.
    let signalled = Arc::new(std::sync::OnceLock::<Instant>::new());
    // Where every layer ended when the stop was told: what both pushes
    // push, and no more.
    let marked = Arc::new(std::sync::OnceLock::<engine::Marks>::new());
    let ending = tokio::spawn({
        let link = link.clone();
        let stop = stop.clone();
        let blocks = blocks.clone();
        let engine = engine.clone();
        let signalled = Arc::clone(&signalled);
        let marked = Arc::clone(&marked);
        async move {
            stop.cancelled().await;
            // The push leaves room for the blocks' own stop after it, so
            // that push, blocks and the engine's stop end before the
            // server ends itself, with a margin: see Config::stopping_at_most.
            let until = *signalled.get_or_init(Instant::now)
                + push_before_stop.saturating_sub(blocks::SERVED);
            let _ = marked.set(engine.mark());
            let waiting = link.clone();
            let _ = tokio::task::spawn_blocking(move || {
                // The disks are served while the push runs, so a machine
                // writing on goes on through the stop's push; what it writes
                // meanwhile is pushed with the rest, until the deadline.
                push_before_stopping(&engine, &waiting, marked.get().expect("marked"), until);
                blocks.stop();
                engine.write_out();
            })
            .await;
            link.stop();
        }
    });
    let blocks_layer = GrpcServerLayer::new(GrpcTrust::Internal, METHODS, always_traced);
    let link_layer = GrpcServerLayer::new(GrpcTrust::Internal, METHODS, metrics_only);
    let served = tokio::try_join!(
        virtax_program::serve_unix(
            Server::builder().add_service(
                blocks_layer.layer(storage_server::StorageServer::from_arc(blocks.clone())),
            ),
            &sockets.blocks,
            stop.clone(),
        ),
        virtax_program::serve_unix(
            Server::builder().add_service(link_layer.layer(
                storage_link_server::StorageLinkServer::new(link::LinkService {
                    link: link.clone(),
                    orders,
                }),
            )),
            &sockets.link,
            stop,
        ),
    );
    match &served {
        Ok(_) => {
            let _ = ending.await;
        }
        Err(_) => ending.abort(),
    }
    link.stop();
    let stopping = blocks.clone();
    // After a crash nothing is pushed before a worker came.
    let left = match engine.kept().is_some_and(|keep| keep.raised()) {
        true => Duration::ZERO,
        false => push_before_stop.saturating_sub(signalled.get_or_init(Instant::now).elapsed()),
    };
    let _ = tokio::task::spawn_blocking(move || {
        stopping.stop();
        match marked.get() {
            Some(marks) => engine.push_to_then_stop(marks, left),
            None => engine.push_then_stop(left),
        };
    })
    .await;
    served?;
    Ok(())
}
