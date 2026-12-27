# Up to four more crashes, for the film

Written before the first of them. After the hundred rounds of this folder server-a is crashed up to four more times with the same build, de53afe1b,
while a screen is recorded: on the left what server-a says on its console, on the right a Postgres session that commits five rows a second over one connection.

- They are not part of the hundred, and no number of the hundred counts them.
- Four at most: one to practise, p-1, and then t-1, t-2 and t-3. No fifth, for no reason.
- One machine with Postgres on server-a, made anew for each take, and nothing else.
- Each is ordered after `raise status` had said yes, as in the hundred.
- The film uses the first of t-1, t-2 and t-3 whose recording is fit: the panic is in the picture, neither the picture nor a clock has a gap of more than 0.25 s,
  both clocks fit, and nothing else disturbed the take. Single pictures that the recorder lost are counted and told.
  How the machine did is never a reason to leave a take out.
- When the machine does not go on in one of them, nothing more is ordered, no take is used, and it is told here.
- Each of them is listed in `takes.txt`, with its time, what came out, and whether its recording was fit.
- They are only played when all of the hundred were whole.

What came out is looked at like this: the connection of `psql` stays the same one, its rows are counted without a gap and without a second one of the same number,
the same process of Postgres answers before and after, and server-a says on its console that it went on in its second Linux with 1 of 1 machines.
