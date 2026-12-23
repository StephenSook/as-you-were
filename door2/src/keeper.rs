// SPDX-License-Identifier: Apache-2.0
//! One process per machine and grant generation. Its fixed mappings outlive the worker.
use crate::card::{Gone, Lane, Layout, real::Link};
use std::{
    collections::BTreeMap,
    fs::{File, OpenOptions},
    io::{Read, Write},
    net::{Ipv4Addr, SocketAddrV4},
    os::unix::fs::{FileTypeExt, MetadataExt, OpenOptionsExt},
    path::{Path, PathBuf},
    sync::Mutex,
};
use tonic::{Request, Response, Status};
use virtax_cluster::{
    Common,
    proof::NodeProof,
    proto::{
        CardAnswer, CardRequest,
        card_request::Action,
        nodes_server::{Nodes, NodesServer},
    },
};

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Config {
    pub machine: u64,
    pub generation: u64,
    pub lengths: [usize; 5],
    pub local: Ipv4Addr,
    pub storage: SocketAddrV4,
    pub state: PathBuf,
    pub lanes: Vec<Lane>,
    pub files: Option<[PathBuf; 5]>,
    pub common: Common,
}

fn private(p: &Path, dir: bool) -> Result<(), Gone> {
    let m = p.symlink_metadata().map_err(|_| Gone::Storage)?;
    if m.mode() & 0o077 != 0
        || m.uid()
            != std::fs::metadata("/proc/self")
                .map_err(|_| Gone::Storage)?
                .uid()
        || (if dir { !m.is_dir() } else { !m.is_file() })
    {
        return Err(Gone::Configuration);
    }
    Ok(())
}
impl Config {
    pub fn from_env() -> Result<Self, Gone> {
        let path = PathBuf::from(std::env::var_os("DOOR2_CONFIG").ok_or(Gone::Configuration)?);
        private(&path, false)?;
        let cfg: Self = toml::from_str(&std::fs::read_to_string(path).map_err(|_| Gone::Storage)?)
            .map_err(|_| Gone::Configuration)?;
        cfg.validate()?;
        Ok(cfg)
    }
    pub(crate) fn validate(&self) -> Result<(), Gone> {
        let cfg = self;
        let mut seen = std::collections::BTreeSet::new();
        if cfg.machine == 0
            || cfg.generation == 0
            || cfg.lengths.contains(&0)
            || cfg.lanes.is_empty()
            || cfg
                .lanes
                .iter()
                .any(|l| l.writer == 0 || l.boot == 0 || !seen.insert(l.writer))
            || [cfg.local, *cfg.storage.ip()].iter().any(|a| {
                a.is_unspecified() || a.is_multicast() || a.is_loopback() || a.is_broadcast()
            })
            || cfg.storage.port() == 0
            || !cfg.proof().configured()
        {
            return Err(Gone::Configuration);
        }
        private(&cfg.state, true)
    }
    pub(crate) fn proof(&self) -> NodeProof {
        NodeProof::new(self.common.node_key.as_ref())
    }
    pub(crate) fn layout(&self) -> Layout {
        Layout {
            machine: self.machine,
            generation: self.generation,
            lengths: self.lengths,
        }
    }
    fn path(&self, name: &str, l: Lane) -> PathBuf {
        self.state.join(format!(
            "{}-{}-{}-{}-{name}",
            self.machine, self.generation, l.writer, l.boot
        ))
    }
    pub(crate) fn save(&self, name: &str, l: Lane, data: &[u8]) -> Result<(), Gone> {
        let mut f = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(self.path(name, l))
            .map_err(|_| Gone::Storage)?;
        f.write_all(data)
            .and_then(|_| f.sync_all())
            .and_then(|_| File::open(&self.state)?.sync_all())
            .map_err(|_| Gone::Storage)
    }
    pub(crate) fn consume(&self, l: Lane) -> Result<[u8; 160], Gone> {
        let path = self.path("ready", l);
        private(&path, false)?;
        let mut bytes = [0; 160];
        let mut f = File::open(path).map_err(|_| Gone::Storage)?;
        if f.metadata().map_err(|_| Gone::Storage)?.len() != 160 {
            return Err(Gone::Refused);
        }
        f.read_exact(&mut bytes).map_err(|_| Gone::Storage)?;
        // A crash here can spend a spare. It must never give it to two readers.
        self.save("spent", l, &[])?;
        Ok(bytes)
    }
}

