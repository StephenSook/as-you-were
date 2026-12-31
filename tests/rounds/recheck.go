// The second judge. It holds the checks of judge.py once more, under the same names, and was written
// from README.md. It reads a packed run folder. The recorded verdict is never an input. Only the limits
// are the same file for both, bars.json.
package main

import (
	"bytes"
	"cmp"
	"crypto/sha256"
	_ "embed"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"maps"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

type row = map[string]any
type violation string // measured, and not as it has to be
type gap string       // not measured

//go:embed bars.json
var barsFile []byte

var bars = func() (b struct {
	Limits map[string]struct {
		Value int64 `json:"value"`
	} `json:"limits"`
	Releases    map[string]string `json:"releases"`
	GuestKernel string            `json:"guest_kernel"`
	ServerFault string            `json:"server_fault"`
}) {
	if err := json.Unmarshal(barsFile, &b); err != nil || b.GuestKernel == "" || b.ServerFault == "" {
		panic("bars.json cannot be read")
	}
	return
}()

func limit(name string) int64 {
	v := bars.Limits[name].Value
	if v <= 0 {
		panic("bars.json has no " + name)
	}
	return v
}

var (
	recovery = limit("recovery_ms")
	rest     = limit("rest_ms")
	timer    = limit("timer_ms") * 1000000 // ns
	streams  = limit("connections")
	// virtax' releases that count, each with the commit that its vx names. A build of ours names the
	// release it was made from and a commit of ours: it may take over, and it is no control.
	releases    = bars.Releases
	guestKernel = regexp.MustCompile("^(?:" + bars.GuestKernel + ")$")
	// The test server died of the computer under it, not of a planted crash.
	fault = regexp.MustCompile(bars.ServerFault)
)

const block = 4096

// What shows that it is one and the same server all the time. Beneath a virtual one there is a computer
// that hears it. A real one has another server for that.
var rigs = map[string][]string{
	"qemu": {"qemu_pid", "start_ticks", "end_ticks"},
	"metal": {"server_id_before", "server_id_after", "listener_id_before", "listener_id_after",
		"listener_boot_before", "listener_boot_after"},
}

func violate(bad bool, name string) {
	if bad {
		panic(violation(name))
	}
}
func need(ok bool, name string) {
	if !ok {
		panic(gap(name))
	}
}

// attempt runs one check. What it cannot read is a gap without a name.
func attempt(check func()) (found any) {
	defer func() {
		if found = recover(); found != nil {
			switch found.(type) {
			case violation, gap:
			default:
				found = gap("")
			}
		}
	}()
	check()
	return nil
}

// every looks at all rows: a gap in one does not hide a violation in a later one.
func every(n int, check func(int)) {
	var first any
	for i := 0; i < n; i++ {
		found := attempt(func() { check(i) })
		if _, bad := found.(violation); bad {
			panic(found)
		}
		if first == nil {
			first = found
		}
	}
	if first != nil {
		panic(first)
	}
}

// each does the same for the parts of one check.
func each(parts ...func()) { every(len(parts), func(i int) { parts[i]() }) }

func hash(b []byte) string { return fmt.Sprintf("%x", sha256.Sum256(b)) }
func isDigest(x any) bool {
	s, ok := x.(string)
	return ok && regexp.MustCompile("^[0-9a-f]{64}$").MatchString(s)
}
func isBoot(x any) bool {
	s, ok := x.(string)
	return ok && regexp.MustCompile("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$").MatchString(s)
}
func digest(x any) []byte {
	need(isDigest(x), "")
	b, _ := hex.DecodeString(x.(string))
	return b
}
func number(x any) int64 {
	n, err := x.(json.Number).Int64()
	need(err == nil, "")
	return n
}
func positive(x any) bool {
	n, ok := x.(json.Number)
	if !ok {
		return false
	}
	i, err := n.Int64()
	return err == nil && i > 0
}
func load(path string) ([]byte, bool) {
	st, err := os.Lstat(path)
	if err != nil || !st.Mode().IsRegular() {
		return nil, false
	}
	b, err := os.ReadFile(path)
	return b, err == nil
}
func text(path, missing string) string {
	b, ok := load(path)
	need(ok, missing)
	return string(b)
}

// A record is what one number has to look like on the disk.
func record(chain string) []byte { return bytes.Repeat(digest(chain), block/32) }

func manifest(dir string) bool {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return false
	}
	var sums strings.Builder
	for _, entry := range entries {
		if name := entry.Name(); name != "SHA256SUMS" {
			b, ok := load(filepath.Join(dir, name))
			if !ok {
				return false
			}
			fmt.Fprintf(&sums, "%s  %s\n", hash(b), name)
		}
	}
	want, ok := load(filepath.Join(dir, "SHA256SUMS"))
	return ok && sums.String() == string(want)
}

// Decode each key once. Two values for the same field are ambiguous.
func value(d *json.Decoder) any {
	tok, err := d.Token()
	need(err == nil, "")
	switch tok {
	case json.Delim('{'):
		obj := row{}
		for d.More() {
			key, err := d.Token()
			need(err == nil, "")
			k := key.(string)
			_, exists := obj[k]
			need(!exists, "")
			obj[k] = value(d)
		}
		_, err = d.Token()
		need(err == nil, "")
		return obj
	case json.Delim('['):
		a := []any{}
		for d.More() {
			a = append(a, value(d))
		}
		_, err = d.Token()
		need(err == nil, "")
		return a
	}
	return tok
}

// read returns the rows up to the first bad one, and whether the file is whole.
func read(path string) (out []row, whole bool) {
	b, ok := load(path)
	if !ok || len(b) == 0 {
		return nil, false
	}
	whole = b[len(b)-1] == '\n'
	lines := bytes.Split(b, []byte("\n"))
	for _, line := range lines[:len(lines)-1] {
		if attempt(func() {
			need(json.Valid(line), "")
			dec := json.NewDecoder(bytes.NewReader(line))
			dec.UseNumber()
			out = append(out, value(dec).(row))
		}) != nil {
			return out, false
		}
	}
	return out, whole
}

// The forms of a round's files that count, and the one that is written today.
const oldest, form = 5, 6

// The two connections, by who opened them.
var connections = []string{"from_caller", "from_guest"}

type probe struct {
	n       int
	devices row
}

type round struct {
	dir                    string
	lost                   string
	events, asked, answers []row
	tcp                    []row
	meta, result           row
	steps                  map[string]row
	stamps                 map[string]any
	open                   row
	kind                   any
	crash                  bool
	chains                 []string
	files                  []found
	probes                 []probe
	looked                 []row // the second connection, if there was one
}

func newRound(dir string) *round {
	r := &round{dir: dir, meta: row{}, result: row{}, steps: map[string]row{}, stamps: map[string]any{}, open: row{}}
	files := [][]row{}
	for _, f := range [][2]string{{"witness.jsonl", "events"}, {"caller.jsonl", "caller"}, {"guest.jsonl", "guest"},
		{"tcp.jsonl", "tcp"}, {"server.json", "meta"}, {"close.json", "verdict"}} {
		rows, whole := read(filepath.Join(dir, f[0]))
		if !whole && r.lost == "" {
			r.lost = "missing_" + f[1]
		}
		files = append(files, rows)
	}
	r.events, r.asked, r.answers, r.tcp = files[0], files[1], files[2], files[3]
	if len(files[4]) == 1 {
		r.meta = files[4][0]
	}
	if len(files[5]) == 1 {
		r.result = files[5][0]
	}
	for _, e := range r.events {
		step, named := e["step"].(string)
		data, ok := e["data"].(row)
		if _, had := r.steps[step]; named && ok && !had {
			r.steps[step], r.stamps[step] = data, e["t_ms"]
		}
	}
	if o := r.steps["open"]; o != nil {
		r.open = o
	}
	r.kind = r.meta["case"]
	r.crash = r.kind == "panic" || r.kind == "change" || r.steps["panic"] != nil
	// The numbers as they follow from what the caller asked, never from what the guest says.
	attempt(func() {
		chain := hex.EncodeToString(digest(r.open["session"]))
		for i, m := range r.asked {
			chain = advance(chain, i+1, m["nonce"])
			r.chains = append(r.chains, chain)
		}
	})
	r.files = filesWith(r.chains)
	if in := r.steps["inspection"]; in != nil {
		r.looked = []row{in}
	}
	for i, a := range r.answers {
		if d, ok := a["devices"].(row); ok && (i == 0 || a["op"] == "challenge") {
			r.probes = append(r.probes, probe{i + 1, d})
		}
	}
	return r
}

