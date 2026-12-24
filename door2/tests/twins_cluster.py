# SPDX-License-Identifier: Apache-2.0
"""The same as twins.py for the rules of the cluster's record, virtax/cluster/src/apply/rescue.rs."""
from pathlib import Path
import shutil
import sys
import tempfile
from twins import cargo, go_through, root

PLACE = "rescue:a_claim_names_the_place_of_the_machine_and_a_server_that_can_take_it"
SINCE = "rescue:what_changed_after_the_claim_stops_the_take_over"
ENDS = "rescue:a_rescue_ends_only_after_a_take_over_and_never_goes_to_an_older_save"
DISKS = "rescue:only_the_owner_speaks_for_the_disks"
MOVED = "rescue:a_strict_machine_is_not_moved_and_its_disk_stays_as_it_is_during_a_rescue"
RESTART = "rescue:a_worker_restart_keeps_the_linux_owners_grant_stop_and_start"
STOPPED = "rescue:a_stopped_machine_lets_its_disks_go_and_starts_anywhere_under_a_new_number"
GIVEN_UP = "rescue:a_stop_ends_a_rescue_that_cannot_end_and_only_while_the_machine_runs_nowhere"
ADOPTED = "rescue:a_label_from_before_the_raise_makes_a_machine_strict_once_it_is_stopped"
WHOSE = "rescue:a_strict_machine_belongs_to_the_linux_that_the_record_names_and_to_no_other"
AGAIN = "rescue:a_claim_of_a_server_ends_when_the_server_starts_another_linux"
RESTARTED = "rescue:restarted_destination_can_be_replaced_at_either_boundary"
NEXT = "rescue:the_linux_after_one_that_said_nothing_may_claim"
LOCKED_OUT = "another Linux since the claim"
IN_A_MOVE = "rescue:a_machine_in_a_move_is_not_claimed"
WISH = "rescue:a_wish_that_was_not_carried_out_goes_along_with_a_rescue"
SILENT = "rescue:a_silent_linux_runs_its_machine_as_long_as_its_server_lives"
AFTER = "rescue:a_machine_whose_linux_ended_can_be_stopped_and_only_then_by_the_next_linux"
ASK = "rescue:a_disk_gets_places_from_the_ask_that_a_worker_makes"
CALLED_OFF = "rescue:a_hibernation_is_called_off_by_the_owner_and_by_no_other"
NAMES = "rescue:a_report_of_a_strict_machine_names_its_server_and_no_other"
LATE = "rescue:a_late_word_of_the_linux_before_does_not_end_the_silent_one"
POINT = "rescue:a_hibernation_point_is_that_of_the_owner_and_of_no_other"
NOT_THE_OWNER = "not from the active owner"
WRONG = "rescue:wrong_disk"
STILL = "if now != grant.boot && now != r.said {"
BEFORE = "if now != grant.boot && now != grant.previous_boot {"
FOLLOWED = "\n        && !followed(state, &said.node, said.linux)"
HEARD = "rescue:a_linux_that_another_server_or_its_own_claim_followed_is_still_heard"
CLAIMED = "    still_claimed(state, r, grant)?;\n    let carry"
ELIGIBLE = "    eligible(state, m, &grant.from, &grant.to)?;\n    still_claimed(state, r, grant)?;\n    let carry"
FINISHED = "    still_claimed(state, r, grant)?;\n    change_machine(state, &c.machine"
OPENED = "if c.opened != r.epoch || r.takeover_digest.is_none()"
FENCED = "|| c.fenced != r.epoch || c.save < r.save"
WAYS = """|| matches!(
                c,
                Change::MoveMachine(_) | Change::Switch(_) | Change::BringBack(_)
            )"""
