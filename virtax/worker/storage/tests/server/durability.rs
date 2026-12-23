//! Real storage and split ring. The test worker only assigns places.
use std::fs::{self, File};
use std::os::fd::AsRawFd;
use std::os::unix::net::UnixStream;
use std::sync::atomic::Ordering;
use std::time::Instant;

use vhost::vhost_user::message::VhostUserProtocolFeatures as Protocol;
use vhost::vhost_user::{Frontend, VhostUserFrontend, VhostUserVirtioFeatures};
use vhost::{VhostBackend, VhostUserMemoryRegionInfo, VringConfigData};
use vm_memory::{Bytes as _, FileOffset, GuestAddress as At, GuestMemoryMmap};
use vmm_sys_util::eventfd::EventFd;

use super::*;

const NAME: &str = "round";
const AVAIL: u64 = 4096;
const USED: u64 = 8192;
const HEADER: u64 = 12288;
const DATA: u64 = 16384;
const STATUS: u64 = DATA + 4096;
const SIZE: u16 = 16;

struct Ring {
    memory: GuestMemoryMmap,
    _frontend: Frontend,
    kick: EventFd,
    index: u16,
}

impl Ring {
    fn connect(socket: &Path) -> Self {
        let file = tempfile::tempfile().unwrap();
        let bytes = 32768;
        file.set_len(bytes).unwrap();
        let memory = GuestMemoryMmap::<()>::from_ranges_with_files([(
            At(0),
            bytes as usize,
            Some(FileOffset::new(file.try_clone().unwrap(), 0)),
        )])
        .unwrap();
        use vm_memory::GuestMemoryBackend as _;
        let user = memory.get_host_address(At(0)).unwrap() as u64;
        let mut front = Frontend::from_stream(UnixStream::connect(socket).unwrap(), 1);
        front.set_owner().unwrap();
        let want = (1 << 32) | (1 << 9) | VhostUserVirtioFeatures::PROTOCOL_FEATURES.bits();
        assert_eq!(front.get_features().unwrap() & want, want);
        front.set_features(want).unwrap();
        front.get_protocol_features().unwrap();
        front
            .set_protocol_features(Protocol::MQ | Protocol::CONFIG)
            .unwrap();
        front
            .set_mem_table(&[VhostUserMemoryRegionInfo {
                guest_phys_addr: 0,
                memory_size: bytes,
                userspace_addr: user,
                mmap_offset: 0,
                mmap_handle: file.as_raw_fd(),
            }])
            .unwrap();
        front.set_vring_num(0, SIZE).unwrap();
        front
            .set_vring_addr(
                0,
                &VringConfigData {
                    queue_max_size: SIZE,
                    queue_size: SIZE,
                    flags: 0,
                    desc_table_addr: user,
                    avail_ring_addr: user + AVAIL,
                    used_ring_addr: user + USED,
                    log_addr: None,
                },
            )
            .unwrap();
        front.set_vring_base(0, 0).unwrap();
        let kick = EventFd::new(0).unwrap();
        front.set_vring_call(0, &EventFd::new(0).unwrap()).unwrap();
        front.set_vring_kick(0, &kick).unwrap();
        front.set_vring_enable(0, true).unwrap();
        Self {
            memory,
            _frontend: front,
            kick,
            index: 0,
        }
    }

    fn submit(&mut self, kind: u32, block: u64) -> Duration {
        let m = &self.memory;
        m.write_obj(kind, At(HEADER)).unwrap();
        m.write_obj(block * 8, At(HEADER + 8)).unwrap();
        m.write_obj(0xffu8, At(STATUS)).unwrap();
        for (i, (addr, len, flags, next)) in [
            (HEADER, 16u32, 1u16, if kind == 4 { 2u16 } else { 1 }),
            (DATA, 4096, if kind == 0 { 3 } else { 1 }, 2),
            (STATUS, 1, 2, 0),
        ]
        .into_iter()
        .enumerate()
        {
            let base = 16 * i as u64;
            m.write_obj(addr, At(base)).unwrap();
            m.write_obj(len, At(base + 8)).unwrap();
            m.write_obj(flags, At(base + 12)).unwrap();
            m.write_obj(next, At(base + 14)).unwrap();
        }
        // Every available slot names head zero. Only one request is open.
        let start = Instant::now();
        self.index = self.index.wrapping_add(1);
        m.store(self.index, At(AVAIL + 2), Ordering::Release)
            .unwrap();
        self.kick.write(1).unwrap();
        while m.load::<u16>(At(USED + 2), Ordering::Acquire).unwrap() != self.index {
            assert!(
                start.elapsed() < PATIENCE,
                "stalled request {kind} at {block}"
            );
            std::hint::spin_loop();
        }
        let elapsed = start.elapsed();
        assert_eq!(
            m.read_obj::<u8>(At(STATUS)).unwrap(),
            0,
            "request {kind} at {block}"
        );
        elapsed
    }
}