// found is a file of the guest's disk: its length and its hash.
type found struct {
	size int64
	sum  string
}

// filesWith says what the guest's file has to be with none of these numbers in it, with the first one, and so on.
func filesWith(chains []string) []found {
	h := sha256.New()
	made := []found{{0, hex.EncodeToString(h.Sum(nil))}}
	for i, c := range chains {
		h.Write(record(c))
		made = append(made, found{int64(i+1) * block, hex.EncodeToString(h.Sum(nil))})
	}
	return made
}

// foundIn reads what a look at the disk says.
func foundIn(x any) found {
	said, ok := x.([]any)
	need(ok && len(said) == 2, "missing_disk")
	size, whole := said[0].(json.Number)
	sum, named := said[1].(string)
	need(whole && named, "missing_disk")
	return found{number(size), sum}
}

func (r *round) step(name, reason string) row {
	s := r.steps[name]
	need(s != nil, reason)
	return s
}
func (r *round) pairs() int          { return min(len(r.asked), len(r.answers)) }
func (r *round) twice(reason string) { need(len(r.probes) == 2, reason) }
func (r *round) trial() row          { return r.meta["trial"].(row) }

func files(r *round) {
	need(r.lost == "", r.lost)
	need(len(r.meta) > 0 && len(r.result) > 0, "missing_meta")
}

func events(r *round) {
	seen := map[string]bool{}
	last := int64(-1)
	every(len(r.events), func(i int) {
		e := r.events[i]
		step := e["step"].(string)
		violate(seen[step], "step_twice")
		violate(step == "guest_error" || step == "reconnect", step)
		seen[step] = true
		_, ok := e["data"].(row)
		need(ok, "")
		t := number(e["t_ms"])
		violate(t < last, "times_disagree")
		last = t
		_, count := e["count"]
		_, server := e["server"]
		need(count && server && number(e["line"]) == int64(i+1) && e["file"] == "events.jsonl" &&
			e["kind"] == "witness" && e["text"] == step, "")
	})
}

var identity = []string{"boot", "build", "disk", "pid", "ram_hash", "shell_hash", "start_ticks"}

func compare(a, first row) {
	whole := true
	for _, k := range identity {
		x, here := a[k]
		y, there := first[k]
		whole = whole && here && there
		if here && there {
			name := "identity_changed"
			if k == "boot" {
				name = "guest_restarted"
			}
			violate(x != y, name)
		}
	}
	need(whole, "")
}

func sameGuest(r *round) { every(len(r.answers), func(i int) { compare(r.answers[i], r.open) }) }

func processorsOf(d, before row, made int64) {
	cpus, ok := d["cpus"].(row)
	need(ok && len(cpus) > 0, "missing_processors")
	for k, n := range cpus {
		_, err := strconv.ParseUint(k, 10, 32)
		_, whole := n.(json.Number)
		need(err == nil && whole, "missing_processors")
	}
	violate(int64(len(cpus)) != made, "processors_changed")
	for i := int64(0); i < made; i++ {
		violate(cpus[strconv.FormatInt(i, 10)] == nil, "processors_changed")
	}
	for k, n := range cpus {
		last := int64(0)
		if before != nil {
			last = number(before["cpus"].(row)[k])
		}
		violate(number(n) <= last, "processor_stalled")
	}
	timers, ok := d["timers"].(row)
	need(ok && len(timers) == len(cpus), "missing_timers")
	for k := range cpus {
		t, ok := timers[k].([]any)
		need(ok && len(t) == 2, "missing_timers")
		for _, x := range t {
			_, whole := x.(json.Number)
			need(whole, "missing_timers")
		}
	}
	for k := range cpus {
		t := timers[k].([]any)
		start, fired := number(t[0]), number(t[1])
		violate(fired-start < timer, "timer_stalled")
		violate(before != nil && start <= number(before["timers"].(row)[k].([]any)[1]), "timer_stalled")
	}
}

func kernelOf(d row) {
	k, ok := d["kernel"].(string)
	need(ok, "missing_kernel")
	violate(!guestKernel.MatchString(k), "guest_kernel")
}

func diskOf(d row, chain string) (size int64, sum string) {
	kept, ok := d["kept"].([]any)
	fresh, read := d["readback"].(string)
	need(ok && read && len(kept) == 2, "missing_disk")
	n, whole := kept[0].(json.Number)
	sum, named := kept[1].(string)
	need(whole && named, "missing_disk")
	violate(fresh != hash(record(chain)), "disk_readback")
	return number(n), sum
}

// advance gives the chain after one more number.
func advance(chain string, n int, nonce any) string {
	return hash(append(binary.BigEndian.AppendUint64(digest(chain), uint64(n)), digest(nonce)...))
}

// ledger is the hash of what the guest's file of these numbers has to hold.
func ledger(chains []string) string {
	h := sha256.New()
	for _, c := range chains {
		h.Write(record(c))
	}
	return hex.EncodeToString(h.Sum(nil))
}

func startsOf(now, first any) {
	_, a := now.(json.Number)
	_, b := first.(json.Number)
	need(a && b, "missing_starts")
	violate(now != first, "machine_started_again")
}

// A second connection finds the same guest. How well it is there, the device checks see.
// newConnection: right after the crash too a new connection may only find the same guest, or there would be two of them.
func newConnection(r *round) {
	if beside := r.steps["new_connection"]; beside != nil {
		violate(beside["boot"] != r.open["boot"], "guest_restarted")
		violate(beside["word_ok"] != true, "wrong_word")
	}
	if in := r.steps["inspection"]; in != nil {
		compare(in, r.open)
	} else {
		need(r.kind == "live" && !r.crash, "missing_inspection")
	}
}

func numbers(r *round) {
	for _, rows := range [][]row{r.asked, r.answers} {
		last := int64(0)
		every(len(rows), func(i int) {
			n := number(rows[i]["count"])
			violate(n <= last, "out_of_order")
			next := n == last+1
			last = n
			need(next, "")
		})
	}
	d := len(r.asked) - len(r.answers)
	need(d == 0 || d == 1, "")
}

func replies(r *round) {
	heard, tick := int64(-1), int64(-1)
	nonces := map[any]bool{}
	each(func() {
		every(r.pairs(), func(i int) { r.reply(i, &heard, nonces) })
	}, func() {
		every(len(r.answers), func(i int) {
			clock := number(r.answers[i]["clock"])
			violate(clock <= tick, "clock_not_advancing")
			tick = clock
		})
	})
	digest(r.open["session"])
}

