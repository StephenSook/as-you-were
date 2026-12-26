use std::pin::Pin;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use bytes::{Buf, BufMut, Bytes};
use hyper_util::rt::TokioIo;
use tokio_stream::{Stream, StreamExt};
use tonic::codec::{Codec, DecodeBuf, Decoder, EncodeBuf, Encoder};
use tonic::codegen::http::uri::PathAndQuery;
use tonic::transport::{Channel, Endpoint, Uri};
use tonic::{Response, Status};

use crate::proto::{CallRequest, Characters};
use crate::vm::virtio::vsock::Connector;

// One message each way, as the worker's client to the vmm and the vmm's
// orders server take (tonic's default): no honest call carries more.
const MOST_MESSAGE: usize = virtax_program::LARGEST_CALL_MESSAGE;

pub const PORT: u32 = 7410;
const FRAME: u32 = 256 * 1024;

pub type Answers = Pin<Box<dyn Stream<Item = Result<Characters, Status>> + Send>>;

#[derive(Debug, Clone, Copy, Default)]
pub struct Raw;

impl Codec for Raw {
    type Encode = Bytes;
    type Decode = Bytes;
    type Encoder = Raw;
    type Decoder = Raw;

    fn encoder(&mut self) -> Raw {
        Raw
    }

    fn decoder(&mut self) -> Raw {
        Raw
    }
}

impl Encoder for Raw {
    type Item = Bytes;
    type Error = Status;

    fn encode(&mut self, item: Bytes, into: &mut EncodeBuf<'_>) -> Result<(), Status> {
        into.put(item);
        Ok(())
    }
}

impl Decoder for Raw {
    type Item = Bytes;
    type Error = Status;

    fn decode(&mut self, from: &mut DecodeBuf<'_>) -> Result<Option<Bytes>, Status> {
        Ok(Some(from.copy_to_bytes(from.remaining())))
    }
}

/// How often the connection to init is pinged, and how long an answer may
/// take, so that a connection the machine dropped without a word is found
/// dead and the next call opens a new one.
const PING: Duration = Duration::from_secs(5);
/// How long an answer to a ping may take while a machine that has just
/// booted begins: a computer with much to do can leave it standing still for
/// longer than [`PING`], and a begin that is cut off then may start the
/// machine's command twice ([`Begins`]).
const PING_WHILE_IT_BEGINS: Duration = Duration::from_secs(120);

const BEGIN: &str = "/virtax.init.Init/Begin";

/// The begins sent to init in one run of a machine. Init starts the machine's
/// command in its first begin and counts the start only at that begin's end:
/// a begin cut off in between leaves a start that init does not know of, and
/// the next one starts the command again. So a begin on its way is never cut
/// off here, also when its caller goes away, and the next one is sent only
/// once it has ended: at most one of them is on its way.
#[derive(Clone)]
pub struct Begins {
    turn: Arc<tokio::sync::Mutex<()>>,
    done: Arc<AtomicBool>,
}

impl Begins {
    fn new(done: bool) -> Self {
        Self {
            turn: Arc::default(),
            done: Arc::new(AtomicBool::new(done)),
        }
    }

    /// Sends one begin in a task of its own once it is its turn.
    async fn send<T: Send + 'static>(
        &self,
        begin: impl Future<Output = Result<T, Status>> + Send + 'static,
    ) -> Result<T, Status> {
        use tracing::Instrument;
        let turn = Arc::clone(&self.turn).lock_owned().await;
        let done = Arc::clone(&self.done);
        let sent = async move {
            let _turn = turn;
            let answer = begin.await;
            if answer.is_ok() {
                done.store(true, Ordering::Release);
            }
            answer
        };
        tokio::spawn(sent.in_current_span())
            .await
            .map_err(|error| Status::internal(format!("the begin failed: {error}")))?
    }
}

/// The way to init in one run of a machine.
pub struct ToInit {
    begins: Begins,
    /// The connection the next call takes, and how long its pings may take.
    channel: Option<(Duration, Channel)>,
}

impl ToInit {
    /// Of a machine that boots: its first begin starts its command.
    pub fn booted() -> Self {
        Self {
            begins: Begins::new(false),
            channel: None,
        }
    }

    /// Of a machine that goes on from where it was: its command runs already.
    pub fn carried_on() -> Self {
        Self {
            begins: Begins::new(true),
            channel: None,
        }
    }

    pub fn begins(&self) -> Begins {
        self.begins.clone()
    }

