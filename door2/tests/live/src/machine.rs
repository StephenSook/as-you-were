// SPDX-License-Identifier: Apache-2.0
//! One strict machine, started by hand: its memory in the host module, its disk from virtax's storage server, its way
//! to the caller, and its monitor. The machine never uses the disk, which is empty on both servers.
use crate::{
    gate::{Gate, Standing},
    network::{Network, TAP},
    storage,
};
use prost::Message;
use std::{fs, path::Path};
use tonic::Status;
use virtax_host_module::{Control, MemoryLayerName, MemoryName, PAGE, Pages, RegionName};
use virtax_machine::{Bytes, proto as machine};
use virtax_program::testing::{Running, unix};
use virtax_vmm::{
    Assets, Fittings, KernelBoot, Saved, StartRequest, TakeRequest, Tap, fittings,
    vmm_client::VmmClient,
};

pub const FOLDER: &str = "/run/door-live";
/// What a gate of this machine's monitor is asked through.
pub const ORDERS: &str = "/run/door-live/vmm.sock";
/// Holds the numbers of the owners that began the machine anew.
const OWNERS: &str = "/var/lib/door-live/owners";
const NAME: &str = "door-live";
/// How the request that describes the machine and the monitor's state are padded, so that every save is as long.
const DESCRIBED: usize = 64 << 10;
const STATE: usize = 2 << 20;
const HEADER: usize = 5 * 8;

pub type Failed = Box<dyn std::error::Error>;

/// The machine at one instant, as the vote's digest covers it: whose instant, what the machine is, its memory, its state.
pub struct Image {
    pub owner: u64,
    pub instant: u64,
    pub take: TakeRequest,
    pub ram: Vec<u8>,
    pub state: Vec<u8>,
}

impl Image {
    pub fn length(ram: u64) -> usize {
        DESCRIBED + usize::try_from(ram).expect("a small machine") + STATE
    }

    pub fn to_bytes(&self) -> Result<Vec<u8>, Failed> {
        let take = self.take.encode_to_vec();
        if HEADER + take.len() > DESCRIBED || self.state.len() > STATE {
            return Err("the machine's description or state is too long".into());
        }
        let mut all = Vec::with_capacity(Self::length(self.ram.len() as u64));
        for n in [
            self.owner,
            self.instant,
            take.len() as u64,
            self.ram.len() as u64,
            self.state.len() as u64,
        ] {
            all.extend(n.to_le_bytes());
        }
        all.extend(take);
        all.resize(DESCRIBED, 0);
        all.extend(&self.ram);
        all.extend(&self.state);
        all.resize(DESCRIBED + self.ram.len() + STATE, 0);
        Ok(all)
    }

    pub fn from_bytes(all: &[u8]) -> Result<Self, Failed> {
        let word = |n: usize| -> Result<u64, Failed> {
            let bytes = all.get(n * 8..n * 8 + 8).ok_or("no header")?;
            Ok(u64::from_le_bytes(bytes.try_into()?))
        };
        let [take, ram, state] = [word(2)?, word(3)?, word(4)?].map(|n| n as usize);
        let part = |from: usize, len: usize| {
            all.get(from..from.saturating_add(len))
                .ok_or("a part of the image is missing")
        };
        Ok(Self {
            owner: word(0)?,
            instant: word(1)?,
            take: TakeRequest::decode(part(HEADER, take)?)?,
            ram: part(DESCRIBED, ram)?.to_vec(),
            state: part(DESCRIBED.saturating_add(ram), state)?.to_vec(),
        })
    }
}

/// The machine as it starts for the first time.
pub fn new(programs: &Path, address: &str, port: u16, memory: u64) -> TakeRequest {
    let far = address.rsplit_once('.').expect("an address").0.to_owned() + ".1";
    let command_line = format!(
        "console=ttyS0 panic=-1 root=/dev/pmem0 rootfstype=erofs rootflags=dax ro init=/init/root \
         ip={address}::{far}:255.255.255.0::eth0:off -- {port}"
    );
    TakeRequest {
        machine: Some(machine::Machine {
            id: NAME.into(),
            cpus: 1,
            memory,
            most: Some(machine::Most { cpus: 1, memory }),
            blocks: vec![machine::Block {
                name: storage::DISK.into(),
                volume: storage::DISK.into(),
            }],
            boot: Some(machine::Boot {
                by: machine::boot::By::Kernel.into(),
                block: storage::DISK.into(),
            }),
            nets: vec![machine::Net {
                name: "eth0".into(),
                address: address.into(),
            }],
        }),
        fittings: Some(Fittings {
            boot: Some(fittings::Boot::Kernel(KernelBoot {
                kernel: programs.join("bzImage").display().to_string(),
                command_line,
                initramfs: None,
            })),
            taps: vec![Tap {
                net: "eth0".into(),
                tap: TAP.into(),
                largest: None,
            }],
            memory: Some(NAME.into()),
            assets: Some(Assets {
                from: vec![programs.join("root").display().to_string()],
            }),
            ..Default::default()
        }),
    }
}

pub struct Machine {
    pub monitor: Running,
    pub storage: Running,
}

