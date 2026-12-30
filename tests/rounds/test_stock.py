"""The judge of the stock clients, on a round that is played here, and the clients themselves against a played server."""
import json
from contextlib import ExitStack, contextmanager
import io
from pathlib import Path
import re
import shlex
import shutil
import socketserver
import subprocess
import sys
import tarfile
import threading
import time
from types import SimpleNamespace

import pytest

import stock
import stock_judge
from stock_judge import BARS, N, SESSIONS

ORDER = 5_000_000_000  # ns, when the order to crash is given
TRIAL = dict(case="panic", expected="PASS", reason="crash_survived", takeover=True, seed=7, first="caller", round=1, delay_ms=20)
TABLE = [" pg_backend_pid | pg_current_xact_id | pg_postmaster_start_time | clock_timestamp ", "----+----+----+----"]


def who(at, pid=68, transaction=800, started="2026-12-24 07:29:50+00"):
    return [*TABLE, f"             {pid} |                {transaction} | {started} | {at} ", "(1 row)"]


def played():
    """What a round writes down in which everything went on. Each question takes a ms, and those in the crash 2 s."""
    lines, at = [], [1_000_000_000]

    def ask(client, what, asked, said, took=1_000_000):
        at[0] += 1_000_000
        lines.append(dict(client=client, what=what, asked=asked, said=said, sent_ns=at[0], t_ns=at[0] + took))
        at[0] += took

    def connections(when):
        for i, client in enumerate(SESSIONS):
            lines.append(dict(client=client, what="connection", when=when, t_ns=at[0],
                              found=[dict(socket=100 + i, port=40000 + i, to_port=6379, state=1)]))
        ask("redis-cli", "id", "CLIENT ID", ["5"])
        ask("redis-cli", "name", "CLIENT GETNAME", ["panic"])
        ask("curl", "id", "CLIENT ID", [":7"])
        ask("another redis-cli", "server", "INFO server", ["process_id:1", "run_id:" + "a" * 40])

    for n in range(1, N + 1):
        ask("redis-cli", "write", f"SET panic-{n} {n}", ["OK"])
        ask("psql", "write", f"INSERT INTO panic.writes VALUES ({n});", ["INSERT 0 1"])
    ask("redis-benchmark", "write", "INCR panic-bench", ["all"])
    ask("pgbench", "write", "INSERT INTO panic.bench", ["all"])
    connections("before")
    ask("psql", "begin", "BEGIN;", ["BEGIN"])
    ask("psql", "row", "INSERT INTO panic.writes VALUES (0);", ["INSERT 0 1"])
    for n, took in enumerate((1_000_000, 2_000_000_000, 1_000_000), 1):
        if n == 2:
            at[0] = ORDER - 2_000_000
        start = at[0]
        for client, what, asked, said in (("psql", "who", stock.WHO, who(n)), ("redis-cli", "count", "INCR panic-count", [str(n)]),
                                          ("curl", "ping", f"PING {n}", ["$1", str(n)])):
            at[0] = start
            ask(client, what, asked, said, took)
    connections("after")
    everything = ",".join(map(str, range(N + 1)))
    ask("psql", "who", stock.WHO, who(4))
    ask("psql", "rows", "SELECT string_agg", [" string_agg ", "-----", f" {everything} ", "(1 row)"])
    ask("another psql", "hidden", "SELECT count(*)", ["0"])
    ask("psql", "commit", "COMMIT;", ["COMMIT"])
    ask("psql", "checkpoint", "CHECKPOINT;", ["CHECKPOINT"])
    for asked, said in ("BEGIN;", "BEGIN"), ("INSERT INTO panic.writes VALUES (17);", "INSERT 0 1"), ("COMMIT;", "COMMIT"):
        ask("psql", "later", asked, [said])
    tables = ("writes", f"{everything},{N + 1}"), ("bench", everything[2:])
    for table, there in tables:
        ask("another psql", "table", "SELECT to_regclass", ["t"])
        ask("another psql", table, "SELECT string_agg", [there])
    ask("another redis-cli", "count", "GET panic-count", ["3"])
    ask("another redis-cli", "bench", "GET panic-bench", [str(N)])
    ask("another redis-cli", "writes", "MGET", [str(n) for n in range(1, N + 1)])
    for what in "stop", "start":
        ask("vx", what, f"vx machine {what} --wait", ["done"])
    for table, there in tables:
        ask("a later psql", table, "SELECT string_agg", [there])
    return lines


AGAIN = """2026-12-24 08:14:40.194 UTC [1] LOG:  starting PostgreSQL 16.16 on x86_64-pc-linux-musl
2026-12-24 08:14:40.259 UTC [23] LOG:  database system was shut down at 2026-12-24 08:14:36 UTC
2026-12-24 08:14:40.260 UTC [24] FATAL:  the database system is starting up
2026-12-24 08:14:40.317 UTC [1] LOG:  database system is ready to accept connections
"""