func (r *round) reply(i int, heard *int64, nonces map[any]bool) {
	m, a := r.asked[i], r.answers[i]
	fields, whole := 0, true
	for _, k := range append([]string{"proof", "clock", "count", "op", "chain"}, identity...) {
		_, ok := a[k]
		whole = whole && ok
		fields++
	}
	for _, k := range []string{"t_ms", "proof_ok", "word_ok", "reverse", "devices", "found"} {
		if _, ok := a[k]; ok {
			fields++
		}
	}
	if whole {
		violate(len(a) != fields, "guest_fields")
		for _, k := range []string{"pid", "start_ticks", "clock", "count"} {
			violate(!positive(a[k]), "guest_fields")
		}
		for _, k := range []string{"build", "disk", "shell_hash", "ram_hash", "proof", "chain"} {
			violate(!isDigest(a[k]), "guest_fields")
		}
		op, _ := a["op"].(string)
		violate(!isBoot(a["boot"]) || !regexp.MustCompile("^(work|arm|pulse|challenge|finish)$").MatchString(op),
			"guest_fields")
	}
	sent, got := number(m["t_ms"]), number(a["t_ms"])
	violate(sent < *heard || got < sent, "times_disagree")
	*heard = got
	violate(got-sent > recovery, "guest_silent") // As if it had never come, though this caller had the patience.
	sender := "caller"
	if m["op"] == "pulse" {
		sender = "guest"
	}
	need(a["chain"] != nil && m["op"] != nil && a["op"] != nil && m["session"] != nil && m["sender"] != nil, "")
	violate(a["chain"] != r.chains[i] || m["op"] != a["op"] || m["session"] != r.open["session"] ||
		m["sender"] != sender || nonces[m["nonce"]], "chain_or_challenge")
	nonces[m["nonce"]] = true
	need(a["reverse"] != nil, "")
	violate(a["reverse"] != a["chain"], "reverse_sequence")
}

func proofs(r *round) {
	verifier, ok := r.steps["stream"]["verifier"].(string)
	every(len(r.answers), func(i int) {
		a := r.answers[i]
		violate(a["proof_ok"] == false, "chain_or_challenge")
		need(a["proof"] != nil, "")
		violate(a["proof"] == strings.Repeat("0", 64), "chain_or_challenge")
		violate(ok && a["proof"] != hash([]byte(verifier+r.chains[i])), "chain_or_challenge")
		need(r.asked[i]["expected_proof"] != nil, "")
		violate(a["proof"] != r.asked[i]["expected_proof"], "chain_or_challenge")
		need(a["proof_ok"] == true, "")
	})
	need(ok && isDigest(verifier), "missing_verifier")
}

func word(r *round) {
	rows := append(append([]row{r.open}, r.answers...), r.looked...)
	every(len(rows), func(i int) {
		violate(rows[i]["word_ok"] == false, "wrong_word")
		need(rows[i]["word_ok"] == true, "")
	})
}

func stream(r *round) {
	end := r.step("stream", "missing_stream")
	result := end["result"].(string)
	if result == "continuous" {
		return
	}
	violate(!strings.HasPrefix(result, "missing_") && result != "unproven_pulse", result)
	// Is the server there, so that the guest can get the blame? After a crash that is another start
	// of it, without one the same.
	before, after := r.meta["server_boot_before"], r.meta["server_boot_after"]
	if r.crash {
		before, after = r.steps["kernel_changed"]["before"], r.steps["kernel_changed"]["after"]
	}
	if result == "missing_reply" && len(r.asked) == len(r.answers)+1 && isBoot(before) &&
		isBoot(after) && (before != after) == r.crash {
		since := number(r.stamps["stream"]) - number(r.asked[len(r.answers)]["t_ms"])
		if min(number(end["waited_ms"]), since) >= recovery {
			violate(r.steps["inspection"] != nil, "connection_silent")
			panic(violation("guest_silent"))
		}
	}
	panic(gap(result))
}

func processors(r *round) {
	each(func() {
		var before row
		for _, p := range r.probes {
			processorsOf(p.devices, before, number(r.open["cpus"]))
			kernelOf(p.devices)
			before = p.devices
		}
	}, func() {
		every(len(r.looked), func(i int) {
			d := devicesOf(r.looked[i])
			// In the same life of the guest they went on from what they were at its last answer. Another start counts anew.
			var before row
			if r.form() > 5 && len(r.probes) > 0 && r.looked[i]["boot"] == r.open["boot"] {
				before = r.probes[len(r.probes)-1].devices
			}
			processorsOf(d, before, number(r.open["cpus"]))
			kernelOf(d)
		})
	}, func() {
		violate(number(r.open["cpus"]) != number(r.meta["before"].(row)["cpus"]), "processors_changed")
	}, func() { r.twice("missing_processors") })
}

func devicesOf(in row) row {
	d, ok := in["devices"].(row)
	need(ok, "")
	return d
}

func starts(r *round) {
	each(func() {
		every(len(r.probes)+len(r.looked), func(i int) {
			var d row
			if i < len(r.probes) {
				d = r.probes[i].devices
			} else {
				d = devicesOf(r.looked[i-len(r.probes)])
			}
			startsOf(d["starts"], r.open["starts"])
		})
	}, func() {
		if r.form() > 5 { // A new connection says it twice: with the first word, and after the look at the devices.
			every(len(r.looked), func(i int) { startsOf(r.looked[i]["starts"], r.open["starts"]) })
		}
	}, func() {
		before, after := r.meta["before"].(row), r.meta["after"].(row)
		need(before["phase"] == "running", "missing_machine")
		for _, k := range []string{"id", "on", "made", "cpus"} {
			need(before[k] != nil && before[k] != "", "missing_machine")
		}
		need(after["phase"] != nil, "")
		if after["phase"] == "unknown" {
			// Without virtax there is no record to ask. Form 5 took that from a second Linux, where virtax may be missing.
			need(r.meta["stage"] == "second_linux" && r.form() <= 5, "missing_machine")
		} else {
			violate(!reflect.DeepEqual(before, after), "machine_changed")
		}
	}, func() { r.twice("missing_starts") })
}

// placeIn says how many numbers a look at the disk found, by the files that it can be with the first ones of them.
func placeIn(files []found, x any) int64 {
	at := slices.Index(files, foundIn(x))
	need(at >= 0, "")
	return int64(at)
}

// lastLook says how many of the caller's numbers a new connection found on the disk after the event.
// -1: there was no second look, or what is there is not the beginning of them.
func (r *round) lastLook() int64 {
	n := int64(-1)
	attempt(func() {
		chains, last := r.chains, r.asked[len(r.asked)-1]
		if last["op"] == "arm" && len(r.answers) < len(r.asked) {
			// The guest got this one and spoke by itself after it, and no word of that came through.
			nonce := hash(digest(last["nonce"]))
			chains = append(slices.Clone(chains), advance(chains[len(chains)-1], len(chains)+1, nonce))
		}
		n = placeIn(filesWith(chains), devicesOf(r.looked[0])["kept"])
	})
	return n
}

// onDisk says how many of them the disk kept. From form 6 on the guest looks before each number too, and one counts only
// if every look after it found it: a number that was gone and is there in the end was written again.
// -1: as above, or one of those looks says nothing or found something else.
func (r *round) onDisk() int64 {
	there := r.lastLook()
	if there < 0 || r.form() <= 5 {
		return there
	}
	gone := map[int64]bool{}
	look := func(x any, had int) {
		for i := placeIn(r.files[:had+1], x) + 1; i <= int64(had); i++ {
			if i <= there {
				gone[i] = true
			}
		}
	}
	if attempt(func() {
		for i, a := range r.answers {
			look(a["found"], i)
			if d, told := a["devices"]; told {
				look(d.(row)["kept"], i+1)
			}
		}
	}) != nil {
		return -1
	}
	return there - int64(len(gone))
}

// waiting names what waits for the answer to a number: a request of ours, or a line of the guest while
// nothing of ours was under way.
func waiting(m row) string {
	if m["op"] == "pulse" {
		return "guest_line"
	}
	return "request"
}

