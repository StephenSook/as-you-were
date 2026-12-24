// SPDX-License-Identifier: Apache-2.0
//! Build as a second binary of the strict monitor's save-cost fixture.
use anyhow::{Context, ensure};
use std::io::{Read, Write};
use virtax_host_module::{Control, Pages};
use virtax_machine::Bytes;
use virtax_vmm::proto::gate::{
    GoOnRequest, LookRequest, OpenRequest, RefuseRequest, StillRequest, Upto,
    gate_client::GateClient,
};

#[tokio::main(flavor = "current_thread")]
async fn main() -> anyhow::Result<()> {
    let mut args = std::env::args().skip(1);
    let socket = args.next().context("monitor socket")?;
    let owner = args.next().context("owner")?.parse::<u64>()?;
    let mut gate =
        GateClient::new(virtax_program::unix_channel(socket)).max_decoding_message_size(64 << 20);
    let standing = gate.look(LookRequest {}).await?.into_inner();
    ensure!(standing.owner == owner && !standing.is_refused);
    if let Some(new) = args.next() {
        let seen = new.parse::<u64>()?;
        ensure!(seen > owner);
        let denied = gate
            .refuse(RefuseRequest {
                seen,
                why: "another owner won".into(),
            })
            .await?
            .into_inner();
        ensure!(denied.is_refused);
        ensure!(
            gate.open(OpenRequest {
                owner,
                instant: standing.instant,
                upto: vec![]
            })
            .await
            .is_err()
        );
        ensure!(gate.look(LookRequest {}).await?.into_inner().is_refused);
        println!("refused");
        return Ok(());
    }
    let control = Control::open()?;
    let regions = control.regions()?.context("list regions")?;
    let mut mapped = regions.iter().filter(|r| r.mapped);
    let r = mapped.next().context("missing region")?;
    ensure!(mapped.next().is_none(), "more than one mapped machine");
    let cut = gate.still(StillRequest { owner }).await?.into_inner();
    let instant = cut.instant;
    let standing = cut.standing.context("standing")?;
    ensure!(standing.owner == owner && standing.stands == instant && instant != 0);
    let mut ram = vec![0; usize::try_from(r.size.0)?];
    control
        .read(
            &r.region,
            Pages {
                from: Bytes(0),
                size: r.size,
            },
            &mut ram,
        )?
        .map_err(|e| anyhow::anyhow!("missing RAM: {e:?}"))?;
    let state =
        virtax_vmm::saved::decode(&cut.state).map_err(|e| anyhow::anyhow!("state: {e:?}"))?;
    let mut upto = Vec::new();
    for d in &state.devices {
        if let Some(held) = &d.held {
            for q in &held.queues {
                ensure!(standing.lanes.iter().any(|l| l.net == d.name
                    && l.queue == q.queue
                    && l.waiting_to == q.end
                    && l.next == q.next));
                upto.push(Upto {
                    net: d.name.clone(),
                    queue: q.queue,
                    place: q.end,
                });
            }
        }
    }
    ensure!(!upto.is_empty() && upto.len() == standing.lanes.len());
    // Slow SSH copies must not let guest network timers outrun a closed gate.
    let mut out = std::io::stdout().lock();
    for n in [owner, instant, r.size.0, cut.state.len() as u64] {
        out.write_all(&n.to_le_bytes())?;
    }
    out.write_all(&ram)?;
    out.write_all(&cut.state)?;
    out.flush()?;
    let mut permit = [0; 16];
    std::io::stdin().read_exact(&mut permit)?;
    ensure!(permit[..8] == owner.to_le_bytes() && permit[8..] == instant.to_le_bytes());
    let went = gate
        .go_on(GoOnRequest { owner, instant })
        .await?
        .into_inner();
    ensure!(!went.is_refused && went.stands == 0);
    let opened = gate
        .open(OpenRequest {
            owner,
            instant,
            upto,
        })
        .await?
        .into_inner();
    ensure!(!opened.is_refused && opened.owner == owner && opened.instant == instant);
    out.write_all(b"opened")?;
    Ok(())
}