@pytest.fixture
def judged(tmp_path, monkeypatch):
    """Judge these lines. What the witness says is set here: its judges have tests of their own."""
    says = dict(verdict="PASS", reasons=["crash_survived"])
    monkeypatch.setattr(stock_judge.judge, "report", lambda path: says)
    monkeypatch.setattr(stock_judge, "observed", lambda path, trial: trial == TRIAL and says.get("observed", True))

    def write(lines, key_scan="checked", case="panic", **witness):
        says.update(witness)
        clients, seen = stock_judge.places(tmp_path, case)
        for folder in clients, seen:
            folder.mkdir(exist_ok=True)
        (seen / "meta.json").write_text('{"start_ns":0}\n')
        (seen / "events.jsonl").write_text(json.dumps(dict(step="panic", data=dict(
            asked_ns=ORDER, seen_ms=5200, line="Kernel panic - not syncing"))) + "\n")
        (clients / "postgres-again.log").write_text(write.again)
        (clients / "clients.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
        (clients / "trial.json").write_text(json.dumps(dict(TRIAL, case=case, run="1-ours", key_scan=key_scan)) + "\n")
        return stock_judge.report(tmp_path, case)
    write.path, write.again = tmp_path, AGAIN
    return write


def test_sessions_that_went_on(judged):
    said = judged(played())
    assert said == dict(verdict="PASS", reasons=["sessions_went_on"], waited_ms={client: 2000 for client in SESSIONS})
    assert stock_judge.expected(TRIAL, said) and not stock_judge.expected(dict(TRIAL, takeover=False), said)


def those(client, what, n=None):
    """The lines of this client and kind, or the one of them with this number."""
    def choose(lines):
        found = [line for line in lines if (line["client"], line["what"]) == (client, what)]
        return found if n is None else [found[n]]
    return choose


def say(client, what, n, said):
    return lambda lines: [line.update(said=said) for line in those(client, what, n)(lines)]


def ended(client, what, how="ConnectionError"):
    def change(lines):
        line, = those(client, what, -1)(lines)
        line.pop("said")
        line["ended"] = how
    return change


def other(client, **changed):
    return lambda lines: those(client, "connection", 1)(lines)[0]["found"][0].update(changed)


def fast(lines):
    for client, what in (("psql", "who"), ("redis-cli", "count"), ("curl", "ping")):
        line, = those(client, what, 1)(lines)
        if client == "curl":
            line["t_ns"] = max(line["sent_ns"] + 400_000_000, ORDER + 1)


def early(client, what, n=-1):
    """This question was asked and answered within 23 ms after the order to crash, by the Linux that was about to end."""
    def change(lines):
        line, = those(client, what, n)(lines)
        line.update({"t_ns": ORDER + 20_000_000}, **({"sent_ns": ORDER + 10_000_000} if "sent_ns" in line else {}))
    return change


# What is asked for the first time after the crash, or once more after it.
AFTER = [*((client, "connection") for client in SESSIONS), ("redis-cli", "id"), ("redis-cli", "name"), ("curl", "id"),
         ("another redis-cli", "server"), ("psql", "who"), ("psql", "rows"), ("another psql", "hidden"), ("psql", "commit"),
         ("psql", "checkpoint"), ("psql", "later"), ("another psql", "table"), ("another psql", "writes"), ("another psql", "bench"),
         ("another redis-cli", "count"), ("another redis-cli", "bench"), ("another redis-cli", "writes"), ("vx", "stop"),
         ("vx", "start"), ("a later psql", "writes"), ("a later psql", "bench")]

REASONS = [  # What is changed in the round that went on, and what the judge has to say then.
    ("FAIL", "psql_ended", ended("psql", "commit")),
    ("FAIL", "redis_cli_ended", ended("redis-cli", "name")),
    ("FAIL", "curl_ended", ended("curl", "id")),
    ("FAIL", "psql_got_no_answer", ended("psql", "who", "TimeoutError")),
    ("FAIL", "redis_cli_got_no_answer", ended("redis-cli", "count", "TimeoutError")),
    ("FAIL", "curl_got_no_answer", ended("curl", "ping", "TimeoutError")),
    ("FAIL", "psql_connection_lost", other("psql", socket=555)),
    ("FAIL", "redis_cli_connection_lost", other("redis-cli", port=41234)),
    ("FAIL", "curl_connection_lost", other("curl", state=7)),
    ("FAIL", "redis_sees_another_client", say("redis-cli", "id", 1, ["9"])),
    ("FAIL", "redis_sees_another_client", say("redis-cli", "name", 1, [""])),
    ("FAIL", "redis_sees_another_client", say("curl", "id", 1, [":9"])),
    ("FAIL", "another_backend", say("psql", "who", -1, who(4, pid=69))),
    ("FAIL", "another_transaction", say("psql", "who", -1, who(4, transaction=801))),
    ("FAIL", "postgres_started_again", say("psql", "who", -1, who(4, started="2026-12-24 07:31:00+00"))),
    ("FAIL", "transaction_lost_rows", say("psql", "rows", 0, [" string_agg ", "---", " 1,2,3 ", "(1 row)"])),
    ("FAIL", "row_seen_before_commit", say("another psql", "hidden", 0, ["1"])),
    ("FAIL", "not_committed", say("psql", "commit", 0, ["ROLLBACK"])),
    ("FAIL", "no_checkpoint", say("psql", "checkpoint", 0, ["ERROR:  checkpoint request failed"])),
    ("FAIL", "psql_ended", ended("psql", "checkpoint")),
    ("FAIL", "no_new_transaction", say("psql", "later", 2, ["ROLLBACK"])),
    ("FAIL", "no_new_transaction", say("another psql", "writes", 0, [",".join(map(str, range(N + 1)))])),
    ("FAIL", "postgres_did_not_start_again", ended("vx", "stop")),
    ("FAIL", "postgres_did_not_start_again", ended("vx", "start")),
    ("FAIL", "rows_lost_by_a_clean_stop", say("a later psql", "writes", 0, [",".join(map(str, range(N + 1)))])),
    ("FAIL", "rows_lost_by_a_clean_stop", say("a later psql", "bench", 0, ["none"])),
    ("INCOMPLETE", "missing_started_again", lambda lines: lines.remove(those("vx", "start", 0)(lines)[0])),
    ("INCOMPLETE", "missing_started_again", lambda lines: lines.remove(those("a later psql", "bench", 0)(lines)[0])),
    ("FAIL", "row_not_there_after_commit", say("another psql", "writes", 0, [",".join(map(str, range(1, N + 1)))])),
    ("FAIL", "postgres_writes_lost", say("another psql", "writes", 0, [",".join(map(str, range(N)))])),
    ("FAIL", "postgres_writes_lost", say("another psql", "bench", 0, ["none"])),
    ("FAIL", "postgres_writes_lost", say("another psql", "table", 1, ["f"])),
    ("FAIL", "redis_writes_lost", say("another redis-cli", "writes", 0, [""] * N)),
    ("FAIL", "redis_writes_lost", say("another redis-cli", "bench", 0, [""])),
    ("FAIL", "redis_writes_lost", say("another redis-cli", "count", 0, ["2"])),
    ("FAIL", "redis_counted_twice", say("another redis-cli", "count", 0, ["4"])),
    ("FAIL", "redis_counted_anew", say("redis-cli", "count", -1, ["1"])),
    ("FAIL", "redis_started_again", say("another redis-cli", "server", 1, ["process_id:1", "run_id:" + "b" * 40])),
    ("FAIL", "redis_started_again", say("another redis-cli", "server", 1, ["process_id:2", "run_id:" + "a" * 40])),
    ("FAIL", "curl_got_a_wrong_answer", say("curl", "ping", 1, ["$1", "1"])),
    ("INCOMPLETE", "no_question_met_the_crash", fast),
    *(("INCOMPLETE", "asked_before_the_comeback", early(*asked)) for asked in AFTER if asked != ("psql", "who")),
    ("INCOMPLETE", "asked_before_the_comeback", early("psql", "later", 0)),
    ("INCOMPLETE", "missing_sessions", lambda lines: [lines.remove(line) for line in those("curl", "id")(lines)]),
    ("INCOMPLETE", "missing_connections", lambda lines: lines.remove(those("curl", "connection", 1)(lines)[0])),
    ("INCOMPLETE", "missing_transaction", lambda lines: [lines.remove(line) for line in those("psql", "who")(lines)[1:]]),
    ("INCOMPLETE", "missing_commit", lambda lines: lines.remove(those("psql", "checkpoint", 0)(lines)[0])),
    ("INCOMPLETE", "missing_commit", lambda lines: lines.remove(those("another psql", "hidden", 0)(lines)[0])),
    ("INCOMPLETE", "missing_writes", lambda lines: lines.remove(those("psql", "write", 3)(lines)[0])),
    ("INCOMPLETE", "missing_curl", lambda lines: lines.remove(those("curl", "ping", 0)(lines)[0])),
]


@pytest.mark.parametrize("verdict, reason, change", REASONS, ids=[f"{reason}-{i}" for i, (_, reason, _) in enumerate(REASONS)])
def test_each_thing_that_can_be_wrong(judged, verdict, reason, change):
    lines = played()
    change(lines)
    said = judged(lines)
    assert said["verdict"] == verdict and reason in said["reasons"], said
    assert not stock_judge.expected(TRIAL, said)


@pytest.mark.parametrize("name", ["1-ours", "2-ours", "3-ours"])
def test_an_answer_of_the_dying_linux_in_a_counted_round_is_refused(tmp_path, name):
    """tests/commit found that a Linux still answers for some ms after the order to crash. So one answer after the other of the counted
    rounds is put there, in a copy. The round itself passes, and no copy does."""
    run = stock_judge.unpacked(Path(__file__).resolve().parents[2] / "results/stock", tmp_path)[name]
    if not run.is_relative_to(tmp_path):  # This one is a folder in results/stock, and that is left alone.
        run = Path(shutil.copytree(run, tmp_path / "copy" / name))
    passed = stock_judge.report(run, "panic")
    assert passed["verdict"] == "PASS" and passed["reasons"] == ["sessions_went_on"]
    talk, path = stock_judge.Talk(run, "panic"), stock_judge.places(run, "panic")[0] / "clients.jsonl"
    order, whole = talk.ordered(), path.read_text()
    for asked in AFTER:
        lines = [json.loads(line) for line in whole.splitlines()]
        line, = those(*asked, -1)(lines)
        assert line["t_ns"] - order > 7 * 10**9
        line.update({"t_ns": order + 20_000_000}, **({"sent_ns": order + 10_000_000} if "sent_ns" in line else {}))
        path.write_text("".join(json.dumps(line) + "\n" for line in lines))
        said = stock_judge.report(run, "panic")
        assert said["verdict"] == "INCOMPLETE" and not stock_judge.expected(talk.trial, said), asked


@pytest.mark.parametrize("line", [
    "LOG:  database system was not properly shut down; automatic recovery in progress",
    "LOG:  database system was interrupted; last known up at 2026-12-24 08:14:36 UTC",
    "LOG:  redo starts at 0/1508E78",
    "LOG:  invalid record length at 0/1508EF0: expected at least 24, got 0",
    "ERROR:  invalid page in block 0 of relation base/5/16385",
    "PANIC:  could not locate a valid checkpoint record"])
def test_a_postgres_that_had_to_recover(judged, line):
    judged.again = AGAIN + f"2026-12-24 08:14:41.000 UTC [23] {line}\n"
    assert judged(played())["reasons"] == ["postgres_had_to_recover"]


def test_a_postgres_that_does_not_say_how_it_was_stopped(judged):
    judged.again = "".join(line for line in AGAIN.splitlines(True) if "shut down at" not in line)
    assert judged(played())["reasons"] == ["postgres_had_to_recover"]
    judged.again = "virtax gave no log: RuntimeError\n"
    assert judged(played()) == dict(verdict="INCOMPLETE", reasons=["missing_started_again"], waited_ms=dict.fromkeys(SESSIONS, 2000))


def test_the_witness_decides_whether_there_was_a_crash(judged):
    assert judged(played(), verdict="FAIL") == dict(verdict="FAIL", reasons=["witness_did_not_go_on"], waited_ms=None)
    for witness in dict(verdict="INCOMPLETE"), dict(verdict="PASS", observed=False), dict(verdict="FAIL", observed=False):
        assert judged(played(), **witness)["reasons"] == ["witness_incomplete"]
    lines = played()
    ended("psql", "commit")(lines)
    said = judged(lines, verdict="INCOMPLETE")
    assert said["verdict"] == "INCOMPLETE" and said["reasons"] == ["psql_ended", "witness_incomplete"]
    assert judged(played(), verdict="INVALID")["verdict"] == "INVALID"


def test_a_key_in_the_files_is_no_pass(judged):
    said = judged(played(), key_scan="unchecked")
    assert (said["verdict"], said["reasons"]) == ("INCOMPLETE", ["unchecked_keys"])
    for witness in "PASS", "INCOMPLETE", "INVALID":
        said = judged(played(), key_scan="FOUND", verdict=witness)
        assert (said["verdict"], said["reasons"]) == ("INCOMPLETE", ["holds_a_key"])


def test_files_that_are_not_there(judged):
    judged(played())
    (judged.path / "1-panic-clients/clients.jsonl").unlink()
    assert stock_judge.report(judged.path, "panic")["verdict"] == "INCOMPLETE"


def test_every_reason_stands_in_the_bars(judged):
    """And each of them was seen here, but for those of a check that broke off."""
    named = {name for point in [*BARS["points"], dict(BARS["region"], FAIL=[])] for kind in ("FAIL", "INCOMPLETE") for name in point[kind]}
    assert [point["check"] for point in BARS["points"]] == [check.__name__ for check in stock_judge.CHECKS]
    seen = {reason for _, reason, _ in REASONS} | {"witness_did_not_go_on", "witness_incomplete", "unchecked_keys", "holds_a_key",
                                                "region_too_small"}
    assert seen <= named and named - seen == {"missing_met", "postgres_had_to_recover"}  # These have tests of their own.


def test_the_control_has_to_lose_all_three(judged):
    plain = dict(TRIAL, takeover=False)
    lost = ["psql_connection_lost", "redis_cli_connection_lost", "curl_connection_lost", "redis_started_again"]
    assert stock_judge.expected(plain, dict(verdict="FAIL", reasons=["witness_did_not_go_on", *lost]))
    assert not any(stock_judge.expected(plain, dict(verdict="FAIL", reasons=lost[:i] + lost[i+1:])) for i in range(4))


def test_the_session_as_text(judged):
    judged(played())
    text = stock_judge.terminal(judged.path, "panic")
    lines = text.split("\n\n", 1)[1].splitlines()
    assert lines[0] == "    0.000  postgres=# BEGIN;" and lines[1] == "    0.001  BEGIN" and lines[-1].endswith("  COMMIT")
    order, seen = [line.strip().split("  ", 1)[1] for line in lines if "---- " in line and "+" not in line]
    assert order == "---- the server is told to crash" and seen.startswith("---- its console: Kernel panic")
    assert [float(line.split()[0]) for line in lines] == sorted(float(line.split()[0]) for line in lines)


class Played(socketserver.StreamRequestHandler):
    """As much of Redis as this needs: it counts, and after `count` answers it says nothing any more, or hangs up."""
    def handle(self):
        for line in self.rfile:
            word = line.split()
            self.server.count += 1
            if self.server.count > self.server.last:
                if self.server.silent:
                    self.server.gone.wait(10)
                return
            time.sleep(self.server.takes)
            self.wfile.write(b"$%d\r\n%s\r\n" % (len(word[1]), word[1]))


@pytest.fixture
def server():
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Played) as s:
        s.daemon_threads, s.count, s.last, s.takes, s.silent, s.gone = True, 0, 10**6, 0, False, threading.Event()
        threading.Thread(target=s.serve_forever, daemon=True).start()
        yield s
        s.gone.set()
        s.shutdown()