// nextWait is the longest wait after the order to crash beside the one that met it, and when it began
// after that order. It is told and never judged.
func (r *round) nextWait() (wait, at int64, by string, ok bool) {
	_, _, _, met := r.meeting()
	if met < 0 {
		return
	}
	broken := attempt(func() {
		order := number(r.steps["panic"]["asked_ms"])
		for i := 0; i < r.pairs(); i++ {
			sent, got := number(r.asked[i]["t_ms"]), number(r.answers[i]["t_ms"])
			if i != met && got > order && (!ok || got-sent > wait) {
				wait, at, by, ok = got-sent, sent-order, waiting(r.asked[i]), true
			}
		}
	})
	return wait, at, by, ok && broken == nil
}

// newcomer is how long after the order to crash a new connection had its answer. It is told and never judged, and it says
// nothing when the old Linux could still have given that answer.
func (r *round) newcomer() (after *int64) {
	attempt(func() {
		n, p := r.steps["new_connection"], r.steps["panic"]
		began, answered := number(n["began_ms"]), number(n["answered_ms"])
		if began >= number(p["seen_ms"])+rest && answered >= began {
			took := answered - number(p["asked_ms"])
			after = &took
		}
	})
	return after
}

// meeting says how long the request waited that met the crash, how long the caller heard nothing
// around it, what it was, and its place among the requests. -1: nothing shows that one met it. A pause of
// the caller could hide the stop of the machine, so there is none from the order to crash on, until the
// next Linux was there or until a long wait has lasted past the old one's last line.
func (r *round) meeting() (waited, silence int64, by string, at int) {
	at = -1
	if !r.crash {
		return
	}
	met := false
	hidden := attempt(func() {
		p := r.steps["panic"]
		order, line := number(p["asked_ms"]), number(p["seen_ms"])
		for i := 1; i < len(r.asked); i++ {
			sent, last := number(r.asked[i]["t_ms"]), number(r.answers[i-1]["t_ms"])
			var got int64
			if i < len(r.answers) {
				got = number(r.answers[i]["t_ms"])
			} else if end := r.stamps["traffic_stopped"]; end != nil {
				got = number(end)
			} else {
				got = number(r.stamps["stream"])
			}
			if got <= order {
				continue
			}
			paused := sent-last > rest
			need(met || !paused, "")
			if back := r.stamps["kernel_changed"]; back != nil && sent >= number(back) {
				break
			}
			if wait := got - sent; !paused && (wait > waited || wait == waited && got-last > silence) {
				waited, silence, by, at = wait, got-last, waiting(r.asked[i]), i
			}
			met = met || got > line && got-sent > rest
		}
	})
	if hidden != nil || waited <= rest {
		at = -1
	}
	return waited, silence, by, at
}

func disk(r *round) {
	each(func() {
		every(len(r.probes), func(i int) {
			p := r.probes[i]
			size, sum := diskOf(p.devices, r.chains[p.n-1])
			violate(size != int64(p.n)*block || sum != ledger(r.chains[:p.n]), "disk_lost_writes")
		})
	}, func() {
		if r.form() > 5 {
			every(len(r.answers), func(i int) {
				want := r.files[i]
				violate(foundIn(r.answers[i]["found"]) != want, "disk_lost_writes")
			})
		}
	}, func() {
		every(len(r.looked), func(i int) {
			diskOf(devicesOf(r.looked[i]), r.looked[i]["challenge"].(string))
			// A number may have been on its way: it is there or not. What is there has to be whole.
			violate(r.lastLook() < int64(len(r.answers)), "disk_lost_writes")
		})
	}, func() { r.twice("missing_disk") })
}

func said(d row, chain string) string {
	line, ok := d["console"].(string)
	need(ok, "missing_console")
	violate(line != "witness-"+chain, "console_stalled")
	return line
}

func console(r *round) {
	each(func() {
		every(len(r.probes), func(i int) { said(r.probes[i].devices, r.chains[r.probes[i].n-1]) })
	}, func() {
		every(len(r.looked), func(i int) {
			in := r.looked[i]
			said(devicesOf(in), in["challenge"].(string))
			violate(in["printed"] == false, "console_stalled")
			need(in["printed"] == true, "missing_console")
		})
	}, func() {
		want := ""
		for _, p := range r.probes {
			line, _ := p.devices["console"].(string)
			want += line + "\n"
		}
		need(text(filepath.Join(r.dir, "guest-console.log"), "missing_console") == want, "missing_console")
	}, func() { r.twice("missing_console") })
}

func carried(r *round) {
	if !r.crash {
		return
	}
	for _, m := range r.asked[:r.pairs()] {
		if m["op"] == "challenge" && number(m["t_ms"]) >= number(r.stamps["kernel_changed"]) {
			return
		}
	}
	panic(gap("no_reply_after_crash"))
}

func spoke(r *round) {
	var over int64
	if r.crash {
		over = number(r.stamps["kernel_changed"])
	} else {
		over = number(r.asked[2]["t_ms"])
	}
	fresh := false
	for i := 1; i < r.pairs(); i++ {
		if r.asked[i]["op"] == "pulse" {
			violate(r.asked[i]["nonce"] != hash(digest(r.asked[i-1]["nonce"])), "wrong_pulse")
			// Longer after the arm than we took from sending that to the end of the event. 1 for rounding.
			passed := number(r.answers[i]["clock"]) - number(r.answers[i-1]["clock"])
			fresh = fresh || passed > (over+1-number(r.asked[i-1]["t_ms"]))*1000000
		}
	}
	need(fresh, "unproven_pulse")
}

// kindOf gives the kind of the server, if the record has what belongs to it and nothing of the other.
func kindOf(m row) string {
	kind, _ := m["rig"].(string)
	if rigs[kind] == nil {
		return ""
	}
	for name, keys := range rigs {
		for _, k := range keys {
			x, has := m[k]
			right := positive(x)
			if name == "metal" {
				right = isDigest(x)
				if strings.Contains(k, "_boot_") {
					right = isBoot(x)
				}
			}
			if has != (name == kind) || has && !right {
				return ""
			}
		}
	}
	return kind
}

// form says which one these files are of. 0: they do not say it.
func (r *round) form() (n int64) {
	attempt(func() { n = number(r.meta["schema"]) })
	return n
}

func server(r *round) {
	m := r.meta
	kind := kindOf(m)
	id, _ := m["event_id"].(string)
	virtax, ok := m["virtax"].(string)
	need(ok && kind != "" && m["post_notifiers"] == false && isBoot(m["server_boot_before"]) && isBoot(m["server_boot_after"]) &&
		regexp.MustCompile("^[0-9a-f]{32}$").MatchString(id), "missing_server")
	for _, k := range []string{"server", "start_ns"} {
		need(positive(m[k]), "missing_server")
	}
	schema, ok := m["schema"].(json.Number)
	whole := ok && schema.String() == strconv.FormatInt(number(schema), 10)
	need(whole && oldest <= number(schema) && number(schema) <= form && number(m["server"]) <= 99, "missing_server")
	violate(m["start_ticks"] != m["end_ticks"] || m["server_id_before"] != m["server_id_after"], "server_replaced")
	violate(!r.crash && m["server_boot_before"] != m["server_boot_after"], "server_restarted")
	if kind == "metal" {
		id, boot := m["listener_id_before"], m["listener_boot_before"]
		need(id == m["listener_id_after"] && id != m["server_id_before"] && boot == m["listener_boot_after"] &&
			boot != m["server_boot_before"] && boot != m["server_boot_after"], "missing_listener")
	}
	trial, mark := r.trial(), r.step("boundary", "missing_boundary")
	plan, whole := load(filepath.Join(r.dir, "cases.json"))
	need(whole && json.Valid(plan), "missing_trial")
	// Who speaks first: the caller when the seed is odd. In form 5 it was the number of the round.
	odd := number(trial["seed"])
	if r.form() <= 5 {
		odd = number(trial["round"])
	}
	need(trial["first"] == []string{"guest", "caller"}[odd%2], "missing_trial")
	dec := json.NewDecoder(bytes.NewReader(plan))
	dec.UseNumber()
	// The plan of the whole run, from before its first round. Up to form 5 it was only the line of this one.
	rows, found := value(dec).([]any), 0
	for _, x := range rows {
		if x := x.(row); x["round"] == trial["round"] && x["case"] == trial["case"] {
			need(reflect.DeepEqual(x, trial), "missing_trial")
			found++
		}
	}
	need(found == 1 && (len(rows) == 1 || r.form() > 5), "missing_trial")
	need(trial["case"] == r.kind && trial["first"] == m["first"] && r.open["first"] == trial["first"] &&
		mark["case"] == r.kind && mark["seed"] != nil && mark["seed"] == trial["seed"] && mark["event_id"] == id,
		"missing_trial")
	made := regexp.MustCompile(`^vx ([0-9.]+)(?:\+ayw\.([0-9a-f]{8,40}))?, built from ([0-9a-f]{40})\.$`).FindStringSubmatch(virtax)
	need(made != nil && releases[made[1]] != "", "other_virtax")
	if made[2] == "" {
		need(made[3] == releases[made[1]], "other_virtax")
	} else {
		ran, _ := m["provenance"].(row)
		need(trial["takeover"] == true && ran["build"] == made[3] && strings.HasPrefix(made[3], made[2]), "other_virtax")
	}
	need(number(r.open["streams"]) == streams, "missing_stream")
}

