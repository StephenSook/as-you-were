# SPDX-License-Identifier: Apache-2.0
"""Breaks one rule per build. A named test must fail for the reason that is written here.

A rule in SECOND stands behind another one. With it alone broken all tests stay green, and the text says why.
Run it in the folder door2, with the names of rules to try only those, or with part=2/8 for the second of eight."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
IMAGE = "save:a_start_needs_this_servers_current_vote_and_the_agreed_image"
SINCE = "save:what_changed_after_the_check_of_the_image_is_not_started"
ORDER = "lib:fence::tests::no_step_comes_before_the_one_that_it_needs"
LOSER = "lib:fence::tests::a_loser_leaves_no_reset_rule_beside_the_running_owner"
TWICE = "lib:fence::tests::one_number_never_has_two_owners"
HISTORY = "races:own_and_crash_copies_must_fit_the_agreed_history"
FORGOT = "races:a_memory_that_forgot_what_it_was_told_gives_no_vote"
DISTURBED = "races:a_reading_that_another_claimant_disturbed_is_done_again_and_not_for_ever"
WRONG = "receiver:another_image_than_the_chosen_one_is_neither_started_nor_let_out"
DRIVE = "receiver:a_batch_is_on_the_drive_before_the_pool_says_that_it_has_it"
AGREED = "receiver:the_pool_gets_only_batches_of_an_agreed_save"
NAMED = "receiver:the_disk_goes_to_the_state_only_where_the_clusters_record_names_the_server"
FRAMES = "receiver:receipt_and_frame_survive_reopen"
DEATH = "receiver:floor_survives_death_before_answer"
REUSED = "receiver:frozen_owner_and_reused_segment"
ATTACH = "self.host.attach(o)?;\n"
OPEN = "inner.open(o, place).map_err(|_| CannotSay)?;\n"
HIGHER = "r.other > epoch || (!acc && r.other == epoch)"
FIRST = [
    # The vote, in every order that the seeds play.
    ("resend all", "vote", "self.made == previous", "previous > 0", "races:races", "third raw send"),
    ("start not checked", "vote", "gate.start(&self.grant, self.high)?;", "", "races:races",
     "late Start|start bypassed"),
    ("own copy always", "vote", "if h.owner >= self.high.owner", "if { self.high = h; true }", "races:races",
     "reused old copy"),
    ("hears one", "vote", "if self.heard == 2", "if self.heard == 1", "races:races", "heard only one"),
    ("one vote", "vote", "if votes.count_ones() < 2", "if votes.count_ones() < 1", "races:races", "prepare quorum"),
    ("no hush", "vote", "gate.hush(&self.grant)?;", "", "races:races", "reset window"),
    ("equal number", "vote", HIGHER, "r.other > epoch", "races:races",
     "two owners|same number won twice|disk not put|the disk has"),
    ("accepted state ignored", "vote", "if r.high.rank() > self.high.rank() {", "if false {", "races:races",
     "started behind the previous agreed state|reused old copy|lost accepted state|the disk has"),
    ("disk before the vote", "vote", "self.next = 0;\n                WriteAcc",
     "self.next = 0;\n                gate.put_disk(&self.grant, self.high)?;\n                WriteAcc", "races:races",
     "put before the vote"),
    ("start after one batch", "vote", "if gate.put_disk(&self.grant, self.high)? {",
     "if gate.put_disk(&self.grant, self.high)? || true {", "races:races", "disk not put"),
    # The vote, one order each.
    ("late accept", "vote", HIGHER, "!acc && r.other >= epoch",
     "races:a_later_preparation_prevents_a_late_accept", "started behind the previous agreed state|the disk has"),
    ("used slot", "vote", "if card.read(self.region, o.lane, off, FIELD)? != [0; FIELD] {", "if false {",
     "races:one_claim_made_twice_starts_one_machine", "two owners"),
    ("header", "vote", "if bytes[..FIELD] != self.field(voter, 0, self.initial.owner, Some(self.initial)) {",
     "if false {", "races:a_bad_read_is_no_vote", "right: Err(CannotSay)"),
    ("field hash", "vote", "if self.field(voter, 1 + 2 * i + j, epoch, head) != *part {", "if false {",
     "races:a_half_written_field_is_no_vote", "right: Err(CannotSay)|the disk has"),
    ("one place for a start of Linux", "vote", "writer * self.attempts + nth", "writer * self.attempts",
     "races:a_failed_claim_does_not_spend_the_start_of_a_server", "the next number"),
    ("own later number not seen", "vote", "            } else {\n                r.other",
     "            } else if i / self.attempts != a.place / self.attempts {\n                r.other",
     "races:a_later_preparation_prevents_a_late_accept",
     "right: Err(Lost(3))|started behind the previous agreed state|the disk has"),
    ("disturbed reading not repeated", "vote", "for _ in 0..READINGS {", "for _ in 0..1 {",
     DISTURBED, "unexpected end|one memory lost"),
    ("reading repeated for ever", "vote", "for _ in 0..READINGS {", "for _ in 0..1000 {",
     DISTURBED, " times"),
    ("own write not seen", "vote", "r.mine[usize::from(acc)] != epoch || ", "",
     "races:an_acceptance_that_did_not_land_is_no_vote", "right: Some(Err(CannotSay))"),
    ("promise forgotten", "vote", " || (acc && r.mine[0] != epoch)", "", FORGOT, "after WriteAcc"),
    ("copy from the future", "vote", "if !h.valid() || h.owner >= epoch {", "if false {", HISTORY,
     "right: Err(CannotSay)"),
    ("older copy of one owner", "vote", "if h.rank() < self.high.rank() {", "if false {", HISTORY,
     "right: Err(CannotSay)"),
    # The fence and the start.
    ("one promise", "fence", "g.prepared.count_ones() != 2 || ", "", ORDER, "one promise"),
    ("resets first", "fence", "if self.hush != Some(o) {", "if false {", ORDER, "resets not dropped yet"),
    ("disk not put back", "fence", "if inner.end(o.machine) != image.end() {", "if false {", ORDER,
     "disk not put back"),
    ("disk put on one acceptance", "fence",
     "if g.accepted.count_ones() != 2 {\n            return Err(CannotSay);\n        }\n        self.host.named(o)?;",
     "self.host.named(o)?;", ORDER, "put on one acceptance"),
    ("record not asked", "fence", "self.host.named(o)?;", "", NAMED, "right: Err(NotNamed)"),
    ("state not kept in the memories", "fence", "keep(place, o.lane, &image, &mut self.saves)?;", "", NAMED,
     "NoManifest"),
    ("disk of another state", "fence", "!goes_on || ", "",
     "receiver:a_state_that_the_disk_is_no_beginning_of_is_refused_before_it_is_chosen", "value: OtherDisk"),
    ("rows of another machine chosen", "fence", " || inner.validate(o.machine, image.rows()).is_err()", "",
     "receiver:a_state_that_the_disk_is_no_beginning_of_is_refused_before_it_is_chosen", "right: Err(OtherDisk)"),
    ("rule of a loser", "fence", "ahead(&inner, o)?;\n        self", "self", LOSER, "right: Err(Lost(3))"),
    ("lost after its rule", "fence", "            ahead(&inner, o)?;\n", "", LOSER, "right: Err(Lost(3))"),
    ("one acceptance", "fence",
     "if g.accepted.count_ones() != 2 {\n            return Err(CannotSay);\n        }\n        let mut inner",
     "let mut inner", ORDER, "one acceptance"),
    ("session on one acceptance", "receiver", "if g.accepted.count_ones() != 2 {", "if false {", ORDER,
     "one acceptance"),
    ("lower number", "fence", "f.owner.epoch > o.epoch || ", "", DEATH, "right: Err(Lost(3))"),
    ("same number, other server", "fence", " || (f.owner.epoch == o.epoch && f.owner != o)", "", TWICE,
     "right: Err(Lost(2))"),
    ("opened twice", "fence", "if f.owner == o && f.open.is_some() {", "if false {", TWICE, "right: Err(CannotSay)"),
    ("session by number", "receiver", ".filter(|v| v.owner == o)", ".filter(|v| v.owner.epoch == o.epoch)", TWICE,
     "a session for the wrong server"),
    ("no drain", "fence", "self.host.drain(o)?;", "", DEATH, "drain did not run"),
    ("image not compared", "fence", "|| image.head(o.machine, h.owner, h.save, h.sent) != h", "", WRONG,
     "right: Err(CannotSay)"),
    ("wrong frames let out", "image", "if self.head(o.machine, h.owner, h.save, h.sent) != h {", "if false {", WRONG,
     "a frame of a wrong image left|right: Err(Invalid)"),
    ("no sync before a batch is recorded", "receiver", "self.disk.sync_all()?;\n        let [a", "let [a", DRIVE,
     "pages that a power cut would lose"),
    ("rows not written", "receiver", "self.rows(machine, rows)?;", "self.validate(machine, rows)?;", REUSED,
     "right: [7, 7, 7"),
    ("disk given away", "fence",
     "inner\n            .validate(o.machine, image.rows())\n            .map_err(|_| CannotSay)?;", "",
     "receiver:a_disk_given_away_before_the_start_stops_the_start", "right: Some(Err(CannotSay))"),
    ("late open", "fence", "self.check(&inner, o)?;\n        let (place, image) = self.chosen(h)?;",
     "let (place, image) = self.chosen(h)?;",
     "receiver:a_late_open_cannot_lower_the_floor", "late disk open"),
    ("late put", "fence", "self.check(&inner, o)?;\n        let (_, image)", "let (_, image)",
     "receiver:a_late_put_cannot_change_the_running_disk", "right: Some(Err(Lost(3)))"),
    ("open before it is attached", "fence", ATTACH + "        " + OPEN, OPEN + "        " + ATTACH,
     "lib:fence::tests::failed_attach_stays_closed_across_restart_and_either_retry_order",
     "failed attach reopened the pool"),
    # What the pool lets through.
    ("old session", "receiver", "let save = inner.active(self.owner)?;",
     "let save = inner.floors[&self.owner.machine].open.unwrap();", "receiver:frozen_sender_wakes_on_an_old_stream",
     "old session wrote"),
    ("other machine", "receiver", "if s.machine != machine || self", "if self", REUSED, "a row of another machine"),
    ("reused segment", "receiver", "self.segments.get(&s.index) != Some(&s)", "false", REUSED,
     "a row of another generation"),
    ("half a batch", "receiver", "self.validate(machine, rows)?;\n        for", "for", REUSED, "half a batch"),
    ("batch of no agreed save", "receiver", " || after.number >= agreed", "", AGREED, "a batch before its save"),
    ("batch as of an older save", "receiver", "if from != save || after", "if after", AGREED,
     "a batch as of an older save"),
    ("another batch in its place", "receiver", "if there == Some(&new.chain) {", "if there.is_some() {", AGREED,
     "another batch in the place of one that is there"),
    ("another branch", "receiver", "if after != self.end(machine) {",
     "if after.number != self.end(machine).number {", AGREED, "a batch of another branch"),
    ("image of no agreed save", "image", " || !saved.holds(&self.bytes)", "", AGREED, "right: Err(Invalid)"),
    ("frame of another save", "receiver", "if from != save || inner", "if inner", FRAMES, ".is_err()"),
    ("frame named by its save", "receiver", "if inner.seen.contains(&name) {",
     "if save == 5 && inner.seen.contains(&name) {", "receiver:save_six_does_not_repeat_a_place_from_save_five",
     "left: [(0, 9), (0, 9), (1, 9)]"),
    ("frame repeated", "receiver", "inner.seen.contains(&name)", "false", FRAMES, "left: 3"),
    ("frame not recorded", "receiver", "inner.append([PASS, m, queue, name.place, 0, 0, 0, 0, 0])?;",
     "let _ = queue; inner.seen.insert(name);", FRAMES, "left: 3"),
    # A recovered image that is to start.
    ("other server's vote", "recover", "owner.lane != here || ", "", IMAGE, "right: Some(NoVote)"),
    ("other bytes", "recover", " && a.holds(image.bytes())", "", IMAGE, "right: Some(ChangedImage)"),
    ("new owner since", "recover", " || inner.holds(&won.grant).is_err()", "", SINCE, "right: Err(NoVote)"),
    ("new save since", "recover", "inner.agreed.get(&owner.machine) != Some(&self.agreed)", "false", SINCE,
     "the machine was started"),
    ("start after the lock", "recover", "Ok(start(self.image))", "drop(inner); Ok(start(self.image))",
     "save:another_claimant_passes_its_fence_only_after_a_start_that_has_begun",
     "the other claimant passed its fence while the machine started"),
]
SECOND = [
    ("read again", "vote", "card.check_page(self.region, lane, 0, &bytes)?;", "", "field hash",
     "A field never changes once it is whole, and a field that is not whole has a wrong hash. What a single read "
     "misses was written while it ran, as if the read had come a moment earlier."),
    ("two states of one rank in one memory", "vote", " || (h.rank() == r.high.rank() && h != r.high)", "",
     "equal number", "The rank begins with the number of the owner. Two states of one number need two claimants that "
     "both got two of three promises for it."),
    ("two states of one rank in two memories", "vote",
     "if r.high.rank() == self.high.rank() && r.high != self.high {", "if false {", "equal number",
     "The same, seen across two memories."),
    ("own acceptance compared", "vote", "if fields[1] != 0\n", "if false && fields[1] != 0\n", "used slot",
     "Only this attempt writes its slot, and it writes into empty fields only."),
    ("state behind the agreed save", "fence", "if saved.is_some_and(|s| (h.save, h.sent) < (s.save, s.sent)) {",
     "if false {", "accepted state ignored",
     "The vote takes the newest agreed save when its rank is higher, and no owner agrees a save with a lower number."),
]


def tests(copy, program, *names):
    where = ["--lib"] if program == "lib" else ["--test", program]
    return cargo(copy, "--release", *where, "--", *names)


def cargo(where, *given):
    env = dict(os.environ, VOTE_SEED="71732096", VOTE_RUNS="2000")
    env.update(TMPDIR=str(where), CARGO_TARGET_DIR=str(where / "target"))
    done = subprocess.run(["cargo", "test", "--locked", *given], cwd=where, env=env, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    if "test result: " not in done.stdout:
        raise SystemExit("no test ran\n" + done.stdout)
    return done.returncode, done.stdout


def plant(source, name, target, replacement):
    """Breaks the rule, and gives back what repairs it."""
    whole = source.read_text()
    if whole.count(target) != 1:
        raise SystemExit(f"{name}: {whole.count(target)} places instead of one")
    source.write_text(whole.replace(target, replacement))
    return lambda: source.write_text(whole)


def go_through(only, first, second, programs, source, tests):
    """`source` names the file of a rule, and `tests` runs one program with the tests that are named."""
    part = next((word for word in only if re.fullmatch(r"part=\d+/\d+", word)), None)
    if part:
        if len(only) > 1:
            raise SystemExit("a part, or names, and not both")
        at, of = map(int, part[5:].split("/"))
        if not 1 <= at <= of <= len(first + second):
            raise SystemExit(f"no such part: {part}")
        only = [case[0] for case in (first + second)[at - 1::of]]
    unknown = set(only) - {case[0] for case in first + second}
    if unknown:
        raise SystemExit(f"no such rule: {unknown}")
    for program in programs:
        code, said = tests(program)
        if code:
            raise SystemExit(f"red before anything is broken\n{said}")
    given = [case for case in first + second if not only or case[0] in only]
    # A rule that moved stops the run before its start, and not in the middle with the rest unsaid.
    places = {name: source(file).read_text().count(target) for name, file, target, *_ in given}
    moved = {name: count for name, count in places.items() if count != 1}
    if moved or len(places) != len(given):
        raise SystemExit(f"{len(given)} faults given, 0 run: places instead of one, or a name used twice: {moved}")
    caught = explained = 0
    wrong = []
    for name, file, target, replacement, test, why in first:
        if only and name not in only:
            continue
        repair = plant(source(file), name, target, replacement)
        program, test = test.split(":", 1)
        code, said = tests(program, "--exact", test)
        repair()
        failed = code and f"test {test} ... FAILED" in said
        if not failed or not any(part in said for part in why.split("|")):
            wrong.append(name)
            print(f"{name}: {test} {'failed for another reason' if failed else 'did not fail'}\n{said}", flush=True)
            continue
        caught += 1
        seed = re.search(r"caught (run=\d+ seed=\d+)", said)
        print(f"caught {name}: {test}: {why}", seed[1] if seed else "", flush=True)
    for name, file, target, replacement, behind, reason in second:
        if only and name not in only:
            continue
        repair = plant(source(file), name, target, replacement)
        red = [program for program in programs if tests(program)[0]]
        repair()
        if red or behind not in {case[0] for case in first}:
            wrong.append(name)
            print(f"{name}: no second guard behind {behind}, red: {red}", flush=True)
            continue
        explained += 1
        print(f"second {name}: behind {behind}: {reason}", flush=True)
    ran = caught + explained + len(wrong)
    print(f"{len(given)} faults given, {ran} run, {caught} red, {explained} explained, {len(wrong)} not as said",
          flush=True)
    if ran != len(given):
        raise SystemExit("not all were run")
    if wrong:
        raise SystemExit(f"not as said: {wrong}")


def main():
    with tempfile.TemporaryDirectory(dir=root.parent) as folder:
        copy = Path(folder)
        for name in ["Cargo.toml", "Cargo.lock", "build.rs"]:
            shutil.copyfile(root / name, copy / name)
        for name in ["src", "tests"]:
            shutil.copytree(root / name, copy / name, ignore=shutil.ignore_patterns("live"))
        go_through(sys.argv[1:], FIRST, SECOND, ["lib", "vote", "races", "receiver", "save"],
                   lambda file: copy / "src" / (file + ".rs"), lambda *names: tests(copy, *names))


if __name__ == "__main__":
    main()