struct Grant {
    link: Link,
    ticket: [u8; 32],
    attached: bool,
    closed: bool,
}
struct Keeper {
    layout: Layout,
    grants: Mutex<BTreeMap<Lane, Grant>>,
}
impl Keeper {
    fn new(cfg: &Config) -> Result<Self, Gone> {
        if cfg.local != *cfg.storage.ip() {
            return Err(Gone::Configuration);
        }
        let mut files = Vec::new();
        let mut seen = std::collections::BTreeSet::new();
        for (i, path) in cfg
            .files
            .as_ref()
            .ok_or(Gone::Configuration)?
            .iter()
            .enumerate()
        {
            let f = OpenOptions::new()
                .read(true)
                .write(i >= 2)
                .open(path)
                .map_err(|_| Gone::Storage)?;
            let m = f.metadata().map_err(|_| Gone::Storage)?;
            if !seen.insert((m.dev(), m.ino()))
                || !(m.file_type().is_char_device()
                    || m.file_type().is_block_device()
                    || (m.is_file() && m.len() == cfg.lengths[i] as u64))
            {
                return Err(Gone::Configuration);
            }
            files.push(f);
        }
        let mut grants = BTreeMap::new();
        for &lane in &cfg.lanes {
            let link = Link::make(cfg, Some(&files))?;
            let mut ticket = [0; 32];
            File::open("/dev/urandom")
                .and_then(|mut f| f.read_exact(&mut ticket))
                .map_err(|_| Gone::Storage)?;
            grants.insert(
                lane,
                Grant {
                    link,
                    ticket,
                    attached: false,
                    closed: false,
                },
            );
        }
        // Restarting the keeper needs a new generation, even if the old process died.
        cfg.save("served", Lane { writer: 0, boot: 0 }, &[])?;
        Ok(Self {
            layout: cfg.layout(),
            grants: Mutex::new(grants),
        })
    }
}
#[tonic::async_trait]
impl Nodes for Keeper {
    async fn card(&self, req: Request<CardRequest>) -> Result<Response<CardAnswer>, Status> {
        let q = req.into_inner();
        let refuse = || Status::failed_precondition("card grant refused");
        if q.machine != self.layout.machine || q.generation != self.layout.generation {
            return Err(refuse());
        }
        let mut grants = self.grants.lock().map_err(|_| refuse())?;
        let g = grants
            .get_mut(&Lane {
                writer: q.writer,
                boot: q.boot,
            })
            .ok_or_else(refuse)?;
        let mut answer = CardAnswer::default();
        match q.action() {
            Action::Prepare
                if !g.closed && !g.attached && q.ticket.is_empty() && q.endpoint.is_empty() =>
            {
                answer.ticket = g.ticket.to_vec();
                answer.endpoint = g.link.endpoint.to_vec();
            }
            Action::Attach if !g.closed && !g.attached && q.ticket == g.ticket => {
                let wire = q.endpoint.as_slice().try_into().map_err(|_| refuse())?;
                g.attached = true;
                g.link
                    .pair(wire, &self.layout.lengths)
                    .map_err(|_| refuse())?;
            }
            Action::Close if q.ticket == g.ticket && q.endpoint.is_empty() => {
                g.closed = true;
                g.link.revoke().map_err(|_| refuse())?;
            }
            _ => return Err(refuse()),
        }
        Ok(Response::new(answer))
    }
}

pub fn serve(cfg: Config) -> Result<(), Gone> {
    cfg.validate()?;
    let keeper = Keeper::new(&cfg)?;
    let service = NodesServer::with_interceptor(keeper, cfg.proof().check());
    runtime()?
        .block_on(
            tonic::transport::Server::builder()
                .add_service(service)
                .serve(cfg.storage.into()),
        )
        .map_err(|_| Gone::Reset)
}
pub(crate) fn runtime() -> Result<tokio::runtime::Runtime, Gone> {
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|_| Gone::Storage)
}