    pub fn channel(&mut self, connector: impl FnOnce() -> Connector) -> Channel {
        let ping = match self.begins.done.load(Ordering::Acquire) {
            true => PING,
            false => PING_WHILE_IT_BEGINS,
        };
        if let Some((of, channel)) = &self.channel
            && *of == ping
        {
            return channel.clone();
        }
        let channel = answering_within(ping, connector());
        self.channel = Some((ping, channel.clone()));
        channel
    }

    /// Gives up the connection, if there is one: the next call opens another.
    pub fn broke(&mut self) -> bool {
        self.channel.take().is_some()
    }
}

pub fn channel(connector: Connector) -> Channel {
    answering_within(PING, connector)
}

fn answering_within(ping: Duration, connector: Connector) -> Channel {
    Endpoint::from_static("http://machine")
        .max_frame_size(FRAME)
        .http2_keep_alive_interval(PING)
        .keep_alive_timeout(ping)
        .keep_alive_while_idle(true)
        .connect_with_connector_lazy(tower::service_fn(move |_: Uri| {
            let connector = connector.clone();
            async move {
                connector
                    .connect_when_listening(PORT)
                    .await
                    .map(TokioIo::new)
            }
        }))
}

fn method(named: &str) -> Result<PathAndQuery, Status> {
    let wrong = || {
        Status::invalid_argument(format!(
            "{named:?} is not a method: a method is /<package>.<Service>/<Operation>"
        ))
    };
    let (service, operation) = named
        .strip_prefix('/')
        .and_then(|rest| rest.split_once('/'))
        .ok_or_else(wrong)?;
    if service.is_empty() || operation.is_empty() || operation.contains(['/', '?']) {
        return Err(wrong());
    }
    PathAndQuery::try_from(named).map_err(|_| wrong())
}

pub async fn call(
    channel: Channel,
    said: impl Stream<Item = Result<CallRequest, Status>> + Send + 'static,
) -> Result<Response<Answers>, Status> {
    call_with_parent(channel, said, None, &Begins::new(true)).await
}