ACCEPTED = "accepted, and not refused for|instead of"
CHANGED = "assertion failed: matches!(apply(state, change), Outcome::Refused(_))"
FIRST = [
    ("claim of another place", "if m.on.as_deref() != Some(from)\n", "if false\n", PLACE, ACCEPTED),
    ("claim of one that does not run", "        || !matches!(m.phase(), Phase::Running | Phase::Paused)\n", "", PLACE,
     ACCEPTED),
    ("claim with a wish left", "        || m.moving.is_some()\n",
     "        || m.phase != m.wanted\n        || m.moving.is_some()\n", WISH, "phase or move changed"),
    ("claim while it leaves", "        || m.moving.is_some()\n", "", IN_A_MOVE, ACCEPTED),
    ("claim while it arrives", "        || m.arriving.is_some()\n", "", IN_A_MOVE, ACCEPTED),
    ("claim before it is let go", "        || m.from.is_some()\n", "", IN_A_MOVE, ACCEPTED),
    ("server that takes no machine", "if !place::takes_machines(member) {", "if false {", PLACE, ACCEPTED),
    ("full server", "place::check(state, to, place::Need::of_machine(state, m))?;", "", PLACE, CHANGED),
    ("name used twice", ".is_some_and(|last| last.operation == c.operation)", ".is_some_and(|_| false)", PLACE,
     ACCEPTED),
    ("changed since the claim", ELIGIBLE, "    still_claimed(state, r, grant)?;\n    let carry", SINCE, ACCEPTED),
    ("other holder", 'return Err(refused(&m.id, "live layer has another holder"));', "", SINCE, ACCEPTED),
    ("second take-over", "if !r.restore_required || r.takeover_digest.is_some() ||", "if !r.restore_required ||", SINCE,
     ACCEPTED),
    ("older save", FENCED, "|| c.fenced != r.epoch", ENDS, ACCEPTED),
    ("end without a take-over", OPENED, "if c.opened != r.epoch", ENDS, ACCEPTED),
    ("fence of another number", FENCED, "|| c.save < r.save", WRONG, CHANGED),
    ("disk opened under another number", OPENED, "if r.takeover_digest.is_none()",
     "rescue:local_and_old_boot", CHANGED),
    ("new Linux at the end", FINISHED, "    change_machine(state, &c.machine",
     "rescue:restarted_destination_can_be_replaced_at_either_boundary", CHANGED),
    ("new Linux at the claim", "seen != Some(claim.boot)", "false", "rescue:stale_destination_boot", CHANGED),
    ("disk frozen", "return check_disk(state, &v.frozen, Some(r)),", "return Ok(()),", DISKS, ACCEPTED),
    ("disk waits", "return check_disk(state, &v.disk, Some(r)),", "return Ok(()),", DISKS, ACCEPTED),
    ("places granted", "return check_layer(state, v.to.as_ref(), r, &v.by),", "return Ok(()),", DISKS, ACCEPTED),
    ("places given back", "return check_layer(state, v.layer.as_ref(), r, &v.node),", "return Ok(()),", DISKS,
     ACCEPTED),
    ("layer whole", "return check_layer(state, Some(v), r, &r.by),", "return Ok(()),", DISKS, ACCEPTED),
    ("disk let go", "check_disk(state, disk, Some(r))?;\n", "", DISKS, ACCEPTED),
    ("moved like any other", WAYS, "", MOVED, ACCEPTED),
    ("grown during a rescue", "return check_disk(state, &x.disk, None),", "return Ok(()),", MOVED, ACCEPTED),
    ("program for its Linux", "let linux = state.table::<Linuxes>().under(&v.by, v.incarnation);",
     "let linux = Some(v.incarnation);", RESTART, "not from the active owner"),
    ("claim from a living server", "if c.from != c.to && lives(state, r, &c.from, r.boot) {", "if false {",
     "rescue:a_machine_is_not_claimed_from_a_server_that_runs_it", ACCEPTED),
    ("the server lives with another Linux", "\n        && (now == boot || silent)", "",
     "rescue:a_machine_is_not_claimed_from_a_server_that_runs_it", "the server that has the machine is alive"),
    ("given up while it runs", "if lives(state, r, &grant.from, grant.previous_boot) {", "if false {", GIVEN_UP,
     ACCEPTED),
    ("given up while it may start", "if r.takeover_digest.is_some() && lives(state, r, &grant.to, grant.boot) {",
     "if false {", GIVEN_UP, ACCEPTED),
    ("silent, so it does not run", "(now == boot || silent)", "(now == boot)", SILENT, ACCEPTED),
    ("silent for the Linux before", "is_some_and(claims)", "is_some()", SILENT, "instead of"),
    ("silent although another one spoke", "let silent = now == r.said && ", "let silent = ", GIVEN_UP,
     "the server that takes the machine over is alive"),
    ("the next Linux says stopped", "Some(Reported::Transition(t)) => t.to() == Phase::Stopped,",
     "Some(Reported::Transition(_)) => false,", AFTER, NOT_THE_OWNER),
    ("stopped without a wish", "m.wanted() == Phase::Stopped\n        && linux != r.said", "linux != r.said", AFTER,
     ACCEPTED),
    ("late stop of the Linux before", "        && linux != r.said\n", "",
     "rescue:a_late_stop_of_the_linux_before_does_not_end_the_run_of_a_silent_one", ACCEPTED),
    ("the next Linux says that it runs", "Some(Reported::Transition(t)) => t.to() == Phase::Stopped,",
     "Some(Reported::Transition(_)) => true,", AFTER, ACCEPTED),
    ("the next Linux lets go", "            Some(Reported::Dropped(_)) => true,\n", "", AFTER, NOT_THE_OWNER),
    ("any word of the next Linux", "            _ => false,\n        }\n}", "            _ => true,\n        }\n}",
     AFTER,
     ACCEPTED),
    ("the ask of a worker", "if r.by.is_empty() => {", "if false => {", ASK, NOT_THE_OWNER),
    ("the ask for another server", "check_layer(state, v.to.as_ref(), &asked, &v.by)?;", "", ASK, ACCEPTED),
    ("the ask after the disk was let go", "v.held.as_deref() != Some(by)", "false", ASK, ACCEPTED),
    ("the ask before the machine runs", " && m.on.is_none() &&", " &&", ASK, "does not have the disk"),
    ("the ask for an ordinary machine", "if m.recovery.is_some() && m.on.is_none()", "if m.on.is_none()", ASK,
     "does not have the disk"),
    ("the point of a run that ended", "        Some(Reported::Taken(v)) => return check_point(state, v, r),\n", "",
     POINT,
     ACCEPTED),
    ("a machine that only its point names", "Some((machine, _)) if v.machine.is_empty() => machine,", "", POINT,
     ACCEPTED),
    ("a point without the wish", "m.wanted() == Phase::Hibernated && m.from", "m.from", POINT, NOT_THE_OWNER),
    ("a point beside the one there", "is_none_or(|from| *from == v.point)", "is_none_or(|_| true)", POINT,
     NOT_THE_OWNER),
    ("the point that is there, said again", ".is_none_or(|from| *from == v.point)", ".is_none()", POINT, ACCEPTED),
    ("a point with a name", "if state.table::<Points>().get(&v.point).is_none() => {", "=> {", POINT, NOT_THE_OWNER),
    ("hibernation called off", "Some(Reported::Stayed(s)) if s.doing() != proto::Doing::Hibernation",
     "Some(Reported::Stayed(_))", CALLED_OFF, NOT_THE_OWNER),
    ("move called off",
     "            || matches!(&v.reported, Some(Reported::Stayed(s)) if s.doing() != proto::Doing::Hibernation)\n", "",
     CALLED_OFF, ACCEPTED),
    ("moved by a report", "            || matches!(&v.reported, Some(Reported::Moved(_)))\n", "", NAMES, ACCEPTED),
    ("report of another server", "            || m.on.as_ref().is_some_and(|on| *on != v.by)\n", "", NAMES, ACCEPTED),
    ("another server in the report",
     "            || matches!(&v.reported, Some(Reported::Transition(t)) if !t.on.is_empty() && t.on != v.by)\n", "",
     NAMES, ACCEPTED),
    ("another sender of the disk", 'return Err(malformed("strict disk sender differs from reporter"));', "", NAMES,
     ACCEPTED),
    ("the Linux that claimed speaks", STILL, "if now != r.said {",
     "rescue:the_linux_that_claimed_may_speak_before_its_rescue_ends", LOCKED_OUT),
    ("word of a run that was given up",
     "|| (m.on.is_none() && matches!(&v.reported, Some(Reported::Transition(t)) if t.to() != Phase::Stopped))", "",
     GIVEN_UP, "Done("),
    ("given up under the old number", "(r.epoch, r.boot) = (epoch, 0);", "r.boot = 0;", GIVEN_UP, "left: (2, 0)"),
    ("made strict while it runs", "adoptable(m)?;", "", ADOPTED, ACCEPTED),
    ("any machine made strict", "if strict(by) && m.recovery.is_none() && legacy {",
     "if strict(by) && m.recovery.is_none() {", ADOPTED, ACCEPTED),
    ("answered during a rescue", "_ if r.restore_required && r.takeover_digest.is_none() => {", "_ if false => {",
     WHOSE, "opened its disks"),
    ("a copy of a number moved past", "Some(_) if r.epoch != epoch => {", "Some(_) if false => {",
     "rescue:a_copy_of_an_owner_number_a_rescue_moved_past_is_not_told_ours", "right: Over"),
    ("a label value is not escaped", "word.replace('\\'', \"'\\\\''\")", "word.to_string()",
     "rescue:the_help_to_adopt_a_running_machine_quotes_its_labels", "not escaped"),
    ("a control label is not left out", "let how = if printable {", "let how = if true {",
     "rescue:the_help_to_adopt_a_running_machine_quotes_its_labels", "control character"),
    ("another Linux at the take-over", CLAIMED, "    let carry", AGAIN, ACCEPTED),
    ("another Linux of the same server", STILL,
     "if grant.from != grant.to && now != grant.boot && now != r.said {", AGAIN, ACCEPTED),
    ("another server is not asked", STILL, "if grant.from == grant.to && now != grant.boot && now != r.said {",
     RESTARTED, CHANGED),
    ("another server at the take-over", CLAIMED,
     "    if grant.from == grant.to {\n        still_claimed(state, r, grant)?;\n    }\n    let carry",
     RESTARTED, CHANGED),
    ("another server at the end", FINISHED,
     "    if grant.from == grant.to {\n        still_claimed(state, r, grant)?;\n    }\n"
     "    change_machine(state, &c.machine", RESTARTED, CHANGED),
    ("the Linux before, same Linux", STILL, BEFORE, "rescue:a_linux_that_has_said_nothing_may_claim_again", LOCKED_OUT),
    ("the Linux before, next Linux", STILL, BEFORE, NEXT, LOCKED_OUT),
    ("a late word of the Linux before", FOLLOWED, "", LATE, LOCKED_OUT),
    ("a late stop of the Linux before", FOLLOWED, "", "rescue:a_late_stop_does_not_end_the_run_of_the_linux_two_after",
     ACCEPTED),
    ("a late word after a newer one", FOLLOWED, "",
     "rescue:a_late_word_of_the_linux_before_does_not_take_back_the_word_of_the_next",
     "the server that had the machine is alive"),
    ("a late word, with one strict machine", "strict_machines != 0\n        && state",
     "strict_machines > 1\n        && state",
     LATE, LOCKED_OUT),
    ("a server that another one followed is not heard", "c.to == node && c.previous_boot", "c.previous_boot", HEARD,
     NOT_THE_OWNER),
    ("a Linux that claims once more is not heard", "c.previous_boot == linux && c.boot != linux",
     "c.previous_boot == linux", HEARD, NOT_THE_OWNER),
    ("what was said at the claim", "            r.said = said;\n", "", NEXT, LOCKED_OUT),
    ("a strict label is replaced", "if strict(by) && m.recovery.is_none() && legacy {", "if true {",
     "rescue:a_strict_machine_does_not_lose_its_recovery_label_even_stopped", ACCEPTED),
    ("won and not opened yet", "Some(_) if r.restore_required => {", "Some(_) if false => {", WHOSE, "home: ["),
    ("another Linux of this server", "Some(_) if r.boot != linux || linux == 0 =>", "Some(_) if linux == 0 =>", WHOSE,
     "Ours"),
    ("asked without a number", "if r.boot != linux || linux == 0 =>", "if r.boot != linux =>", WHOSE,
     "asked as 0: Ours"),
    ("run that is over", "_ if r.boot == 0 && !runs => Whose::Over,", "",
     "rescue:a_machine_that_was_stopped_given_up_or_removed_runs_on_no_server", "right: [Over, Over, Over]"),
    ("word of an older program", "known.incarnation < said.incarnation", "true",
     "rescue:a_program_that_ended_does_not_speak_for_the_linux_after_it", CHANGED),
    ("program that did not say its Linux", "linux.is_none()\n            || ", "", RESTART, CHANGED),
    ("report of another Linux", "r.boot != 0 && r.boot != linux && !stopped_after(m, r, linux, v)", "false", RESTART,
     CHANGED),
    ("stopped under the old number", "(r.epoch.checked_add(1), 0)", "(Some(r.epoch), 0)", STOPPED, "left: (1, 22)"),
]
SECOND = []


def main():
    with tempfile.TemporaryDirectory(dir=root.parent) as folder:
        copy = Path(folder) / "virtax"
        shutil.copytree(root.parent / "virtax", copy, ignore=shutil.ignore_patterns("target", "node_modules"))
        fast = [f"--config=profile.test.package.virtax-cluster.{said}" for said in ("opt-level=0", "debug=0")]

        def tests(program, *names):
            return cargo(copy, *fast, "-p", "virtax-cluster", "--test", program, "--", *names)

        def cases(rules):
            return [(name, "rescue", *rest) for name, *rest in rules]
        go_through(sys.argv[1:], cases(FIRST), cases(SECOND), ["rescue"],
                   lambda _: copy / "cluster/src/apply/rescue.rs", tests)


if __name__ == "__main__":
    main()
