"""Create panel: pictures, music and stories, each saved with a note of who made it."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QPushButton, QSpinBox, QSplitter,
                               QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

import wb_create
from wb_common import open_path, run_in_background
from wb_settings import Settings

SUFFIX = {"image": "*.png", "music": "*.wav", "story": "*.md", "song": "*.mp3", "movie": "*.mp4"}


class CreatorPage(QWidget):
    """One kind of creation: a request form on top, earlier creations on the left, the result on the right."""

    def __init__(self, s: Settings, status, kind: str, placeholder: str):
        super().__init__()
        self.s, self.status, self.kind = s, status, kind
        self.busy = False
        self.idea = QPlainTextEdit()
        self.idea.setPlaceholderText(placeholder)
        self.idea.setMaximumHeight(70)
        self.options = QHBoxLayout()
        self.go = QPushButton("Create")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.create)
        self.state = QLabel("")
        self.state.setObjectName("muted")

        self.gallery = QListWidget()
        self.gallery.currentItemChanged.connect(lambda item, _: self.show(Path(item.data(Qt.UserRole))) if item else None)
        open_folder = QPushButton("Open folder")
        open_folder.clicked.connect(lambda: open_path(wb_create.folder(self.s, self.kind)))
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel("Made earlier"))
        lv.addWidget(self.gallery, 1)
        lv.addWidget(open_folder)

        self.view = self.make_view()
        self.credit = QLabel("")
        self.credit.setWordWrap(True)
        self.credit.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.credit.setStyleSheet("color: #d4af37;")
        self.open_btn = QPushButton("Open")
        self.open_btn.clicked.connect(lambda: self.path and open_path(self.path))
        self.path: Path | None = None
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(self.view, 1)
        rv.addWidget(self.credit)
        row = QHBoxLayout()
        row.addWidget(self.open_btn)
        row.addStretch()
        rv.addLayout(row)

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([260, 840])

        # where new creations of this kind go: any folder or drive, chosen before creating
        self.save_in = QLabel()
        self.save_in.setTextInteractionFlags(Qt.TextSelectableByMouse)
        change = QPushButton("Change folder…")
        change.setToolTip(f"Save new {wb_create.KIND_WORDS[kind]} in another folder or on another drive")
        change.clicked.connect(self.pick_folder)
        default = QPushButton("Default")
        default.setToolTip(f"Back to {wb_create.default_folder(s, kind)}")
        default.clicked.connect(lambda: self.set_folder(""))
        self.save_row = QHBoxLayout()
        for w in (QLabel("Save in:"), self.save_in, change, default):
            self.save_row.addWidget(w)
        self.save_row.addStretch()
        self._show_folder()

        top = QHBoxLayout()
        top.addWidget(self.idea, 1)
        top.addWidget(self.go)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addLayout(self.options)
        lay.addLayout(self.save_row)
        lay.addWidget(self.state)
        lay.addWidget(split, 1)

    # ---- where new creations go ---------------------------------------------------------------------
    def _show_folder(self):
        self.save_in.setText(f"<b>{wb_create.folder(self.s, self.kind)}</b>")
        self.save_in.setToolTip(f"New {wb_create.KIND_WORDS[self.kind]} are saved here; older ones in other "
                                "folders stay in the list")

    def pick_folder(self):
        from PySide6.QtWidgets import QFileDialog
        d = QFileDialog.getExistingDirectory(self, f"Save {wb_create.KIND_WORDS[self.kind]} in",
                                             str(wb_create.folder(self.s, self.kind)))
        if d:
            self.set_folder(d)

    def set_folder(self, path: str):
        if path:
            p, why = wb_create.check_folder(path)
            if not p:
                self.state.setText(f"<span style='color:#ff8a80'>Can't save there: {why}</span>")
                return
            path = str(p)
        wb_create.set_folder(self.s, self.kind, path)
        try:
            self.s.save()
        except OSError:
            pass
        self._show_folder()
        self.refresh()
        self.state.setText(f"New {wb_create.KIND_WORDS[self.kind]} are saved in {wb_create.folder(self.s, self.kind)}")

    # subclasses: make_view, show_content, work
    def make_view(self) -> QWidget:
        return QTextBrowser()

    def refresh(self, select: Path | None = None):
        self.gallery.blockSignals(True)
        self.gallery.clear()
        found = [p for d in wb_create.folders(self.s, self.kind) for p in d.glob(SUFFIX[self.kind])]
        for p in sorted(found, key=lambda p: p.name, reverse=True):  # names start with the date and time
            rec = wb_create.load_record(p)
            item = QListWidgetItem(f"{p.stem[:8]} {p.stem[9:11]}:{p.stem[11:13]}  {(rec.request if rec else p.stem)[:60]}")
            item.setData(Qt.UserRole, str(p))
            self.gallery.addItem(item)
            if select and p == select:
                self.gallery.setCurrentItem(item)
        self.gallery.blockSignals(False)
        if select:
            self.show(select)

    def show(self, path: Path):
        self.path = path
        rec = wb_create.load_record(path)
        self.credit.setText(rec.credit().replace("\n", "<br>") if rec else "No record of who made this.")
        self.show_content(path)

    def create(self):
        idea = self.idea.toPlainText().strip()
        if not idea or self.busy:
            return
        self.busy = True
        self.go.setEnabled(False)
        self.state.setText("Starting…")

        def done(made):
            self.status(f"Made by {made.by}")
            self.state.setText(f"Saved {made.path.name}")
            self.refresh(select=made.path)

        def finished():
            self.busy = False
            self.go.setEnabled(True)

        run_in_background(self.work, idea, on_progress=self.state.setText, on_result=done,
                          on_error=lambda e: self.state.setText(f"<span style='color:#ff8a80'>Error: {e}</span>"),
                          on_done=finished)


class ImagePage(CreatorPage):
    def __init__(self, s, status):
        super().__init__(s, status, "image", "Describe a picture, in English or Swedish: “a fox reading a book by a "
                                             "campfire, watercolour”")
        self.size = QComboBox()
        self.size.addItems(list(wb_create.SIZES))
        self.improve = QCheckBox("Improve my description first")
        self.improve.setChecked(True)
        self.online = QCheckBox("May use online AI")
        self.online.setChecked(s.online_mode != "off")
        for w in (QLabel("Shape"), self.size, self.improve, self.online):
            self.options.addWidget(w)
        self.options.addStretch()
        self.refresh()

    def make_view(self):
        self.picture = QLabel("Your picture appears here.")
        self.picture.setAlignment(Qt.AlignCenter)
        self.picture.setMinimumHeight(300)
        return self.picture

    def show_content(self, path):
        pix = QPixmap(str(path))
        self.picture.setPixmap(pix.scaled(self.picture.width(), self.picture.height(), Qt.KeepAspectRatio,
                                          Qt.SmoothTransformation))

    def work(self, idea, emit):
        return wb_create.make_image(self.s, idea, self.size.currentText(), self.improve.isChecked(),
                                    online=self.online.isChecked(), emit=emit)


class MusicPage(CreatorPage):
    def __init__(self, s, status):
        super().__init__(s, status, "music", "Describe the music: “calm lo-fi beat with piano and rain”, "
                                             "“epic orchestral battle theme”")
        self.seconds = QSpinBox(minimum=3, maximum=30, value=15)
        self.seconds.setSuffix(" seconds")
        self.improve = QCheckBox("Improve my description first")
        self.improve.setChecked(True)
        for w in (QLabel("Length"), self.seconds, self.improve):
            self.options.addWidget(w)
        self.options.addStretch()
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.refresh()

    def make_view(self):
        box = QWidget()
        v = QVBoxLayout(box)
        self.music_info = QTextBrowser()
        play = QPushButton("▶ Play")
        play.clicked.connect(lambda: self.player.play())
        stop = QPushButton("■ Stop")
        stop.clicked.connect(lambda: self.player.stop())
        row = QHBoxLayout()
        row.addWidget(play)
        row.addWidget(stop)
        row.addStretch()
        v.addLayout(row)
        v.addWidget(self.music_info, 1)
        return box

    def show_content(self, path):
        rec = wb_create.load_record(path)
        self.player.stop()
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        d = rec.details if rec else {}
        self.music_info.setMarkdown(f"**{path.name}**\n\nYour idea: {rec.request if rec else ''}\n\n"
                                    f"Played to the model as: *{d.get('description', '')}*\n\n"
                                    f"{d.get('seconds', '?')} seconds at {d.get('sample_rate', '?')} Hz")

    def work(self, idea, emit):
        return wb_create.make_music(self.s, idea, self.seconds.value(), self.improve.isChecked(), emit=emit)

    def shutdown(self):
        self.player.stop()


class _Toggle(QPushButton):
    """An on/off button that says which it is ("Music: on")."""

    def __init__(self, name: str, on: bool, tip: str = ""):
        super().__init__()
        self.name = name
        self.setCheckable(True)
        self.setToolTip(tip)
        self.toggled.connect(self._label)
        self.setChecked(on)
        self._label(on)

    def _label(self, on: bool):
        self.setText(f"{self.name}: {'on' if on else 'off'}")
        self.setStyleSheet("" if on else "color: #8a94a6;")


class PlayerMixin:
    """Play / Stop buttons over a text panel, for songs and movies."""

    def _player(self, video: bool) -> QWidget:
        from PySide6.QtMultimediaWidgets import QVideoWidget
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        if video:
            self.video_out = QVideoWidget()
            self.video_out.setMinimumHeight(280)
            self.player.setVideoOutput(self.video_out)
            v.addWidget(self.video_out, 3)
        play = QPushButton("▶ Play")
        play.clicked.connect(lambda: self.player.play())
        pause = QPushButton("❚❚ Pause")
        pause.clicked.connect(lambda: self.player.pause())
        stop = QPushButton("■ Stop")
        stop.clicked.connect(lambda: self.player.stop())
        row = QHBoxLayout()
        for b in (play, pause, stop):
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        self.info = QTextBrowser()
        v.addWidget(self.info, 2)
        return box

    def _load(self, path: Path):
        self.player.stop()
        self.player.setSource(QUrl.fromLocalFile(str(path)))

    def shutdown(self):
        self.player.stop()


class SongPage(PlayerMixin, CreatorPage):
    def __init__(self, s, status):
        super().__init__(s, status, "song", "What is the song about? “a happy summer song about the archipelago”, "
                                            "“en vaggvisa om månen”")
        self.style = QLineEdit()
        self.style.setPlaceholderText("style (optional), e.g. pop, acoustic guitar, female vocal, 110 BPM")
        self.length = QComboBox()
        import wb_song
        self.length.addItems(list(wb_song.LENGTHS))
        self.language = QComboBox()
        self.language.addItems(["English", "Swedish"])
        self.own = QCheckBox("I wrote the lyrics")
        self.online = QCheckBox("May use online AI")
        self.online.setToolTip("Let an online AI write the lyrics while it has tokens; the singing is always made here")
        for w in (self.style, self.length, self.language, self.own, self.online):
            self.options.addWidget(w)
        self.lyrics = QPlainTextEdit()
        self.lyrics.setPlaceholderText("Your lyrics, with the parts marked:\n[Verse 1]\n…\n[Chorus]\n…")
        self.lyrics.setMaximumHeight(140)
        self.lyrics.hide()
        self.own.toggled.connect(self.lyrics.setVisible)
        self.layout().insertWidget(2, self.lyrics)
        ok, why = wb_song.installed()
        if not ok:
            self.state.setText(f"<span style='color:#ff8a80'>{why}.</span>")
        self.refresh()

    def make_view(self):
        return self._player(video=False)

    def show_content(self, path):
        self._load(path)
        rec = wb_create.load_record(path)
        d = rec.details if rec else {}
        lyrics = str(d.get("lyrics", "")).replace("\n", "  \n")
        self.info.setMarkdown(f"## {d.get('title', path.stem)}\n\n*{d.get('style', '')}*  \n"
                              f"{d.get('language', '')} · {d.get('seconds', '?')} s"
                              f"{' · ' + str(d['bpm']) + ' BPM' if d.get('bpm') else ''}"
                              f"{' · ' + str(d['key']) if d.get('key') else ''}\n\n{lyrics}")

    def work(self, idea, emit):
        import wb_song
        return wb_song.make_song(self.s, idea, self.style.text().strip(), self.language.currentText(),
                                 self.length.currentText(),
                                 own_lyrics=self.lyrics.toPlainText() if self.own.isChecked() else "",
                                 online=True if self.online.isChecked() else None, emit=emit)


class MoviePage(PlayerMixin, CreatorPage):
    def __init__(self, s, status):
        super().__init__(s, status, "movie", "What is the movie about? “a lighthouse keeper who befriends a lost "
                                             "whale”, “en katt som reser till månen”")
        import wb_movie
        self.length = QComboBox()
        self.length.addItems(list(wb_movie.LENGTHS))
        self.look = QComboBox()
        self.look.addItems(wb_movie.STYLES)
        self.language = QComboBox()
        self.language.addItems(["English", "Swedish"])
        self.language.setToolTip("Language of the narration and subtitles")
        self.online = QCheckBox("May use online AI")
        self.online.setToolTip("Screenplay and pictures online while tokens last; otherwise all made here")
        for w in (self.length, self.look, self.language, self.online):
            self.options.addWidget(w)
        self.options.addStretch()

        self.engine = QComboBox()
        self.engine.setToolTip("Which video model animates the scenes (Settings → Folders → Video models)")
        self.save_row.addWidget(QLabel("Animation:"))
        self.save_row.addWidget(self.engine)
        self._fill_engines()
        self.engine.currentIndexChanged.connect(self._engine_chosen)

        # on/off switches in a row of their own
        import wb_video
        has_video, why = wb_video.installed()
        self.narration = _Toggle("Narration", True, "A narrator reads the story aloud. Off: no voice (a silent "
                                 "film asked for in the request has none either)")
        self.subs = _Toggle("Subtitles", True, "The narration as text at the bottom of the picture "
                            "(a silent film always shows its title cards)")
        self.music = _Toggle("Music", True, "Background music by MusicGen under the whole film")
        # Every movie is animated (the characters act); stills with voices over them are not a movie, so
        # there is no switch for it. Kept as a hidden, always-on toggle for the code that reads it.
        self.moving = _Toggle("Moving scenes", True, "")
        self.moving.hide()
        if not has_video:
            self.go.setEnabled(False)
            self.go.setToolTip(why)
        self.voices = _Toggle("Character voices", s.movie_dialogue,
                              "The characters speak their lines, each with a voice of their own")
        self.effects = _Toggle("Sound effects", s.movie_effects,
                               "Ambience and sound effects for every scene by AudioLDM 2 on this PC "
                               "(install it with install-sound-maker.ps1)")
        self.lookup = _Toggle("Look it up on the web", s.movie_research,
                              "Search the web for what the idea names (a game, a creature, a place) so the "
                              "screenplay gets the looks and sounds right")
        self.review = _Toggle("Check the screenplay first", True,
                              "Write the screenplay, let you read and change it, and film it when you say so")
        self.review.toggled.connect(lambda on: self.go.setText("Write screenplay" if on else "Create"))
        self.go.setText("Write screenplay")
        toggles = QHBoxLayout()
        for w in (self.narration, self.voices, self.effects, self.music, self.subs, self.lookup, self.review):
            toggles.addWidget(w)
        toggles.addStretch()
        self.layout().insertLayout(2, toggles)

        # the screenplay to check and change before filming
        self.play_box = QWidget()
        pv = QVBoxLayout(self.play_box)
        pv.setContentsMargins(0, 0, 0, 0)
        self.play_note = QLabel("")
        self.play_note.setWordWrap(True)
        self.play_text = QPlainTextEdit()
        self.play_text.setMinimumHeight(260)
        film = QPushButton("🎬 Film it")
        film.setObjectName("primary")
        film.clicked.connect(self.film)
        again = QPushButton("Write again")
        again.clicked.connect(self.create)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self._close_play)
        row = QHBoxLayout()
        for b in (film, again, cancel):
            row.addWidget(b)
        row.addStretch()
        pv.addWidget(self.play_note)
        pv.addWidget(self.play_text, 1)
        pv.addLayout(row)
        self.play_box.hide()
        self.layout().insertWidget(4, self.play_box, 2)
        self._play: dict | None = None      # as written, to compare with the edited text
        self._film_play: dict | None = None  # what work() films next
        self.refresh()

    NOTE = ("<b>The screenplay.</b> Change anything you like, then <b>Film it</b>: the title, <i>Silent: yes</i> "
            "for a silent film, the setting and look, the characters (<i>Character: Name | how they look</i>; "
            "the looks go into every picture; add <i>| male</i>, <i>| girl</i>, <i>| creature</i>… for the voice), "
            "and per scene <i>Who</i>, <i>Picture</i> (what is painted), <i>Motion</i> (what moves), "
            "<i>Narration</i>, <i>Line: Name | what they say</i> (dialogue, one per line) and <i>Sounds</i> "
            "(what is heard). Remove a scene by deleting its lines, add one with "
            "a new <i>Scene</i> line. What the writer took from your request: {wishes}")

    def create(self):
        if not self.review.isChecked():
            self._film_play = None
            return super().create()
        idea = self.idea.toPlainText().strip()
        if not idea or self.busy:
            return
        import wb_movie
        self.busy = True
        self.go.setEnabled(False)
        self.state.setText("Writing the screenplay…")

        def written(play):
            self._play = play
            wishes = "; ".join(str(w.get("wish")) for w in play.get("wishes", []) if isinstance(w, dict)) or "—"
            self.play_note.setText(self.NOTE.format(wishes=wishes))
            self.play_text.setPlainText(wb_movie.play_to_text(play))
            self.play_box.show()
            self.state.setText(f"Screenplay written by {play.get('_by', 'the writing expert')}: check it, then Film it")

        def finished():
            self.busy = False
            self.go.setEnabled(True)

        run_in_background(lambda i, emit: wb_movie.write_screenplay(
            self.s, i, self.length.currentText(), self.look.currentText(), self.language.currentText(),
            online=True if self.online.isChecked() else None, emit=emit, dialogue=self.voices.isChecked(),
            research=self.lookup.isChecked()),
            idea, on_progress=self.state.setText, on_result=written,
            on_error=lambda e: self.state.setText(f"<span style='color:#ff8a80'>Error: {e}</span>"),
            on_done=finished)

    def film(self):
        import wb_movie
        if self.busy or self._play is None:
            return
        text = self.play_text.toPlainText()
        try:
            play = wb_movie.text_to_play(text, self._play)
        except ValueError as e:
            self.state.setText(f"<span style='color:#ff8a80'>The screenplay: {e}</span>")
            return
        play["_checked"] = True
        play["_edited"] = text.strip() != wb_movie.play_to_text(self._play).strip()
        self._film_play = play
        self._close_play()
        super().create()  # films it: work() picks up _film_play

    # ---- which model animates it -------------------------------------------------------------------
    def _fill_engines(self):
        import wb_video
        self.engine.blockSignals(True)
        self.engine.clear()
        import dataclasses
        best = wb_video.engine_of(dataclasses.replace(self.s, video_engine="auto"))
        self.engine.addItem(f"Best installed ({best.label})", "auto")
        self.engine.setItemData(0, "LTX-2 if installed, then Wan 2.2, then LTX-Video 2B", Qt.ToolTipRole)
        for key, e in wb_video.ENGINES.items():
            ok, why = wb_video.installed(key, self.s)
            self.engine.addItem(e.label + ("" if ok else " (not installed)"), key)
            self.engine.model().item(self.engine.count() - 1).setEnabled(ok)
            self.engine.setItemData(self.engine.count() - 1, e.about if ok else why, Qt.ToolTipRole)
        i = self.engine.findData(self.s.video_engine)
        self.engine.setCurrentIndex(max(i, 0))
        self.engine.blockSignals(False)

    def _engine_chosen(self):
        self.s.video_engine = self.engine.currentData() or "auto"
        try:
            self.s.save()
        except OSError:
            pass

    def _close_play(self):
        self.play_box.hide()
        if not self.busy:
            self.state.setText("")

    def make_view(self):
        return self._player(video=True)

    def show_content(self, path):
        self._load(path)
        rec = wb_create.load_record(path)
        d = rec.details if rec else {}
        scenes = "\n".join(f"{i}. {sc.get('narration', '')}" for i, sc in enumerate(d.get("scenes", []), 1))
        self.info.setMarkdown(f"## {d.get('title', path.stem)}\n\n{d.get('style', '')} · {d.get('language', '')} · "
                              f"{d.get('seconds', '?')} s · narrator {d.get('voice', '?')}"
                              + (f" · {len(d['cast'])} character voices" if d.get("cast") else "")
                              + (" · sound effects" if d.get("effects") else "") + f"\n\n{scenes}\n\n"
                              f"Scene pictures, narration and subtitles: folder *{d.get('folder', '')}*")

    def work(self, idea, emit):
        import wb_movie
        play, self._film_play = self._film_play, None
        return wb_movie.make_movie(self.s, idea, self.length.currentText(), self.look.currentText(),
                                   self.language.currentText(), self.subs.isChecked(), self.music.isChecked(),
                                   online=True if self.online.isChecked() else None, emit=emit,
                                   moving=self.moving.isChecked(), play=play, narration=self.narration.isChecked(),
                                   dialogue=self.voices.isChecked(), effects=self.effects.isChecked(),
                                   research=self.lookup.isChecked())


class StoryPage(CreatorPage):
    def __init__(self, s, status):
        super().__init__(s, status, "story", "What is the story about? “a robot who is afraid of the dark”, "
                                             "“en drake som vill bli kock”")
        self.genre = QLineEdit()
        self.genre.setPlaceholderText("genre, e.g. fantasy, children's, mystery")
        self.length = QComboBox()
        self.length.addItems(list(wb_create.LENGTHS))
        self.length.setCurrentIndex(1)
        self.language = QComboBox()
        self.language.addItems(["English", "Swedish"])
        self.cover = QCheckBox("Cover picture")
        self.online = QCheckBox("May use online AI")
        self.online.setToolTip("Long stories go online by themselves while tokens last; tick to send this one too")
        for w in (self.genre, self.length, self.language, self.cover, self.online):
            self.options.addWidget(w)
        self.refresh()

    def show_content(self, path):
        self.view.setSearchPaths([str(path.parent.parent / "Images")])
        self.view.setMarkdown(path.read_text(encoding="utf-8"))

    def work(self, idea, emit):
        return wb_create.make_story(self.s, idea, self.genre.text().strip(), self.length.currentText(),
                                    self.language.currentText(), online=True if self.online.isChecked() else None,
                                    cover=self.cover.isChecked(), emit=emit)


class CreateTab(QWidget):
    def __init__(self, settings: Settings, status):
        super().__init__()
        title = QLabel("Create")
        title.setObjectName("title")
        ok, gpu = wb_create.cuda_ready()
        intro = QLabel("Pictures, music, songs, stories and movies. Pictures go to an online image AI while it has "
                       "tokens, otherwise SDXL-Turbo paints them here; music is made here with MusicGen; songs are "
                       "sung here by ACE-Step from lyrics the writing expert writes; stories are written by the "
                       "writing expert, long ones online; movies are painted, narrated and scored scene by scene. "
                       "Each one says who made it. "
                       + (f"Graphics card: {gpu}." if ok else f"<span style='color:#ff8a80'>{gpu}.</span>"))
        intro.setWordWrap(True)
        self.pages = QTabWidget()
        self.image = ImagePage(settings, status)
        self.music = MusicPage(settings, status)
        self.song = SongPage(settings, status)
        self.story = StoryPage(settings, status)
        self.movie = MoviePage(settings, status)
        self.pages.addTab(self.image, "Picture")
        self.pages.addTab(self.music, "Music")
        self.pages.addTab(self.song, "Song")
        self.pages.addTab(self.story, "Story")
        self.pages.addTab(self.movie, "Movie")
        lay = QVBoxLayout(self)
        lay.addWidget(title)
        lay.addWidget(intro)
        lay.addWidget(self.pages, 1)
        wb_create.configure(settings, on_made=self.on_made)

    def on_made(self, made):
        """A creation from the assistant (another thread): refresh the list on the GUI thread."""
        from PySide6.QtCore import QTimer
        page = {"image": self.image, "music": self.music, "story": self.story, "song": self.song,
                "movie": self.movie}[made.kind]
        QTimer.singleShot(0, self, lambda: page.refresh(select=made.path))

    def refresh(self):
        for p in (self.image, self.music, self.song, self.story, self.movie):
            p.refresh()

    def shutdown(self):
        for p in (self.music, self.song, self.movie):
            p.shutdown()
        import wb_song
        wb_song.stop_server()
