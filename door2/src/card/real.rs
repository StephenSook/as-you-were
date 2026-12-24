// SPDX-License-Identifier: Apache-2.0
use super::*;
use crate::keeper::{Config, runtime};
use std::{
    collections::BTreeMap, ffi::c_void, fs::File, os::fd::AsRawFd, ptr::NonNull, time::Duration,
};
use virtax_cluster::{
    proof::NodeProof,
    proto::{CardAnswer, CardRequest, card_request::Action, nodes_client::NodesClient},
};

unsafe extern "C" {
    fn card_make(
        out: *mut *mut c_void,
        ip: *const u8,
        files: *const i32,
        sizes: *const usize,
        wire: *mut u8,
        failed: *mut i32,
    ) -> i32;
    fn card_pair(p: *mut c_void, wire: *const u8, sizes: *const usize) -> i32;
    fn card_io(p: *mut c_void, slot: i32, off: usize, data: *mut u8, n: usize, write: i32) -> i32;
    #[cfg(not(test))]
    fn card_device(p: *mut c_void) -> *const std::ffi::c_char;
    #[cfg(not(test))]
    fn card_revoke(p: *mut c_void) -> i32;
    fn card_drop(p: *mut c_void) -> i32;
}
pub(crate) struct Link {
    p: NonNull<c_void>,
    pub endpoint: [u8; 128],
    failed: bool,
    state: std::path::PathBuf,
}
// The opaque handle owns its PD, queue, mappings and transfer buffer. No shared C state.
// Calls need exclusive access. The keeper serializes them under its grants lock.
unsafe impl Send for Link {}
// No endpoint data in diagnostics. Keep the evidence even if the process exits.
fn retained(state: &std::path::Path, rc: i32) {
    use std::{io::Write, os::unix::fs::OpenOptionsExt};
    eprintln!("card cleanup failed ({rc}), registered memory retained");
    let record = || -> std::io::Result<()> {
        let mut log = File::options()
            .append(true)
            .create(true)
            .mode(0o600)
            .open(state.join("revoke-failed"))?;
        writeln!(log, "{rc}")?;
        log.sync_all()?;
        File::open(state)?.sync_all()
    };
    if record().is_err() {
        eprintln!("could not record the card cleanup failure");
    }
}

impl Drop for Link {
    fn drop(&mut self) {
        let rc = unsafe { card_drop(self.p.as_ptr()) };
        if rc != 0 {
            retained(&self.state, rc);
        }
    }
}
impl Link {
    pub(crate) fn make(cfg: &Config, files: Option<&[File]>) -> Result<Self, Gone> {
        let mut endpoint = [0; 128];
        let mut p = std::ptr::null_mut();
        let mut failed = -1;
        let fds = files.map(|fs| fs.iter().map(AsRawFd::as_raw_fd).collect::<Vec<_>>());
        if fds.as_ref().is_some_and(|v| v.len() != 5) {
            return Err(Gone::Configuration);
        }
        // Input arrays are borrowed for this call only. The C side owns its mappings.
        let rc = unsafe {
            card_make(
                &mut p,
                cfg.local.octets().as_ptr(),
                fds.as_ref().map_or(std::ptr::null(), Vec::as_ptr),
                cfg.lengths.as_ptr(),
                endpoint.as_mut_ptr(),
                &mut failed,
            )
        };
        if rc != 0 {
            if !p.is_null() {
                retained(&cfg.state, rc);
            }
            return Err(
                match [
                    Slot::Memory,
                    Slot::Disk,
                    Slot::Votes,
                    Slot::Log,
                    Slot::Saves,
                ]
                .get(failed as usize)
                {
                    Some(s) => Gone::Registration(*s, rc),
                    None => Gone::Transport(rc),
                },
            );
        }
        Ok(Self {
            p: NonNull::new(p).ok_or(Gone::Reset)?,
            endpoint,
            failed: false,
            state: cfg.state.clone(),
        })
    }
    pub(crate) fn pair(&mut self, wire: &[u8; 128], sizes: &[usize; 5]) -> Result<(), Gone> {
        let rc = unsafe { card_pair(self.p.as_ptr(), wire.as_ptr(), sizes.as_ptr()) };
        if rc == 0 {
            Ok(())
        } else {
            Err(Gone::Transport(rc))
        }
    }
    #[cfg(not(test))]
    pub(crate) fn pci(&self) -> Result<(String, String), Gone> {
        use std::path::Path;
        // Resolve the port selected by verbs, including auxiliary devices.
        let ptr = unsafe { card_device(self.p.as_ptr()) };
        if ptr.is_null() {
            return Err(Gone::Configuration);
        }
        let name = unsafe { std::ffi::CStr::from_ptr(ptr) }
            .to_str()
            .map_err(|_| Gone::Configuration)?;
        let path = Path::new("/sys/class/infiniband")
            .join(name)
            .join("device")
            .canonicalize()
            .map_err(|_| Gone::Storage)?;
        for parent in path.ancestors() {
            let Some(at) = parent.file_name().and_then(|s| s.to_str()) else {
                continue;
            };
            if !Path::new("/sys/bus/pci/devices")
                .join(at)
                .canonicalize()
                .is_ok_and(|p| p == parent)
            {
                continue;
            }
            let read = |field| {
                let text =
                    std::fs::read_to_string(parent.join(field)).map_err(|_| Gone::Storage)?;
                u16::from_str_radix(text.trim().trim_start_matches("0x"), 16)
                    .map_err(|_| Gone::Configuration)
            };
            return Ok((
                at.into(),
                format!("{:04x}:{:04x}", read("vendor")?, read("device")?),
            ));
        }
        Err(Gone::Configuration)
    }

