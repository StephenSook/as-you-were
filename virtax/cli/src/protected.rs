use virtax_control_api::cluster::{Protection, Unprotected, protection::Answer};

/// Whether the machines of a worker would go on after a crash of its server,
/// in one line whose first word is the answer: "yes" when all of them would,
/// and with no other word before it when one would not or it is not known. It
/// ends with how long ago the worker asked its machines, rounded up, and a yes
/// also with how many they are: whoever knows of one more sees that it is not
/// meant.
pub fn line(protection: &Protection) -> String {
    let asked = protection.asked_ms_ago;
    let asked = asked.map(|ago| format!("asked {} s ago", ago.div_ceil(1_000)));
    let of = (protection.answer() == Answer::Yes).then(|| match protection.machines {
        0 => String::from("no machine there"),
        1 => String::from("1 machine"),
        all => format!("{all} machines"),
    });
    let more: Vec<String> = [of, asked].into_iter().flatten().collect();
    match &more[..] {
        [] => answer(protection),
        more => format!("{} ({})", answer(protection), more.join(", ")),
    }
}

fn answer(protection: &Protection) -> String {
    let because = protection.because.join("; ");
    match Answer::try_from(protection.answer) {
        Ok(Answer::Yes) => String::from("yes"),
        Ok(Answer::No) if protection.unprotected.is_empty() => format!("no, because {because}"),
        Ok(Answer::No) => {
            let all = protection.machines;
            let ended = protection.unprotected.len();
            let which: Vec<String> = protection.unprotected.iter().map(one).collect();
            let which = which.join(", ");
            let machines = if all == 1 { "machine" } else { "machines" };
            format!("no, because {ended} of {all} {machines} would end: {which}")
        }
        Ok(Answer::NotKnown) => format!("not known, because {because}"),
        Err(_) => String::from(
            "not known, because the control node gives an answer that this vx does not know",
        ),
    }
}

/// A machine by its name, or by its id when it has none, and why it would end.
fn one(machine: &Unprotected) -> String {
    let name = match machine.name.as_str() {
        "" => &machine.machine,
        name => name,
    };
    format!("{name} ({})", machine.because.join("; "))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn said(answer: Answer, because: &[&str]) -> Protection {
        Protection {
            answer: answer.into(),
            because: because.iter().map(|why| String::from(*why)).collect(),
            machines: 3,
            ..Default::default()
        }
    }

    fn would_end(name: &str, because: &[&str]) -> Unprotected {
        Unprotected {
            machine: "mch_7".into(),
            name: name.into(),
            because: because.iter().map(|why| String::from(*why)).collect(),
        }
    }

    #[test]
    fn the_answer_comes_first_and_then_every_reason() {
        assert_eq!(line(&said(Answer::Yes, &[])), "yes (3 machines)");
        assert_eq!(
            line(&said(Answer::No, &["a card is unknown", "no room"])),
            "no, because a card is unknown; no room"
        );
        assert_eq!(
            line(&said(
                Answer::NotKnown,
                &["this server did not answer within 1 s"]
            )),
            "not known, because this server did not answer within 1 s"
        );
    }

    #[test]
    fn how_old_the_word_is_comes_last() {
        for (answer, because, wanted) in [
            (Answer::Yes, &[][..], "yes (3 machines, asked 7 s ago)"),
            (
                Answer::NotKnown,
                &["web changed since it was asked"],
                "not known, because web changed since it was asked (asked 7 s ago)",
            ),
        ] {
            let mut said = said(answer, because);
            for ago in [6_001, 7_000] {
                said.asked_ms_ago = Some(ago);
                assert_eq!(line(&said), wanted);
            }
        }
    }

    #[test]
    fn a_yes_says_of_how_many_machines_it_is() {
        let mut yes = said(Answer::Yes, &[]);
        yes.asked_ms_ago = Some(1);
        for (machines, wanted) in [
            (0, "yes (no machine there, asked 1 s ago)"),
            (1, "yes (1 machine, asked 1 s ago)"),
        ] {
            yes.machines = machines;
            assert_eq!(line(&yes), wanted);
        }
    }

    #[test]
    fn a_no_for_some_machines_names_each() {
        let mut no = said(Answer::No, &["db was not asked yet"]);
        no.unprotected = vec![would_end("web", &["its disk is full", "no room"])];
        assert_eq!(
            line(&no),
            "no, because 1 of 3 machines would end: web (its disk is full; no room)"
        );
        no.unprotected.push(would_end("", &["no room"]));
        assert_eq!(
            line(&no),
            "no, because 2 of 3 machines would end: web (its disk is full; no room), mch_7 (no room)"
        );
        no.unprotected.truncate(1);
        no.machines = 1;
        assert!(line(&no).starts_with("no, because 1 of 1 machine would end: web ("));
    }

    #[test]
    fn an_answer_that_is_empty_or_new_is_no_yes() {
        assert!(line(&Protection::default()).starts_with("not known"));
        let mut new = said(Answer::Yes, &[]);
        new.answer = 9;
        assert!(line(&new).starts_with("not known, because the control node"));
    }
}
