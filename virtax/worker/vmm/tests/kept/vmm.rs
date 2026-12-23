//! A vmm in a process of its own, as a worker has it.

use std::path::Path;
use std::sync::{Arc, Mutex};

use tokio::sync::mpsc;
use tokio_stream::wrappers::ReceiverStream;
use tonic::transport::Channel;
use virtax_program::testing::{Running, unix};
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
    running: Running,
    pub orders: VmmClient<Channel>,
    pub keeping: KeepingClient<Channel>,
    pub typing: mpsc::Sender<ConsoleRequest>,
    pub written: Arc<Mutex<Vec<u8>>>,
}

impl Vmm {
    /// A vmm with its socket and its assets in `directory` and its storage
    /// server at `blocks`, that keeps each machine under `each`, or keeps
    /// those it is told to.
    pub async fn new(directory: &Path, blocks: &Path, each: Option<&Path>) -> Self {
        Self::of(&program(), directory, blocks, each).await
    }

    /// The same of another build.
    pub async fn of(program: &str, directory: &Path, blocks: &Path, each: Option<&Path>) -> Self {
        let orders = directory.join("vmm.sock");
        let _ = std::fs::remove_file(&orders);
        let assets = directory.join("assets");
        let each = each.map(|each| ("VIRTAX_KEEP_MACHINES", each.to_str().unwrap()));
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
            each.as_slice(),
        );
        let channel = unix(&mut running, &orders).await;
        let mut orders = VmmClient::new(channel.clone());
        let (typing, typed) = mpsc::channel(4);
        let written: Arc<Mutex<Vec<u8>>> = Arc::default();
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
        Self {
            running,
            orders,
            keeping: KeepingClient::new(channel),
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
        };
        let kept = self.keeping.keep(request).await;
        kept.map(drop).map_err(|status| status.message().to_owned())
    }

    pub fn id(&self) -> u32 {
        self.running.id().unwrap()
    }

    pub async fn msrs(&mut self) -> Vec<u32> {
        let asked = self.orders.holding(HoldingRequest { msrs: true }).await;
        match asked.unwrap().into_inner().holding {
            Some(holding_answer::Holding::Busy(busy)) => busy.built.unwrap().msrs,
            other => panic!("the vmm has no machine: {other:?}"),
        }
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