def curl(stack, server, path):
    """The one that a round starts, with its very words."""
    asked = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(stock.Client, "__init__", lambda self, stack, book, name, args: asked.append(args))
        stock.Clients(None, Database([str(word) for word in server.server_address]), None, "x")
    args, = [args for args in asked if args[0] == "curl"]
    return stock.Curl(stack, stock.Book(path / "clients.jsonl"), "curl", args)


class Database:
    def __init__(self, redis):
        self.redis = redis

    def command(self, tool):
        return [tool]


def book(path):
    return [json.loads(line) for line in (path / "clients.jsonl").read_text().splitlines()]


def test_a_real_curl_keeps_its_connection(tmp_path, server):
    with ExitStack() as stack:
        client = curl(stack, server, tmp_path)
        client.ask("ping", "PING first")
        client.connection("before")
        client.keep_asking("ping", lambda n: f"PING {n}")
        time.sleep(0.5)
        client.rest()
        client.connection("after")
    lines = book(tmp_path)
    (before,), (after,) = [line["found"] for line in lines if line["what"] == "connection"]
    assert before == after and before["to_port"] == server.server_address[1] and before["state"] == 1
    asked = [line for line in lines if line["what"] == "ping"]
    assert len(asked) > 2 and all(line["said"][1] == line["asked"].split()[1] for line in asked)
    assert all(line["sent_ns"] < line["t_ns"] for line in asked)


