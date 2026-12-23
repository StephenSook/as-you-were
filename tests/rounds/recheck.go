// Reconstruct the stream directly from the outside messages. The recorded
// verdict is never an input to the decision.
package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"strconv"
	"strings"
)

type row = map[string]any

const missing = "INCOMPLETE"
const fail = "FAIL"

// What a request gets that is on its way when the server dies.
const recovery = 120000 // ms

func require(ok bool) {
	if !ok {
		panic(missing)
	}
}
func verify(ok bool) {
	if !ok {
		panic(fail)
	}
}
func hash(b []byte) string { return fmt.Sprintf("%x", sha256.Sum256(b)) }
func digest(x any) []byte {
	s := x.(string)
	b, err := hex.DecodeString(s)
	verify(err == nil && len(b) == 32 && hex.EncodeToString(b) == s)
	return b
}
func number(x any) int64 { n, err := x.(json.Number).Int64(); require(err == nil); return n }
func load(path string) []byte {
	st, err := os.Lstat(path)
	require(err == nil && st.Mode().IsRegular())
	b, err := os.ReadFile(path)
	require(err == nil)
	return b
}
func manifest(dir string) {
	entries, err := os.ReadDir(dir)
	require(err == nil)
	var sums strings.Builder
	for _, entry := range entries {
		name := entry.Name()
		if name != "SHA256SUMS" {
			fmt.Fprintf(&sums, "%s  %s\n", hash(load(filepath.Join(dir, name))), name)
		}
	}
	require(sums.String() == string(load(filepath.Join(dir, "SHA256SUMS"))))
}

// Decode each key once. Two values for the same field are ambiguous.
func value(d *json.Decoder) any {
	tok, err := d.Token()
	require(err == nil)
	switch tok {
	case json.Delim('{'):
		obj := row{}
		for d.More() {
			key, err := d.Token()
			require(err == nil)
			k := key.(string)
			_, exists := obj[k]
			require(!exists)
			obj[k] = value(d)
		}
		_, err = d.Token()
		require(err == nil)
		return obj
	case json.Delim('['):
		a := []any{}
		for d.More() {
			a = append(a, value(d))
		}
		_, err = d.Token()
		require(err == nil)
		return a
	}
	return tok
}
func read(dir, name string) []row {
	b := load(filepath.Join(dir, name))
	require(len(b) > 0 && b[len(b)-1] == '\n')
	var out []row
	for _, line := range bytes.Split(b[:len(b)-1], []byte("\n")) {
		require(json.Valid(line))
		dec := json.NewDecoder(bytes.NewReader(line))
		dec.UseNumber()
		out = append(out, value(dec).(row))
	}
	return out
}
func one(dir, name string) row { rows := read(dir, name); require(len(rows) == 1); return rows[0] }
func identity(a, b row) {
	for _, k := range []string{"boot", "pid", "start_ticks", "disk", "ram_hash", "build", "shell_hash"} {
		require(a[k] != nil && b[k] != nil)
		verify(a[k] == b[k])
	}
}
func probe(p row, chain string, prev row) {
	cpus, timers := p["cpus"].(row), p["timers"].(row)
	require(len(cpus) == 2 && len(timers) == 2)
	for _, cpu := range []string{"0", "1"} {
		var last int64
		if prev != nil {
			last = number(prev["cpus"].(row)[cpu])
		}
		verify(number(cpus[cpu]) > last)
		timer := timers[cpu].([]any)
		require(len(timer) == 2)
		start, fired := number(timer[0]), number(timer[1])
		verify(fired-start >= 10000000 && (prev == nil || start > number(prev["timers"].(row)[cpu].([]any)[1])))
	}
	require(p["console"] != nil && p["readback"] != nil && p["kernel"] != nil)
	verify(p["console"] == "witness-"+chain && p["readback"] == hash(bytes.Repeat(digest(chain), 128)))
	verify(regexp.MustCompile("^6\\.18\\.66[\\w.+-]*$").MatchString(p["kernel"].(string)))
}