fn pattern(block: u64) -> [u8; 4096] {
    let mut bytes = [0xa5; 4096];
    bytes[..8].copy_from_slice(&block.to_le_bytes());
    bytes
}

async fn open(root: &Path) -> (Server, Ring) {
    let local = root.join("local");
    if !local.exists() {
        assert_ne!(std::env::var("ROUND_MODE").unwrap(), "read");
        fs::create_dir(&local).unwrap();
        fs::write(
            local.join("store"),
            "id = \"round-store\"\nfresh = false\n[behind]\n",
        )
        .unwrap();
        File::open(local.join("store")).unwrap().sync_all().unwrap();
        File::open(&local).unwrap().sync_all().unwrap();
        File::open(root).unwrap().sync_all().unwrap();
    }
    let pools = format!(
        "[pools.scratch]\nfile = {:?}\nsize = {POOL}\n",
        root.join("pool")
    );
    let server = Server::start_in(
        FakeModule::default(),
        Arc::new(FakeModule::default()),
        Some(pools),
        Some(local),
    )
    .await;
    let worker = server.talk().await;
    // The worker's allocation counter survives the test guest. Only one layer asks.
    let grants = root.join("grants");
    if grants.exists() {
        let count: usize = fs::read_to_string(&grants).unwrap().parse().unwrap();
        for _ in 0..count {
            worker.cluster.segment(disk("round-live")).unwrap();
        }
    }
    tokio::spawn(async move {
        let mut worker = worker;
        while let Ok(Some(message)) = worker.said.message().await {
            if let Some(talk_answer::Said::Asked(Asked {
                question,
                ask: Some(ask),
            })) = message.said
            {
                let answer = worker.cluster.answer(ask, 1 << 30);
                if matches!(answer, answered::To::Segment(_)) {
                    let count = worker.cluster.0.lock().unwrap().held.len();
                    fs::write(&grants, count.to_string()).unwrap();
                    File::open(&grants).unwrap().sync_all().unwrap();
                    File::open(grants.parent().unwrap())
                        .unwrap()
                        .sync_all()
                        .unwrap();
                }
                worker.answer(question, answer);
            }
        }
    });
    server
        .storage()
        .attach(AttachRequest {
            volume: NAME.into(),
            r#as: "data".into(),
        })
        .await
        .unwrap();
    let ring = Ring::connect(&virtax_storage::vhost_socket(
        &server.blocks(),
        &NAME.into(),
    ));
    (server, ring)
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
#[ignore = "run by disk.sh on a fresh scratch drive"]
async fn disk_round() {
    let root = PathBuf::from(std::env::var_os("ROUND_ROOT").unwrap());
    let count: u64 = std::env::var("ROUND_COUNT").unwrap().parse().unwrap();
    assert!(count > 0);
    let mode = std::env::var("ROUND_MODE").unwrap();
    let (_server, mut ring) = open(&root).await;
    if mode == "read" {
        let mut lost = 0;
        for block in 0..count {
            ring.memory.write_slice(&[0x55; 4096], At(DATA)).unwrap();
            ring.submit(0, block);
            let mut got = [0; 4096];
            ring.memory.read_slice(&mut got, At(DATA)).unwrap();
            lost += u64::from(got != pattern(block));
        }
        println!("CHECK answered={count} lost={lost}");
        return;
    }
    assert!(matches!(mode.as_str(), "write" | "latency"));
    let mut times = Vec::new();
    for block in 0..count {
        ring.memory.write_slice(&pattern(block), At(DATA)).unwrap();
        let elapsed = ring.submit(1, block);
        if mode == "write" {
            ring.submit(4, 0);
        } else {
            times.push(elapsed.as_nanos());
        }
    }
    if mode == "latency" {
        let worst_at = times
            .iter()
            .enumerate()
            .max_by_key(|(_, value)| **value)
            .unwrap()
            .0;
        println!("slowest block {worst_at}, opening write {} ns", times[0]);
        times.sort_unstable();
        let n = times.len();
        println!(
            "WRITE_NS n={n} median={} p99={} worst={}",
            times[(n - 1) / 2],
            times[(99 * n).div_ceil(100) - 1],
            times[n - 1]
        );
    } else {
        println!("FLUSHED {count}");
        // Keep the server alive until the guest's init cuts its kernel.
        std::thread::sleep(Duration::from_secs(10));
        panic!("guest did not crash");
    }
}