def test_an_answer_that_takes_long_is_read_when_it_comes(tmp_path, server):
    """As after a crash. An ordinary curl shows it only when the next question is typed."""
    server.takes = 0.6
    with ExitStack() as stack:
        client = curl(stack, server, tmp_path)
        assert [client.ask("ping", f"PING {n}", timeout=5) for n in "12"] == [["$1", "1"], ["$1", "2"]]
    assert all(600 <= (line["t_ns"] - line["sent_ns"]) / 10**6 < 3000 for line in book(tmp_path))


@pytest.mark.parametrize("silent, how", [(False, "ConnectionError"), (True, "TimeoutError")])
def test_a_client_that_ends_is_written_down(tmp_path, server, silent, how):
    server.last, server.silent = 2, silent
    with ExitStack() as stack:
        client = curl(stack, server, tmp_path)
        assert [client.ask("ping", f"PING {n}", timeout=5) for n in "12"] == [["$1", "1"], ["$1", "2"]]
        with pytest.raises(OSError):
            client.ask("ping", "PING 3", timeout=1)
        server.last = 10**6
        with pytest.raises(OSError):
            client.ask("ping", "PING 4", timeout=1)  # The answer to the third could come now.
        client.stop()
        client.connection("after")
    *_, last, gone = book(tmp_path)
    assert last["ended"] == how and "said" not in last and gone["found"] == []


def test_a_new_connection_of_the_same_program_is_another_one(tmp_path, server):
    """redis-cli makes a new one by itself when it has lost the first. So the socket is looked at, and not the process."""
    class Other(stock.Client):
        def answer(self, asked, timeout):
            return self.lines(asked, lambda said: len(said) == 1, timeout)
    program = ("import socket, sys\nfor line in sys.stdin:\n"
               f" s = socket.create_connection(('127.0.0.1', {server.server_address[1]}))\n print('ok', flush=True)\n")
    with ExitStack() as stack:
        client = Other(stack, stock.Book(tmp_path / "clients.jsonl"), "redis-cli", ["python3", "-c", program])
        for when in "before", "after":
            client.ask("ping", "go")
            client.connection(when)
    (before,), (after,) = [line["found"] for line in book(tmp_path) if line["what"] == "connection"]
    assert before["socket"] != after["socket"] and before["to_port"] == after["to_port"]


def test_it_starts_as_a_program():
    """Alone, and not among the other tests, which have imported everything before."""
    for program, code in (("stock.py", 0), ("stock_judge.py", 1)):
        done = subprocess.run([sys.executable, stock_judge.record.HERE / program, *["--help"] * (code == 0)],
                              capture_output=True, text=True, timeout=30)
        assert done.returncode == code and "redis-cli" in done.stdout + done.stderr