// Without these no round can be made or judged. The driver of a server lies beside this folder.
var scripts = []string{"run.py", "faults.py", "virtax.py", "witness.py", "work.py", "judge.py", "recheck.go", "bars.json"}

// What has to be on a server, and what of it has to run. A module says what it was made from.
var (
	run      = []string{"virtax-vmm", "virtax-worker"}
	module   = "virtax_host"
	ourTools = []string{"raise", "raise-first", "raise-net", "raise-next", "raise-state"}
)

// Our scripts are those of a commit. The machine ran on the server that the round is about: where there are
// several, another one can crash beside it. Of each program on the server there is the hash, and with a second
// Linux all that belongs to it is of one release, on the drive and in what runs.
func provenance(r *round) {
	if r.form() <= 5 {
		return
	}
	const gone = "missing_provenance"
	ran, takeover := r.meta["provenance"].(row), r.trial()["takeover"] == true
	type program struct {
		name string
		hash any
	}
	found, has := []program{}, map[string]bool{}
	commit, _ := ran["commit"].(string)
	need(regexp.MustCompile("^[0-9a-f]{40}$").MatchString(commit), gone)

	ours, driver := ran["source_sha256"].(row), false
	for _, x := range ours {
		need(isDigest(x), gone)
		driver = driver || x == ran["driver"]
	}
	need(driver, gone)
	for _, name := range append([]string{"../" + r.meta["rig"].(string) + "/server.sh"}, scripts...) {
		need(ours[name] != nil, gone)
	}
	programs := ran["programs"].(row)
	for path, x := range programs {
		need(isDigest(x) && strings.Contains(path, "/"), gone)
		name := path[strings.LastIndex(path, "/")+1:]
		has[name] = true
		found = append(found, program{name, x})
	}
	running := ran["running"].(row)
	for name, all := range running {
		need(len(all.([]any)) > 0, gone)
		for _, x := range all.([]any) {
			need(isDigest(x), gone)
			found = append(found, program{name, x})
		}
	}
	for _, name := range run {
		need(has[name] && running[name] != nil, gone)
	}
	need(has["vx"], gone)
	if takeover {
		need(running[module] != nil, gone)
		for _, name := range ourTools {
			need(has[name], gone)
		}
	}
	clean, said := ran["clean"].(bool)
	need(said, gone)
	node, _ := ran["node"].(string)
	need(node != "", gone)
	need(r.meta["before"].(row)["on"] == node, "other_server")
	need(clean, "changed_tree")
	if !takeover {
		return
	}
	release := ran["release"].(row)
	for _, x := range release {
		need(isDigest(x), gone)
	}
	for _, name := range append(append([]string{module}, run...), ourTools...) {
		need(release[name] != nil, gone)
	}
	if r.crash {
		// What the kernel holds was loaded by this very Linux, or it is not known what came up after the crash.
		second := ran["second"].(row)
		need(isDigest(second["kernel"]) && isDigest(second["loaded"]) && isDigest(programs[second["image"].(string)]) &&
			second["boot"] == r.meta["server_boot_before"], gone)
	}
	ordered := r.kind == "change"
	if ordered {
		// The module of before goes with its Linux. The one that runs after it has to be the release's.
		after, _ := r.step("kernel_changed", gone)["module"].([]any)
		need(len(after) > 0, gone)
		for _, x := range after {
			need(isDigest(x), gone)
			need(release[module] == x, "other_programs")
		}
	}
	for _, p := range found {
		need(release[p.name] == nil || release[p.name] == p.hash || ordered && p.name == module, "other_programs")
	}
}

const prefix = `^(?:<\d+>)?(?:\[\s*\d+(?:\.\d+)?\]\s*)?`

var (
	lineBreak = regexp.MustCompile(`[\r\n]|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-Z\\-_]`) // A real port has the firmware's screens too.
	markLine  = regexp.MustCompile(prefix + `as-you-were round ([0-9a-f]{32})$`)
	panicLine = regexp.MustCompile(prefix + `Kernel panic`)
	planted   = regexp.MustCompile(prefix + `Kernel panic - not syncing: sysrq triggered crash$`)
	// virtax's module says it before it goes over to the next Linux on purpose.
	changeLine = regexp.MustCompile(prefix + `virtax_host: this kernel goes over to the second one, as it was told to$`)
	otherLine = regexp.MustCompile(prefix + `(?:Oops\b|BUG:|(?:NMI )?watchdog: (?:BUG: soft lockup|(?:CPU\d+: )?Watchdog detected hard LOCKUP))`)
	startLine = regexp.MustCompile(prefix + `Linux version (\S+)`)
	argsLine  = regexp.MustCompile(prefix + `Kernel command line: `)
	crashArg  = regexp.MustCompile(`^elfcorehdr=(?:(?:0x)?[0-9a-fA-F]+[KMG]?@)?(?:0x)?0*[1-9a-fA-F][0-9a-fA-F]*[KMG]?$`)
)

// One Linux that ran on the server, by what its console shows.
type life struct {
	release string
	crashes []string
	marks   []string // The names of rounds that it said before it crashed.
	record  bool     // Was it started by a crash, with the record of it?
}

func lives(log string) []*life {
	ran := []*life{{}}
	for _, s := range lineBreak.Split(log, -1) {
		now := ran[len(ran)-1]
		if m := startLine.FindStringSubmatch(s); m != nil {
			ran = append(ran, &life{release: m[1]})
		} else if at := argsLine.FindStringIndex(s); at != nil {
			records := 0
			for _, word := range strings.Fields(s[at[1]:]) {
				if crashArg.MatchString(word) {
					records++
				}
			}
			now.record = now.record || records == 1
		} else if m := markLine.FindStringSubmatch(s); m != nil {
			if len(now.crashes) == 0 && !slices.Contains(now.marks, m[1]) {
				now.marks = append(now.marks, m[1])
			}
		} else if panicLine.MatchString(s) || changeLine.MatchString(s) {
			now.crashes = append(now.crashes, s)
		} else if m := otherLine.FindString(s); m != "" {
			now.crashes = append(now.crashes, m)
		}
	}
	return ran
}

