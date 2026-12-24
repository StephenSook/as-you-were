import sys
which, root = sys.argv[1], sys.argv[2]
def sub(path, a, b):
    p = f"{root}/virtax/worker/bin/src/{path}"
    s = open(p).read(); assert s.count(a) == 1, (s.count(a), a)
    open(p, "w").write(s.replace(a, b))
if which == "A":
    sub("work/found.rs", "        return match follows {\n", "        return match follows || true {\n")
    sub("work.rs", """        let follows = self.parts.cluster.follows_now();
        Some((self.routes_now()?, follows))""", """        let routes = self.routes_now()?;
        Some((routes, self.parts.cluster.follows_now()))""")
    sub("work.rs", "            slot.is_some_and(|slot| slot.running.is_some() || slot.busy.is_some())\n        };\n        let prefix = &self.shared.parts.paths.taps;", "            slot.is_some_and(|slot| slot.running.is_some() || slot.busy.is_some()) || true\n        };\n        let prefix = &self.shared.parts.paths.taps;")
elif which == "B":
    sub("work/found.rs", "matches!(applied, Ok(()) | Err(Error::NoTap(_)))", "matches!(applied, Ok(()))")
elif which == "C":
    sub("work.rs", "            self.found_running = Some(left);\n", "            drop(left);\n")
elif which == "R":
    sub("work.rs", "            slot.is_some_and(|slot| slot.running.is_some() || slot.busy.is_some())\n        };\n        let prefix = &self.shared.parts.paths.taps;", "            slot.is_some_and(|slot| slot.running.is_some() || slot.busy.is_some()) || true\n        };\n        let prefix = &self.shared.parts.paths.taps;")
elif which == "V":
    sub("work/alter.rs", "                .is_some_and(|now| now.shape == wanted.shape && now.disks == wanted.disks)\n", "                .is_some_and(|now| now.shape == wanted.shape && now.disks == wanted.disks || true)\n")
elif which == "W":
    sub("work/alter.rs", "        cluster.follows_now()\n            && cluster", "        cluster")
elif which == "L":
    sub("work/tests/last/prepared.rs", """                let _not_alone =
                    tracing::Dispatch::new(tracing::subscriber::NoSubscriber::default());
""", "")
elif which == "before":
    p = f"{root}/virtax/worker/bin/src/work/tests/taps.rs"
    s = open(p).read(); a = s.index("/// The view catches up as the worker asks"); b = s.index("/// A machine that is to stop gets its tap")
    open(p, "w").write(s[:a] + s[b:])
else:
    raise SystemExit("which")
