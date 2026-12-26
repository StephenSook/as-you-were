//! A begin is never cut off on its way to init: not when its caller goes
//! away, and not when the machine stands still for a while in its first one.

use tokio::io::{AsyncRead, AsyncWrite};
use tokio::task::JoinHandle;
use tonic::codegen::{BoxFuture, http};

use super::*;
use crate::call::ToInit;

/// An init that takes its time for each call, and says of each when it came
/// and whether it was done or cut off.
#[derive(Clone)]
struct Slow {
    takes: Duration,
    said: mpsc::UnboundedSender<String>,
}

struct Call {
    operation: String,
    done: bool,
    said: mpsc::UnboundedSender<String>,
}

impl Drop for Call {
    fn drop(&mut self) {
        let end = if self.done { "done" } else { "cut off" };
        // ignored: a test that has ended listens no more
        let _ = self.said.send(format!("{} {end}", self.operation));
    }
}

impl Slow {
    async fn answer(
        self,
        operation: String,
    ) -> Result<tonic::Response<bytes::Bytes>, tonic::Status> {
        // ignored: a test that has ended listens no more
        let _ = self.said.send(format!("{operation} came"));
        let mut call = Call {
            operation,
            done: false,
            said: self.said,
        };
        tokio::time::sleep(self.takes).await;
        call.done = true;
        Ok(tonic::Response::new(bytes::Bytes::new()))
    }
}

impl tonic::server::NamedService for Slow {
    const NAME: &'static str = "virtax.init.Init";
}

impl tower::Service<http::Request<tonic::body::Body>> for Slow {
    type Response = http::Response<tonic::body::Body>;
    type Error = std::convert::Infallible;
    type Future = BoxFuture<Self::Response, Self::Error>;

    fn poll_ready(&mut self, _: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        Poll::Ready(Ok(()))
    }

    fn call(&mut self, request: http::Request<tonic::body::Body>) -> Self::Future {
        let slow = self.clone();
        let operation = request.uri().path().replace("/virtax.init.Init/", "");
        Box::pin(async move {
            let answer = tower::service_fn(move |said: tonic::Request<bytes::Bytes>| {
                let words = WhichAnswer::decode(said.into_inner())
                    .expect("what a test says")
                    .library;
                slow.clone().answer(format!("{operation}{words}"))
            });
            Ok(tonic::server::Grpc::new(call::Raw)
                .unary(answer, request)
                .await)
        })
    }
}

/// Passes on what comes, but nothing while `standing` is held.
async fn pass(
    mut from: impl AsyncRead + Unpin,
    mut to: impl AsyncWrite + Unpin,
    standing: Arc<tokio::sync::Mutex<()>>,
) {
    let mut bytes = vec![0; 4096];
    while let Ok(length) = from.read(&mut bytes).await
        && length > 0
    {
        drop(standing.lock().await);
        if to.write_all(&bytes[..length]).await.is_err() {
            return;
        }
    }
    // ignored: the other side may be gone before
    let _ = to.shutdown().await;
}

struct Inside {
    vsock: Vsock,
    said: mpsc::UnboundedReceiver<String>,
    /// Held, the machine stands still.
    standing: Arc<tokio::sync::Mutex<()>>,
}

impl Inside {
    fn new(takes: Duration) -> Self {
        let vsock = Vsock::new().expect("an eventfd");
        lock(&vsock.shared.connections).ready();
        let (serving, mut accepted) = mpsc::channel::<Result<DuplexStream, io::Error>>(4);
        let (passing, incoming) = mpsc::channel(4);
        let (say, said) = mpsc::unbounded_channel();
        let standing = Arc::new(tokio::sync::Mutex::new(()));
        tokio::spawn(
            tonic::transport::Server::builder()
                .add_service(Slow { takes, said: say })
                .serve_with_incoming(ReceiverStream::new(incoming)),
        );
        tokio::spawn(machine(vsock.shared.clone(), serving));
        let stands = Arc::clone(&standing);
        tokio::spawn(async move {
            while let Some(Ok(outside)) = accepted.recv().await {
                let (inside, theirs) = tokio::io::duplex(1 << 20);
                let (from_outside, to_outside) = tokio::io::split(outside);
                let (from_inside, to_inside) = tokio::io::split(inside);
                tokio::spawn(pass(from_outside, to_inside, Arc::clone(&stands)));
                tokio::spawn(pass(from_inside, to_outside, Arc::clone(&stands)));
                if passing.send(Ok::<_, io::Error>(theirs)).await.is_err() {
                    return;
                }
            }
        });
        Self {
            vsock,
            said,
            standing,
        }
    }

    fn asked(&self, init: &mut ToInit, operation: &str) -> JoinHandle<Result<(), tonic::Status>> {
        self.asked_with(init, operation, "")
    }

    fn asked_with(
        &self,
        init: &mut ToInit,
        operation: &str,
        words: &str,
    ) -> JoinHandle<Result<(), tonic::Status>> {
        let channel = init.channel(|| self.vsock.connector());
        let begins = init.begins();
        let said = calling(
            &format!("/virtax.init.Init/{operation}"),
            &WhichAnswer {
                library: words.into(),
            },
        );
        tokio::spawn(async move {
            let mut answers = call::call_with_parent(channel, said, None, &begins)
                .await?
                .into_inner();
            while let Some(answer) = answers.next().await {
                answer?;
            }
            Ok(())
        })
    }