func plantedLine(ran []*life) string {
	panics := []string{}
	for _, s := range ran[0].crashes {
		if panicLine.MatchString(s) {
			panics = append(panics, s)
		}
	}
	if len(panics) > 0 {
		need(len(panics) == 1 && planted.MatchString(panics[0]), "missing_crash")
		return panics[0]
	}
	if len(ran[0].crashes) == 1 && changeLine.MatchString(ran[0].crashes[0]) {
		return ran[0].crashes[0]
	}
	// An Oops alone can leave its Linux alive.
	need(len(ran[0].crashes) > 0 && len(ran) > 1 && ran[1].record, "missing_crash")
	return ran[0].crashes[0]
}

// anew: since the order to crash more time has passed than this Linux runs.
func (r *round) anew(name string) {
	up, whole := r.steps[name]["up_ms"].(json.Number)
	need(whole && number(up) >= 0, "missing_uptime")
	violate(number(r.stamps[name])-number(up) < number(r.steps["panic"]["asked_ms"]), "started_before_the_crash")
}

func crash(r *round) {
	if !r.crash {
		return
	}
	p, k := r.step("panic", "missing_crash"), r.step("kernel_changed", "missing_crash")
	d := r.step("dispatch", "missing_crash")
	for _, s := range []row{p, k, d} {
		need(s["event_id"] == r.meta["event_id"] && s["server"] == r.meta["server"], "missing_crash")
	}
	ordered, how := r.kind == "change", "sysrq"
	if ordered {
		how = "change"
	}
	need(p["console"] == fmt.Sprintf("console-%d.log", number(r.meta["server"])) && p["planted"] == how &&
		number(p["hits"]) == 1 && number(p["console_from"]) >= number(d["offset"]) &&
		k["before"] == r.meta["server_boot_before"] && k["after"] == r.meta["server_boot_after"], "missing_crash")
	violate(k["before"] == k["after"], "same_kernel")
	r.anew("kernel_changed")
	ran := lives(text(filepath.Join(r.dir, p["console"].(string)), "missing_crash"))
	line := plantedLine(ran)
	need(line == p["line"] && changeLine.MatchString(line) == ordered, "missing_crash")
	violate(ordered && ran[1].release != p["to"], "other_linux")
	for _, l := range ran[1:] {
		violate(len(l.crashes) > 0, "server_crashed_again")
	}
	id, _ := r.meta["event_id"].(string)
	need(slices.Contains(ran[0].marks, id), "missing_planted_line") // Beside it there can be those of other callers.
}

// worker: where virtax's worker was started again before the crash, it is another start of it, and later than the opening
// of the old connections.
func worker(r *round) {
	said, had := r.steps["worker_restarted"]
	if !had {
		return
	}
	start := regexp.MustCompile("^[0-9a-f]{32}$")
	before, after := said["before"].(string), said["after"].(string)
	need(start.MatchString(before) && start.MatchString(after) && before != after && r.crash, "missing_worker_restart")
	at := number(r.stamps["worker_restarted"])
	violate(at < number(r.answers[1]["t_ms"]) || at > number(r.stamps["boundary"]), "times_disagree")
}

func takenOver(r *round) {
	if !r.crash {
		return
	}
	ran := lives(text(filepath.Join(r.dir, r.steps["panic"]["console"].(string)), "missing_crash_record"))
	need(len(ran) > 1 && ran[1].record, "missing_crash_record")
	second := r.step("second_linux", "missing_second_linux")
	r.anew("second_linux")
	build, _ := second["build"].(string)
	stage := r.meta["stage"]
	need(r.trial()["takeover"] == true && build != "" && second["release"] == ran[1].release &&
		isBoot(second["boot"]) && second["boot"] != r.meta["server_boot_before"] &&
		(stage == "second_linux" || stage == "full_server") &&
		(second["boot"] == r.steps["kernel_changed"]["after"]) == (stage == "second_linux"), "missing_second_linux")
}

func requests(r *round) {
	if !r.crash {
		return
	}
	p := r.step("panic", "missing_crash_times")
	asked, seen := number(p["asked_ms"]), number(p["seen_ms"])
	need(asked == (number(p["asked_ns"])-number(r.meta["start_ns"]))/1000000 && asked <= seen &&
		number(r.stamps["dispatch"]) <= asked && seen <= number(r.stamps["panic"]), "missing_crash_times")
	_, _, _, met := r.meeting()
	need(met >= 0, "no_request_met_the_crash")
	if met < len(r.answers) {
		// The answer can have come in time and lain there while the caller slept.
		at := r.tcp[met+1]
		came := number(at["t_ms"]) - min(number(at["from_caller"].(row)["unread_ms"]), number(at["from_guest"].(row)["unread_ms"]))
		need(came > seen && came-number(r.asked[met]["t_ms"]) > rest, "answer_read_late")
	}
}

func questions(r *round) {
	ops := ""
	for _, m := range r.asked {
		ops += m["op"].(string)[:1]
	}
	first, running, last := "ww", "w*", "apcf"
	if r.open["first"] == "guest" {
		first, running, last = "wa", "(pa)*", "p(ap)?cf"
	}
	if !r.crash {
		running = ""
	}
	need(regexp.MustCompile("^"+first+running+last+"$").MatchString(ops) && len(r.asked) == len(r.answers), "missing_questions")
	if !r.crash {
		steps := ""
		for _, e := range r.events {
			steps += e["step"].(string) + " "
		}
		need(steps == "open boundary stream close ", "unexpected_step")
	}
}

func order(r *round) {
	mark := number(r.stamps["boundary"])
	violate(number(r.stamps["open"]) > number(r.asked[0]["t_ms"]) ||
		number(r.answers[len(r.answers)-1]["t_ms"]) > number(r.stamps["stream"]) ||
		number(r.answers[1]["t_ms"]) > mark || mark > number(r.asked[2]["t_ms"]), "times_disagree")
}

func closing(r *round) {
	last := r.events[len(r.events)-1]
	need(last["step"] == "close" && reflect.DeepEqual(last["data"], r.result), "")
	n := len(r.answers)
	need(n > 0 && number(r.result["last_count"]) == int64(n) && number(r.result["first_count"]) == 3 &&
		r.result["chain"] != nil, "")
	violate(r.result["chain"] != r.chains[n-1], "chain_or_challenge")
	// Alone, the caller cannot accept a crash round: it does not know the server.
	if r.crash {
		need(r.result["verdict"] == "INCOMPLETE" && r.result["reason"] == "recovery_checks_pending", "")
	} else {
		need(r.result["verdict"] == "PASS" && r.result["reason"] == "continuous", "")
	}
	need(r.kind == "live" || r.kind == "panic" || r.kind == "change", "event_not_observed")
}

// What the caller's own Linux counted on the two connections: open all the time, with the same two ends,
// and every byte that was said on them once.
// written is how long a value is in the JSON of the guest: plain ASCII, a space after each comma and each colon.
func written(x any) (n int64) {
	inside := func(parts int, more int64) int64 { return 2 + max(0, int64(parts-1))*2 + more }
	switch x := x.(type) {
	case row:
		for k, v := range x {
			n += written(k) + 2 + written(v)
		}
		return inside(len(x), n)
	case []any:
		for _, v := range x {
			n += written(v)
		}
		return inside(len(x), n)
	case string:
		return int64(len(strconv.QuoteToASCII(x)))
	case json.Number:
		return int64(len(x))
	case bool:
		if !x {
			return 5
		}
	}
	return 4 // true and null
}

// answeredWith is how many bytes the guest sent on the caller's connection for this answer. Only its word is not in
// the files, and that is always as long as a hash.
func answeredWith(a row) int64 {
	line := maps.Clone(a)
	for _, k := range []string{"t_ms", "proof_ok", "word_ok", "reverse"} {
		delete(line, k)
	}
	line["word"] = strings.Repeat("0", 64)
	return written(line) + 1
}