    #[cfg(not(test))]
    pub(crate) fn revoke(&mut self) -> Result<(), Gone> {
        let rc = unsafe { card_revoke(self.p.as_ptr()) };
        if rc != 0 {
            retained(&self.state, rc);
            return Err(Gone::Transport(rc));
        }
        Ok(())
    }
    fn io(&mut self, slot: Slot, off: usize, data: &mut [u8], write: bool) -> Result<(), Gone> {
        if self.failed {
            return Err(Gone::Reset);
        }
        // Only the C staging buffer is posted, never this Rust slice.
        let rc = unsafe {
            card_io(
                self.p.as_ptr(),
                slot as i32,
                off,
                data.as_mut_ptr(),
                data.len(),
                i32::from(write),
            )
        };
        self.failed = rc != 0;
        match rc {
            0 => Ok(()),
            -1 => Err(Gone::Refused), // A remote access error, distinct from a local errno.
            _ => Err(Gone::Uncertain),
        }
    }
}

fn request(cfg: &Config, l: Lane, action: Action) -> CardRequest {
    CardRequest {
        machine: cfg.machine,
        generation: cfg.generation,
        writer: l.writer,
        boot: l.boot,
        action: action as i32,
        ..Default::default()
    }
}
async fn call(cfg: &Config, proof: NodeProof, q: CardRequest) -> Result<CardAnswer, Gone> {
    let channel = tonic::transport::Endpoint::from_shared(format!("http://{}", cfg.control()))
        .map_err(|_| Gone::Configuration)?
        .connect_timeout(Duration::from_secs(5))
        .timeout(Duration::from_secs(5))
        .connect()
        .await
        .map_err(|_| Gone::Reset)?;
    let mut client = NodesClient::with_interceptor(channel, proof.carry());
    client
        .card(q)
        .await
        .map(tonic::Response::into_inner)
        .map_err(|s| match s.code() {
            tonic::Code::PermissionDenied => Gone::Closed,
            tonic::Code::FailedPrecondition => Gone::Refused,
            _ => Gone::Uncertain,
        })
}
struct Active {
    link: Link,
    ticket: Vec<u8>,
    closed: bool,
}
pub struct Real {
    cfg: Config,
    lanes: BTreeMap<Lane, Active>,
}

