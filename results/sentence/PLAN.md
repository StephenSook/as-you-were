# A language model answers, and its server's Linux panics in the middle of the sentence: what is fixed before the rounds

State: written on 28 December 2026, before any crash of it. The trial without a crash came first, and its values are written in below. Nothing else below has a result yet.

## What is asked

A small language model runs in a virtax machine and streams its answer over one TCP connection to a caller outside the server. In the middle of the answer the server's Linux panics. With my release the answer has to go on, on the same connection, from the same start of the machine, with nothing missing. With virtax alone it has to stop.

## What runs

- **The model:** SmolLM2-360M-Instruct by Hugging Face, in the file `smollm2-360m-instruct-q8_0.gguf` from its makers' repository `HuggingFaceTB/SmolLM2-360M-Instruct-GGUF` at commit `593b5a2e04c8f3e4ee880263f93e0bd2901ad47f`. Licence: Apache-2.0. 386,404,992 bytes, SHA-256 `48ab3034d0dd401fbc721eb1df3217902fee7dab9078992d66431f09b7750201`. The round checks that sum before it begins.
- **The program:** llama.cpp's own server, in its makers' image `ghcr.io/ggml-org/llama.cpp:server`, named by the digest of its build for x86-64, `sha256:f5a0ce219f7923ece9c23dbfef6cce3115dbd70339092d8e442cc47066b83343` (llama.cpp revision `96585a55b40f`, MIT licence). The image is not changed. The model is put into the machine before the question, and the server program starts on it with one thread.
- **The machine:** one virtax machine with 1 GiB of memory, made from that image, on a virtual server in QEMU on a test computer with an AMD EPYC 4345P.
- **The question:** sent once, as `POST /completion` with `"stream": true`, and with these words: "Tell a long, calm story about a lighthouse keeper who writes down every ship that passes. Use many short sentences." The other settings: temperature 0, `top_k` 1, seed 20261228, `cache_prompt` false, `ignore_eos` true, and `n_predict` 3000.
- **The caller** is a program of mine outside the server. It writes down every piece of bytes that comes, with its time, and it never opens a second connection for the answer.
- **The crash:** once the caller has had the pieces of the first fifth of the answer, `tests/qemu/server.sh crash` panics the server's Linux through its own `/proc/sysrq-trigger`.

## The rounds

1. **My release:** the release of join-113, `release.txt` SHA-256 `c7f6070554bd8cdb889ce01cb47e181d21005122afca3c7043fd218cc74d132b`, on a server that has its second Linux ready. One round.
2. **The control:** virtax v0.1.19 as its makers publish it, nothing of mine, on a server of the same kind. The server starts again by itself after the panic. One round.

A round that breaks off before the order to crash is no result: it is named, and played once more under a new name. From the order on it counts.

## The trial before them, without a crash

On a server with my release, the same question is asked twice, one after the other, on two connections, with the same seed, temperature 0 and the same one thread.

- If the two answers are the same byte for byte, point 4 below stands as written.
- If they are not, point 4 becomes: "The answer is the same as the trial's up to the crash, and after it the answer is complete", and this page says so before it is public.

What the trial gave, on 28 December 2026 at 11:23 and at 11:27 UTC (`trial-1` and `trial-2` beside this page): with 1,200 tokens and with 3,000, the two answers were the same byte for byte each time. With 3,000 the answers had 3,001 events each, which came in 65.4 s and 65.7 s, and the longest pause between two pieces was 116 ms. So point 4 stands as written, `n_predict` is 3000, and the bound of point 3 is 2 s. <!-- not a result: the trial before the rounds -->

## What counts

A round with my release **goes on** only if all four hold, read from the caller's own files:

1. **One connection.** The answer came on the one TCP connection that asked, to its end mark (`"stop": true`), and the caller's Linux says that this connection was open before the crash and after it. No other connection carried any of it.
2. **The same start of the machine.** Its boot id before the crash and after it are the same, and so is the process id of the server program.
3. **No gap beyond the silence.** Of the pauses between two pieces, the longest lies across the moment of the crash. Every other one is shorter than 2 s.
4. **Nothing missing.** The text of the answer is byte for byte the text that the same machine gives to the same question once more after the round, on a new connection.

The control **stops** if the connection is reset or falls silent before the end mark. Any other end of the control is told as it is, and then neither round counts.

## What I expect

My release: the answer goes on after a silence of a few seconds, with all four points. The control: the connection is lost, the answer is cut, and the machine starts anew from its disk.

## What this cannot say

One round of each, on virtual servers: what can happen, and not how often. A small model on one thread is no load, and the times are those of a virtual server inside a test computer. The model's answer is not judged for its sense, only for its bytes.
