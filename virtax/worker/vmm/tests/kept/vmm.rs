//! A vmm in a process of its own, as a worker has it.

use std::path::Path;
use std::sync::{Arc, Mutex};

use tokio::sync::mpsc;
use tokio_stream::wrappers::ReceiverStream;
use tonic::transport::Channel;
use virtax_program::testing::{Running, unix};
use virtax_vmm::hold::STRICT_OWNER;
use virtax_vmm::proto::gate::gate_client::GateClient;
use virtax_vmm::proto::kept::keeping_client::KeepingClient;
use virtax_vmm::proto::kept::{ComeBack, Exit, KeepRequest};
use virtax_vmm::vmm_client::VmmClient;
use virtax_vmm::*;

use crate::crash::Frozen;

pub fn program() -> String {
    std::env::var("VIRTAX_TRY_VMM").unwrap_or_else(|_| env!("CARGO_BIN_EXE_virtax-vmm").into())
}

/// A vmm, and its machine's console.
pub struct Vmm {
    pub running: Running,
    pub orders: VmmClient<Channel>,
    pub keeping: KeepingClient<Channel>,
    #[allow(dead_code)] // asked only for the machines whose frames wait
    pub gate: GateClient<Channel>,
    pub typing: mpsc::Sender<ConsoleRequest>,
    pub written: Arc<Mutex<Vec<u8>>>,
}

impl Vmm {
    /// A vmm of the build `program`, with its socket and its assets in
    /// `directory` and its storage server at `blocks`.
    pub async fn of(
        program: &str,
        directory: &Path,
        blocks: &Path,
        environment: &[(&str, &str)],
    ) -> Self {
        let orders = directory.join("vmm.sock");
        let _ = std::fs::remove_file(&orders);
        let assets = directory.join("assets");
        let mut running = Running::start_with(
            program,
            &[
                "--orders",
                orders.to_str().unwrap(),
                "--storage",
                blocks.to_str().unwrap(),
                "--assets",
                assets.to_str().unwrap(),
            ],
            environment,
        );
        let channel = unix(&mut running, &orders).await;
        let mut orders = VmmClient::new(channel.clone());
        let (typing, typed) = mpsc::channel(4);
        let written: Arc<Mutex<Vec<u8>>> = Arc::default();
        // A strict machine has no console.
        if !environment.iter().any(|(name, _)| *name == STRICT_OWNER) {
            let mut said = orders
                .console(ReceiverStream::new(typed))
                .await
                .expect("the vmm opens its console")
                .into_inner();
            tokio::spawn({
                let written = written.clone();
                async move {
                    while let Ok(Some(characters)) = said.message().await {
                        written.lock().unwrap().extend(characters.bytes);
                    }
                }
            });
        }
        Self {
            running,
            orders,
            keeping: KeepingClient::new(channel.clone()),
            gate: GateClient::new(channel),
            typing,
            written,
        }
    }

    /// Tells the vmm to keep its next machine in `directory`: a new one, or
    /// one that comes back with its processors as they left KVM.
    pub async fn keep(&mut self, directory: &Path, back: Option<Vec<Exit>>) -> Result<(), String> {
        let request = KeepRequest {
            directory: directory.display().to_string(),
            back: back.map(|exits| ComeBack { exits }),
            or_unprotected: false,
        };
        let kept = self.keeping.keep(request).await;
        kept.map(drop).map_err(|status| status.message().to_owned())
    }

    pub fn id(&self) -> u32 {
        self.running.id().unwrap()
    }

    pub async fn busy(&mut self) -> Busy {
        let asked = self.orders.holding(HoldingRequest { msrs: true }).await;
        match asked.unwrap().into_inner().holding {
            Some(holding_answer::Holding::Busy(busy)) => *busy,
            other => panic!("the vmm has no machine: {other:?}"),
        }
    }

    pub async fn msrs(&mut self) -> Vec<u32> {
        self.busy().await.built.unwrap().msrs
    }

    pub async fn type_in(&self, bytes: Vec<u8>) {
        let typed = Some(Characters { bytes });
        self.typing.send(ConsoleRequest { typed }).await.unwrap();
    }

    /// Stops the vmm where it is.
    pub fn freeze(&self) -> Frozen {
        Frozen::new(self.id())
    }
}
