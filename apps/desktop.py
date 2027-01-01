import shutil
import sys
import threading
from pathlib import Path

import wx
import wx.adv

ROOT = Path(__file__).resolve().parent
# Windows bundles the skill next to the app; source runs use the repo's scripts.
if not getattr(sys, 'frozen', False):
    sys.path.insert(0, str((ROOT if (ROOT / 'scripts').is_dir() else ROOT.parent) / 'scripts'))
import capture
import engine

NAME = 'Stack Captions'
MAC = sys.platform == 'darwin'
MARK, RANGE = 781, 782


def show_file(path):
    if not wx.LaunchDefaultApplication(str(path)):
        wx.LaunchDefaultBrowser(path.as_uri())


class Tray(wx.adv.TaskBarIcon):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.refresh()
        if not MAC:
            self.Bind(wx.adv.EVT_TASKBAR_LEFT_UP, lambda _: owner.present())

    def refresh(self):
        state = 'busy' if self.owner.busy else 'marked' if self.owner.marks.first else 'idle'
        icon = wx.Icon(str(ROOT / f'icons/{state}.png'), wx.BITMAP_TYPE_PNG)
        self.SetIcon(icon, NAME + ' · ' + self.owner.message.GetLabel())

    def CreatePopupMenu(self):
        f = self.owner
        menu = wx.Menu()

        def item(title, callback, enabled=True):
            entry = menu.Append(wx.ID_ANY, title)
            entry.Enable(enabled)
            menu.Bind(wx.EVT_MENU, lambda e: wx.CallAfter(callback), entry)

        menu.Append(wx.ID_ANY, NAME).Enable(False)
        menu.Append(wx.ID_ANY, f.message.GetLabel()[:65]).Enable(False)
        menu.AppendSeparator()
        item('Enter range…', f.present)
        menu.Append(wx.ID_ANY, 'Mark start / end     Ctrl + Shift + 8').Enable(False)
        menu.Append(wx.ID_ANY, 'Current video        Ctrl + Shift + 9').Enable(False)
        if f.marks.first:
            item('Clear start mark', f.reset, not f.busy)
        menu.AppendSeparator()
        if f.latest:
            item('Open latest PNG', lambda: show_file(f.latest))
        item('Show output folder', f.folder)
        item('Browser setup', f.help)
        menu.AppendSeparator()
        item('Quit', f.quit, not f.busy)
        return menu


