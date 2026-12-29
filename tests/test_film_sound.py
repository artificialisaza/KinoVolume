"""The film's sound follows its pictures, once somebody turned it on.  Nothing is played here."""

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtMultimedia import QMediaPlayer

from ui.widgets import film_sound
from ui.widgets.transport_bar import TransportBar
from utils.settings import load_setting


class Player(QObject):
    """Does what Qt's player would, without a loudspeaker."""

    mediaStatusChanged = Signal(object)
    errorOccurred = Signal(object, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.at, self.playing, self.rate, self.file, self.asked = 0, False, 1, "", []
        self.audio = True

    def setSource(self, url):
        self.file = url.toLocalFile()

    def setPosition(self, at):
        self.at = at
        self.asked.append(at)

    def position(self):
        return self.at

    def setPlaybackRate(self, rate):
        self.rate = rate

    def play(self):
        self.playing = True

    def pause(self):
        self.playing = False

    def hasAudio(self):
        return self.audio


@pytest.fixture
def made(monkeypatch):
    players = []
    monkeypatch.setattr(film_sound, "_make_player",
                        lambda parent: players.append(Player(parent)) or players[-1])
    now = SimpleNamespace(seconds=100.0)
    monkeypatch.setattr(film_sound, "time", SimpleNamespace(monotonic=lambda: now.seconds))
    players_and_clock = SimpleNamespace(players=players, clock=now)
    return players_and_clock


@pytest.fixture
def sound(made):
    bar = TransportBar()
    sound = film_sound.FilmSound(bar, "here")
    sound.bar = bar
    sound.set_film("/films/one.mp4", 25)
    yield sound
    sound.close()


def test_nothing_is_opened_before_it_is_turned_on(sound, made):
    sound.play(50, 1.0, True)
    sound.follow(51)
    sound.pause()
    assert made.players == []


def test_it_begins_with_the_picture_and_is_put_right(sound, made):
    sound.bar.buttons["sound"].click()
    assert load_setting("sound_on_here") is True and made.players == []
    sound.play(50, 0.5, True)
    (player,) = made.players
    assert (player.file, player.at) == ("/films/one.mp4", 2000)
    assert (player.rate, player.playing) == (.5, True)
    made.clock.seconds += 1
    sound.follow(80)                                    # the loudspeaker isn't awake yet
    assert player.asked == [2000]
    player.at = 3300                                    # 0.1 s apart: nobody hears that
    sound.follow(80)
    assert player.asked == [2000]
    player.at = 2900
    sound.follow(80)
    assert player.asked == [2000, 3200]
    player.at = 2900
    sound.follow(81)                                    # not again at once
    assert player.asked == [2000, 3200]
    made.clock.seconds += 1
    player.at = 9000
    sound.follow(10)                                    # In to Out begins again
    assert player.asked[-1] == 400
    sound.pause()
    assert not player.playing


def test_turning_it_on_and_off_in_the_middle(sound, made):
    sound.play(0, 1.0, True)
    sound.follow(100)
    sound.bar.buttons["sound"].click()
    (player,) = made.players
    assert player.playing and player.at == 4000
    sound.bar.buttons["sound"].click()
    assert not player.playing
    sound.bar.buttons["sound"].click()
    sound.play(100, 1.0, False)                         # backwards is silent
    assert not player.playing


def test_another_film_and_silent_ones(sound, made):
    said = []
    sound.silent.connect(said.append)
    sound.bar.buttons["sound"].click()
    sound.play(0, 1.0, True)
    (player,) = made.players
    sound.set_film("/films/two.mp4", 10)
    assert player.file == "" and not player.playing
    player.audio = False
    sound.play(20, 1.0, True)
    assert player.file == "/films/two.mp4" and player.at == 2000
    player.mediaStatusChanged.emit(QMediaPlayer.LoadedMedia)
    assert said == ["This film has no sound"]
    sound.set_film(None, 0)
    sound.play(0, 1.0, True)
    assert player.file == ""


def test_the_choice_is_remembered(sound):
    sound.bar.buttons["sound"].click()
    again = film_sound.FilmSound(TransportBar(), "here")
    elsewhere = film_sound.FilmSound(TransportBar(), "there")
    assert again._button.isChecked() and not elsewhere._button.isChecked()
