//! virtax's monitor in a process of its own, as a worker has it, and what its machine writes to its console.

use std::path::Path;
use tokio::sync::mpsc;
use tokio_stream::wrappers::ReceiverStream;
use tonic::transport::Channel;
use virtax_program::testing::{Running, unix};
use virtax_vmm::ConsoleRequest;
use virtax_vmm::proto::kept::keeping_client::KeepingClient;
use virtax_vmm::proto::kept::{ComeBack, Exit, KeepRequest, Protection, ProtectionRequest};
use virtax_vmm::vmm_client::VmmClient;

pub struct Monitor {
    pub running: Running,
    pub orders: VmmClient<Channel>,
    keeping: KeepingClient<Channel>,
    _typing: mpsc::Sender<ConsoleRequest>,
}

pub fn said(status: &tonic::Status) -> String {
    format!("the monitor refuses: {}", status.message())
}

impl Monitor {
    /// Each line of the machine's console is printed with `before` in front of it.
    pub async fn start(programs: &Path, sockets: &Path, assets: &Path, before: &'static str) -> Result<Self, String> {
        let (orders, blocks) = (sockets.join("vmm.sock"), sockets.join(crate::BLOCKS));
        let paths = [&programs.join("virtax-vmm"), &orders, &blocks, assets];
        let [program, orders_at, blocks, assets] = paths.map(|path| path.to_str().expect("a path of this test"));
        let arguments = ["--orders", orders_at, "--storage", blocks, "--assets", assets];
        let mut running = Running::start_with(program, &arguments, &[]);
        let channel = unix(&mut running, &orders).await;
        let mut orders = VmmClient::new(channel.clone());
        let (typing, typed) = mpsc::channel(1);
        let console = orders.console(ReceiverStream::new(typed)).await.map_err(|status| said(&status))?;
        let mut console = console.into_inner();
        tokio::spawn(async move {
            let mut line = Vec::new();
            while let Ok(Some(characters)) = console.message().await {
                for byte in characters.bytes {
                    match byte {
                        b'\n' => {
                            println!("{before}{}", String::from_utf8_lossy(&line));
                            line.clear();
                        }
                        b'\r' => {}
                        _ => line.push(byte),
                    }
                }
            }
            println!("round: the machine's console ended");
        });
        Ok(Self { running, orders, keeping: KeepingClient::new(channel), _typing: typing })
    }

    pub async fn keep(&mut self, directory: &Path, back: Option<Vec<Exit>>) -> Result<(), String> {
        let request = KeepRequest {
            directory: directory.display().to_string(),
            back: back.map(|exits| ComeBack { exits }),
            or_unprotected: false,
        };
        self.keeping.keep(request).await.map(drop).map_err(|status| said(&status))
    }

    pub async fn protection(&mut self) -> Result<Protection, String> {
        self.keeping
            .protection(ProtectionRequest {})
            .await
            .map(|said| said.into_inner())
            .map_err(|status| said(&status))
    }
}
