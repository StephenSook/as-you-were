"""When a crash of the server that keeps connections alone counts as expected."""
import pytest

import died
import died_alone


def found(way, **more):
    looks, loader = died.of_the_end("interrupt" if way == "unread" else way), []
    if way == "unread":
        why = died_alone.UNREAD + "/raise/hardware: No such file or directory (os error 2)"
        looks = dict(refused=[], unclear=[why], told=[why])
        loader = ["loaded: Linux", died_alone.NOTE + "this kernel has no mce_panicked", "it ended with 0"]
    return dict(dict(way=way, server=1, protected=True, loader=loader, planted=True, named=True, second_linux=way != "hardware",
                     reset_by_hand=False, login_s=9.0, works=True, looks=looks), **more)


@pytest.mark.parametrize("way", died_alone.WAYS)
def test_what_is_expected(way):
    assert died_alone.as_expected(found(way))
    for wrong in (dict(protected=False), dict(planted=False), dict(named=False), dict(works=False), dict(reset_by_hand=True),
                  dict(second_linux=way == "hardware"), dict(second_linux=None)):
        assert not died_alone.as_expected(found(way, **wrong)), wrong


def test_a_loader_that_does_not_find_the_count_says_so_and_loads():
    good = found("unread")
    no_file = good["looks"]["unclear"]
    for wrong in (dict(loader=[]), dict(loader=good["loader"][:2]), dict(loader=good["loader"][::2]),
                  dict(looks=died.of_the_end("interrupt")), dict(looks=dict(refused=[], unclear=no_file, told=[])),
                  dict(looks=dict(refused=["any"], unclear=no_file, told=no_file)), dict(looks=died.of_the_end("nmi"))):
        assert not died_alone.as_expected(dict(good, **wrong)), wrong


def test_the_words_have_to_be_those_of_the_way():
    other = died.of_the_end("interrupt")
    assert not died_alone.as_expected(found("hardware", looks=other))
    assert not died_alone.as_expected(found("interrupt", looks=died.of_the_end("hardware")))
    # Without a word in `raise status` a person hears nothing of it.
    assert not died_alone.as_expected(found("hardware", looks=dict(died.of_the_end("hardware"), told=[])))