class Window(wx.Frame):
    def __init__(self):
        super().__init__(None, title=NAME, style=wx.DEFAULT_FRAME_STYLE & ~(wx.RESIZE_BORDER | wx.MAXIMIZE_BOX))
        self.busy = False
        self.marks = capture.Marks()
        self.current = self.latest = self.server = None
        self.output = Path(wx.StandardPaths.Get().GetUserDir(wx.StandardPaths.Dir_Pictures)) / NAME
        self.Bind(wx.EVT_CLOSE, lambda _: self.Hide())
        self.SetIcon(wx.Icon(str(ROOT / 'icons/idle.png'), wx.BITMAP_TYPE_PNG))
        p = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        dip = self.FromDIP
        width = dip(398)

        def add(widget, gap=10):
            s.Add(widget, 0, wx.EXPAND | wx.TOP, dip(gap))

        def label(text, large=False):
            w = wx.StaticText(p, label=text)
            if large:
                w.SetFont(w.GetFont().Bold().Larger())
            return w

        def row(*controls):
            line = wx.BoxSizer(wx.HORIZONTAL)
            for idx, control in enumerate(controls):
                if idx:
                    line.AddSpacer(dip(12))
                line.Add(control, 1, wx.EXPAND)
            return line

        def button(title, fn):
            w = wx.Button(p, label=title)
            w.Bind(wx.EVT_BUTTON, lambda _: fn())
            return w

        add(label('Capture a video', True), 0)
        add(label('Ctrl + Shift + 8     Mark start, then press again to save\nCtrl + Shift + 9     Enter times for the active video'))
        add(wx.StaticLine(p), 16)
        self.title_line = label('Video link')
        self.title_line.SetMinSize((width, -1))
        self.title_line.SetWindowStyleFlag(wx.ST_ELLIPSIZE_END | wx.ST_NO_AUTORESIZE)
        add(self.title_line, 15)
        self.url = wx.TextCtrl(p, size=(width, -1))
        self.url.SetHint('https://…')
        self.url.Bind(wx.EVT_TEXT, lambda _: self.reset())
        add(self.url, 4)
        add(row(label('Start'), label('End')), 14)
        self.start = wx.TextCtrl(p)
        self.end = wx.TextCtrl(p)
        for control in (self.start, self.end):
            control.SetHint('MM:SS')
        add(row(self.start, self.end), 4)
        self.subs = wx.FilePickerCtrl(p, message='Select timed captions',
            wildcard='Subtitle files (*.srt, *.vtt)|*.srt;*.vtt',
            style=wx.FLP_OPEN | wx.FLP_USE_TEXTCTRL | wx.FLP_FILE_MUST_EXIST)
        add(label('Optional subtitles  ·  SRT or VTT'), 14)
        add(self.subs, 4)
        self.speech = wx.CheckBox(p, label='Use local Whisper if captions are missing')
        if shutil.which('mlx_whisper') or shutil.which('whisper'):
            add(self.speech)
        else:
            self.speech.Hide()
        self.message = label('Ready')
        add(self.message, 16)
        self.build = button('Generate PNG', self.submit)
        self.build.SetDefault()
        add(row(button('Browser setup', self.help), self.build))
        self.fields = (self.url, self.start, self.end, self.subs, self.speech, self.build)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(s, 1, wx.EXPAND | wx.ALL, dip(20))
        p.SetSizerAndFit(outer)
        self.SetClientSize(p.GetBestSize())
        self.Center()
        self.tray = Tray(self)

    def listen(self):
        if MAC:
            for key, char in [(MARK, '8'), (RANGE, '9')]:
                self.Bind(wx.EVT_HOTKEY, self.hotkey, id=key)
                if not self.RegisterHotKey(key, wx.MOD_RAW_CONTROL | wx.MOD_SHIFT, ord(char)):
                    self.error(f'Ctrl + Shift + {char} is unavailable. Check for a shortcut conflict.')
        else:
            try:
                self.server = capture.serve(lambda a, v: wx.CallAfter(self.receive, a, v))
            except OSError:
                self.error('Browser Link port 47638 is unavailable. Check for another running copy.')

    def hotkey(self, event):
        if not self.busy:
            try:
                self.receive('mark' if event.GetId() == MARK else 'range', capture.mac_video())
            except ValueError as exc:
                self.error(str(exc))

    def status(self, text):
        self.message.SetLabel(text)
        self.tray.refresh()

    def reset(self):
        self.marks.first = self.current = None
        self.subs.SetPath('')
        self.title_line.SetLabel('Video link')
        self.status('Ready')

    def receive(self, action, data):
        if self.busy:
            return
        try:
            if 'error' in data:
                raise ValueError(data['error'])
            video = capture.Video(**data)
            if not self.current or self.current.identity() != video.identity():
                self.reset()
            self.current = video
            self.url.ChangeValue(video.page)
            self.title_line.SetLabelText(video.title or 'Video link')
            at = capture.clock(video.time)
            if action == 'mark':
                if self.marks.press(video) is None:
                    self.start.ChangeValue(at)
                    self.end.Clear()
                    self.status(f'Start marked at {at}  ·  Press again to save')
                    return
                self.start.ChangeValue(capture.clock(self.marks.first.time))
                self.end.ChangeValue(at)
                self.submit()
            else:
                first = self.marks.first
                self.start.ChangeValue(capture.clock(first.time) if first else at)
                self.end.ChangeValue(at if first and video.time > first.time else '')
                self.present()
                self.end.SetFocus()
        except (ValueError, TypeError) as exc:
            self.error(str(exc))

    def submit(self):
        if self.busy:
            return
        try:
            video = self.current or capture.Video(self.url.Value.strip())
            bounds = video.interval(self.start.Value, self.end.Value)
            side = self.subs.GetPath() or None
            speech = self.speech.GetValue()
        except ValueError as exc:
            return self.error(str(exc))
        self.busy = True
        self.marks.first = None
        self.status('Starting…')
        for control in self.fields:
            control.Disable()

        def work():
            try:
                result = engine.generate(video, bounds, self.output,
                    lambda msg: wx.CallAfter(self.status, msg), side, speech)
                wx.CallAfter(self.finish, result, None)
            except Exception as exc:
                wx.CallAfter(self.finish, None, str(exc) or 'Could not generate this stack.')
        threading.Thread(target=work, daemon=True).start()

    def finish(self, path, error):
        self.busy = False
        for control in self.fields:
            control.Enable()
        if error:
            self.status('Could not generate PNG')
            self.error(error)
        else:
            self.latest = path
            self.status('Saved to Pictures / Stack Captions')
            show_file(path)

    def present(self):
        self.Show()
        self.Raise()
        if MAC:
            from AppKit import NSApp
            NSApp().activateIgnoringOtherApps_(True)

    def error(self, message):
        self.present()
        wx.MessageBox(message[:700], NAME, wx.OK | wx.ICON_INFORMATION, self)

    def help(self):
        show_file(ROOT / 'SETUP.txt')

    def folder(self):
        self.output.mkdir(parents=True, exist_ok=True)
        show_file(self.output)

    def quit(self):
        if self.busy:
            return
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        if MAC:
            for key in (MARK, RANGE):
                self.UnregisterHotKey(key)
        self.tray.RemoveIcon()
        self.tray.Destroy()
        self.Destroy()
        wx.GetApp().ExitMainLoop()


def main():
    engine.configure()
    app = wx.App(False)
    app.SetAppName(NAME)
    singleton = wx.SingleInstanceChecker('StackCaptions-' + wx.GetUserId())
    if singleton.IsAnotherRunning():
        wx.MessageBox('Stack Captions is already running. Use its menu bar or tray icon.', NAME)
        return
    window = Window()
    app.SetTopWindow(window)
    window.present()
    window.listen()
    app.MainLoop()


if __name__ == '__main__':
    main()
