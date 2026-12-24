// SPDX-License-Identifier: Apache-2.0
//! One process per machine and grant generation. Its fixed mappings outlive the worker.
#[cfg(not(test))]
use crate::card::real::Link;
use crate::card::{Gone, Lane, Layout};
#[cfg(test)]
use tests::Link;
#[cfg(test)]
mod tests;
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

#[derive(Clone, serde::Deserialize)]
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
    pub strict_note: Option<StrictNote>,
    #[cfg(feature = "rig")]
    #[serde(default)]
    pub ssh_control: bool,
}

#[derive(Clone, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StrictNote {
    pub path: PathBuf,
    pub run: u64,
    pub recovery: Strict,
}

#[derive(Clone, serde::Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Strict {
    Strict,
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
    pub(crate) fn control(&self) -> SocketAddrV4 {
        #[cfg(feature = "rig")]
        if self.ssh_control {
            return SocketAddrV4::new(Ipv4Addr::LOCALHOST, self.storage.port());
        }
        self.storage
    }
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
        for (ready, spent) in [("ready", "spent"), ("ready-next", "spent-next")] {
            let path = self.path(ready, l);
            private(&path, false)?;
            let mut bytes = [0; 160];
            let mut f = File::open(path).map_err(|_| Gone::Storage)?;
            if f.metadata().map_err(|_| Gone::Storage)?.len() != 160 {
                return Err(Gone::Refused);
            }
            f.read_exact(&mut bytes).map_err(|_| Gone::Storage)?;
            // Only a collision permits moving on. Never return an unsynced ticket.
            let mark = match OpenOptions::new()
                .write(true)
                .create_new(true)
                .mode(0o600)
                .open(self.path(spent, l))
            {
                Ok(mark) => mark,
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(_) => return Err(Gone::Storage),
            };
            mark.sync_all()
                .and_then(|_| File::open(&self.state)?.sync_all())
                .map_err(|_| Gone::Storage)?;
            return Ok(bytes);
        }
        Err(Gone::Refused)
    }
}

struct Spare {
    link: Link,
    ticket: [u8; 32],
    retired: bool,
}
impl Spare {
    fn new(cfg: &Config, files: &[File]) -> Result<Self, Gone> {
        let mut ticket = [0; 32];
        File::open("/dev/urandom")
            .and_then(|mut f| f.read_exact(&mut ticket))
            .map_err(|_| Gone::Storage)?;
        Ok(Self {
            link: Link::make(cfg, Some(files))?,
            ticket,
            retired: false,
        })
    }
}
struct Protection {
    path: PathBuf,
    note: crate::note::Note,
    uncertain: bool,
}

impl Protection {
    fn arm(cfg: &Config, link: &Link, files: &[File]) -> Result<Option<Self>, Gone> {
        let Some(target) = &cfg.strict_note else {
            return Ok(None);
        };
        let (at, id) = link.pci()?;
        let boot = std::fs::read_to_string("/proc/sys/kernel/random/boot_id")
            .map_err(|_| Gone::Storage)?;
        let note = crate::note::Note::new(boot.trim(), target.run, cfg.generation, &at, &id)
            .ok_or(Gone::Configuration)?;
        let p = Self {
            path: target.path.clone(),
            note,
            uncertain: false,
        };
        let file = p.file()?;
        let m = file.metadata().map_err(|_| Gone::Storage)?;
        for other in files {
            let s = other.metadata().map_err(|_| Gone::Storage)?;
            if (s.dev(), s.ino()) == (m.dev(), m.ino()) {
                return Err(Gone::Configuration);
            }
        }
        p.note.change(file, true)?;
        Ok(Some(p))
    }

    fn file(&self) -> Result<File, Gone> {
        private(&self.path, false)?;
        let f = File::options()
            .read(true)
            .write(true)
            .open(&self.path)
            .map_err(|_| Gone::Storage)?;
        if f.metadata().map_err(|_| Gone::Storage)?.len() != crate::note::Note::SIZE as u64 {
            return Err(Gone::Configuration);
        }
        Ok(f)
    }
    fn release(&mut self) -> Result<(), Gone> {
        if self.uncertain {
            return Err(Gone::Uncertain);
        }
        let result = self.note.change(self.file()?, false);
        self.uncertain = result == Err(Gone::Uncertain);
        result
    }
}

struct Grant {
    spares: [Spare; 2],
    attached: Option<usize>,
    protection: Option<Protection>,
    closed: bool,
}
impl Drop for Grant {
    fn drop(&mut self) {
        if let Some(p) = &mut self.protection
            && (self.spares.iter_mut().any(|s| s.link.revoke().is_err()) || p.release().is_err())
        {
            eprintln!("could not retire the strict card note");
        }
    }
}
struct Keeper {
    layout: Layout,
    cfg: Config,
    files: Vec<File>,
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
        // Restarting the keeper needs a new generation, even if the old process died.
        cfg.save("served", Lane { writer: 0, boot: 0 }, &[])?;
        let mut grants = BTreeMap::new();
        for &lane in &cfg.lanes {
            grants.insert(
                lane,
                Grant {
                    spares: [Spare::new(cfg, &files)?, Spare::new(cfg, &files)?],
                    attached: None,
                    protection: None,
                    closed: false,
                },
            );
        }
        Ok(Self {
            layout: cfg.layout(),
            cfg: cfg.clone(),
            files,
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
        let index = g
            .spares
            .iter()
            .position(|s| !s.retired && q.ticket == s.ticket);
        match q.action() {
            Action::Prepare if !g.closed && g.attached.is_none() && q.endpoint.is_empty() => {
                // Present the first ticket to ask for the second endpoint.
                let i = match (q.ticket.is_empty(), index) {
                    (true, _) => 0,
                    (false, Some(0)) => 1,
                    _ => return Err(refuse()),
                };
                let s = &g.spares[i];
                if s.retired {
                    return Err(refuse());
                }
                answer.ticket = s.ticket.to_vec();
                answer.endpoint = s.link.endpoint.to_vec();
            }
            Action::Attach if !g.closed && g.attached.is_none() => {
                let i = index.ok_or_else(refuse)?;
                let s = &mut g.spares[i];
                // An empty endpoint retires a ticket after a client-side pair failure.
                let paired = q
                    .endpoint
                    .as_slice()
                    .try_into()
                    .is_ok_and(|wire| s.link.pair(wire, &self.layout.lengths).is_ok());
                let protection = if paired {
                    Protection::arm(&self.cfg, &s.link, &self.files)
                } else {
                    Err(Gone::Refused)
                };
                let Ok(protection) = protection else {
                    s.retired = true;
                    s.link.revoke().map_err(|_| refuse())?;
                    *s = Spare::new(&self.cfg, &self.files).map_err(|_| refuse())?;
                    return Err(refuse());
                };
                g.protection = protection;
                g.attached = Some(i);
            }
            Action::Close if index.is_some() && index == g.attached && q.endpoint.is_empty() => {
                for s in &mut g.spares {
                    s.link.revoke().map_err(|_| refuse())?;
                }
                if let Some(p) = &mut g.protection {
                    p.release().map_err(|_| refuse())?;
                    g.protection = None;
                }
                g.closed = true;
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
                .serve(cfg.control().into()),
        )
        .map_err(|_| Gone::Reset)
}
pub(crate) fn runtime() -> Result<tokio::runtime::Runtime, Gone> {
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|_| Gone::Storage)
}
