# Three servers running plain virtax

The storage box stays up. The three Linux servers reboot. All 8 machines start again with their original disk IDs. Each loses both TCP connections and the values in memory.

An earlier caller judged both runs below. They do not count any more, and new ones take their place here.

**MEASURED** in two runs of `vx 0.1.18`. The records for [run A](../results/superseded/cluster-plain/rounds.jsonl) and [run B](../results/superseded/cluster-repeat/rounds.jsonl) show the same machine ID, creation time, worker and boot disk ID before and after each reset. The guest boot ID and both memory hashes change. In each run, all 8 original sessions fail with `guest_restarted`. Only the new sessions answer.

**Disk warning.** In run A, 8 of 8 marker hashes changed. In run B, 8 of 8 survived. The guest creates the marker only when absent. It syncs the file and its directory, then reads the file back (`tests/rounds/work.py:22-37`). A matching disk ID alone cannot establish that the write survived. The cause of the difference remains open. The runs used different machine disks and host loads. They cannot isolate an effect of load. A later write and read succeeded in each new guest.

## Recovery times

**MEASURED** from the earliest QEMU guest reset. The caller records the instant when it observes success. Load is the host's one-minute load average before the crash command and after recovery.

| Run | Load before / after | From earliest request to last panic confirmation | Records |
| --- | --- | ---: | --- |
| A | 10.67 / 10.73 | 278.754 ms | [Timing](../results/superseded/cluster-plain/timing.json), [panics](../results/superseded/cluster-plain/panic.jsonl) |
| B | 16.38 / 19.07 | 289.483 ms | [Timing](../results/superseded/cluster-repeat/timing.json), [panics](../results/superseded/cluster-repeat/panic.jsonl) |

| Observation | A, seconds | B, seconds |
| --- | ---: | ---: |
| Server 1 accepts SSH with a new Linux boot ID | 7.471 | 10.634 |
| Server 2 accepts SSH with a new Linux boot ID | 6.689 | 11.595 |
| Server 3 accepts SSH with a new Linux boot ID | 7.233 | 11.912 |
| The helper sees leader `ctl-3` | 7.869 | 11.416 |
| Both worker services are active locally | 7.456 | 12.266 |
| Both workers are alive and serving in `vx node list` | 8.083 | 11.731 |
| Both local and membership checks have succeeded | 8.083 | 12.266 |
| The complete cluster check succeeds | 8.697 | 13.262 |
| Earliest valid reply on a fresh connection | 12.749 | 19.121 |
| All 8 machines have answered | 13.804 | 20.354 |

The test sets a one-second Linux panic delay with `server.sh crash --restart 1`. This delay precedes the reset. The caller records QEMU reset events and probe results on the same clock (`CLOCK_MONOTONIC_RAW`). Subtract `start_ns` and divide by 1,000,000,000 for seconds.

Probes begin at least two seconds after the last panic confirmation. The old Linux can still answer while it stops. Failed probes wait 0.4 seconds before another attempt. A list or guest inspection can itself take two seconds. The caller samples the leader through control 1, then samples worker membership. A saved member entry can predate the reset. The caller checks each local worker service after that server's Linux boot ID changes. These observations include sampling and command time. They do not isolate each cause of delay.

After recovery in each run, a new machine moved from worker 2 to worker 3 and back. Its [counter](../results/superseded/cluster-plain/move/events.jsonl) reached 3 on worker 3 and 4 back on worker 2. The [final exchange](../results/superseded/cluster-plain/move/verdict.json) reached 6 on the original streams. The [second move record](../results/superseded/cluster-repeat/move/events.jsonl) and [final reply](../results/superseded/cluster-repeat/move/verdict.json) show the same counts.

Run A used the tree at `2f9e5ea`. Run B used the tree at `dae66b4`, which checks bridge ownership. Both used the same plain release. A separate installer rerun after run B failed to reach the local release server. Both guest tests and the removal of their machines and ports had already finished. The reason for that connection refusal is unknown. Two consecutive installs succeeded in a separate run from a cold start. The [service check extract](../results/superseded/cluster-repeat/installation.txt) shows the same committed ID on all controls. It also shows the stopped ingress in red while its recorded membership still says alive.

## Where virtax waits

**SOURCED** from the vendored virtax release. Virtax paths start in `virtax/`. The SSH probe lives under `tests/`. The waits overlap. Adding them would give a misleading estimate.

