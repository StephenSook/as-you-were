"""When a crash of the server that keeps connections alone counts as expected."""
import pytest

import died
import died_alone


def found(way, **more):
    return dict(dict(way=way, server=1, protected=True, planted=True, named=True, second_linux=way == "interrupt",
                     reset_by_hand=False, login_s=9.0, works=True, looks=died.of_the_end(way)), **more)


@pytest.mark.parametrize("way", died_alone.WAYS)
def test_what_is_expected(way):
    assert died_alone.as_expected(found(way))
    for wrong in (dict(protected=False), dict(planted=False), dict(named=False), dict(works=False), dict(reset_by_hand=True),
                  dict(second_linux=way != "interrupt"), dict(second_linux=None)):
        assert not died_alone.as_expected(found(way, **wrong)), wrong


def test_the_words_have_to_be_those_of_the_way():
    other = died.of_the_end("interrupt")
    assert not died_alone.as_expected(found("hardware", looks=other))
    assert not died_alone.as_expected(found("interrupt", looks=died.of_the_end("hardware")))
    # Without a word in `raise status` a person hears nothing of it.
    assert not died_alone.as_expected(found("hardware", looks=dict(died.of_the_end("hardware"), told=[])))