impl Real {
    pub fn prepare(cfg: &Config) -> Result<(), Gone> {
        cfg.validate()?;
        let rt = runtime()?;
        for &l in &cfg.lanes {
            let mut q = request(cfg, l, Action::Prepare);
            for name in ["ready", "ready-next"] {
                let answer = rt.block_on(call(cfg, cfg.proof(), q.clone()))?;
                if answer.ticket.len() != 32
                    || answer.endpoint.len() != 128
                    || answer.ticket == q.ticket
                {
                    return Err(Gone::Refused);
                }
                q.ticket.clone_from(&answer.ticket);
                let mut bytes = answer.ticket;
                bytes.extend_from_slice(&answer.endpoint);
                cfg.save(name, l, &bytes)?;
            }
        }
        Ok(())
    }
    pub fn connect_from_env() -> Result<Self, Gone> {
        let cfg = Config::from_env()?;
        let rt = runtime()?;
        let mut lanes = BTreeMap::new();
        for &l in &cfg.lanes {
            let attach = || {
                let mut link = Link::make(&cfg, None)?;
                let data = cfg.consume(l)?;
                let mut q = request(&cfg, l, Action::Attach);
                q.ticket = data[..32].to_vec();
                let ticket = q.ticket.clone();
                let wire = data[32..].try_into().map_err(|_| Gone::Refused)?;
                if link.pair(wire, &cfg.lengths).is_ok() {
                    q.endpoint = link.endpoint.to_vec();
                }
                // Pair locally first. Only a confirmed refusal permits a second attempt.
                rt.block_on(call(&cfg, cfg.proof(), q))?;
                Ok(Active {
                    link,
                    ticket,
                    closed: false,
                })
            };
            let active = match attach() {
                Err(Gone::Refused) => attach()?,
                result => result?,
            };
            lanes.insert(l, active);
        }
        Ok(Self { cfg, lanes })
    }
    fn open(&mut self, l: Lane) -> Result<&mut Link, Gone> {
        self.lanes
            .get_mut(&l)
            .filter(|v| !v.closed)
            .map(|v| &mut v.link)
            .ok_or(Gone::Closed)
    }
    /// A hardware control. Only a remote access error counts as a refused write.
    #[cfg(feature = "rig")]
    pub fn check_revoked(&mut self, l: Lane) -> Result<(), Gone> {
        let lane = self
            .lanes
            .get_mut(&l)
            .filter(|v| v.closed)
            .ok_or(Gone::Closed)?;
        if lane.link.io(Slot::Votes, 7, &mut [0], true) == Err(Gone::Refused) {
            Ok(())
        } else {
            Err(Gone::Uncertain)
        }
    }
    /// Probe the actual keeper before a test consumes its spare.
    #[cfg(feature = "rig")]
    pub fn check_refusals() -> Result<(), Gone> {
        let cfg = Config::from_env()?;
        let rt = runtime()?;
        let mut q = request(&cfg, cfg.lanes[0], Action::Prepare);
        if !matches!(
            rt.block_on(call(&cfg, NodeProof::default(), q.clone())),
            Err(Gone::Closed)
        ) {
            return Err(Gone::Uncertain);
        }
        q.action = Action::Attach as i32;
        q.ticket = vec![0; 32];
        let link = Link::make(&cfg, None)?;
        q.endpoint = link.endpoint.to_vec();
        if !matches!(rt.block_on(call(&cfg, cfg.proof(), q)), Err(Gone::Refused)) {
            return Err(Gone::Uncertain);
        }
        Ok(())
    }
    #[cfg(feature = "rig")]
    pub fn check_replay(&self, l: Lane) -> Result<(), Gone> {
        let v = self.lanes.get(&l).ok_or(Gone::Closed)?;
        let mut q = request(&self.cfg, l, Action::Attach);
        q.ticket = v.ticket.clone();
        q.endpoint = v.link.endpoint.to_vec();
        if matches!(
            runtime()?.block_on(call(&self.cfg, self.cfg.proof(), q)),
            Err(Gone::Refused)
        ) {
            Ok(())
        } else {
            Err(Gone::Uncertain)
        }
    }
}
impl Card for Real {
    fn read(&mut self, r: Region, l: Lane, off: usize, n: usize) -> Result<Vec<u8>, Gone> {
        self.cfg.layout().range(r, off, n, false)?;
        let mut bytes = vec![0; n];
        self.open(l)?.io(r.slot, off, &mut bytes, false)?;
        Ok(bytes)
    }
    fn write(&mut self, r: Region, l: Lane, off: usize, b: &[u8]) -> Result<(), Gone> {
        self.cfg.layout().range(r, off, b.len(), true)?;
        self.open(l)?.io(r.slot, off, &mut b.to_vec(), true)
    }
    fn close(&mut self, writer: u64, boot: u64) -> Result<(), Gone> {
        let l = Lane { writer, boot };
        let v = self.lanes.get_mut(&l).ok_or(Gone::Closed)?;
        let mut q = request(&self.cfg, l, Action::Close);
        q.ticket = v.ticket.clone();
        if let Err(err) = runtime()?.block_on(call(&self.cfg, self.cfg.proof(), q)) {
            // The peer may already have revoked part of the grant. Only retry Close.
            v.link.failed = true;
            return Err(err);
        }
        v.closed = true;
        Ok(())
    }
}
