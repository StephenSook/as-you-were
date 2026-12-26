//! virtax's storage server in a process of its own, with one disk in one pool, and what a cluster would say to it.

use crate::BLOCKS;
use prost::Message;
use raise_first::disks;
use std::ffi::CString;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::net::UnixStream;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};
use tokio::sync::mpsc;
use tokio_stream::wrappers::UnboundedReceiverStream;
use virtax_program::testing::Running;
use virtax_storage::storage_link_client::StorageLinkClient;
use virtax_storage::{
    Answered, AnyLayer, AskSegment, AskVolume, Held, Layer, NoSuchVolume, PoolFull, Segment, SegmentAnswer,
    TalkRequest, Volume, VolumeAnswer, answered, any_layer, asked, layer, segment, talk_answer, talk_request,
};

pub const DISK: &str = "data";
const SIZE: u64 = 256 << 20;
const POOL: u64 = 1 << 30;
const NODE: &str = "one";

/// The parts of the pool that were given to the disk. They are kept beside the machine, as a cluster keeps them.
struct Cluster {
    record: PathBuf,
    pool: u64,
    given: Vec<Segment>,
}

impl Cluster {
    fn open(record: PathBuf, pool: u64) -> Result<Self, String> {
        let bytes = std::fs::read(&record).unwrap_or_default();
        let (mut rest, mut given) = (&bytes[..], Vec::new());
        while !rest.is_empty() {
            let segment = Segment::decode_length_delimited(&mut rest);
            given.push(segment.map_err(|error| format!("{}: {error}", record.display()))?);
        }
        Ok(Self { record, pool, given })
    }

    fn give(&mut self, layer: Option<AnyLayer>) -> std::io::Result<Option<Segment>> {
        let at = self.given.len() as u64 * virtax_storage::engine::SEGMENT;
        if at + virtax_storage::engine::SEGMENT > self.pool {
            return Ok(None);
        }
        let held = Held { by: NODE.into(), layer };
        let segment = Segment { on: "pool".into(), at, r#use: Some(segment::Use::Held(held)) };
        self.given.push(segment.clone());
        let bytes: Vec<u8> = self.given.iter().flat_map(Message::encode_length_delimited_to_vec).collect();
        let new = self.record.with_extension("new");
        std::fs::write(&new, bytes)?;
        std::fs::rename(new, &self.record)?;
        Ok(Some(segment))
    }

    fn answer(&mut self, ask: asked::Ask) -> answered::To {
        let live = format!("{DISK}-live");
        match ask {
            asked::Ask::Volume(AskVolume { volume }) if volume == DISK => answered::To::Volume(VolumeAnswer {
                segments: self.given.clone(),
                volume: Some(Volume {
                    name: volume,
                    size: SIZE,
                    chain: vec![Layer { layer: live, is: layer::Is::Live.into() }],
                    open: Some(NODE.into()),
                    left: None,
                }),
            }),
            asked::Ask::Volume(AskVolume { volume }) => answered::To::Missing(NoSuchVolume { volume }),
            asked::Ask::Segment(AskSegment { layer, .. })
                if layer == Some(AnyLayer { kind: Some(any_layer::Kind::Disk(live)) }) =>
            {
                match self.give(layer) {
                    Ok(Some(segment)) => answered::To::Segment(SegmentAnswer { segment: Some(segment) }),
                    Ok(None) => answered::To::None(PoolFull {}),
                    Err(error) => panic!("{}: {error}", self.record.display()),
                }
            }
            _ => answered::To::None(PoolFull {}),
        }
    }
}

/// The server's own disk, with virtax's local store on it and the pool as a file. What virtax writes to a real pool is
/// there when it is told so, and it throws its own copy away then; a file does the same only when the kernel does not
/// keep back what is written to it.
fn mount(disk: &Path, folder: &Path) -> Result<(), String> {
    let failed = |error: std::io::Error| format!("{}: {error}", disk.display());
    std::fs::create_dir_all(folder).map_err(failed)?;
    let [from, to] = [disk, folder].map(|path| CString::new(path.as_os_str().as_bytes()).expect("a path has no zero"));
    // SAFETY: three texts that end, and no options.
    let done =
        unsafe { libc::mount(from.as_ptr(), to.as_ptr(), c"ext4".as_ptr(), libc::MS_SYNCHRONOUS, std::ptr::null()) };
    if done == 0 { Ok(()) } else { Err(failed(std::io::Error::last_os_error())) }
}

/// Starts it, or starts it again after the crash of the boot `after`. What it shares with the machine lies in `kept`;
/// all else is on the `disk` of the server, which has an empty file system at first.
pub async fn start(
    programs: &Path,
    kept: &Path,
    sockets: &Path,
    disk: &Path,
    after: Option<&str>,
) -> Result<Running, String> {
    let failed = |what: &Path, error: std::io::Error| format!("{}: {error}", what.display());
    let own = sockets.join("disk");
    mount(disk, &own)?;
    let (local, tables) = (own.join("local"), kept.join("tables"));
    for folder in [&local, &tables, &sockets.to_owned()] {
        std::fs::create_dir_all(folder).map_err(|error| failed(folder, error))?;
    }
    if let Some(crashed) = after {
        disks::give_leave(&tables, &sockets.join("raised"), crashed)?;
    } else {
        let known = "id = \"known\"\nfresh = false\n\n[behind]\n";
        std::fs::write(local.join("store"), known).map_err(|error| failed(&local, error))?;
    }
    let config = sockets.join("storage.toml");
    let says = format!(
        "node = \"{NODE}\"\nlocal = \"{}\"\nqueues = 2\npush_before_stop_seconds = 1\n\n[pools.pool]\nfile = \"{}\"\nsize = {POOL}\n",
        local.display(),
        own.join("pool").display(),
    );
    std::fs::write(&config, says).map_err(|error| failed(&config, error))?;
    let (blocks, link) = (sockets.join(BLOCKS), sockets.join("link.sock"));
    let mut cluster = Cluster::open(kept.join("cluster"), POOL)?;
    let mut running = Running::start_with(
        text(&programs.join("virtax-worker"))?,
        &["storage", "--config", text(&config)?, "--blocks", text(&blocks)?, "--link", text(&link)?],
        &[("VIRTAX_KEEP_STORAGE", text(&tables)?)],
    );
    let since = Instant::now();
    // A socket has its name a moment before anybody listens at it.
    while !(blocks.exists() && UnixStream::connect(&link).is_ok()) {
        if let Some(status) = running.exited() {
            return Err(format!("the storage server ended: {status}"));
        }
        if since.elapsed() > Duration::from_secs(20) {
            return Err("the storage server does not start".into());
        }
        tokio::time::sleep(Duration::from_millis(2)).await;
    }
    let (says, said) = mpsc::unbounded_channel();
    let mut client = StorageLinkClient::new(virtax_program::unix_channel(&link));
    let talk = client.talk(UnboundedReceiverStream::new(said)).await;
    let mut asks = talk.map_err(|status| format!("the storage server does not talk: {status}"))?.into_inner();
    tokio::spawn(async move {
        while let Ok(Some(message)) = asks.message().await {
            let Some(talk_answer::Said::Asked(asked)) = message.said else { continue };
            let to = asked.ask.map(|ask| cluster.answer(ask));
            let answered = Answered { question: asked.question, to };
            // ignored: the storage server has gone then, and the round sees that
            let _ = says.send(TalkRequest { from_worker: Some(talk_request::FromWorker::Answered(answered)) });
        }
    });
    Ok(running)
}

fn text(path: &Path) -> Result<&str, String> {
    path.to_str().ok_or(format!("{} is not text", path.display()))
}
