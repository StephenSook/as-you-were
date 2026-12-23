use super::*;
use crate::reach::proto;

#[tokio::test]
async fn one_channel_is_kept_for_each_worker_until_it_is_forgotten() {
    let channels = Channels::default();
    channels.to("10.0.0.20", 7404).unwrap();
    channels.to("10.0.0.20", 7404).unwrap();
    assert_eq!(
        channels.kept(),
        1,
        "a second call to a worker uses the same connection"
    );
    channels.to("10.0.0.21", 7404).unwrap();
    assert_eq!(channels.kept(), 2);
    channels.forget("10.0.0.20");
    assert_eq!(
        channels.kept(),
        1,
        "a worker that did not answer gets a new connection next time"
    );
    channels.to("10.0.0.20", 7404).unwrap();
    assert_eq!(channels.kept(), 2);
}

/// A worker that begins an answer, over a connection that then goes silent
/// with both ends open, as when its host's Linux ends: the answer ends with
/// an error within seconds. Another connection that stays quiet as long, with
/// its worker alive, is not cut.
#[tokio::test]
async fn an_answer_ends_when_its_worker_goes_silent_and_not_when_it_is_only_quiet() {
    use tokio_stream::StreamExt as _;

    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let worker = listener.local_addr().unwrap();
    tokio::spawn(
        tonic::transport::Server::builder()
            .add_service(proto::reach_server::ReachServer::new(Quiet))
            .serve_with_incoming(tokio_stream::wrappers::TcpListenerStream::new(listener)),
    );
    let (between, silent) = through(worker).await;
    let (quiet, _open) = through(worker).await;
    let mut answers = Vec::new();
    for at in [between, quiet] {
        let channel = Channels::default().to("127.0.0.1", at.port()).unwrap();
        let mut answer = proto::reach_client::ReachClient::new(channel)
            .console(tokio_stream::pending())
            .await
            .unwrap()
            .into_inner();
        assert_eq!(answer.next().await.unwrap().unwrap().bytes, b"login: ");
        answers.push(answer);
    }
    silent.cancel();
    let [cut, kept] = &mut answers[..] else {
        unreachable!()
    };
    let within = virtax_program::WATCH_PING + virtax_program::WATCH_PING_ANSWER;
    let end = tokio::time::timeout(within + std::time::Duration::from_secs(5), cut.next())
        .await
        .expect("the answer of a silent worker ends");
    assert!(end.unwrap().is_err(), "it ends with an error");
    assert!(
        tokio::time::timeout(within, kept.next()).await.is_err(),
        "the answer of a quiet worker stays open"
    );
}

/// A worker that begins the answer of a console and says nothing more.
struct Quiet;

type Said<T> =
    std::pin::Pin<Box<dyn tokio_stream::Stream<Item = Result<T, tonic::Status>> + Send + 'static>>;

#[tonic::async_trait]
impl proto::reach_server::Reach for Quiet {
    type ConsoleStream = Said<proto::Chunk>;
    type CallStream = Said<proto::Chunk>;
    type ProgressStream = Said<proto::MoveProgress>;

    async fn console(
        &self,
        _: tonic::Request<tonic::Streaming<proto::ConsoleRequest>>,
    ) -> Result<tonic::Response<Self::ConsoleStream>, tonic::Status> {
        use tokio_stream::StreamExt as _;
        let begun = proto::Chunk {
            bytes: b"login: ".to_vec(),
        };
        let said = tokio_stream::iter([Ok(begun)]).chain(tokio_stream::pending());
        Ok(tonic::Response::new(Box::pin(said)))
    }

    async fn call(
        &self,
        _: tonic::Request<tonic::Streaming<proto::CallRequest>>,
    ) -> Result<tonic::Response<Self::CallStream>, tonic::Status> {
        Err(tonic::Status::unimplemented("no call"))
    }

    async fn progress(
        &self,
        _: tonic::Request<proto::ProgressRequest>,
    ) -> Result<tonic::Response<Self::ProgressStream>, tonic::Status> {
        Err(tonic::Status::unimplemented("no progress"))
    }

    async fn runs(
        &self,
        _: tonic::Request<proto::RunsRequest>,
    ) -> Result<tonic::Response<proto::RunsAnswer>, tonic::Status> {
        Err(tonic::Status::unimplemented("no runs"))
    }
}

/// A way to `to` that passes everything on until it is told to be silent:
/// then both its connections stay open and nothing more passes.
async fn through(
    to: std::net::SocketAddr,
) -> (std::net::SocketAddr, tokio_util::sync::CancellationToken) {
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let at = listener.local_addr().unwrap();
    let silent = tokio_util::sync::CancellationToken::new();
    let told = silent.clone();
    tokio::spawn(async move {
        let (mut near, _) = listener.accept().await.unwrap();
        let mut far = tokio::net::TcpStream::connect(to).await.unwrap();
        tokio::select! {
            _ = tokio::io::copy_bidirectional(&mut near, &mut far) => {}
            () = told.cancelled() => std::future::pending::<()>().await,
        }
    });
    (at, silent)
}
