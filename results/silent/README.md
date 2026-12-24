# Why some callers hear nothing any more

`packets.txt` holds every packet of the caller's old connection from one second before the crash on, recorded on the computer outside the server. It is job 10 of `results/ten-github-2.txt`, the one of those ten whose connection ended in silence.

1. The caller's last question left 0.325 s before the crash. The server's Linux confirmed it 0.007 s later, and crashed before the machine's answer came.
2. A question that was confirmed is not sent again. So the caller sent nothing, and the server's new Linux had nothing to answer with a reset.
3. After 290 s the caller gave up and ended the connection. That was its first packet since the crash, and the new Linux answered it with a reset within 0.011 s.

In the nine other jobs the caller sent something to the new Linux, and was reset. How often a round ends in silence depends on how long an answer takes: the longer, the likelier a crash falls between the confirmation and the answer. In job 10 the usual answer took 294 ms, in the others 7 to 68 ms.