impl Machine {
    /// Starts the monitor under this owner setting and gives it the machine: from its beginning, or where it stood.
    pub async fn start(
        programs: &Path,
        owner: &str,
        mut take: TakeRequest,
        from: Option<&Image>,
    ) -> Result<Self, Failed> {
        let described = take.machine.as_ref().ok_or("no machine")?;
        let address = &described.nets.first().ok_or("no net")?.address;
        Network::find(address)?.up()?;
        crate::network::keep_address()?;
        // The tap's first question for the machine's address waits for a save as every frame of the machine does.
        fs::write(
            format!("/proc/sys/net/ipv4/neigh/{TAP}/mcast_solicit"),
            "60",
        )?;

        let control = Control::open()?;
        let layer = MemoryLayerName::try_from(NAME)?;
        let region = control
            .create(Bytes(described.memory), &[], &layer)?
            .map_err(said)?;
        if let Some(from) = from {
            if from.ram.len() as u64 != described.memory {
                return Err("the memory is not as long as the machine's".into());
            }
            for (i, part) in from.ram.chunks(4 << 20).enumerate() {
                control
                    .write(&region.name, Bytes((i as u64) << 22), part)?
                    .map_err(said)?;
            }
            take.fittings.as_mut().ok_or("no fittings")?.state = Some(Saved {
                bytes: from.state.clone(),
            });
        }
        control
            .map(&region.name, &MemoryName::try_from(NAME)?, Bytes(0))?
            .map_err(said)?;

        let folder = Path::new(FOLDER);
        let storage = storage::start(
            programs,
            &folder.join("kept"),
            folder,
            Path::new("/dev/loop0"),
            false,
        )
        .await?;
        fs::create_dir_all(OWNERS)?;
        let program = programs.join("virtax-vmm").display().to_string();
        let blocks = folder.join(crate::BLOCKS).display().to_string();
        let assets = folder.join("assets").display().to_string();
        let mut monitor = Running::start_with(
            &program,
            &[
                "--orders",
                ORDERS,
                "--storage",
                &blocks,
                "--assets",
                &assets,
            ],
            &[
                ("VIRTAX_STRICT_OWNER", owner),
                ("VIRTAX_STRICT_OWNERS", OWNERS),
            ],
        );
        let mut orders = VmmClient::new(unix(&mut monitor, Path::new(ORDERS)).await)
            .max_encoding_message_size(64 << 20);
        orders.take(take).await?;
        orders.start(StartRequest::default()).await?;
        Ok(Self { monitor, storage })
    }

    /// Says when either of its programs is gone.
    pub fn runs(&mut self) -> Result<(), Failed> {
        match self.monitor.exited().or_else(|| self.storage.exited()) {
            Some(status) => {
                Err(format!("the monitor or the storage server ended: {status}").into())
            }
            None => Ok(()),
        }
    }
}

fn said(why: impl std::fmt::Debug) -> Failed {
    format!("the host module refuses: {why:?}").into()
}

/// What saves the running machine: it stands still from `cut` until `leave`.
pub struct Cutter {
    gate: Gate,
    owner: u64,
    take: TakeRequest,
    control: Control,
    region: RegionName,
}

impl Cutter {
    pub fn new(owner: u64, take: TakeRequest) -> Result<Self, Failed> {
        let control = Control::open()?;
        let mut mapped = control
            .regions()?
            .ok_or("the module lists no regions")?
            .into_iter()
            .filter(|r| r.mapped);
        let region = mapped
            .next()
            .ok_or("no machine has its memory in the module")?
            .region;
        if mapped.next().is_some() {
            return Err("more than one machine".into());
        }
        let gate = Gate::new(virtax_program::unix_channel(ORDERS));
        Ok(Self {
            gate,
            owner,
            take,
            control,
            region,
        })
    }

    pub async fn look(&mut self) -> Result<Standing, Failed> {
        let standing = self.gate.look().await?;
        if standing.owner != self.owner || standing.is_refused || !standing.no_life.is_empty() {
            return Err(format!("the gate is not this owner's: {standing:?}").into());
        }
        if standing.lanes.iter().any(|l| l.lost != 0) {
            return Err("the monitor lost a frame of the machine".into());
        }
        Ok(standing)
    }

    pub async fn cut(&mut self) -> Result<Image, Failed> {
        self.look().await?;
        let still = self.gate.still(self.owner).await?;
        if still.instant == 0 || still.state.is_empty() {
            return Err("the monitor gave no instant".into());
        }
        let size = Bytes(self.take.machine.as_ref().ok_or("no machine")?.memory);
        let mut ram = vec![0; usize::try_from(size.0)?];
        assert_eq!(size.0 % PAGE, 0);
        self.control
            .read(
                &self.region,
                Pages {
                    from: Bytes(0),
                    size,
                },
                &mut ram,
            )?
            .map_err(said)?;
        Ok(Image {
            owner: self.owner,
            instant: still.instant,
            take: self.take.clone(),
            ram,
            state: still.state,
        })
    }

    pub async fn leave(&mut self, instant: u64) -> Result<(), Status> {
        self.gate.go_on_and_open(self.owner, instant).await
    }
}