| What waits | Setting and source |
| --- | --- |
| SSH | Linux must start and accept a login. The caller reads the boot ID in `tests/rounds/faults.py` outside virtax. |
| Leader | Raft heartbeats every 250 ms. The election timeout ranges from 1,000 to 2,000 ms. See `cluster/src/raft/mod.rs:128,311-315`. |
| Member health | The leader checks each second. A leadership change starts a grace period. The default time to declare a member dead is 30 seconds. See `control/bin/src/health.rs:8-36` and `cluster/src/configuration.rs:506-507,1380`. |
| Storage and worker | Storage waits for its sockets. The worker checks storage and the sockets before it starts. Each loop allows 300 sleeps of 0.1 seconds and exits early on success. See `installer/node/systemd/virtax-storage.service:15-17` and `virtax-worker.service:16-21` in the same directory. |
| Failed services | The restart delay is two seconds. See the same two units and `installer/node/systemd/virtax-control.service:11-12`, `virtax-ingress.service:12-13`. |
| Guest work | The worker takes inventory and runs a pass immediately. Changes can wake it before its five-second tick. See `worker/bin/src/work.rs:27,3071-3105`. |
| Pool | The NVMe connection has a 30-second keep-alive timeout. The worker sends keep-alives every 2.5 seconds. This is a connection limit. See `worker/storage/pool/src/volume.rs:22-23` and `worker/storage/pool/src/lib.rs:123`. |
| Installer | The 120-second worker readiness limit applies during installation. See `installer/src/up.rs:21,2258`. The measured reboot runs without the installer. |

## Run it

**SOURCED** from `tests/qemu/cluster.sh` and `tests/rounds/virtax.py`. Use a dedicated Linux test host with nested KVM, QEMU, SSH and permission to make a private bridge and network namespace. Each role has its own address.

| Server number | Roles | Memory in MiB | Virtual processors |
| --- | --- | ---: | ---: |
| 60 | Control 1 and ingress | 2048 | 2 |
| 61 | Control 2 and worker 2 | 5120 | 2 |
| 62 | Control 3 and worker 3 | 5120 | 2 |
| 63 | Shared NVMe/TCP pool and installer | 1536 | 2 |

The four servers use 13.5 GiB and eight virtual processors. The helper has a 192 GiB sparse backing file. Each worker runs four nested machines with two processors and 512 MiB each.

Use a free network number. Keep the cache and state private. Prepare the release and guest image with network access from the repository root.

```bash
export AYW_NET=160
export AYW_STATE="$HOME/.local/state/ayw-cluster"
export AYW_CACHE="$HOME/.cache/ayw-cluster"
(
  set -eu
  trap 'tests/qemu/cluster.sh down' EXIT
  tests/qemu/cluster.sh up 3
  python3 -I tests/rounds/cluster.py prepare
)
```

Run the caller and bridge together inside a private network namespace. This gives the guest a route back to the caller on the reverse TCP connection. Use the same environment and disks. A private mount of sysfs lets the ownership check read this bridge and its taps.

```bash
unshare --net --mount --propagation private bash -c '
  set -eu
  mount -t sysfs -o ro,nosuid,nodev,noexec sysfs /sys
  test "$(ls /sys/class/net)" = lo
  ip link set lo up
  trap "tests/qemu/cluster.sh down" EXIT
  tests/qemu/cluster.sh up 3
  tests/qemu/cluster.sh check
  python3 -I tests/rounds/cluster.py plain
  python3 -I tests/rounds/cluster.py move
'
```

- `up 3` runs the release installer and its preflight. A network created once provides a committed ID to read back through each control. `tests/qemu/clustertest.sh` repeats installation and stops the ingress to check for a red service line. It shuts down the servers on exit.
- `tests/qemu/cluster.sh crash 1 2 3` plants SysRq panics through `server.sh` and prints the times. For a timed reset without nested machines use `python3 -I tests/rounds/cluster.py reset`. It waits for `check` to succeed. The storage box stays up.
- `plain` creates machines with `vx machine create --wait` and reaches them through `vx port`. It tests each old stream. Fresh challenges check both processors, a disk write and read, a timer and console output. Its expected outcome is eight named continuity failures. Missing evidence fails the command. Disk markers have a separate result.
- `move` checks placement by machine ID after each move. A move completed in testing while the CLI event wait still blocked. The two live streams must still exchange counters on each destination.
- Find each new run under `.lab/results/`. In the saved [sample](../results/superseded/cluster-plain/), folders `0` to `7` hold the original and fresh transcripts. The guest verdict applies only to its own session. A successful new session cannot restore an old session.
- `down` removes the running servers, taps and bridge. It keeps the installation and pool disks. After a reset, stop all measured machines before waiting for any one to release memory. During serial shutdown, a worker reported memory still in use after its machine process ended. The region became free as shutdown continued.
