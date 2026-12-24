//! virtax's own storage server in a process of its own, with a file as its
//! pool, and what the cluster says to it.

use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use tokio::sync::mpsc;
use tokio_stream::wrappers::UnboundedReceiverStream;
use tonic::{Request, Response, Status};
use virtax_program::testing::Running;
use virtax_storage::storage_link_client::StorageLinkClient;
use virtax_storage::storage_server::{self, StorageServer};
use virtax_storage::{
    Answered, AnyLayer, AskSegment, AskVolume, AttachAnswer, AttachRequest, CannotServe,
    DetachAnswer, DetachRequest, Held, Layer, NoSuchVolume, PoolFull, Segment, SegmentAnswer,
    TalkRequest, Volume, VolumeAnswer, answered, any_layer, asked, layer, segment, talk_answer,
    talk_request,
};

pub const VOLUME: &str = "data";
const SIZE: u64 = 1 << 30;
const POOL: u64 = 64 << 30;
const NODE: &str = "one";

/// The cluster as the storage server knows it: one volume, with one layer
/// that is written to, and the parts of the pool that were given to it.
#[derive(Default)]
pub struct Cluster {
    given: Vec<Segment>,
    /// Another server has the volume.
    pub elsewhere: bool,
    /// When that was said.
    pub said: Option<Instant>,
}

impl Cluster {
    fn answer(&mut self, ask: asked::Ask) -> answered::To {
        let live = format!("{VOLUME}-live");
        match ask {
            asked::Ask::Volume(AskVolume { volume }) if volume == VOLUME => {
                if self.elsewhere {
                    self.said.get_or_insert_with(Instant::now);
                }
                let of_it = |segment: &&Segment| {
                    let layer = Some(AnyLayer {
                        kind: Some(any_layer::Kind::Disk(live.clone())),
                    });
                    matches!(&segment.r#use, Some(segment::Use::Held(held)) if held.layer == layer)
                };
                answered::To::Volume(VolumeAnswer {
                    segments: self.given.iter().filter(of_it).cloned().collect(),
                    volume: Some(Volume {
                        name: volume,
                        size: SIZE,
                        chain: vec![Layer {
                            layer: live.clone(),
                            is: layer::Is::Live.into(),
                        }],
                        open: Some(if self.elsewhere { "two" } else { NODE }.to_owned()),
                        left: None,
                    }),
                })
            }
            asked::Ask::Volume(AskVolume { volume }) => {
                answered::To::Missing(NoSuchVolume { volume })
            }
            asked::Ask::Segment(AskSegment { layer, .. }) => {
                let at = self.given.len() as u64 * virtax_storage::engine::SEGMENT;
                if at + virtax_storage::engine::SEGMENT > POOL {
                    return answered::To::None(PoolFull {});
                }
                let segment = Segment {
                    on: "pool".to_owned(),
                    at,
                    r#use: Some(segment::Use::Held(Held {
                        by: NODE.to_owned(),
                        layer,
                    })),
                };
                self.given.push(segment.clone());
                answered::To::Segment(SegmentAnswer {
                    segment: Some(segment),
                })
            }
            _ => answered::To::None(PoolFull {}),
        }
    }
}

pub struct Storage {
    running: Running,
    pub blocks: PathBuf,
    link: PathBuf,
}

impl Storage {
    /// Starts the storage server on what is in `directory`, with its tables
    /// of open requests in `tables`. `again` says that it is the second one.
    pub async fn start(
        directory: &Path,
        tables: &Path,
        cluster: &Arc<Mutex<Cluster>>,
        again: bool,
    ) -> Self {
        let storage = Self::alone(directory, tables, again).await;
        storage.talk(cluster).await;
        storage
    }

