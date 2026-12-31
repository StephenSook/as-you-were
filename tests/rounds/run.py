"""Run the plain controls against one server that was made for it: a virtual one here, or a real one."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import threading
import time
import traceback

if __package__:
    from .bars import planted
    from .faults import BARRIERS, SUITES, boot, catalog, excerpt, in_a_row, new_seeds, refused_change, schedule
    from . import judge as judges
    from .judge import SAID, SCHEMA, Round, read, report, totals
    from .ready import looks_of
    from .virtax import ROUND, Rig, Told, recovery, session, startup
    from .witness import BOOT, RECOVERY, SILENT, Missing, progress, save
else:
    from bars import planted
    from faults import BARRIERS, SUITES, boot, catalog, excerpt, in_a_row, new_seeds, refused_change, schedule
    import judge as judges
    from judge import SAID, SCHEMA, Round, read, report, totals
    from ready import looks_of
    from virtax import ROUND, Rig, Told, recovery, session, startup
    from witness import BOOT, RECOVERY, SILENT, Missing, progress, save


SEARCH = Path(__file__).resolve().parents[1] / "ci/keys.sh"
# What ends the server's Linux: a crash, or an order to go over to another one.
CRASHES = {"panic": "random_panic", "change": "ordered_change"}


def target(rig):
    """The private folder of this server on this computer, and what shows that it is the same server all
    the time."""
    return virtual(rig) if rig.kind == "qemu" else real(rig)


def private(folder):
    st = folder.stat()
    if (not folder.is_absolute() or folder.resolve() != folder
            or st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) != 0o700):
        raise ValueError("private server state")


def real(rig):
    """The driver says where the server is and by which key it is known, and the same of the other server
    that hears its console. An address or a key goes into no file: a hash with a random number in it, that
    is thrown away, shows only whether they are still the same."""
    info = dict(line.split("=", 1) for line in rig.call("show", timeout=30).splitlines())
    folder = Path(info["folder"])
    private(folder)
    names = "address", "host_key", "listener_address", "listener_key"
    address, key, other, other_key = (info[k].strip() for k in names)
    if not all((address, key, other, other_key)) or address == other or key == other_key:
        raise ValueError("a real server is heard by another one")
    if not BOOT.fullmatch(info["listener_boot"]):
        raise ValueError("listener boot ID")

    def known(*parts):
        return sha256("\n".join((rig.salt, *parts)).encode()).hexdigest()
    return folder, dict(server_id=known(address, key), listener_id=known(other, other_key),
                        listener_boot=info["listener_boot"])


def virtual(rig):
    net = os.environ.get("AYW_NET", "")
    state = Path(os.environ.get("AYW_STATE", ""))
    if (not state.is_absolute() or state.resolve() != state or not net.isdecimal()
            or not 1 <= int(net) <= 255 or not 1 <= int(rig.number) <= 99):
        raise ValueError("AYW_STATE, AYW_NET or server")
    if os.path.samefile("/proc/self/ns/net", "/proc/1/ns/net"):
        raise ValueError("run inside the dedicated network namespace")
    name = f"ayw{net}-{rig.number}"
    folder = state / name
    master = Path("/sys/class/net") / name / "master"
    if folder.resolve() != folder or master.resolve(strict=True).name != "ayw" + net:
        raise ValueError("server tap or state")
    private(state)
    private(folder)
    info = dict(line.split("=", 1) for line in rig.call("show", timeout=5).splitlines())
    pid = int(info["pid"])
    proc = Path("/proc") / str(pid)
    args = (proc / "cmdline").read_bytes().decode().split("\0")
    if (info["folder"] != str(folder) or info["bridge"] != "ayw" + net or
            (proc / "exe").resolve().name != "qemu-system-x86_64" or
            args[args.index("-name") + 1] != name or
            args[args.index("-pidfile") + 1] != str(folder / "qemu.pid")):
        raise ValueError("wrong QEMU process")
    return folder, dict(qemu_pid=pid, start_ticks=int((proc / "stat").read_text().rsplit(")", 1)[1].split()[19]))


@contextmanager
def locked_server(rig):
    bound = target(rig)
    fd = os.open(bound[0] / "lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as lock:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.geteuid():
            raise ValueError("server lock")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if target(rig) != bound:
            raise ValueError("server changed")
        yield bound


def sources(folder=Path(__file__).parent):
    """The hash of each program of a round, and of the judges, the plan and what drives a server."""
    names = [*(p.name for kind in ("*.py", "*.sh") for p in folder.glob(kind)),
             "recheck.go", "bars.json", "cases.json", "plan.sha256",
             *(f"../{part}/{p.name}" for part in ("qemu", "metal") for kind in ("*.py", "*.sh")
               for p in (folder.parent / part).glob(kind))]
    return {name: sha256((folder / name).read_bytes()).hexdigest() for name in sorted(names)}


def origin(root=Path(__file__).resolve().parents[2]):
    """The commit of these scripts, and whether they are what it has. What a round writes is no part of that. Without git
    the commit is only what was said, and None stands for: not known."""
    def git(*words):
        # git refuses the folder of somebody else, because settings in it can name programs. Ours run out of this one
        # already, so it is let into this one alone, and looks for no other above it.
        return subprocess.run(["git", "-c", f"safe.directory={root}", "-c", "core.fsmonitor=false", "--no-optional-locks",
                               "-C", root, *words], capture_output=True, text=True, timeout=30,
                              env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(root.parent)))
    here = git("rev-parse", "--show-toplevel", "HEAD")
    top, commit = (*here.stdout.split("\n"), "", "")[:2]
    clean = None
    if here.returncode or Path(top) != root:
        commit = os.getenv("AYW_COMMIT", "")
    else:
        changes = git("status", "--porcelain", "--untracked-files=all", "--", ".", ":!results")
        clean = not changes.stdout if not changes.returncode else None
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("commit")
    return commit, clean


def provenance(rig):
    kernel, cpu, arguments = rig.call("ssh", "uname -r; grep -m1 '^model name' /proc/cpuinfo; "
                                      "cat /proc/cmdline", timeout=10).splitlines()
    shadow = "nousershstk" not in arguments.split()
    if shadow and rig.kind == "qemu":
        # Without it a server inside a server dies now and then by itself, see docs/ASSUMPTIONS.md.
        raise ValueError("the server runs with shadow stacks")
    digest = rig.desk("sha256sum /root/cluster/SHA256SUMS", timeout=10).split()[0]
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("release manifest")
    commit, clean = origin()
    build = rig.build if "+ayw." in rig.version else None
    return dict(commit=commit, clean=clean, build=build, source_sha256=sources(),
                driver=sha256(Path(rig.script).read_bytes()).hexdigest(), release_sha256=digest, **rig.programs(),
                date_utc=datetime.now(timezone.utc).isoformat(), kernel=kernel,
                cpu=cpu.split(":", 1)[1].strip(), guest_image=rig.image, nousershstk=not shadow)


def same_server(before, after):
    """What showed which server it was, at the beginning and at the end of a round."""
    if "qemu_pid" in before:
        return dict(before, end_ticks=after["start_ticks"])
    return {f"{k}_{when}": now[k] for when, now in (("before", before), ("after", after)) for k in now}


def run_trial(rig, bound, trial, out, by_hand=()):
    """`by_hand`: what a person or a script did to help a comeback, one line each. With any the round
    is shown and does not count."""
    case = trial["case"]
    prior = boot(rig)
    build = rig.again(provenance, rig)
    before = rig.again(rig.state)
    ident = secrets.token_hex(16)
    if target(rig) != bound:
        raise ValueError("server changed")
    w = rig.witness(out, trial["first"])
    stopped = None
    try:
        if rig.new_worker and case == "panic":
            w.mark("worker_restarted", rig.restart_worker())
        # Keep the boundary in the caller's clock domain.
        delay = trial["delay_ms"] / 1000
        time.sleep(delay)
        w.mark("boundary", dict(case=case, event_id=ident, seed=trial["seed"]))
        diagnostic = None
        if case == "restart":
            diagnostic = rig.restart()
        elif case in CRASHES:
            if target(rig) != bound:
                raise ValueError("server changed before dispatch")
            order = dict(run=out.parent.name, round=trial["round"], case=case, seed=trial["seed"], event_id=ident,
                         rig=rig.kind, virtax=rig.version, build=build["build"], commit=build["commit"],
                         at=datetime.now(timezone.utc).isoformat(), caller_pid=os.getpid(),
                         **{k: bound[1][k] for k in ("qemu_pid",) if k in bound[1]})
            if case == "change":
                order["to"] = rig.change_to
            diagnostic = BARRIERS[CRASHES[case]](rig, w, prior, ident, order) or rig.inspection
        elif case in ("stopped", "cut"):
            stopped = rig.stop_guest() if case == "stopped" else w.cut()
            w.mark("silenced", dict(what="guest" if stopped else "connection", event_id=ident,
                   server=int(rig.number)))
            diagnostic = rig.inspection
        elif case != "live":
            raise ValueError("unsupported case")
        elif rig.change_to:
            save(out / "refused.json", refused_change(rig, bound[0], prior), "x")
        result = w.check(diagnostic=diagnostic, recovery=case in CRASHES)
        diagnostic = next((e["data"] for e in w.steps if e["step"] == "inspection"), None)
        now = rig.again(target, rig)
        after = rig.again(rig.state, after=True)
        steps = {e["step"]: e["data"] for e in w.steps}
        if "panic" in steps:
            excerpt(rig, w, steps["dispatch"]["offset"])  # Did it crash once more since?
        save(out / "meta.json", dict(case=case, first=w.first, trial=trial, schema=SCHEMA,
             event_id=ident, provenance=build, virtax=rig.version, before=before, after=after,
             server_boot_before=prior, server_boot_after=boot(rig), post_notifiers=False,
             server=int(rig.number), start_ns=w.start,
             rig=rig.kind, **same_server(bound[1], now[1]),
             stage="second_linux" if rig.again(rig.second) else "full_server", by_hand=list(by_hand),
             disk_survived=(diagnostic or result).get("disk") == w.before["disk"]), "x")
        if now != bound:
            raise ValueError("server changed")
        return result["reason"], steps["stream"]["result"]
    finally:
        w.close()
        if stopped:
            rig.go_on(stopped)


def observed(path, trial):
    """Did the event of this trial reach the guest? Another question than what became of it."""
    try:
        return coverage(path, trial)
    except (KeyError, TypeError, IndexError, ValueError, AttributeError, OSError, Missing):
        return False


def coverage(path, trial):
    r = Round(path)
    judges.files(r)
    judges.events(r)
    meta, steps = r.meta, r.steps
    found = report(path)
    verdict, reason = found["verdict"], found["reasons"][0]
    if (meta["trial"] != trial or r.events[-1]["step"] != "close" or r.events[-1]["data"] != r.result
            or meta["by_hand"] != [] or meta["before"]["phase"] != "running"):
        return False
    # Up to the event everything has to be well, and what was said on the old connection is true.
    # What a new connection found says what became of the guest. That is not asked here.
    r.looked = []
    for check in (judges.server, judges.same_guest, judges.numbers, judges.replies,
                  judges.proofs, judges.word, judges.order):
        check(r)
    progress(r.probes[0][1], r.chains[0], written=r.chains[:1], cpus=steps["open"]["cpus"],
             starts=steps["open"]["starts"])
    if trial["case"] not in CRASHES:
        if (verdict, reason) != (trial["expected"], trial["reason"]) or "panic" in steps:
            return False
        # An orderly restart keeps the disk. So a loss after a crash comes from the crash and not from
        # the way in which it is measured.
        if set(planted(trial["case"], trial["takeover"]).get("none_of", [])) & set(found["reasons"]):
            return False
    else:
        if verdict not in ("PASS", "FAIL"):
            return False
        judges.crash(r)
        judges.requests(r)
    return reason != "guest_restarted" or started_anew(r, trial["case"], found["reasons"])


def started_anew(r, case, reasons):
    """The guest that answers now is another start of the same machine, with the same disk."""
    first, new, meta = r.open, r.steps["inspection"], r.meta
    # Probe the new start too, but never credit it as progress of the old one.
    progress(new["devices"], new["challenge"], cpus=first["cpus"])
    if (new["printed"] is not True or new["word_ok"] is not False or not BOOT.fullmatch(new["boot"])
            or any(new[k] == first[k] for k in ("boot", "ram_hash", "shell_hash"))
            or meta["before"] != meta["after"]):
        return False
    # An orderly restart keeps the disk's marker and is counted there. A crash of the server can take
    # both back, see docs/LIMITS.md, but then the numbers that came later are gone too.
    kept = first["disk"] == new["disk"] and meta["disk_survived"] is True
    if (not kept and (case == "restart" or "disk_lost_writes" not in reasons)
            or case == "restart" and new["starts"] != first["starts"] + 1):
        return False
    # The new guest knows nothing of the old connections and has to say so to the caller's Linux. What
    # the caller itself noticed is one of two: the end of a connection, or only its silence.
    bar = planted(case, False)  # Also where a second Linux of ours should have kept the guest.
    if not set(bar.get("one_of", reasons)) & set(reasons):
        return False
    stream, stopped = r.steps["stream"]["result"], r.steps.get("traffic_stopped", {})
    if stream == "original_connection_lost":
        return True
    if stream != "missing_reply" or len(r.asked) != len(r.answers) + 1:
        return False
    if case == "restart":
        # The guest was gone before the line that it had been asked for. Nothing of the caller's was on
        # its way then, and an end of the machine says nothing on the old connections.
        return r.asked[-1]["op"] == "pulse"
    return stopped.get("reason") == "new_start" or (
        stopped.get("reason") == "TimeoutError" and (r.silence or 0) >= RECOVERY * 1000)


def counted(rig, bound, trial, out, keys, limit=recovery):
    """One round, and its line for rounds.jsonl. The error that broke it off comes back beside it.
    `limit` ends the whole of it. It works in the main thread only."""
    offset, stream, error = -1, None, None
    try:
        offset = int(rig.call("console", "--size", timeout=5))
        with limit():
            _, stream = run_trial(rig, bound, trial, out)
    except (Exception, KeyboardInterrupt) as e:
        error = e
    scan = secret = "unchecked"
    found = dict.fromkeys(SAID) | dict(verdict="INCOMPLETE", reasons=["not_judged"])
    try:
        scan = rig.scan(out, offset)
        found = report(out)
    except (Exception, KeyboardInterrupt) as e:
        error = error or e
    # Whatever went wrong until here, these files are searched before somebody else can get them.
    try:
        secret = key_scan(keys, out)
    except (Exception, KeyboardInterrupt) as e:
        error = error or e
    verdict, reason = found["verdict"], found["reasons"][0]
    if scan == "INVALID":
        verdict, reason = "INVALID", "server_fault"
    elif error and verdict != "INVALID":
        reason = type(error).__name__
        verdict = "INCOMPLETE" if verdict == "PASS" else verdict
    hit = not error and scan == secret == "checked" and observed(out, trial)
    rows, _ = read(out / "meta.json")
    beside = {k: rows[0].get(k) if rows else None for k in ("stage", "by_hand")}
    beside.update({k: found[k] for k in SAID})
    beside.update({k: found[k] for k in ("worker_restarted_ms",) if k in found})
    return dict(**trial, **beside, verdict=verdict, observed=reason, hits=int(hit), stream=stream,
                console_scan=scan, key_scan=secret), error


def key_scan(keys, out):
    """Is a key of this server in a file of the round? A search that does not find what it has planted by
    itself says nothing."""
    codes = [subprocess.run(["bash", SEARCH, key, out], stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=120).returncode for key in keys]
    return "FOUND" if 1 in codes else "unchecked" if any(codes) or not codes else "checked"


@contextmanager
def noted(path, name):
    """A thread of the caller that ends with an error breaks nothing off. A line says which it was and where, without the
    text of the error, which can hold an address."""
    def note(died):
        where = [f"{Path(at.filename).name}:{at.lineno}" for at in traceback.extract_tb(died.exc_traceback)]
        save(path, {"in": name, "thread": died.thread and died.thread.name, "error": died.exc_type.__name__, "where": where})
        before(died)
    before, threading.excepthook = threading.excepthook, note
    try:
        yield
    finally:
        threading.excepthook = before


def rounds(rig, bound, trials, root, answers=None, look=None):
    """Every trial that reached the guest counts. One that missed it ends the run, and so does one that
    must not be shown to others. In a row of crashes `look` asks the server before each one, and after the last."""
    if any(trial["case"] == "stopped" for trial in trials):
        rig.only_guest()
    with rig.keys(bound[0]) as keys:
        return with_keys(rig, bound, trials, root, [] if answers is None else answers, keys, look)


def with_keys(rig, bound, trials, root, answers, keys, look=None):
    ok = True
    for trial in trials:
        if look and not look(trial["round"]):
            return False, answers
        out = root / f"{trial['round']}-{trial['case']}"
        with noted(root / "threads.jsonl", out.name):
            row, error = counted(rig, bound, trial, out, keys, lambda: recovery(ROUND[rig.kind]))
        verdict, reason, hit = row["verdict"], row["observed"], row["hits"]
        answers.append(verdict)
        save(root / "rounds.jsonl", row)
        if row["key_scan"] == "FOUND":
            print(out.name, "holds a key of its server. Keep this folder private.", flush=True)
        if error:
            raise error
        silent = "" if row["silence_ms"] is None else f"silent for {row['silence_ms']} ms, met a {row['met_by']}"
        print(out.name, verdict, reason, silent, "hits", hit, flush=True)
        ok &= hit == 1 and verdict == trial["expected"] and reason == trial["reason"]
        if not hit or look and not ok:
            return False, answers
        if reason in SILENT:
            with recovery():
                rig.revive()
    if look:
        ok &= look(trials[-1]["round"] + 1)
    return ok, answers


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", required=True)
    p.add_argument("--rig", choices=["qemu", "metal"], required=True)
    p.add_argument("--suite", choices=["A", "B", "D", "N", "O", "S", "all"], required=True)
    p.add_argument("--rounds", required=True, type=int)
    p.add_argument("--from", type=int, default=1, dest="start", metavar="N",
                   help="number of the round to begin with, to go on where another call ended")
    p.add_argument("--seed", type=int, nargs="+",
                   help="one for each round, to play them again. Without it each round gets a new one")
    p.add_argument("--takeover", action="store_true",
                   help="the server holds a second Linux of ours, so a crash has to be survived")
    p.add_argument("--new-worker", action="store_true",
                   help="start virtax's worker again before each crash, while the machine runs and the old connections are open")
    p.add_argument("--to", metavar="VERSION", help="suites O and N: which Linux the server is told to go over to, as uname -r says it")
    p.add_argument("--row", action="store_true",
                   help="only crashes, one after the other, with no start in between and one seed for all. row.py judges them")
    p.add_argument("--server", type=int, default=os.getenv("AYW_SERVER_NUMBER"))
    args = p.parse_args()
    if not re.fullmatch("[a-z][a-z0-9-]{0,39}", args.run) or not 1 <= args.rounds <= 99:
        p.error("run ID or rounds")
    if args.row and not (args.takeover and args.suite == "A" and args.start == 1):
        p.error("a row is of suite A, begins with its first crash and needs --takeover")
    if (args.suite in ("N", "O")) != bool(args.to) or args.to and not args.takeover:
        p.error("the suites N and O need --takeover and --to, and no other suite takes --to")
    seeds = args.seed or new_seeds(1 if args.row else args.rounds)
    if len(seeds) != (1 if args.row else args.rounds) or len(set(seeds)) != len(seeds) or min(args.start, *seeds) < 1:
        p.error("one seed for each round, all different, and rounds from 1 on")
    if args.suite not in SUITES or not args.server:
        print("INCOMPLETE: these controls require --suite A, N, O or S and an explicit server")
        return 2
    root = Path("results") / args.run
    root.mkdir(parents=True)
    if args.row:
        save(root / "row.json", dict(seed=seeds[0], crashes=args.rounds), "x")
        trials = list(in_a_row(catalog(), seeds[0], args.rounds))
    else:
        trials = list(schedule(catalog(), seeds, args.takeover, args.suite, args.start))
    save(root / "cases.json", trials, "x")
    if not origin()[1]:
        print("These scripts are not known to be those of a commit, so no round of them can count.", flush=True)
    rig = Rig(args.server, os.getenv("AYW_SERVER"), args.rig)
    rig.takeover, rig.new_worker, rig.change_to = args.takeover, args.new_worker, args.to
    answers = []
    try:
        with locked_server(rig) as bound, session(args.run) as owner:
            with startup():
                rig.create(owner)
            ok, _ = rounds(rig, bound, trials, root, answers, looks_of(rig, root) if args.row else None)
    except (Exception, KeyboardInterrupt) as e:
        why = dict(why=str(e)) if isinstance(e, Told) else {}
        save(root / "interrupted.json", dict(status="INCOMPLETE", reason=type(e).__name__, **why), "x")
        print("INCOMPLETE", why.get("why", type(e).__name__),
              *["check the session journal"] * (args.rig == "qemu"), flush=True)
        return 2
    finally:
        save(root / "totals.json", totals(answers), "x")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