func crash(data []byte, marker string) {
	lines := strings.Split(strings.TrimSuffix(string(data), "\n"), "\n")
	require(lines[0] == marker)
	prefix := `^(?:<[0-9]+>)?(?:\[\s*[0-9.]+\]\s*)?`
	if regexp.MustCompile(prefix + `Kernel panic - not syncing: sysrq triggered crash$`).MatchString(marker) {
		require(len(lines) == 1)
		return
	}
	require(len(lines) == 3 && regexp.MustCompile(prefix+`(?:Oops\b|BUG:)`).MatchString(marker))
	require(regexp.MustCompile(prefix + `Linux version \S+`).MatchString(lines[1]))
	require(regexp.MustCompile(prefix + `Kernel command line: (?:.* )?elfcorehdr=(?:(?:0x)?[0-9a-fA-F]+[KMG]?@)?(?:0x)?0*[1-9a-fA-F][0-9a-fA-F]*[KMG]?(?: |$)`).MatchString(lines[2]))
}

func replay(dir string) string {
	manifest(dir)
	files, err := filepath.Glob(filepath.Join(dir, "console-*.log"))
	require(err == nil)
	fault := regexp.MustCompile(`segfault at .* error (44|46)\b|exitcode=0x0000008b\b`)
	for _, file := range files {
		if fault.Match(load(file)) {
			return "INVALID"
		}
	}
	meta := one(dir, "server.json")
	if meta["provenance"] != nil {
		require(bytes.HasPrefix(load(filepath.Join(dir, "console-scan.log")), []byte("checked ")))
	}
	events := read(dir, "witness.jsonl")
	messages, answers := read(dir, "caller.jsonl"), read(dir, "guest.jsonl")
	steps := map[string]row{}
	times := map[string]int64{}
	confirmed := map[string]bool{}
	last := int64(-1)
	for i, e := range events {
		step, data := e["step"].(string), e["data"].(row)
		if step == "confirmed" {
			id := data["txid"].(string)
			verify(!confirmed[id])
			confirmed[id] = true
			continue
		}
		if step == "read_back" {
			found := map[string]bool{}
			for _, id := range data["txids"].([]any) {
				s := id.(string)
				verify(!found[s])
				found[s] = true
			}
			for id := range confirmed {
				verify(found[id])
			}
			continue
		}
		verify(steps[step] == nil && step != "reconnect" && step != "guest_error")
		t := number(e["t_ms"])
		verify(t >= last)
		last = t
		require(number(e["line"]) == int64(i+1) && e["text"] == step && e["kind"] == "witness" && e["file"] == "events.jsonl")
		steps[step] = data
		times[step] = t
	}
	initial := steps["open"]
	require(number(initial["cpus"]) == 2 && number(initial["streams"]) == 2)
	require(regexp.MustCompile("^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$").MatchString(initial["boot"].(string)))
	for _, k := range []string{"disk", "ram_hash", "build", "shell_hash"} {
		digest(initial[k])
	}
	require(number(initial["pid"]) > 0 && number(initial["start_ticks"]) > 0)
	chain := initial["session"].(string)
	seen := map[string]bool{}
	probes := []any{}
	var previous row
	var tick, received int64
	for i, a := range answers {
		m := messages[i]
		n := int64(i + 1)
		identity(initial, a)
		verify(number(a["count"]) >= n && number(m["count"]) >= n)
		require(number(a["count"]) == n && number(m["count"]) == n)
		verify(number(m["t_ms"]) >= received && number(a["t_ms"]) >= number(m["t_ms"]) && number(a["clock"]) > tick)
		received = number(a["t_ms"])
		tick = number(a["clock"])
		nonce := m["nonce"].(string)
		verify(m["session"] == initial["session"] && !seen[nonce] && m["op"] == a["op"])
		seen[nonce] = true
		sender := "caller"
		if m["op"] == "pulse" {
			sender = "guest"
			verify(i > 0 && hash(digest(messages[i-1]["nonce"])) == nonce)
		}
		verify(m["sender"] == sender)
		chain = hash(append(binary.BigEndian.AppendUint64(digest(chain), uint64(n)), digest(nonce)...))
		require(m["expected_proof"] != nil && a["proof"] != nil && a["reverse"] != nil && a["proof_ok"] != nil)
		digest(a["proof"])
		verify(a["chain"] == chain && a["reverse"] == chain && m["expected_proof"] == a["proof"] && a["proof_ok"] == true && a["proof"] != strings.Repeat("0", 64))
		if i == 0 || a["op"] == "challenge" {
			p := a["devices"].(row)
			probe(p, chain, previous)
			previous = p
			probes = append(probes, p["console"])
		}
	}
	trial := meta["trial"].(row)
	boundary := steps["boundary"]
	require(meta["post_notifiers"] == false && number(meta["schema"]) == 3 && number(meta["qemu_pid"]) > 0 && number(meta["start_ns"]) > 0)
	require(meta["virtax"] == "vx 0.1.18, built from 0f4ed9dccf6d9d2bd8edb43688d1fee419f07a7d.")
	require(meta["event_id"] != nil && boundary["event_id"] == meta["event_id"] && boundary["seed"] == trial["seed"] && boundary["case"] == meta["case"] && trial["case"] == meta["case"])
	require(reflect.DeepEqual(onePlan(dir), trial))
	verify(number(meta["start_ticks"]) == number(meta["end_ticks"]))
	if meta["case"] == "panic" {
		p, k := steps["panic"], steps["kernel_changed"]
		server := strconv.FormatInt(number(meta["server"]), 10)
		log := "console-" + server + ".log"
		require(p["console"] == log)
		crash(load(filepath.Join(dir, log)), p["line"].(string))
		require(number(p["hits"]) == 1 && number(p["console_from"]) >= number(steps["dispatch"]["offset"]))
		for _, s := range []string{"dispatch", "panic", "kernel_changed"} {
			require(steps[s]["event_id"] == meta["event_id"] && steps[s]["server"] == meta["server"])
		}
		require(k["before"] == meta["server_boot_before"] && k["after"] == meta["server_boot_after"] && k["before"] != k["after"])
		if stream := steps["stream"]; stream["result"] == "missing_reply" && len(messages) == len(answers)+1 {
			since := times["stream"] - number(messages[len(answers)]["t_ms"])
			if since >= recovery && stream["waited_ms"] != nil && number(stream["waited_ms"]) >= recovery {
				return fail // The server came back and the guest never answered.
			}
		}
	} else {
		verify(meta["server_boot_before"] == meta["server_boot_after"])
	}
	if inspect := steps["inspection"]; inspect != nil {
		identity(initial, inspect)
	}
	if steps["stream"]["result"] == "original_connection_lost" {
		return fail
	}
	// A plain server has no evidence of an in-place recovery.
	require(meta["case"] == "live" && len(confirmed) == 0 && len(events) == 4 && len(probes) == 2)
	require(initial["first"] == meta["first"] && trial["first"] == meta["first"])
	ops := []string{"work", "work", "challenge", "finish"}
	if initial["first"] == "guest" {
		ops = []string{"work", "arm", "pulse", "challenge", "finish"}
	} else {
		require(initial["first"] == "caller")
	}
	require(len(answers) == len(ops) && len(messages) == len(ops))
	for i, op := range ops {
		verify(messages[i]["op"] == op)
	}
	verify(times["open"] <= number(messages[0]["t_ms"]) && number(answers[1]["t_ms"]) <= times["boundary"] && times["boundary"] <= number(messages[2]["t_ms"]) && received <= times["stream"])
	if initial["first"] == "guest" {
		require(number(answers[2]["clock"])-number(answers[1]["clock"]) > (number(messages[2]["t_ms"])+1-number(messages[1]["t_ms"]))*1000000)
	}
	require(number(events[1]["count"]) == 2 && number(steps["stream"]["count"]) == int64(len(answers)) && steps["stream"]["result"] == "continuous")
	verify(reflect.DeepEqual(meta["before"], meta["after"]) && meta["before"].(row)["phase"] == "running" && meta["disk_survived"] == true)
	close := steps["close"]
	identity(initial, close)
	verify(close["chain"] == chain && number(close["last_count"]) == int64(len(answers)) && number(close["first_count"]) == 3 && reflect.DeepEqual(close["console"], probes))
	require(close["reason"] == "continuous" && reflect.DeepEqual(close, one(dir, "close.json")))
	return "PASS"
}

func onePlan(dir string) row {
	b := load(filepath.Join(dir, "cases.json"))
	require(json.Valid(b))
	d := json.NewDecoder(bytes.NewReader(b))
	d.UseNumber()
	a := value(d).([]any)
	require(len(a) == 1)
	return a[0].(row)
}
func main() {
	if len(os.Args) != 2 {
		os.Exit(2)
	}
	defer func() {
		if r := recover(); r != nil {
			if r == fail {
				fmt.Println(fail)
			} else {
				fmt.Println(missing)
			}
		}
	}()
	fmt.Println(replay(os.Args[1]))
}
