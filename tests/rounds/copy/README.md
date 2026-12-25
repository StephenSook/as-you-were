THE SIDE "nohooks" OF copy.sh IS A MACHINE THAT A CRASH WOULD NOT CARRY ON. It is here to measure what the hooks of our module
cost, and it is no faster way to run our build.

Only on the branch look/slow-2. `../copy.sh` makes one machine on each of four servers, one after the other on one computer:
virtax alone, our build before the repair of the copy into /keep, our build with it, and that build with the module's hooks in
KVM switched off before the machine is made. What is asked, and what counts, stands at the head of
`.github/workflows/slow2.yml`, written before the first run.

- `inside.py` runs in the machine and answers.
- `server_numbers.py` runs on the server: KVM's counts for one machine, the server's processor ticks, each unit's processor time.
- `between.py` reads what that said before the order for a machine and after its first answer.
- `switch.py` puts the switch for the hooks into the module's source on the test server. Never for a release.
