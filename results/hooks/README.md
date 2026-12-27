# Which functions does our kernel module follow, and how long does it take to begin?

24 December 2026, AMD EPYC 4345P, QEMU 8.2.2, a virtual server with 4 processors, Linux 7.0.0-56-generic of Ubuntu 24.04. amdgpu is loaded there, whose 17,691 functions ftrace goes through when it looks for a name. Release builds ran beside it on the same computer.

`bash tests/qemu/hooks.sh <server> <times> <file for the list>`, twice on the same server without a restart between them. Only our kernel module was exchanged, KVM stayed loaded.

| Our module | Gives ftrace | Starts | Middle | Most | Script ended with |
|---|---|---|---|---|---|
| of commit 35828c8be | names | 4 | 17.6 s | 18.2 s | 1, because that is too long |
| of commit cac01f198 | addresses | 21 | 0.022 s | 0.059 s | 0 |

The time is what the monitor writes of the machine's start. It has the making of the processors in it as well, so it is a little more than the wait for our module.

`by-name.txt` and `by-address.txt` are the whole output. `by-name.list` and `by-address.list` have the ten functions, each with its address, its module and who follows it, and they are the same byte for byte. Each of the ten names is there once in its module: one place that ftrace can follow and one symbol. So the search by name could not have found more than the address does. That is so on this kernel, and the script asks it anew on each.

20 times the last machine ended and came again. Each time the eight functions of KVM and of the crash were let go, and followed again.

`wrong-list.txt` is the control: the same script with one wrong name in what it expects. It ends with 1.

The commit message of cac01f198 has 9.2 s and 0.02 s. They come from an earlier run, with an earlier form of the script. The form that was committed with it lost what it had read, and always ended with 1. The numbers here take their place.