    /// The same, with no worker there yet.
    pub async fn alone(directory: &Path, tables: &Path, again: bool) -> Self {
        let local = directory.join("local");
        std::fs::create_dir_all(&local).unwrap();
        std::fs::create_dir_all(tables).unwrap();
        let private = std::fs::Permissions::from_mode(0o700);
        std::fs::set_permissions(tables, private).unwrap();
        if !again {
            let known = "id = \"known\"\nfresh = false\n\n[behind]\n";
            std::fs::write(local.join("store"), known).unwrap();
        }
        let config = directory.join("storage.toml");
        let says = format!(
            "node = \"{NODE}\"\nlocal = \"{}\"\nqueues = 2\npush_before_stop_seconds = 1\n\n[pools.pool]\nfile = \"{}\"\nsize = {POOL}\n",
            local.display(),
            directory.join("pool").display(),
        );
        std::fs::write(&config, says).unwrap();
        let (blocks, link) = (directory.join("blocks.sock"), directory.join("link.sock"));
        for old in [&blocks, &link] {
            let _ = std::fs::remove_file(old);
        }
        // The tables are on a drive here, which is right while no Linux
        // crashes: only a storage server built for tests takes that.
        let environment = [
            ("VIRTAX_KEEP_STORAGE", tables.to_str().unwrap()),
            ("VIRTAX_TEST_KEEP_ON_A_DRIVE", "1"),
        ];
        if again {
            // The boot whose Linux crashed: here it is the one that runs.
            let boot = std::fs::read("/proc/sys/kernel/random/boot_id").unwrap();
            std::fs::write(directory.join("raised"), boot).unwrap();
        }
        let worker = std::env::var("VIRTAX_TRY_WORKER").expect("VIRTAX_TRY_WORKER is not set");
        let arguments = [
            "storage",
            "--config",
            config.to_str().unwrap(),
            "--blocks",
            blocks.to_str().unwrap(),
            "--link",
            link.to_str().unwrap(),
        ];
        let mut running = Running::start_with(&worker, &arguments, &environment);
        let since = Instant::now();
        while !(blocks.exists() && link.exists()) {
            assert!(running.exited().is_none(), "the storage server ended");
            assert!(since.elapsed() < Duration::from_secs(20));
            tokio::time::sleep(Duration::from_millis(2)).await;
        }
        Self {
            running,
            blocks,
            link,
        }
    }

    /// The worker comes, and answers what the storage server asks.
    pub async fn talk(&self, cluster: &Arc<Mutex<Cluster>>) {
        let (says, said) = mpsc::unbounded_channel();
        let mut client = StorageLinkClient::new(virtax_program::unix_channel(&self.link));
        let talk = client.talk(UnboundedReceiverStream::new(said)).await;
        let mut asks = talk.expect("the storage server talks").into_inner();
        let cluster = cluster.clone();
        tokio::spawn(async move {
            while let Ok(Some(message)) = asks.message().await {
                let Some(talk_answer::Said::Asked(asked)) = message.said else {
                    continue;
                };
                let to = asked.ask.map(|ask| cluster.lock().unwrap().answer(ask));
                let _ = says.send(TalkRequest {
                    from_worker: Some(talk_request::FromWorker::Answered(Answered {
                        question: asked.question,
                        to,
                    })),
                });
            }
        });
    }

    /// Stops it where it is, with the requests it has. It ends when it is
    /// dropped, and does not run again without [`Storage::thaw`].
    pub fn freeze(&self) {
        let id = libc::pid_t::try_from(self.running.id().unwrap()).unwrap();
        // SAFETY: it is this test's own child.
        assert_eq!(unsafe { libc::kill(id, libc::SIGSTOP) }, 0);
        let mut status = 0;
        // SAFETY: `status` is a valid place for the answer.
        let of = unsafe { libc::waitpid(id, &raw mut status, libc::WUNTRACED) };
        assert!(of == id && libc::WIFSTOPPED(status), "it stops");
    }

    pub fn thaw(&self) {
        let id = libc::pid_t::try_from(self.running.id().unwrap()).unwrap();
        // SAFETY: it is this test's own child.
        assert_eq!(unsafe { libc::kill(id, libc::SIGCONT) }, 0);
    }
}

/// Says of every volume that it is not to be served here any more, as the
/// storage server does, and when it was asked.
#[derive(Clone, Default)]
pub struct Refusing(pub Arc<Mutex<Vec<Instant>>>);

impl Refusing {
    pub fn serve(&self, blocks: PathBuf) {
        let router =
            tonic::transport::Server::builder().add_service(StorageServer::new(self.clone()));
        tokio::spawn(async move {
            let stop = tokio_util::sync::CancellationToken::new();
            virtax_program::serve_unix(router, &blocks, stop).await
        });
    }
}

#[tonic::async_trait]
impl storage_server::Storage for Refusing {
    async fn attach(
        &self,
        request: Request<AttachRequest>,
    ) -> Result<Response<AttachAnswer>, Status> {
        let volume = request.into_inner().volume;
        let mut asked = self.0.lock().unwrap();
        asked.push(Instant::now());
        Err(virtax_program::failure(
            tonic::Code::FailedPrecondition,
            format!("volume {volume} is not served: server two has it open"),
            "virtax.storage.NotServed",
            &CannotServe { volume },
        ))
    }

    async fn detach(&self, _: Request<DetachRequest>) -> Result<Response<DetachAnswer>, Status> {
        Err(Status::unimplemented("nothing was attached"))
    }
}
