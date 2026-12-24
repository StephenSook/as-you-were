# A machine whose processors run their own interrupt controllers (AVIC)

On AMD's processors KVM can let the processor itself run a machine's interrupt controller (`avic=1` of `kvm_amd`). virtax's installer switches that on. A virtual test server has no AVIC, so only a real one can show what becomes of such a machine after a crash. All rounds here ran on `server-a` with AVIC on in both kernels.

With AVIC the processor sometimes leaves the machine in the middle of an act: an interrupt for another processor of the machine is noted and not yet delivered (`0x401`), or a write to the interrupt controller is noted and not yet done (`0x402`). When the kernel dies just there, the next monitor has to finish the act. The rig does that. In the controls it was told not to.

| Round | Processors | How the kernel died | The act was finished | Result |
|---|---|---|---|---|
| `av1` | 2 | crash key | yes | goes on |
| `av2` | 2 | panic in an interrupt | yes | goes on |
| `av3` | 2 | a fault in the kernel | yes | goes on |
| `av4` | 1 | while KVM handled `0x402` | yes | goes on |
| `av5` | 2 | while KVM handled `0x401` | yes | goes on |
| `av6` | 2 | while KVM handled `0x401`, another kind | yes | goes on |
| `av7`, control | 2 | as `av6` | **no** | **the timer of processor 1 stood still** |
| `av17`, control | 2 | as `av6` | **no** | **the timer of processor 0 stood still** |
| `av9`, control | 1 | as `av4` | **no** | goes on: leaving it out did no harm that we saw |
| `av12` | 2 | ten crashes in a row, mixed | yes | 10 of 10 go on, but **one number was sent twice**: failed |
| `av18` | 2 | the same ten, with the repair for that | yes | 10 of 10 go on, no number twice |

`av12` has nothing to do with AVIC. The kernel died after the monitor had passed on the machine's output and before KVM knew it, so the machine sent it once more. The rig then learned to see that.

**What it shows.** With AVIC on, a machine goes on after a crash when a half-finished act is finished for it. When it is not, a processor of the machine loses its timer although the count goes on. So a round that looks at the count alone would have passed `av7` and `av17`.

**Rounds that are not copied here.** `av10`, `av11` and `av13` to `av16`: ten crashes in a row each, all with the next number after each crash. In `av11` and `av14`, with one processor, most stretches between two crashes were too slow for the strict check to say more, and one stretch of `av16` was too short for it. `av19` ran while another list of rounds ran on the same server, by mistake, so it shows nothing. In eight more tries the crash did not come at the wanted place, or the machine was set up wrongly; they say nothing about the question and are not counted.

**What it does not show.** These rounds ran with throwaway programs. As You Were finishes such an act too (`raise/state/src/behind.rs`), but only its tests say so: it has not been played on a real server with AVIC on. The installer that ran on this server still switched AVIC off, and that worked both ways: on before an install, off in a round after it, on again after `remove.sh` and a restart, off in a round after the next install (`switch.txt`).