    async fn says(&mut self) -> Option<String> {
        tokio::time::timeout(Duration::from_secs(600), self.said.recv())
            .await
            .expect("init says something")
    }

    /// What becomes of a call of `operation` that takes 20 s, in a machine
    /// that stands still from the fourth second of it to the twelfth.
    async fn standing_still(
        &mut self,
        init: &mut ToInit,
        operation: &str,
    ) -> Result<(), tonic::Status> {
        let asking = self.asked(init, operation);
        assert_eq!(self.says().await, Some(format!("{operation} came")));
        tokio::time::sleep(Duration::from_secs(4)).await;
        let still = self.standing.lock().await;
        tokio::time::sleep(Duration::from_secs(8)).await;
        drop(still);
        asking.await.expect("the call ends")
    }
}

const TAKES: Duration = Duration::from_secs(20);

#[tokio::test(start_paused = true)]
async fn a_begin_goes_on_when_its_caller_goes_away_and_any_other_call_ends_with_it() {
    for (operation, end) in [("Begin", "done"), ("Told", "cut off"), ("Stop", "cut off")] {
        for mut init in [ToInit::booted(), ToInit::carried_on()] {
            let mut inside = Inside::new(TAKES);
            let asking = inside.asked(&mut init, operation);
            assert_eq!(inside.says().await, Some(format!("{operation} came")));
            asking.abort();
            assert_eq!(inside.says().await, Some(format!("{operation} {end}")));
        }
    }
}

#[tokio::test(start_paused = true)]
async fn a_begin_is_sent_once_the_one_before_it_has_ended_and_not_at_all_without_its_caller() {
    let mut inside = Inside::new(TAKES);
    let mut init = ToInit::booted();
    for words in [" first", " second", " third"] {
        let asking = inside.asked_with(&mut init, "Begin", words);
        tokio::time::sleep(Duration::from_secs(1)).await;
        asking.abort();
    }
    let newer = inside.asked_with(&mut init, "Begin", " newer");
    tokio::time::sleep(Duration::from_secs(1)).await;
    let newest = inside.asked_with(&mut init, "Begin", " newest");
    newer.await.expect("the call ends").expect("init began");
    newest.await.expect("the call ends").expect("init began");
    let mut said = Vec::new();
    while let Ok(one) = inside.said.try_recv() {
        said.push(one);
    }
    assert_eq!(
        said,
        [
            "Begin first came",
            "Begin first done",
            "Begin newer came",
            "Begin newer done",
            "Begin newest came",
            "Begin newest done",
        ]
    );
}

#[tokio::test(start_paused = true)]
async fn a_machine_that_stands_still_in_its_first_begin_keeps_its_connection() {
    let mut inside = Inside::new(TAKES);
    let mut init = ToInit::booted();
    inside
        .standing_still(&mut init, "Begin")
        .await
        .expect("the begin goes on");
    assert_eq!(inside.says().await.as_deref(), Some("Begin done"));

    let later = inside.standing_still(&mut init, "Told").await;
    assert_eq!(
        later.expect_err("5 s for a ping again").code(),
        tonic::Code::Unavailable
    );
}

#[tokio::test(start_paused = true)]
async fn a_machine_that_was_carried_on_has_5_s_for_a_ping_also_in_a_begin() {
    let mut inside = Inside::new(TAKES);
    let failed = inside
        .standing_still(&mut ToInit::carried_on(), "Begin")
        .await;
    assert_eq!(
        failed.expect_err("the connection is given up").code(),
        tonic::Code::Unavailable
    );
}

#[tokio::test(start_paused = true)]
async fn a_begin_on_its_way_ends_with_its_machine() {
    let mut inside = Inside::new(LONG * 1000);
    let mut init = ToInit::booted();
    let asking = inside.asked(&mut init, "Begin");
    assert_eq!(inside.says().await.as_deref(), Some("Begin came"));
    asking.abort();
    let mut next = inside.asked(&mut init, "Begin");
    assert!(
        tokio::time::timeout(LONG, &mut next).await.is_err(),
        "the next begin waits for the one on its way"
    );
    assert!(
        inside.said.try_recv().is_err(),
        "the first one goes on, and init has heard of no other"
    );
    drop(inside.vsock);
    let next = tokio::time::timeout(Duration::from_secs(1), next)
        .await
        .expect("nothing is on its way any more")
        .expect("the call ends");
    assert_eq!(
        next.expect_err("the machine is gone").code(),
        tonic::Code::Unavailable
    );
}

#[test]
fn a_begin_on_its_way_does_not_hold_up_the_end_of_the_vmm() {
    let runtime = tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .build()
        .expect("a runtime");
    let inside = runtime.block_on(async {
        let mut inside = Inside::new(LONG);
        let asking = inside.asked(&mut ToInit::booted(), "Begin");
        assert_eq!(inside.says().await.as_deref(), Some("Begin came"));
        asking.abort();
        inside
    });
    let began = std::time::Instant::now();
    runtime.shutdown_timeout(LONG);
    assert!(began.elapsed() < Duration::from_secs(5));
    drop(inside);
}