def test_the_measurements_start_too():
    """bench.py loads run.py before stock.py, and tests/qemu has a record.py of its own."""
    done = subprocess.run([sys.executable, stock_judge.record.HERE / "bench.py", "--check", "--run", "bench-paired"],
                          cwd=stock_judge.record.HERE.parent.parent, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr


def archive(path, *members):
    with tarfile.open(path, "w:xz") as tar:
        for name, text in members:
            member = tarfile.TarInfo(name)
            member.size, member.mode = len(text), 0o755
            tar.addfile(member, io.BytesIO(text))


def test_each_archive_gets_a_folder_of_its_own(tmp_path):
    (tmp_path / "rounds").mkdir()
    (tmp_path / "rounds/1-ours").mkdir()
    archive(tmp_path / "rounds/2-ours.tar.xz", ("2-ours/cases.json", b"[]"))
    (tmp_path / "rounds/orders.jsonl").touch()
    found = stock_judge.unpacked(tmp_path / "rounds", tmp_path / "into")
    assert found == {"1-ours": tmp_path / "rounds/1-ours", "2-ours": tmp_path / "into/2-ours/2-ours"}
    assert (found["2-ours"] / "cases.json").read_text() == "[]"


@pytest.mark.parametrize("member", ["recheck", "1-ours/cases.json", "2-ours/../recheck", "../recheck", "/recheck", "./2-ours/a", "2-ours-/a"])
def test_an_archive_with_anything_else_in_it_is_not_unpacked(tmp_path, member):
    """The checker once lay in the folder that all of them went to, and one with a member `recheck` took its place."""
    (tmp_path / "rounds").mkdir()
    archive(tmp_path / "rounds/2-ours.tar.xz", ("2-ours/cases.json", b"[]"), (member, b"#!/bin/sh"))
    (tmp_path / "into").mkdir()
    with pytest.raises(ValueError, match="2-ours.tar.xz holds .* which is not of the run 2-ours"):
        stock_judge.unpacked(tmp_path / "rounds", tmp_path / "into")
    assert not [*(tmp_path / "into").iterdir()]


OURS, PLAIN = "vx 0.1.19+ayw.0123456789ab, built from 0123456789abcdef.", "vx 0.1.19, built from fedcba9876543210."


@pytest.fixture
def series(tmp_path, monkeypatch):
    """A series of runs whose verdicts are set here. Only the counting is asked about."""
    root = tmp_path / "stock"
    root.mkdir()
    monkeypatch.setattr(stock_judge, "report", lambda run, case: json.loads(
        (stock_judge.places(run, case)[0] / "says.json").read_text()))
    monkeypatch.setattr(stock_judge.record, "ask", lambda path, checker: ("said", checker))

    def run(name, waited=None, commit="c" * 40, packed=False, order=True, ordered=True):
        ours, seed = name.endswith("ours"), int(name.split("-")[0])
        crash = dict(verdict="PASS" if waited else "FAIL", reasons=["sessions_went_on" if waited else "psql_ended"],
                     waited_ms=dict(zip(SESSIONS, waited)) if waited else None)
        if order:
            with (root / "orders.jsonl").open("a") as f:
                f.write(json.dumps(dict(run=name, round=1, case="panic", seed=seed, event_id=name, rig="qemu",
                                        virtax=OURS if ours else PLAIN, build="b", commit=commit,
                                        qemu_pid=71, caller_pid=72)) + "\n")
        plan = [dict(case=case, round=1, seed=seed, takeover=ours) for case in ("panic", "live")]
        for trial in plan:
            clients, seen = stock_judge.places(root / name, trial["case"])
            said, steps = crash, [dict(step="open", data={}), dict(step="dispatch", data=dict(event_id=name))][:1 + ordered]
            if trial["case"] == "live":
                said, steps = dict(verdict="PASS", reasons=["no_crash"], waited_ms=None), steps[:1]
            for file, text in ((clients / "says.json", said), (clients / "verdict.json", said),
                               (seen / "meta.json", dict(provenance=dict(date_utc="2026-12-24T08:10:00+00:00"))),
                               (clients / "trial.json", dict(trial, run=name, key_scan="checked"))):
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(json.dumps(text) + "\n")
            (seen / "events.jsonl").write_text("".join(json.dumps(step) + "\n" for step in steps))
        (root / name / "cases.json").write_text(json.dumps(plan))
        if packed:
            with tarfile.open(root / f"{name}.tar.xz", "w:xz") as tar:
                tar.add(root / name, name)
            shutil.rmtree(root / name)
        return root / name
    run.root = root
    run.again = lambda checker="said": stock_judge.again(root, checker, tmp_path / "into")
    return run


def facts(text):
    return {fact["id"]: fact for fact in (json.loads(line[5:]) for line in text.splitlines() if line.startswith("FACT "))}


def test_a_series_is_counted(series):
    series("1-ours", waited=(1900, 2000, 2100))
    series("1-plain")
    series("2-plain", packed=True)
    series("2-ours", waited=(2500, 1000, 900), packed=True)
    text = series.again()
    found = facts(text)
    assert {name: (fact["value"], fact["n"]) for name, fact in found.items()} == {
        "stock-went-on-ours": (2, 2), "stock-went-on-plain": (0, 2),
        "stock-wait-psql": (2500, 2), "stock-wait-redis_cli": (2000, 2), "stock-wait-curl": (2100, 2)}
    assert {fact["commit"] for fact in found.values()} == {"c" * 40}
    assert "given in this order: 1-ours, 1-plain, 2-plain, 2-ours" in text


def test_a_round_of_virtax_alone_that_went_on_counts_and_gives_no_wait_of_ours(series):
    series("1-plain", waited=(900, 900, 900))
    counted = facts(series.again())
    assert list(counted) == ["stock-went-on-plain"]
    assert (counted["stock-went-on-plain"]["value"], counted["stock-went-on-plain"]["n"]) == (1, 1)
    series("1-ours", waited=(300, 200, 100))
    counted = facts(series.again())
    assert [(counted[f"stock-wait-{client}"]["value"], counted[f"stock-wait-{client}"]["n"])
            for client in ("psql", "redis_cli", "curl")] == [(300, 1), (200, 1), (100, 1)]


def test_an_order_without_its_round_counts_as_a_failure(series):
    """Also when nothing at all is left of the run, and when its folder has no order."""
    series("1-ours", waited=(1900, 2000, 2100))
    series("2-ours", waited=(1900, 2000, 2100))
    shutil.rmtree(series.root / "2-ours")
    text = series.again()
    assert (facts(text)["stock-went-on-ours"]["value"], facts(text)["stock-went-on-ours"]["n"]) == (1, 2)
    assert "its_files_are_not_here" in text


def without(series, name, pid=None, **other):
    """What `next.sh play` puts into the list of the orders, and into the folder of the run: that the kernel ended this program."""
    line = dict(run=name, no_result="NOT A RESULT", why="lack of memory", began="2026-12-24T08:09:00+00:00",
                ended="2026-12-24T08:12:00+00:00") | other
    with (series.root / "orders.jsonl").open("a") as f:
        f.write(json.dumps(line) + "\n")
    if pid:
        (series.root / name / "kernel.txt").write_text(
            f"2026-12-24T08:11:00+00:00 kernel: oom-kill:constraint=CONSTRAINT_NONE,task=qemu-system-x86,pid={pid},uid=0\n")


@pytest.mark.parametrize("pid", [71, 72])
@pytest.mark.parametrize("name, waited, ours", [("2-ours", None, 2), ("2-ours", (1900, 2000, 2100), 2), ("2-plain", None, 1)])
def test_a_round_that_lost_its_memory_is_never_a_point_for_us(series, name, waited, ours, pid):
    """One of ours counts as a machine that did not go on, also when its sessions did. One of virtax alone is in no number."""
    series("1-ours", waited=(1900, 2000, 2100))
    series("1-plain")
    (stock_judge.places(series(name, **dict(waited=waited) if waited else {}), "panic")[0] / "verdict.json").unlink()
    without(series, name, pid)
    without(series, "3-ours", no_result="NOT STARTED")
    text = series.again()
    assert [facts(text)[f"stock-went-on-{kind}"]["n"] for kind in ("ours", "plain")] == [ours, 1]
    assert facts(text)["stock-went-on-ours"]["value"] == facts(text)["stock-wait-psql"]["n"] == 1
    assert f"\n{name} panic" in text and "no_result:lack_of_memory" in text
    assert re.search("(?m)^3-ours .* not_started:lack_of_memory$", text) and "1-ours, 1-plain, " + name in text


@pytest.mark.parametrize("other", [dict(pid=None), dict(pid=73), dict(no_result="NOT STARTED"), dict(ended="2026-12-24T08:09:30+00:00")])
def test_a_round_does_not_leave_the_number_without_the_words_of_the_kernel(series, other):
    series("1-ours", waited=(1900, 2000, 2100))
    series("2-ours")
    without(series, "2-ours", **dict(pid=71) | other)
    with pytest.raises(ValueError, match="does not fit this crash"):
        series.again()


def test_a_round_before_the_order_is_shown_and_not_counted(series):
    series("1-ours", waited=(1900, 2000, 2100))
    series("2-ours", order=False, ordered=False)
    text = series.again()
    assert facts(text)["stock-went-on-ours"]["n"] == 1
    assert [line.split()[:4] for line in text.splitlines() if line.startswith("2-ours")] == [
        ["2-ours", "panic", "FAIL", "-"], ["2-ours", "live", "PASS", "-"]]


def test_a_crash_without_an_order_is_an_error(series):
    series("1-ours", waited=(1900, 2000, 2100))
    series("2-ours", waited=(1900, 2000, 2100), order=False)
    with pytest.raises(ValueError, match="does not have the order to crash of 2-ours"):
        series.again()


@pytest.mark.parametrize("packed", [False, True])
def test_a_run_that_is_copied_under_another_name(series, packed):
    """One crash is one crash. The copy is named, whether its files still say the old name or a new one."""
    first = series("1-ours", waited=(1900, 2000, 2100))
    second = series("2-ours", waited=(1900, 2000, 2100))
    shutil.rmtree(second)
    shutil.copytree(first, second)
    if packed:
        archive(series.root / "2-ours.tar.xz", *[(f"2-ours/{path.relative_to(second).as_posix()}", path.read_bytes())
                                                 for path in sorted(second.rglob("*")) if path.is_file()])
        shutil.rmtree(second)
    with pytest.raises(ValueError, match="one crash is kept twice, as 1-ours and as 2-ours"):
        series.again()


def test_an_order_that_is_listed_twice(series):
    series("1-ours", waited=(1900, 2000, 2100))
    orders = series.root / "orders.jsonl"
    orders.write_text(orders.read_text() * 2)
    with pytest.raises(ValueError, match="one order is there twice"):
        series.again()


@pytest.mark.parametrize("changed", [dict(run="2-ours"), dict(seed=9), dict(round=2), dict(case="live"), dict(rig="metal")])
def test_an_order_of_another_run_or_trial(series, changed):
    """The name of the crash alone could be put into the files of any other run."""
    series("1-ours", waited=(1900, 2000, 2100))
    orders = series.root / "orders.jsonl"
    orders.write_text(json.dumps(json.loads(orders.read_text()) | changed) + "\n")
    with pytest.raises(ValueError, match="the crash of 1-ours as one of another run or another trial"):
        series.again()


def test_the_files_of_another_run(series):
    clients = stock_judge.places(series("1-ours", waited=(1900, 2000, 2100)), "panic")[0]
    trial = json.loads((clients / "trial.json").read_text())
    for changed in dict(run="7-ours"), dict(seed=9):
        (clients / "trial.json").write_text(json.dumps(trial | changed) + "\n")
        with pytest.raises(ValueError, match="1-ours: trial.json is of another run or another trial"):
            series.again()


LIE = 'FACT {"id": "stock-went-on-ours", "value": 9}'


@pytest.mark.parametrize("name", [f"1-ours{end}{LIE}" for end in ("\n", "\r", "\v", "\f", "\x1c", "\x85", "\u2028")]
                         + ["1-ours\n", " 1-ours", "x-ours", "../1-ours", "", 7, None])
@pytest.mark.parametrize("lost", [False, True])
def test_no_name_in_the_list_of_the_orders_becomes_a_line(series, name, lost):
    """An order without its files has no folder whose name could be looked at."""
    series("1-ours", waited=(1900, 2000, 2100))
    if lost:
        without(series, name, no_result="NOT STARTED")
    else:
        series("2-ours")
        shutil.rmtree(series.root / "2-ours")
        first, second = (series.root / "orders.jsonl").read_text().splitlines()
        (series.root / "orders.jsonl").write_text(first + "\n" + json.dumps(json.loads(second) | dict(run=name)) + "\n")
    with pytest.raises(ValueError, match="is no name of a run"):
        series.again()


def test_a_run_whose_program_was_killed_counts(series):
    """Its order is there, and no verdict of its own. The last line of a file can be half of one."""
    run = series("1-ours")
    clients, seen = stock_judge.places(run, "panic")
    (clients / "verdict.json").unlink()
    with (seen / "events.jsonl").open("a") as f:
        f.write('{"step":"pan')
    found = facts(series.again())["stock-went-on-ours"]
    assert (found["value"], found["n"]) == (0, 1)


@pytest.mark.parametrize("case", ["../../../elsewhere", "/etc", "panic\nFACT {}", "restart", "live", 7, None])
def test_no_name_out_of_a_run_becomes_a_path(series, monkeypatch, case):
    run = series("1-ours", waited=(1900, 2000, 2100))
    monkeypatch.setattr(stock_judge, "report", lambda *_: pytest.fail("it was read"))
    plan = json.loads((run / "cases.json").read_text())
    (run / "cases.json").write_text(json.dumps([dict(plan[0], case=case), plan[1]]))
    with pytest.raises(ValueError, match="1-ours: its plan is not one of stock.py"):
        series.again()


@pytest.mark.parametrize("name", ["ours", "1-Ours", "x-ours", "1-ours-2", "1-ours\nFACT", "again.txt.tar.xz", "recheck"])
@pytest.mark.parametrize("folder", [False, True])
def test_only_the_runs_of_a_series_are_there(series, name, folder):
    series("1-ours", waited=(1900, 2000, 2100))
    (series.root / name).mkdir() if folder else archive(series.root / f"{name}.tar.xz")
    with pytest.raises(ValueError, match="is no run of this series"):
        series.again()
    assert not (series.root.parent / "into").exists()


def test_two_trees_are_never_one_number(series):
    series("1-ours", waited=(1900, 2000, 2100))
    series("2-ours", waited=(1900, 2000, 2100), commit="d" * 40)
    with pytest.raises(ValueError, match="two trees"):
        series.again()


def test_a_run_has_the_kind_of_its_name(series):
    series("1-ours", waited=(1900, 2000, 2100))
    orders = series.root / "orders.jsonl"
    orders.write_text(orders.read_text().replace(OURS, PLAIN))
    with pytest.raises(ValueError, match="1-ours is not of the kind"):
        series.again()


def test_a_changed_verdict_and_two_judges_that_differ_are_errors(series):
    series("1-ours", waited=(1900, 2000, 2100))
    with pytest.raises(ValueError, match="two judges of the witness do not agree about 1-ours"):
        series.again(checker="something else")
    (series.root / "1-ours/1-panic-clients/verdict.json").write_text('{"verdict":"PASS"}\n')
    with pytest.raises(ValueError, match="1-ours: the judge of today says"):
        series.again()


def test_the_checker_is_never_beside_what_was_unpacked(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(stock_judge.record, "build", lambda path: path)
    monkeypatch.setattr(stock_judge, "again", lambda root, checker, into: seen.update(checker=checker, into=into) or "said")
    stock_judge.main(tmp_path, False)
    assert seen["into"] not in seen["checker"].parents and seen["checker"].parent not in [seen["into"], *seen["into"].parents]


@pytest.mark.parametrize("broken", [None, "stop", "start", "ready"])
def test_postgres_is_stopped_and_started_in_the_usual_way(tmp_path, monkeypatch, broken):
    """After its log was kept, because virtax has only what was written since the start."""
    done = []

    class Server:
        def vx(self, *words):
            done.append(words)
            if broken == words[1]:
                raise RuntimeError("vx machine " + broken)

        def again(self, ask, command):
            return f"log {len(done)}\n"
        desk = None

    class Stock:
        machines, redis = dict(postgres="m-1", redis="m-2"), ["localhost", "1"]

        def command(self, tool):
            return ["echo"]

        def ready(self):
            if broken == "ready":
                raise TimeoutError("database startup")

    monkeypatch.setattr(stock.Client, "__init__", lambda *_: None)
    clients = stock.Clients(None, Stock(), stock.Book(tmp_path / "clients.jsonl"), "panic")
    clients.start_again(Server(), tmp_path)
    stock.logs(Server(), Stock(), tmp_path)  # As at the end of each round. It changes none that is there.
    words = [("machine", what, "m-1", "--wait") for what in ("stop", "start")][:1 if broken == "stop" else 2]
    assert done == words
    assert {path.name: path.read_text() for path in tmp_path.glob("*.log")} == {
        "postgres.log": "log 0\n", "redis.log": "log 0\n", "postgres-again.log": f"log {len(words)}\n"}
    said = [(line["client"], line["what"], "said" in line) for line in book(tmp_path)]
    assert said == dict(stop=[("vx", "stop", False)], start=[("vx", "stop", True), ("vx", "start", False)],
                        ready=[("vx", "stop", True), ("vx", "start", False)]).get(broken, [
                            ("vx", "stop", True), ("vx", "start", True), ("a later psql", "writes", True),
                            ("a later psql", "bench", True)])


@pytest.fixture
def played_server(tmp_path, monkeypatch):
    """stock.py from its first line to its last, without a server. What goes wrong in it is set by the test."""
    wrong, begun = {}, []

    def step(name):
        if name in wrong:
            raise wrong[name]

    @contextmanager
    def nothing(*_, **__):
        yield [None]

    @contextmanager
    def session(run):
        yield None
        step("session")

    class Server:
        def __init__(self, *_):
            pass

        def call(self, *_, **__):
            step("call")
            return "0"

        def scan(self, path, offset):
            path.mkdir(exist_ok=True)
            step("scan")

        def create(self, owner):
            pass

        def again(self, *_, **__):
            raise RuntimeError("this server answers nothing")
        desk = vx = None
        keys = nothing

    class Clients:
        def __init__(self, stack, db, book, case):
            begun.append(case)

        def before(self):
            step("before")

        def after(self):
            step("after")

    def book(path):
        path.write_text('{"client":"psql","what":"begin"}\n')

    monkeypatch.chdir(tmp_path)
    for name, fake in dict(Rig=Server, locked_server=nothing, session=session, Clients=Clients, Book=book,
                           logs=lambda *_: step("logs"), Databases=lambda *_: None, run_trial=lambda *_: None,
                           key_scan=lambda keys, run: step("key_scan") or wrong.get("found", "checked")).items():
        monkeypatch.setattr(stock, name, fake)
    monkeypatch.setattr(sys, "argv", ["stock.py", "--run", "1-plain", "--server", "1"])

    def main(**happens):
        wrong.update(happens)
        try:
            return stock.main(), begun
        finally:
            main.rows = [json.loads(line) for line in (tmp_path / "results/1-plain/rounds.jsonl").read_text().splitlines()]
    return main


@pytest.mark.parametrize("step", [None, "call", "before", "after", "logs", "scan", "session"])
@pytest.mark.parametrize("error", [RuntimeError("it broke"), KeyboardInterrupt()], ids=["error", "stopped"])
def test_a_key_in_a_file_ends_the_series(played_server, capsys, step, error):
    """Whatever else went wrong, before or after. The next case is not begun, and the program ends in a way of its own."""
    code, begun = played_server(found="FOUND", **{step: error} if step else {})
    assert code == stock.KEY == 3 and len(begun) == (step != "call")
    row, = played_server.rows
    assert row["key_scan"] == "FOUND" and row["reasons"] == ["holds_a_key"]
    assert "results/1-plain holds a key of its server. Keep this folder private." in capsys.readouterr().out


@pytest.mark.parametrize("step", ["before", "after", "logs", "scan"])
def test_a_round_that_broke_off_was_searched_too(played_server, step):
    with pytest.raises(RuntimeError, match="it broke"):
        played_server(**{step: RuntimeError("it broke")})
    row, = played_server.rows
    assert row["key_scan"] == "checked" and row["verdict"] == "INCOMPLETE"


def test_a_search_that_breaks_off_is_no_search(played_server):
    code, begun = played_server(key_scan=subprocess.TimeoutExpired("keys.sh", 120))
    assert code == 1 and len(begun) == 2 and {row["key_scan"] for row in played_server.rows} == {"unchecked"}


def test_a_round_that_breaks_off_is_written_down(tmp_path, monkeypatch):
    class Server:
        def call(self, *_, **__):
            return "0"

        def scan(self, path, offset):
            path.mkdir(exist_ok=True)

        def again(self, ask, *args):
            return ask(*args)

        def desk(self, command):
            assert command.endswith(" 2>&1")
            if "m-2" in command:
                raise RuntimeError("ssh failed (1)")
            return "LOG:  checkpoint starting: time\n"

    class Clients:
        def __init__(self, stack, db, book, case):
            book.write(client="psql", what="begin", asked="BEGIN;", said=["BEGIN"], sent_ns=1, t_ns=2)

        def before(self):
            raise TimeoutError("the database does not come")

    class Database:
        machines = dict(postgres="m-1", redis="m-2")

    monkeypatch.setattr(stock, "Clients", Clients)
    monkeypatch.setattr(stock, "key_scan", lambda keys, out: "checked")
    out = tmp_path / "1-panic-clients"
    with pytest.raises(TimeoutError):
        stock.exercise(Server(), None, Database(), tmp_path, TRIAL, [], [])
    said, = [json.loads(line) for line in (tmp_path / "rounds.jsonl").read_text().splitlines()]
    assert said["verdict"] == "INCOMPLETE" and said["case"] == "panic"
    assert (out / "postgres.log").read_text() == "LOG:  checkpoint starting: time\n"
    assert (out / "redis.log").read_text() == "virtax gave no log: RuntimeError\n"
    assert "postgres=# BEGIN;" in (out / "psql.txt").read_text()


def test_kept_rounds_that_nobody_asked_about(tmp_path):
    """As for the crashes of run.py. Here it is this judge that counts them, and tests/facts.py names it."""
    (tmp_path / "results/stock/1-ours").mkdir(parents=True)
    said = subprocess.run([sys.executable, stock_judge.record.HERE.parent / "facts.py", "check"], cwd=tmp_path,
                          capture_output=True, text=True)
    assert said.returncode == 1 and "no again.txt: python3 tests/rounds/stock_judge.py results/stock" in said.stderr


MIB = 1 << 20
FITS = dict(keeps=True, size=4096 * MIB, pages=3072 * MIB, free=2400 * MIB, machines=[512 * MIB] * 3)
SMALL = dict(FITS, size=3073 * MIB, pages=3071 * MIB)
ALONE = dict(keeps=False, error="Inappropriate ioctl for device", machines=[512 * MIB] * 3)


@pytest.mark.parametrize("read,word", [
    (FITS, None), (SMALL, "region_too_small"), (dict(FITS, machines=[512 * MIB] * 4), "region_too_small"),
    (ALONE, "region_unread"), (dict(keeps=False, error="TimeoutExpired"), "region_unread"), (None, "region_unread"),
    (dict(FITS, machines=[]), "region_unread"), (dict(FITS, pages="many"), "region_unread")])
def test_all_machines_fit_the_region_twice(judged, read, word):
    """The bytes of its pages count and not its size, in which the module's own tables are. Nothing read is no reason to
    leave a crash out: it counts, and the table says it."""
    assert judged(played())["verdict"] == "PASS"
    if read:
        (stock_judge.places(judged.path, "panic")[0] / "region.json").write_text(json.dumps(read) + "\n")
    assert stock_judge.region(judged.path, TRIAL) == word
    assert stock_judge.region(judged.path, dict(TRIAL, case="live")) is None
    assert stock_judge.region(judged.path, dict(TRIAL, takeover=False)) is None
    said = stock_judge.report(judged.path, "panic")
    assert (said["verdict"], said["reasons"]) == (
        ("INCOMPLETE", ["region_too_small"]) if word == "region_too_small" else ("PASS", ["sessions_went_on"]))
    assert stock_judge.expected(TRIAL, said) == (word != "region_too_small")


def test_the_region_takes_no_pass_from_virtax_alone(judged, monkeypatch):
    """Its sessions went on, and its files speak of a region that is too small."""
    monkeypatch.setattr(stock_judge, "observed", lambda path, trial: True)
    judged(played())
    clients = stock_judge.places(judged.path, "panic")[0]
    (clients / "region.json").write_text(json.dumps(SMALL) + "\n")
    (clients / "trial.json").write_text(json.dumps(dict(TRIAL, takeover=False, run="1-plain", key_scan="checked")) + "\n")
    assert stock_judge.report(judged.path, "panic")["verdict"] == "PASS"


def test_virtax_alone_counts_whatever_its_files_say_of_a_region(series):
    held(series, "1-plain", dict(SMALL), waited=(1900, 2000, 2100))
    text = series.again()
    assert (facts(text)["stock-went-on-plain"]["value"], facts(text)["stock-went-on-plain"]["n"]) == (1, 1)
    assert ["1-plain", "panic", "PASS", "yes", "1900", "2000", "2100", "sessions_went_on"] in lines(text)


class Real(stock.Rig):
    """A server on which the two machines are made. `said` is what virtax says of a port, if not what it was told."""

    def __init__(self, kind, listener=None, address="198.51.100.9", said=None):
        super().__init__(7, kind=kind)
        self.listener, self.address, self.said, self.made = listener, address, said, []

    def call(self, action, *args, timeout=120):
        return f"listener_address={self.listener}\n" if action == "show" else ""

    def make(self, owner, kind, *args, command=()):
        self.made.append((kind, *args))
        let = [args[i + 1] for i, word in enumerate(args) if word == "--from"]
        return dict(id=kind + "_1", address=self.address, port=20001, **{"from": let if self.said is None else self.said})


def opened(rig):
    stock.service(rig, SimpleNamespace(run="r"), "postgres", 5432)
    port, = [args for kind, *args in rig.made if kind == "port"]
    return port[port.index("--to") + 2:]


@pytest.mark.parametrize("kind,listener,address,let", [
    ("metal", "192.0.2.7", "8.8.8.8", ["--from", "192.0.2.7/32"]), ("metal", "2001:db8::7", "8.8.8.8", ["--from", "2001:db8::7/128"]),
    ("qemu", None, "192.168.77.101", [])])
def test_only_the_caller_reaches_a_database_without_a_password(kind, listener, address, let):
    assert opened(Real(kind, listener, address)) == let


@pytest.mark.parametrize("kind,listener,address,said", [
    ("metal", "192.0.2.7", "8.8.8.8", []), ("metal", "192.0.2.7", "8.8.8.8", ["0.0.0.0/0"]),
    ("metal", "192.0.2.7", "8.8.8.8", ["192.0.2.7/32", "0.0.0.0/0"]), ("qemu", None, "8.8.8.8", None)])
def test_a_database_that_is_open_to_the_world_ends_the_run(kind, listener, address, said):
    with pytest.raises(ValueError, match="open to others"):
        opened(Real(kind, listener, address, said))


@pytest.mark.parametrize("listener", ["", "0.0.0.0", "listener.example"])
def test_no_database_is_made_without_the_callers_address(listener):
    rig = Real("metal", listener)
    with pytest.raises(ValueError):
        opened(rig)
    assert not rig.made


def test_the_region_is_asked_on_the_server():
    """keep_status is request 17 of the module, and the memory is what virtax says of all machines there."""
    asked = []

    class Server:
        def again(self, ask, *args, **kind):
            return ask(*args, **kind)

        def desk(self, command, timeout):
            asked.append(command)
            return json.dumps(dict(keeps=True, size=9, pages=8, free=5))

        def vx(self, *args, timeout):
            assert args == ("machine", "list", "--json")
            return json.dumps(dict(machines=[dict(shape=dict(memory=n)) for n in (1, 2, 3)]))
    assert stock.region(Server()) == dict(keeps=True, size=9, pages=8, free=5, machines=[1, 2, 3])
    compile(stock.REGION, "region", "exec")
    assert asked == ["python3 -I -c " + shlex.quote(stock.REGION)]
    abi = (stock_judge.record.HERE.parents[1] / "virtax/worker/kernel/zig/Keep.zig").read_text()
    assert re.search(r"\.size = .*\.free = .*\.layers = .*\.regions = .*\.pages = .*\.armed = .*\.found = ", abi)
    Server.vx = lambda *_, **__: "{}"
    assert stock.region(Server()) == dict(keeps=False, error="KeyError")


@pytest.mark.parametrize("read,ends,ordered", [(FITS, 1, 1), (SMALL, 5, 0), (ALONE, 1, 1)])
def test_no_crash_is_ordered_when_the_machines_do_not_fit(played_server, monkeypatch, capsys, read, ends, ordered):
    """It ends in a way of its own, and what the round has so far is searched for keys and kept."""
    orders = []
    monkeypatch.setattr(stock, "region", lambda rig: read)
    monkeypatch.setattr(stock.Clients, "start_again", lambda *_: None, raising=False)
    monkeypatch.setattr(stock, "run_trial", lambda rig, bound, trial, out: orders.append(trial["case"]))
    monkeypatch.setattr(stock, "schedule", lambda *_: [dict(TRIAL, case="panic"), dict(TRIAL, case="live")])
    code, begun = played_server()
    assert (code, orders.count("panic")) == (ends, ordered) and begun == ["panic", "live"][:1 + ordered]
    row = played_server.rows[0]
    assert (row["key_scan"], row["verdict"]) == ("checked", "INCOMPLETE")
    assert (row["reasons"] == ["region_too_small"]) == ("no crash was ordered" in capsys.readouterr().out) == (not ordered)


def held(series, name, read, **kind):
    """A round of a series with this reading. What the judge says of it is what it says of a real one."""
    folder = series(name, **kind)
    clients = stock_judge.places(folder, "panic")[0]
    (clients / "region.json").write_text(json.dumps(read) + "\n")
    if read is SMALL:
        for file in "says.json", "verdict.json":
            (clients / file).write_text(json.dumps(dict(verdict="INCOMPLETE", reasons=["region_too_small"], waited_ms=None)) + "\n")


def lines(text):
    return [line.split() for line in text.splitlines() if " panic " in line]


@pytest.mark.parametrize("plain", ["there", "gone"])
def test_a_round_that_was_refused_takes_its_pair_along(series, plain):
    """Ours had no crash. That virtax alone had lost its sessions in this pair is then no point for us."""
    went = dict(waited=(1900, 2000, 2100))
    held(series, "1-ours", FITS, **went)
    held(series, "1-plain", ALONE)
    held(series, "2-plain", ALONE)
    held(series, "2-ours", SMALL, order=False, ordered=False)
    if plain == "gone":
        shutil.rmtree(series.root / "2-plain")
    text = series.again()
    assert [facts(text)[f"stock-went-on-{kind}"][n] for kind in ("ours", "plain") for n in ("value", "n")] == [1, 1, 0, 1]
    assert ["2-ours", "panic", "INCOMPLETE", "-", "-", "-", "-", "region_too_small"] in lines(text)
    left, = [line.split() for line in text.splitlines() if "pair_left_out" in line]
    assert (left[0], left[-1]) == ("2-plain", "pair_left_out:region_too_small")
    assert "1-ours, 1-plain, 2-plain\n" in text


def test_a_crash_that_was_ordered_counts_whatever_the_region_had(series):
    """Also when its sessions went on, and its pair stays. So no result can be taken out after it is known."""
    held(series, "1-ours", FITS, waited=(1900, 2000, 2100))
    held(series, "1-plain", ALONE)
    held(series, "2-ours", SMALL, waited=(1900, 2000, 2100))
    held(series, "2-plain", ALONE)
    text = series.again()
    assert [facts(text)[f"stock-went-on-{kind}"][n] for kind in ("ours", "plain") for n in ("value", "n")] == [1, 2, 0, 2]
    assert ["2-ours", "panic", "INCOMPLETE", "no", "-", "-", "-", "region_too_small"] in lines(text)
    assert "pair_left_out" not in text


@pytest.mark.parametrize("name,order", [("2-ours", True), ("2-plain", False)])
def test_a_round_of_ours_never_leaves_the_number_with_its_pair(series, name, order):
    """Neither when its own files say that it had no order, but the list has one, nor for what a round of virtax alone says,
    also when that one says it had a second Linux."""
    held(series, "1-ours", FITS, waited=(1900, 2000, 2100))
    held(series, "2-ours", SMALL if order else FITS, ordered=not order)
    held(series, "2-plain", ALONE if order else SMALL, order=order, ordered=order)
    if not order:
        plan = series.root / "2-plain/cases.json"
        plan.write_text(plan.read_text().replace('"takeover": false', '"takeover": true'))
        for file in (series.root / "2-plain").glob("*/trial.json"):
            file.write_text(file.read_text().replace('"takeover": false', '"takeover": true'))
    text = series.again()
    assert (facts(text)["stock-went-on-ours"]["value"], facts(text)["stock-went-on-ours"]["n"]) == (1, 2)
    assert "pair_left_out" not in text


def test_a_region_that_could_not_be_read_is_shown(series):
    held(series, "1-ours", dict(keeps=False, error="TimeoutExpired"), waited=(1900, 2000, 2100))
    held(series, "1-plain", ALONE)
    series("2-ours")
    text = series.again()
    assert facts(text)["stock-went-on-ours"]["n"] == 2
    assert [(line[0], line[3], line[-1]) for line in lines(text)] == [
        ("1-ours", "yes", "region_unread"), ("1-plain", "no", "psql_ended"), ("2-ours", "no", "region_unread")]
