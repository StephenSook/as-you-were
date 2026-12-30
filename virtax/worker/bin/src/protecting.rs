//! Tells a control node that asks whether the machines here would go on should
//! the Linux of this host end now: what each vmm said when all of them were
//! asked last, and what the host says as it is asked. Nothing of it is kept
//! anywhere else, so an answer is never older than it says.

use std::sync::Arc;

use tonic::service::interceptor::InterceptedService;
use tonic::{Request, Response, Status};
use virtax_cluster::proof::Check;

use crate::proto::protecting_server::{Protecting as Service, ProtectingServer};
use crate::proto::{ProtectionRequest, ProtectionSaid};
use crate::work::protection::Keeps;

/// How far this worker follows the cluster now.
pub type Position = Arc<dyn Fn() -> u64 + Send + Sync>;

pub struct Protecting {
    worker: String,
    keeps: Keeps,
    position: Position,
}

/// The service of the worker named `worker`, which keeps its machines as
/// `keeps` says, for who proves to be a node of the cluster.
pub fn protecting(
    worker: String,
    keeps: Keeps,
    position: Position,
    check: Check,
) -> InterceptedService<ProtectingServer<Protecting>, Check> {
    let protecting = Protecting {
        worker,
        keeps,
        position,
    };
    ProtectingServer::with_interceptor(protecting, check)
}

#[tonic::async_trait]
impl Service for Protecting {
    async fn protection(
        &self,
        _request: Request<ProtectionRequest>,
    ) -> Result<Response<ProtectionSaid>, Status> {
        Ok(Response::new(ProtectionSaid {
            worker: self.worker.clone(),
            view: Some((self.position)()),
            ..self.keeps.said()
        }))
    }
}

#[cfg(test)]
mod tests {
    use std::collections::BTreeMap;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::time::Duration;

    use virtax_cluster::proof::NodeProof;

    use super::*;
    use crate::names::MachineId;
    use crate::proto::MachineProtection;
    use crate::proto::protecting_client::ProtectingClient;
    use crate::second_linux::SecondLinux;
    use crate::work::Sockets;

    /// A control node asks over the network and is told the last round, how
    /// far this worker followed the cluster at its begin and how far it does
    /// now. Whoever does not prove to be a node of the cluster is told nothing.
    #[tokio::test]
    async fn a_node_that_asks_is_told_the_last_round_and_how_far_this_worker_is() {
        let folder = tempfile::tempdir().unwrap();
        let file = |name: &str, text: &str| {
            let file = folder.path().join(name);
            std::fs::write(&file, text).unwrap();
            file
        };
        let second_linux = SecondLinux {
            says: file("says", r#"{"boot":"this","at_ms":1000,"lacks":[]}"#),
            loaded: file("loaded", "1\n"),
            up: file("up", "1.00 1.00\n"),
            boot: "this".into(),
        };
        let machine = MachineProtection {
            machine: "mch_1".into(),
            ready: true,
            ..Default::default()
        };
        let socket = PathBuf::from("/run/mch_1");
        let sockets = Sockets::default();
        *sockets.write().unwrap() = BTreeMap::from([(MachineId("mch_1".into()), socket.clone())]);
        let second = Duration::from_secs(1);
        let keeps = Keeps::new(folder.path().join("keep"), second, second, second)
            .with_second_linux(Some(second_linux))
            .with_sockets(sockets.clone())
            .after_a_round(41, vec![(socket, machine.clone())]);

        let key: virtax_cluster::configuration::NodeKey =
            toml::Value::String("node-key".into()).try_into().unwrap();
        let proof = NodeProof::new(Some(&key));
        let position = Arc::new(AtomicU64::new(43));
        let now = Arc::clone(&position);
        let service = protecting(
            "worker-1".into(),
            keeps,
            Arc::new(move || now.load(Ordering::SeqCst)),
            proof.check(),
        );
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let port = listener.local_addr().unwrap().port();
        tokio::spawn(
            tonic::transport::Server::builder()
                .add_service(service)
                .serve_with_incoming(tokio_stream::wrappers::TcpListenerStream::new(listener)),
        );

        let channel = virtax_program::tcp_channel("127.0.0.1", port).unwrap();
        let mut asks = ProtectingClient::with_interceptor(channel.clone(), proof.carry());
        let said = asks.protection(ProtectionRequest {}).await.unwrap();
        let said = said.into_inner();
        assert!(said.asked_ms_ago.is_some_and(|ago| ago < 20_000));
        let wanted = ProtectionSaid {
            server_ready: true,
            asked_ms_ago: said.asked_ms_ago,
            machines: vec![machine],
            as_of: Some(41),
            view: Some(43),
            worker: "worker-1".into(),
            ..Default::default()
        };
        assert_eq!(said, wanted);

        // As it is when it is asked, not as it was before.
        file("loaded", "0\n");
        position.store(44, Ordering::SeqCst);
        sockets.write().unwrap().clear();
        let said = asks.protection(ProtectionRequest {}).await.unwrap();
        let said = said.into_inner();
        assert_eq!((said.server_ready, said.view), (false, Some(44)));
        assert_eq!((said.server_lacks.len(), said.machines), (1, Vec::new()));

        let mut unproven = ProtectingClient::new(channel);
        let refused = unproven.protection(ProtectionRequest {}).await;
        assert_eq!(
            refused.map_err(|status| status.code()).err(),
            Some(tonic::Code::PermissionDenied)
        );
    }
}