func oneConnection(r *round) {
	answered := len(r.answers)
	if answered > 0 && r.answers[answered-1]["op"] == "finish" {
		answered-- // The guest closes its side then, and nothing is counted any more.
	}
	first, before := map[string]row{}, map[string]row{}
	each(func() {
		every(len(r.tcp), func(i int) {
			for _, name := range connections {
				now := r.tcp[i][name].(row)
				if first[name] == nil {
					first[name] = now
				}
				state := number(now["state"])
				violate(state == 7, "connection_reset")
				violate(state != 1, "connection_closed")
				digest(now["ends"])
				number(now["socket"])
				number(now["unread_ms"])
				counted := []string{"sent", "read", "acked", "received", "resent", "segs_out", "segs_in"}
				for _, k := range counted {
					number(now[k])
				}
				violate(now["socket"] != first[name]["socket"] || now["ends"] != first[name]["ends"], "other_connection")
				for _, k := range counted {
					violate(before[name] != nil && number(now[k]) < number(before[name][k]), "counters_went_back")
				}
				before[name] = now
			}
		})
	}, func() {
		every(min(answered, len(r.tcp)-1), func(i int) {
			n := i + 1
			at, m := r.tcp[n], r.asked[i]
			need(number(at["count"]) == int64(n), "")
			t := number(at["t_ms"])
			violate(t < number(r.answers[i]["t_ms"]) || n < len(r.asked) && t > number(r.asked[n]["t_ms"]), "times_disagree")
			// The bytes of the question as the caller sends it: one line of JSON, and 32 more on the other one.
			sent := map[string]int64{}
			if m["op"] != "pulse" {
				line := fmt.Sprintf(`{"op": "%s", "count": %d, "nonce": "%s"`, m["op"].(string), number(m["count"]), m["nonce"].(string))
				if wait, has := m["wait_ms"]; has {
					line += fmt.Sprintf(`, "wait_ms": %d`, number(wait))
				}
				sent["from_caller"], sent["from_guest"] = int64(len(line)+len("}\n")), 32
			}
			read := map[string]int64{"from_guest": int64(len(fmt.Sprintf(`{"count": %d, "chain": "%s"}`, n, r.chains[i])) + 1)}
			if r.form() > 5 {
				read["from_caller"] = answeredWith(r.answers[i])
			}
			for _, name := range connections {
				of := func(n int) func(string) int64 {
					c := r.tcp[n][name].(row)
					return func(k string) int64 { return number(c[k]) }
				}
				now, last, start := of(n), of(i), of(0)
				violate(now("sent")-last("sent") != sent[name], "bytes_unaccounted")
				violate(now("acked")-now("sent") != start("acked")-start("sent"), "bytes_unaccounted")
				violate(now("received")-now("read") < start("received")-start("read"), "bytes_unaccounted")
				want, known := read[name]
				violate(known && now("read")-last("read") != want, "bytes_unaccounted")
			}
		})
	}, func() {
		need(len(r.tcp) > answered && number(r.tcp[0]["count"]) == 0, "")
		a, b := first["from_caller"], first["from_guest"]
		need(r.form() <= 5 || a["socket"] != b["socket"] && a["ends"] != b["ends"], "") // Else it is one, told twice.
	})
}

// packet is the head of one: when, whether the caller sent it, the two ports with the caller's first.
type packet struct {
	at               int64
	sent             bool
	ends             [2]uint16
	flags            byte
	number, confirms uint32
	carried          int64
}

const fin, syn, rst, ack = 1, 2, 4, 16

// packets reads the file: pcap with times in ns, where each packet begins with the head of IP.
func packets(path string) (found []packet) {
	b, ok := load(path)
	begin := append(binary.LittleEndian.AppendUint32(nil, 0xa1b23c4d), 2, 0, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 120, 0, 0, 0, 101, 0, 0, 0)
	need(ok && bytes.HasPrefix(b, begin), "")
	caller, server := []byte{192, 0, 2, 1}, []byte{192, 0, 2, 2}
	for b = b[len(begin):]; len(b) > 0; {
		field := func(i int) int64 { return int64(binary.LittleEndian.Uint32(b[4*i:])) }
		p := packet{at: field(0)*1e9 + field(1)}
		head, length := b[16:16+field(2)], field(3)
		b = b[16+len(head):]
		from, to := head[12:16], head[16:20]
		p.sent = bytes.Equal(from, caller)
		need(p.sent && bytes.Equal(to, server) || bytes.Equal(from, server) && bytes.Equal(to, caller), "")
		size := int(head[0]&15) * 4
		tcp := head[size : size+14]
		p.ends = [2]uint16{binary.BigEndian.Uint16(tcp), binary.BigEndian.Uint16(tcp[2:])}
		if !p.sent {
			p.ends[0], p.ends[1] = p.ends[1], p.ends[0]
		}
		p.number, p.confirms = binary.BigEndian.Uint32(tcp[4:]), binary.BigEndian.Uint32(tcp[8:])
		p.flags, p.carried = tcp[13], length-int64(size)-int64(tcp[12]>>4)*4
		found = append(found, p)
	}
	return
}

// onTheWire has the packets of each connection up to the last number of all, or nothing if they were not kept.
func (r *round) onTheWire() map[string][]packet {
	if r.steps["stream"]["packets"] == nil {
		return nil // The caller had no right to read them.
	}
	said := r.steps["stream"]["packets"].(row)
	all := packets(filepath.Join(r.dir, "packets.pcap"))
	need(int64(len(all)) == number(said["kept"]), "")
	wire := map[string][]packet{}
	for _, name := range connections {
		first := slices.IndexFunc(all, func(p packet) bool {
			return p.flags&(syn|ack) == syn && p.sent == (name == "from_caller")
		})
		for _, p := range all {
			if p.ends == all[first].ends {
				wire[name] = append(wire[name], p)
			}
		}
		// The guest closes its side after the last question, so this looks up to there.
		if mine := wire[name]; r.asked[len(r.asked)-1]["op"].(string) == "finish" {
			begin := mine[slices.IndexFunc(mine, func(p packet) bool { return p.sent })].number
			last, far := 0, int64(-1)
			for i, p := range mine {
				if place := int64(p.number - begin); p.sent && p.carried > 0 && place > far {
					last, far = i, place
				}
			}
			wire[name] = mine[:last]
		}
	}
	return wire
}

// side: how far the bytes go that one side sent, how far the other one confirmed them, what was sent once more.
func side(wire []packet, ours bool, until int64) (whole, confirmed int64, again []int64) {
	begin := wire[slices.IndexFunc(wire, func(p packet) bool { return p.sent == ours })]
	need(begin.flags&syn != 0, "")
	var parts [][2]int64
	var top int64
	for _, p := range wire {
		if p.sent == ours && p.carried > 0 {
			start := int64(p.number - begin.number - 1)
			if start < top {
				again = append(again, p.at)
			}
			top = max(top, start+p.carried)
			parts = append(parts, [2]int64{start, start + p.carried})
		} else if p.sent != ours && p.flags&ack != 0 && p.at < until {
			confirmed = max(confirmed, int64(p.confirms-begin.number-1))
		}
	}
	slices.SortFunc(parts, func(a, b [2]int64) int { return cmp.Compare(a[0], b[0]) })
	for _, part := range parts {
		if part[0] > whole {
			break
		}
		whole = max(whole, part[1])
	}
	return
}

// told is what a judge says of the packets besides the verdict.
type told struct {
	Kept     int   `json:"kept"`
	Lost     int64 `json:"lost"`
	Skipped  int64 `json:"skipped"`
	Silent   int64 `json:"silent_ms"`
	From     int64 `json:"silent_from_ms"`
	Resent   int   `json:"resent"`
	InSilent int   `json:"resent_in_silence"`
}

