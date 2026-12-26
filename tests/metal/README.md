These tests crash a rented server while another server records its last messages.

| Open | What stops the test |
| --- | --- |
| [server.sh](server.sh) | The listener cannot hear a test message before the crash. |
| [watchdog.py](watchdog.py) | The timer that restarts a stuck server fails to count down. |
| [test_server.sh](test_server.sh) | A simulated server gets a crash order even when the timer fails. |

The other files prepare servers, check clocks and network links, and remove private details from logs.

From the repository root, run `bash tests/metal/test_server.sh` on Linux with Python 3. It replaces SSH with a local script. GitHub's [text job](../../.github/workflows/ci.yml) runs this test without renting a server.

Compare the recorded crashes [with our build](../../results/rented-2) and [with plain virtax or a part missing](../../results/rented-controls-2).
