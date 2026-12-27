# Plan: six stock images on one server, one crash

Written on 27 December 2026 before the first crash of this kind. Whatever comes out is told, also when it is not what we expect. This is its second form. The first (SHA-256 `055663e89dc8fc271bd6c74de9e3cfcc5d3ddbce8c0ecd64bae58ff34a1f7ac9`) was never played. It said nothing of the pool, and the round `dozens-1` has since shown that a small pool can stop machines that came back. So this one names a pool of 64 GiB. Nothing else changed.

**The question.** Do other well-known programs go on as Postgres and Redis did, when the Linux under their machines crashes?

**What runs.** The release `0c6fcfa0f832` as it is handed out (archive `c6dbaccbf08846888a78625afa9ab2b021b18bdbc78525a2bb7c0002076ec894`), on a virtual server with 4 processors, 15,616 MiB of memory, Ubuntu's 7.0.0-56-generic, a kept region of 8 GiB and a pool of 64 GiB. On it one machine for each of these images, and one for the outside witness of every other round. Each image is unchanged and named by its digest:

| Image | Digest | Memory of its machine | What the program keeps in its memory alone |
|---|---|---:|---|
| `nginx:1.29-alpine` | `5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de` | 256 MiB | nothing: here only the connection and the processes are asked about |
| `mysql:8.4` | `40cbe63f35f4ebcf8261d4bf3eceabce8a7d0043fef38b36315206a0c91a60ea` | 1,024 MiB | a variable of the session, and an open transaction with a row that is not committed |
| `memcached:1.6-alpine` | `6cddaa7796e9322de7ca2778b48ed7878c51b6514acaa68773f3282a75c76f32` | 256 MiB | a random word and a number that grows |
| `hashicorp/vault:1.21`, in its dev mode | `4e33b126a59c0c333b76fb4e894722462659a6bec7c48c9ee8cea56fccfd2569` | 512 MiB | a secret with a random word |
| `node:24-alpine` | `deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f` | 256 MiB | a random word of its start and a number that grows |
| `eclipse-temurin:21-jdk-alpine` (Java) | `c07bb82e004a166b5d3d63b84ad70e2e822f228505e2e0c0b8dfdc2890d22f13` | 512 MiB | the same |

Node.js and Java are no services by themselves. There the image is unchanged, and the few lines that count are ours. The programs of the round are `tests/rounds/images.py` and `images_judge.py` of the commit that `run.txt` names.

**One round**
1. Each image has one client, with one TCP connection that is never opened again. It asks ten times a second at most.
2. The witness has a round without a crash while the six clients ask. If that is not well, no crash is ordered.
3. virtax and `raise status` are asked whether each machine would outlive a crash now. If one would not, no crash is ordered, and the reason is the result.
4. One order crashes the server's Linux under all seven machines.
5. The clients ask on for 8 seconds. Then MySQL's session commits, and another session looks before and after that.

**What counts, for each image by itself.** PASS needs all of it: a question of its client waited 500 ms or longer through the crash, each question was answered on the same connection, at least ten were asked afterwards, the value is the same in every answer and the number misses no question, and the machine's Linux and the program's processes are those from before. For MySQL the transaction too: the row is there for its session, hidden from another one, and there for both after COMMIT. `images_judge.py` has each reason by its name.

**The control.** The same six on virtax 0.1.19 as its makers publish it, on a server of the same size, crashed the same way. There every connection has to be gone. If one goes on, the test sees nothing, and neither round counts.

**What we expect.** Six of six PASS, and six of six FAIL in the control. This is a guess and no bar.

**What these rounds cannot say.** It is one crash for each image, so it gives no rate. One client with a few questions a second is no load. The silences are those of a virtual server.

**When something goes wrong.** A round that breaks off before the order to crash is no result. It is named, and played once more under a new name. From the order on it counts. If an image does not go on with our release: nothing more is played, all files are kept, and the coordinator hears it first.

**Order.** The round `images-1`, then the control `images-plain-1`.