func (r *round) tell(wire map[string][]packet) *told {
	opened, end := number(r.stamps["open"])*1e6, number(r.tcp[len(r.tcp)-1]["t_ms"])*1e6
	said := r.steps["stream"]["packets"].(row)
	heard, again, t := []int64{opened, end}, []int64{}, &told{Lost: number(said["lost"]), Skipped: number(said["skipped"])}
	for _, all := range wire {
		t.Kept += len(all)
		for _, p := range all {
			if !p.sent && opened < p.at && p.at < end {
				heard = append(heard, p.at)
			}
		}
		_, _, more := side(all, true, end)
		again = append(again, more...)
	}
	slices.Sort(heard)
	var silent, from int64 = -1, 0
	for i := range heard[1:] {
		if gap := heard[i+1] - heard[i]; gap >= silent {
			silent, from = gap, heard[i]
		}
	}
	t.Silent, t.From, t.Resent = silent/1e6, from/1e6, len(again)
	for _, at := range again {
		if from < at && at < from+silent {
			t.InSilent++
		}
	}
	return t
}

func everyPacket(r *round) {
	first, last := r.tcp[0], r.tcp[len(r.tcp)-1]
	end := number(last["t_ms"])*1e6 - 5e6 // The times in the file are nearer than that to the caller's.
	_, said := r.steps["stream"]["packets"]
	_, counted := r.steps["stream"]["linux"]
	need(said && counted || r.form() <= 5, "")
	wire := r.onTheWire()
	each(func() {
		linux, _ := r.steps["stream"]["linux"].(row)
		if linux == nil {
			return
		}
		before, after := linux["before"].(row), linux["after"].(row)
		for k := range before {
			need(number(after[k]) >= number(before[k]), "")
		}
		var ours int64
		for _, name := range connections {
			ours += number(last[name].(row)["resent"]) - number(first[name].(row)["resent"])
		}
		need(number(after["RetransSegs"])-number(before["RetransSegs"]) >= ours, "")
	}, func() {
		for _, name := range connections {
			begin, spoke := map[bool]uint32{}, map[bool]bool{}
			for _, p := range wire[name] {
				violate(p.flags&rst != 0, "connection_reset")
				violate(p.flags&fin != 0, "connection_closed")
				if p.flags&syn == 0 {
					spoke[p.sent] = true
					continue
				}
				if _, had := begin[p.sent]; !had {
					begin[p.sent] = p.number
				}
				violate(spoke[p.sent] || p.number != begin[p.sent], "other_connection")
			}
		}
	}, func() {
		if wire == nil {
			return
		}
		every(4, func(i int) {
			name, ours, count := connections[i/2], i%2 == 0, "received"
			if ours {
				count = "acked"
			}
			whole, confirmed, again := side(wire[name], ours, end)
			now, was := last[name].(row), first[name].(row)
			need(number(now[count])-number(was[count]) <= whole && confirmed <= min(whole, number(now[count])), "")
			before := slices.DeleteFunc(again, func(at int64) bool { return at >= end })
			need(!ours || int64(len(before)) <= number(now["resent"]), "")
		})
	})
}

var checks = []struct {
	name  string
	check func(*round)
}{
	{"files", files},
	{"events", events},
	{"same_guest", sameGuest},
	{"new_connection", newConnection},
	{"numbers", numbers},
	{"replies", replies},
	{"proofs", proofs},
	{"word", word},
	{"stream", stream},
	{"one_connection", oneConnection},
	{"every_packet", everyPacket},
	{"processors", processors},
	{"starts", starts},
	{"disk", disk},
	{"console", console},
	{"carried", carried},
	{"spoke", spoke},
	{"server", server},
	{"provenance", provenance},
	{"crash", crash},
	{"worker", worker},
	{"taken_over", takenOver},
	{"requests", requests},
	{"questions", questions},
	{"order", order},
	{"closing", closing},
}

// All that is wrong stands side by side: a restarted guest does not hide a disk that lost writes.
// With nothing wrong, the first thing that is missing.
type answer struct {
	Verdict   string   `json:"verdict"`
	Reasons   []string `json:"reasons"`
	Confirmed int      `json:"confirmed"`
	OnDisk    *int64   `json:"on_disk"`
	Waited    *int64   `json:"waited_ms"`
	Silence   *int64   `json:"silence_ms"`
	MetBy     *string  `json:"met_by"`
	Next      *int64   `json:"next_wait_ms"`
	NextAt    *int64   `json:"next_wait_at_ms"`
	NextBy    *string  `json:"next_wait_by"`
	Newcomer  *int64   `json:"new_connection_ms"`
	Resent    *int64   `json:"resent"`
	Rig       *string  `json:"rig"`
	Packets   *told    `json:"packets,omitempty"`
	Worker    *int64   `json:"worker_restarted_ms,omitempty"`
}

func judge(dir string) (a answer) {
	say := func(verdict string, reasons ...string) answer {
		a.Verdict, a.Reasons = verdict, reasons
		return a
	}
	r := newRound(dir)
	a.Confirmed = len(r.answers)
	if n := r.onDisk(); n >= 0 {
		a.OnDisk = &n
	}
	if waited, silence, by, met := r.meeting(); met >= 0 {
		a.Waited, a.Silence, a.MetBy = &waited, &silence, &by
	}
	if wait, at, by, ok := r.nextWait(); ok {
		a.Next, a.NextAt, a.NextBy = &wait, &at, &by
	}
	a.Newcomer = r.newcomer()
	if kind := kindOf(r.meta); kind != "" {
		a.Rig = &kind
	}
	attempt(func() {
		var sum int64
		for _, name := range connections {
			sum += number(r.tcp[len(r.tcp)-1][name].(row)["resent"])
		}
		a.Resent = &sum
	})
	attempt(func() {
		if at, had := r.stamps["worker_restarted"]; had {
			before := number(r.steps["panic"]["asked_ms"]) - number(at)
			a.Worker = &before
		}
	})
	attempt(func() {
		if wire := r.onTheWire(); wire != nil {
			a.Packets = r.tell(wire)
		}
	})
	if _, err := os.Lstat(filepath.Join(dir, "SHA256SUMS")); os.IsNotExist(err) {
		return say("INCOMPLETE", "not_packed")
	}
	if !manifest(dir) {
		return say("INCOMPLETE", "wrong_checksum")
	}
	logs, _ := filepath.Glob(filepath.Join(dir, "*.log"))
	for _, log := range logs {
		if b, ok := load(log); ok && fault.Match(b) {
			return say("INVALID", "server_fault")
		}
	}
	if b, ok := load(filepath.Join(dir, "console-scan.log")); !ok || !bytes.HasPrefix(b, []byte("checked ")) {
		return say("INCOMPLETE", "unchecked_server")
	}
	wrong, missing := []string{}, ""
	attempt(func() {
		if n := r.form(); 0 < n && n < oldest {
			missing = fmt.Sprintf("recorded_before_form_%d", oldest)
		}
	})
	for _, c := range checks {
		switch found := attempt(func() { c.check(r) }).(type) {
		case violation:
			if !slices.Contains(wrong, string(found)) {
				wrong = append(wrong, string(found))
			}
		case gap:
			if missing == "" {
				if missing = string(found); missing == "" {
					missing = "missing_" + c.name
				}
			}
		}
	}
	if len(wrong) > 0 {
		return say("FAIL", wrong...)
	}
	if missing != "" {
		return say("INCOMPLETE", missing)
	}
	// A round without a crash says nothing about a crash, and its name says that.
	if r.kind == "change" {
		return say("PASS", "change_survived")
	}
	if r.crash {
		return say("PASS", "crash_survived")
	}
	return say("PASS", "no_crash_continuous")
}

func main() {
	if len(os.Args) != 2 {
		os.Exit(2)
	}
	out, err := json.Marshal(judge(os.Args[1]))
	if err != nil {
		os.Exit(2)
	}
	fmt.Println(string(out))
}
