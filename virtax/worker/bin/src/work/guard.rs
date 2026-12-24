use std::mem::DropGuard;
use std::path::{Path, PathBuf};
use std::sync::Arc;

use super::known::MayEnd;
use super::stopping::Gate;
use crate::vmm::Processes;

/// A vmm that a start took, and that is no machine's own yet.
pub(super) struct Vmm<P> {
    socket: PathBuf,
    processes: Arc<P>,
    gate: Arc<Gate>,
}

impl<P> Vmm<P> {
    pub(super) fn socket(&self) -> &Path {
        &self.socket
    }
}

/// A vmm taken for a start, ended unless it is handed on as the machine's own.
pub(super) struct Taken<P: Processes>(DropGuard<Vmm<P>, fn(Vmm<P>)>);

impl<P: Processes> Taken<P> {
    pub(super) fn new(socket: PathBuf, processes: Arc<P>, gate: Arc<Gate>) -> Self {
        let vmm = Vmm {
            socket,
            processes,
            gate,
        };
        Self(DropGuard::new(vmm, left::<P>))
    }

    pub(super) fn socket(&self) -> &Path {
        self.0.socket()
    }

    pub(super) fn vmm(&self) -> &Vmm<P> {
        &self.0
    }

    pub(super) fn handed(self) -> PathBuf {
        DropGuard::dismiss(self.0).socket
    }

    pub(super) async fn end(self) -> anyhow::Result<()> {
        let vmm = DropGuard::dismiss(self.0);
        vmm.gate.may_end()?;
        let processes = &vmm.processes;
        processes
            .end(&MayEnd::taken(&vmm), crate::vmm::ENDING)
            .await
    }
}

fn left<P: Processes>(vmm: Vmm<P>) {
    let socket = vmm.socket.clone();
    if vmm.gate.closed() {
        tracing::info!(socket = %socket.display(), "a vmm taken for a start that did not finish is left as it is: this worker is stopping");
        return;
    }
    let Ok(runtime) = tokio::runtime::Handle::try_current() else {
        tracing::error!(socket = %socket.display(), "a vmm taken for a start that did not finish cannot be ended: there is no runtime");
        return;
    };
    runtime.spawn(async move {
        tracing::info!(socket = %socket.display(), "a vmm taken for a start that did not finish is ended");
        let may_end = MayEnd::taken(&vmm);
        if let Err(error) = vmm.processes.end(&may_end, crate::vmm::ENDING).await {
            tracing::error!(socket = %socket.display(), "a vmm taken for a start that did not finish is not ended: {error:#}");
        }
    });
}
