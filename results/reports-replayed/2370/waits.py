"""waits.py: on a server of the cluster. Calls `vx machine start --wait` through a control node that leads, and through one that does not."""
import json, os, random, subprocess, sys, time
def vx(*w, api=None, limit=60):
    env = dict(os.environ, **({"VIRTAX_API": api} if api else {}))
    try: d = subprocess.run(["vx", *w[:2], "--json", *w[2:]], capture_output=True, text=True, timeout=limit, env=env)
    except subprocess.TimeoutExpired: return None, ""
    return d.returncode, d.stdout or d.stderr
leader, others = sys.argv[1], sys.argv[2].split(","); quick = sys.argv[3:4] != []; many = sys.argv[3:] == ["many"]  # pause and resume in place of stop and start
disk = json.loads(vx("disk", "copy", open("/root/python.disk").read().strip())[1])["id"]; vx("disk", "wait", disk, limit=120)
net = json.loads(vx("network", "create", "--name", "waits")[1])["id"]
code, said = vx("machine", "create", disk, "--cpus", "1", "--memory", "256M", "--net", f"eth0={net}", "--", "sh", "-c", "trap 'exit 0' TERM INT; while :; do sleep 1 & wait; done"); m = json.loads(said)["id"]
def phase(): return json.loads(vx("machine", "get", m)[1])["phase"]
def until(want):
    for _ in range(300):
        if phase() == want: return
        time.sleep(0.1)
    raise SystemExit(f"never {want}")
until("running"); order = ["other"] * (1200 if many else 240 if quick else 60) + ["leader"] * (300 if many else 60 if quick else 30); LIMIT = 5 if quick else 15; random.Random(2370).shuffle(order); took = {"other": [], "leader": []}; stuck = {"other": 0, "leader": 0}
for i, who in enumerate(order, 1):
    vx("machine", "pause" if quick else "stop", m); until("paused" if quick else "stopped"); time.sleep(0.1 if quick else 0.5); api = leader if who == "leader" else others[i % len(others)]
    begin = time.monotonic(); code, said = vx("machine", "resume" if quick else "start", m, "--wait", api=api, limit=LIMIT); t = time.monotonic() - begin
    if code is None: stuck[who] += 1; print(f"call {i} at {who} {api}: did not come back in {LIMIT} s; the machine is {phase()}", flush=True)
    elif code: print(f"call {i} at {who} {api}: {code} {said[-200:]}", flush=True)
    else: took[who].append(t)
    until("running")
for who in took: print(f"{who}: {stuck[who]} of {order.count(who)} did not come back; the others took {min(took[who]):.3f} to {max(took[who]):.3f} s")
for who in took: slow = sorted(t for t in took[who] if t > 2 * sorted(took[who])[len(took[who]) // 2] and t > 1); print(f"{who}: {len(slow)} came back late: {' '.join(f'{t:.2f}' for t in slow[:40])} s")