pub async fn call_with_parent(
    channel: Channel,
    said: impl Stream<Item = Result<CallRequest, Status>> + Send + 'static,
    parent: Option<opentelemetry::Context>,
    begins: &Begins,
) -> Result<Response<Answers>, Status> {
    use tracing::Instrument;
    use tracing_opentelemetry::OpenTelemetrySpanExt;
    use virtax_program::telemetry::grpc::{
        GuestCallKind, Side, TracedStream, classify_guest_method, finish_grpc_span, split_grpc_path,
    };

    let mut said = Box::pin(said);
    let first =
        said.next().await.transpose()?.ok_or_else(|| {
            Status::invalid_argument("a call names its method in its first message")
        })?;
    let path = method(&first.method)?;
    let begin = first.method == BEGIN;
    let span = match classify_guest_method(&first.method) {
        GuestCallKind::Traced => {
            let (service, op) = split_grpc_path(&first.method);
            let name = format!("{service}/{op}");
            let span = tracing::info_span!(
                parent: None,
                "grpc.server",
                otel.name = %name,
                otel.kind = "server",
                rpc.system = "grpc",
                rpc.service = %service,
                rpc.method = %op,
            );
            if let Some(parent) = parent {
                let _ = span.set_parent(parent);
            }
            Some(span)
        }
        GuestCallKind::Streaming => None,
    };
    let run = async move {
        let messages = tokio_stream::iter(first.said)
            .chain(
                said.map_while(Result::ok)
                    .filter_map(|request| request.said),
            )
            .map(|characters| Bytes::from(characters.bytes));
        let mut client = tonic::client::Grpc::new(channel)
            .max_decoding_message_size(MOST_MESSAGE)
            .max_encoding_message_size(MOST_MESSAGE);
        client.ready().await.map_err(|error| {
            Status::unavailable(format!("the machine cannot be reached: {error}"))
        })?;
        let (metadata, answers, _) = client
            .streaming(tonic::Request::new(messages), path, Raw)
            .await?
            .into_parts();
        Ok::<_, Status>((metadata, answers))
    };
    let run = async {
        match begin {
            true => begins.send(run).await,
            false => run.await,
        }
    };
    let called = match &span {
        Some(span) => run.instrument(span.clone()).await,
        None => run.await,
    };
    let (metadata, answers) = match called {
        Ok(called) => called,
        Err(status) => {
            if let Some(span) = &span {
                finish_grpc_span(span, status.code() as i32, Some(status.message()), true);
            }
            return Err(status);
        }
    };
    let answers = answers.map(|answer| {
        answer.map(|bytes| Characters {
            bytes: bytes.to_vec(),
        })
    });
    let answers: Answers = match span {
        Some(span) => Box::pin(TracedStream::new(answers, span, Side::Server)),
        None => Box::pin(answers),
    };
    Ok(Response::from_parts(
        metadata,
        answers,
        tonic::Extensions::default(),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_method_is_a_grpc_path() {
        assert!(method("/virtax.init.Root/Which").is_ok());
        for wrong in [
            "",
            "/",
            "virtax.init.Root/Which",
            "/virtax.init.Root",
            "//Which",
            "/a/b/c",
            "/a/b?c",
        ] {
            assert!(method(wrong).is_err(), "{wrong}");
        }
    }

    struct Long(usize);

    #[tonic::async_trait]
    impl virtax_init_proto::init::root_server::Root for Long {
        async fn which(
            &self,
            _request: tonic::Request<virtax_init_proto::init::WhichRequest>,
        ) -> Result<tonic::Response<virtax_init_proto::init::WhichAnswer>, Status> {
            Ok(tonic::Response::new(virtax_init_proto::init::WhichAnswer {
                library: "l".repeat(self.0),
            }))
        }

        async fn replace(
            &self,
            request: tonic::Request<virtax_init_proto::init::ReplaceRequest>,
        ) -> Result<tonic::Response<virtax_init_proto::init::ReplaceAnswer>, Status> {
            Ok(tonic::Response::new(
                virtax_init_proto::init::ReplaceAnswer {
                    library: request.into_inner().library,
                },
            ))
        }
    }

    async fn answering(long: usize) -> Channel {
        let (ours, theirs) = tokio::io::duplex(1 << 20);
        tokio::spawn(
            tonic::transport::Server::builder()
                .add_service(virtax_init_proto::init::root_server::RootServer::new(Long(
                    long,
                )))
                .serve_with_incoming(tokio_stream::once(Ok::<_, std::io::Error>(theirs))),
        );
        let ours = std::sync::Arc::new(std::sync::Mutex::new(Some(ours)));
        Endpoint::from_static("http://machine")
            .connect_with_connector(tower::service_fn(move |_: Uri| {
                let taken = ours.lock().ok().and_then(|mut held| held.take());
                async move {
                    taken
                        .map(TokioIo::new)
                        .ok_or_else(|| std::io::Error::other("one connection only"))
                }
            }))
            .await
            .expect("an in-memory connection")
    }

    async fn asked(channel: Channel, method: &str, said: Vec<u8>) -> Result<Vec<u8>, Status> {
        let request = CallRequest {
            method: method.into(),
            said: Some(Characters { bytes: said }),
        };
        let answers = call(channel, tokio_stream::once(Ok(request))).await?;
        let mut answers = answers.into_inner();
        let mut bytes = Vec::new();
        while let Some(answer) = answers.next().await {
            bytes.extend(answer?.bytes);
        }
        Ok(bytes)
    }

    #[tokio::test]
    async fn a_message_init_sends_is_taken_up_to_the_bound_and_one_past_it_fails_the_call() {
        use prost::Message;
        let which = virtax_init_proto::init::WhichRequest {}.encode_to_vec();
        let within = asked(
            answering(1 << 20).await,
            "/virtax.init.Root/Which",
            which.clone(),
        )
        .await
        .expect("an answer within the bound comes back");
        assert!(within.len() > 1 << 20);
        let past = asked(
            answering(MOST_MESSAGE).await,
            "/virtax.init.Root/Which",
            which,
        )
        .await
        .expect_err("an answer past the bound fails the call");
        assert_ne!(past.code(), tonic::Code::Ok, "{past:?}");
    }

    #[tokio::test]
    async fn a_message_to_init_past_the_bound_is_not_sent() {
        use prost::Message;
        let replace = virtax_init_proto::init::ReplaceRequest {
            library: "l".repeat(MOST_MESSAGE),
        }
        .encode_to_vec();
        let past = asked(answering(0).await, "/virtax.init.Root/Replace", replace)
            .await
            .expect_err("a message past the bound fails the call");
        assert_ne!(past.code(), tonic::Code::Ok, "{past:?}");
    }
}
