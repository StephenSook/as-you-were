// SPDX-License-Identifier: Apache-2.0
//! The calls of a strict monitor's gate, with the numbers of its gate.proto. They are written out here because the
//! library of the monitor in this tree may be one without a gate.
use tonic::{Request, Status, client::Grpc, codegen::http::uri::PathAndQuery, transport::Channel};
use tonic_prost::ProstCodec;

#[derive(Clone, PartialEq, prost::Message)]
pub struct Nothing {}

#[derive(Clone, PartialEq, prost::Message)]
struct Still {
    #[prost(uint64, tag = "1")]
    owner: u64,
}

#[derive(Clone, PartialEq, prost::Message)]
pub struct Stilled {
    #[prost(bytes = "vec", tag = "1")]
    pub state: Vec<u8>,
    #[prost(uint64, tag = "6")]
    pub instant: u64,
}

#[derive(Clone, PartialEq, prost::Message)]
struct GoOn {
    #[prost(uint64, tag = "1")]
    owner: u64,
    #[prost(uint64, tag = "2")]
    instant: u64,
}

#[derive(Clone, PartialEq, prost::Message)]
struct Open {
    #[prost(uint64, tag = "1")]
    owner: u64,
    #[prost(uint64, tag = "3")]
    instant: u64,
}

#[derive(Clone, PartialEq, prost::Message)]
struct Refuse {
    #[prost(uint64, tag = "1")]
    seen: u64,
    #[prost(string, tag = "2")]
    why: String,
}

#[derive(Clone, PartialEq, prost::Message)]
pub struct Standing {
    #[prost(uint64, tag = "1")]
    pub owner: u64,
    #[prost(message, repeated, tag = "2")]
    pub lanes: Vec<Lane>,
    #[prost(uint64, tag = "6")]
    pub instant: u64,
    #[prost(uint64, tag = "7")]
    pub stands: u64,
    #[prost(bool, tag = "8")]
    pub is_refused: bool,
    #[prost(string, tag = "10")]
    pub no_life: String,
}

#[derive(Clone, PartialEq, prost::Message)]
pub struct Lane {
    #[prost(uint64, tag = "4")]
    pub waiting_to: u64,
    #[prost(uint64, tag = "5")]
    pub open_to: u64,
    #[prost(uint64, tag = "6")]
    pub lost: u64,
}

impl Standing {
    /// How many frames of the machine wait for a save.
    pub fn waiting(&self) -> u64 {
        self.lanes
            .iter()
            .map(|l| l.waiting_to.saturating_sub(l.open_to))
            .sum()
    }
}

pub struct Gate(Grpc<Channel>);

impl Gate {
    pub fn new(channel: Channel) -> Self {
        Self(Grpc::new(channel).max_decoding_message_size(64 << 20))
    }

    async fn call<Q, A>(&mut self, path: &'static str, ask: Q) -> Result<A, Status>
    where
        Q: prost::Message + 'static,
        A: prost::Message + Default + 'static,
    {
        self.0
            .ready()
            .await
            .map_err(|error| Status::unavailable(error.to_string()))?;
        let path = PathAndQuery::from_static(path);
        let codec = ProstCodec::<Q, A>::default();
        let answer = self.0.unary(Request::new(ask), path, codec).await?;
        Ok(answer.into_inner())
    }

    pub async fn look(&mut self) -> Result<Standing, Status> {
        self.call("/virtax.vmm.gate.Gate/Look", Nothing {}).await
    }

    pub async fn still(&mut self, owner: u64) -> Result<Stilled, Status> {
        self.call("/virtax.vmm.gate.Gate/Still", Still { owner })
            .await
    }

    /// The machine goes on, and what it had sent up to that instant leaves.
    pub async fn go_on_and_open(&mut self, owner: u64, instant: u64) -> Result<(), Status> {
        let went: Standing = self
            .call("/virtax.vmm.gate.Gate/GoOn", GoOn { owner, instant })
            .await?;
        if went.is_refused || went.stands != 0 {
            return Err(Status::failed_precondition("the machine did not go on"));
        }
        self.open(owner, instant).await
    }

    pub async fn open(&mut self, owner: u64, instant: u64) -> Result<(), Status> {
        let open: Standing = self
            .call("/virtax.vmm.gate.Gate/Open", Open { owner, instant })
            .await?;
        if open.is_refused || open.owner != owner {
            return Err(Status::failed_precondition("the gate did not open"));
        }
        Ok(())
    }

    pub async fn refuse(&mut self, seen: u64) -> Result<Standing, Status> {
        let why = "another owner won".into();
        self.call("/virtax.vmm.gate.Gate/Refuse", Refuse { seen, why })
            .await
    }
}
