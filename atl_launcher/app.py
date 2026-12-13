"""The window: a list of APKs on the left, details and controls on the right."""

import json
import shutil
import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import apk, inbox, runner  # noqa: E402

APP_ID = "io.github.mmuradc.AtlLauncher"


class Library:
    """Remembered packages: APK files anywhere, or folders kept by inbox.py."""

    def __init__(self):
        self.path = runner.data_root() / "library.json"
        try:
            self.items = [str(p) for p in json.loads(self.path.read_text())]
        except (OSError, ValueError, TypeError):
            self.items = []

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.items, indent=2))
        temp.replace(self.path)

    def add(self, item):
        if item not in self.items:
            self.items.append(item)
            self.save()

    def remove(self, item):
        if item in self.items:
            self.items.remove(item)
            self.save()


class Window(Adw.ApplicationWindow):
    def __init__(self, application):
        super().__init__(application=application, title="ATL Launcher",
                         default_width=900, default_height=640)
        self.library = Library()
        self.selected = None
        self.info = None
        self.process = None
        self.log_file = None
        self.installer = None  # running app that may install others
        self.inbox_timer = 0
        self.running_container = None  # package of a running 32-bit container
        self.asking = False  # an install question is being prepared or shown
        inbox.clean()

        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add APK")
        add.connect("clicked", lambda *_: self.choose())

        self.list = Gtk.ListBox(css_classes=["navigation-sidebar"])
        self.list.connect("row-selected", self.on_row)
        side_header = Adw.HeaderBar()
        side_header.pack_start(add)
        sidebar = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=self.list))
        sidebar.add_top_bar(side_header)

        self.details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18,
                               margin_top=18, margin_bottom=18,
                               margin_start=18, margin_end=18)
        content = Adw.ToolbarView(content=Gtk.ScrolledWindow(
            child=Adw.Clamp(child=self.details, maximum_size=640)))
        content.add_top_bar(Adw.HeaderBar())

        split = Adw.NavigationSplitView(
            sidebar=Adw.NavigationPage(child=sidebar, title="Apps"),
            content=Adw.NavigationPage(child=content, title="ATL Launcher"))
        self.toasts = Adw.ToastOverlay(child=split)
        self.set_content(self.toasts)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self.on_drop)
        self.add_controller(drop)
        self.connect("close-request", self.on_close)
        self.refresh()

    # ------------------------------------------------------------- library

    def toast(self, message):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(message)))

    def choose(self):
        only = Gtk.FileFilter(name="Android package")
        only.add_pattern("*.apk")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(only)
        Gtk.FileDialog(title="Choose APK", filters=filters).open(self, None, self.on_chosen)

    def on_chosen(self, dialog, result):
        try:
            self.add(dialog.open_finish(result).get_path())
        except GLib.Error:
            pass  # cancelled

    def on_drop(self, _target, files, _x, _y):
        for file in files.get_files():
            if file.get_path():
                self.add(file.get_path())
        return True

    def add(self, path):
        try:
            apk.inspect(path)
        except apk.ApkError as error:
            self.toast(str(error))
            return
        self.library.add(str(Path(path).resolve()))
        self.refresh(str(Path(path).resolve()))

    def refresh(self, select=None):
        self.list.remove_all()
        for item in self.library.items:
            row = self.append_row(item)
            if item == (select or self.selected):
                self.list.select_row(row)
        if not self.list.get_selected_row():
            first = self.list.get_row_at_index(0)
            if first:
                self.list.select_row(first)
            else:
                self.show_apk(None)

    def append_row(self, item):
        row = Adw.ActionRow(title=GLib.markup_escape_text(Path(item).name))
        row.path = item
        self.list.append(row)
        return row

    def on_row(self, _list, row):
        if row:
            self.show_apk(row.path)

    # ------------------------------------------------------------- details

    def clear(self):
        while child := self.details.get_first_child():
            self.details.remove(child)

    @staticmethod
    def row(group, title, value):
        group.add(Adw.ActionRow(title=title, subtitle=GLib.markup_escape_text(value),
                                subtitle_selectable=True, css_classes=["property"]))

    @staticmethod
    def signer_text(info):
        if info.problem:
            return "invalid"
        if not info.signer:
            return "could not be checked"
        return f"valid, certificate {info.signer[:16]}…"

    def show_apk(self, path):
        self.clear()
        self.selected, self.info = path, None
        if path is None:
            self.details.append(Adw.StatusPage(
                icon_name="application-x-executable-symbolic",
                title="Add APK",
                description="Drop a file here or press the + button.",
                vexpand=True))
            return
        try:
            self.info = apk.inspect(path)
        except apk.ApkError as error:
            self.details.append(Gtk.Label(label=str(error), wrap=True))
            self.details.append(self.remove_button())
            return
        info = self.info

        about = Adw.PreferencesGroup(title=GLib.markup_escape_text(info.package))
        self.row(about, "Version", info.version or "unknown")
        self.row(about, "Size", f"{info.size / 1e6:.1f} MB"
                 + (f" ({info.parts} parts)" if info.parts > 1 else ""))
        self.row(about, "Signature", self.signer_text(info))
        self.row(about, "Architecture", ", ".join(info.abis) or "Java only")
        self.row(about, "SHA-256", info.sha256)
        self.row(about, "File", path)
        self.details.append(about)

        if warnings := info.warnings():
            group = Adw.PreferencesGroup(title="Warnings")
            for warning in warnings:
                line = Adw.ActionRow(title=GLib.markup_escape_text(warning),
                                     title_lines=0)
                line.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic",
                                          css_classes=["warning"]))
                group.add(line)
            self.details.append(group)

        options = Adw.PreferencesGroup(title="Run")
        self.sandbox = Adw.SwitchRow(
            title="Run isolated",
            subtitle="The app cannot see your files and uses its own folder",
            active=shutil.which("bwrap") is not None,
            sensitive=shutil.which("bwrap") is not None)
        self.network = Adw.SwitchRow(title="Internet access", active=True)
        self.width = Adw.SpinRow.new_with_range(0, 3840, 10)
        self.width.set_title("Window width (0: default)")
        self.height = Adw.SpinRow.new_with_range(0, 2160, 10)
        self.height.set_title("Window height (0: default)")
        self.sdk = Adw.SpinRow.new_with_range(0, 36, 1)
        self.sdk.set_title("Android SDK version (0: default)")
        self.sdk.set_subtitle("Leave at 0 with the patched ATL")
        built = runner.patched_build()
        self.patched = Adw.SwitchRow(
            title="Use patched ATL",
            subtitle="The copy built by build-atl.sh" if built else
                     "Not built yet (build-atl.sh)",
            active=built is not None, sensitive=built is not None)
        problem = runner.container_problem()
        ready = problem is None
        self.container = Adw.SwitchRow(
            title="Run in the 32-bit container",
            subtitle="For apps with only 32-bit x86 libraries (podman)" if ready
                     else problem,
            subtitle_lines=0,
            active=ready and info.needs_container(), sensitive=ready)
        self.container.connect("notify::active", self.sync_options)
        self.installs = Adw.SwitchRow(
            title="Let the app install packages",
            subtitle="The package it asks for is checked first and you are asked")
        for switch in (self.sandbox, self.patched):
            switch.connect("notify::active", self.sync_options)
        for widget in (self.container, self.sandbox, self.network, self.installs,
                       self.patched,
                       self.width, self.height, self.sdk):
            options.add(widget)
        self.sync_options()
        self.details.append(options)

        buttons = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        self.start_button = Gtk.Button(css_classes=["pill", "suggested-action"])
        self.start_button.connect("clicked", lambda *_: self.toggle())
        buttons.append(self.start_button)
        buttons.append(self.remove_button())
        self.details.append(buttons)

        self.log = Gtk.TextView(editable=False, monospace=True,
                                wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                top_margin=8, left_margin=8, right_margin=8)
        self.details.append(Gtk.ScrolledWindow(child=self.log, min_content_height=160,
                                               css_classes=["card"]))
        self.sync_button()

    def sync_options(self, *_):
        boxed = self.container.get_active()
        sandboxed = self.sandbox.get_active()
        self.sandbox.set_sensitive(not boxed and shutil.which("bwrap") is not None)
        self.patched.set_sensitive(not boxed and runner.patched_build() is not None)
        self.network.set_sensitive(sandboxed or boxed)
        self.installs.set_sensitive(
            sandboxed and self.patched.get_active() and not boxed)

    def remove_button(self):
        owned = self.selected is not None and inbox.owns(self.selected)
        button = Gtk.Button(label="Delete" if owned else "Remove from list",
                            css_classes=["pill"])

        def remove():
            path, self.selected = self.selected, None
            self.library.remove(path)
            if owned:
                shutil.rmtree(path, ignore_errors=True)
            self.refresh()

        def clicked(*_):
            if not owned:
                remove()
                return
            dialog = Adw.AlertDialog(
                heading="Delete this package?",
                body="The package files are deleted. The app's own data stays.")
            dialog.add_response("cancel", "Cancel")
            dialog.add_response("remove", "Delete")
            dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
            dialog.connect("response", lambda _d, answer: answer == "remove" and remove())
            dialog.present(self)

        button.connect("clicked", clicked)
        return button

    # ------------------------------------------------------------- running

    def sync_button(self):
        running = self.process is not None
        self.start_button.set_label("Stop" if running else "Run")

    def toggle(self):
        if self.process:
            self.process.force_exit()
            if self.running_container:
                runner.stop_container(self.running_container)
            return
        if self.container.get_active():
            self.start()
            return
        if not shutil.which(runner.ATL):
            self.toast(f"{runner.ATL} was not found.")
            return
        if self.sandbox.get_active():
            self.start()
            return
        dialog = Adw.AlertDialog(
            heading="Isolation is off",
            body="The app will run with your permissions and can reach your files.")
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("run", "Run anyway")
        dialog.set_response_appearance("run", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", lambda _d, answer: answer == "run" and self.start())
        dialog.present(self)

    def start(self):
        # A number typed into a spin row is not applied until it is committed.
        for row in (self.width, self.height, self.sdk):
            row.update()
        package = self.info.package
        boxed = self.container.get_active()
        sandboxed = self.sandbox.get_active() and not boxed
        build = runner.patched_build() if self.patched.get_active() and not boxed else None
        installs = bool(self.installs.get_active() and sandboxed and build)
        try:
            if sandboxed or boxed:
                runner.check_owner(package, self.info.signer)
            if installs:
                inbox.clean_unfinished(package)
            if boxed:
                command = runner.container_command(
                    self.selected, package, self.network.get_active(),
                    int(self.width.get_value()), int(self.height.get_value()))
            else:
                command = runner.build(
                    self.selected, package, sandboxed,
                    self.network.get_active(), int(self.width.get_value()),
                    int(self.height.get_value()), int(self.sdk.get_value()),
                    build, inbox.folder(package) if installs else None)
            self.process = Gio.Subprocess.new(
                command, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        except (OSError, RuntimeError, GLib.Error) as error:
            self.toast(str(error))
            return
        # Say which settings were really used, so a pasted log shows them.
        self.running_container = package if boxed else None
        self.log.get_buffer().set_text(
            f"[settings] container={'32-bit' if boxed else 'off'} "
            f"isolation={'on' if sandboxed else 'off'} "
            f"internet={'on' if self.network.get_active() else 'off'} "
            f"sdk={int(self.sdk.get_value()) or 'default'} "
            f"atl={'patched' if build else 'system'} "
            f"installs={'on' if installs else 'off'}\n")
        buffer = self.log.get_buffer()
        self.log_file = open(runner.data_root() / "last.log", "wb")
        self.log_file.write(
            buffer.get_text(*buffer.get_bounds(), False).encode())
        self.log_file.flush()
        self.sync_button()
        self.read(Gio.DataInputStream.new(self.process.get_stdout_pipe()), self.log)
        self.process.wait_async(None, self.on_exit)
        if self.inbox_timer:
            GLib.source_remove(self.inbox_timer)
            self.inbox_timer = 0
        if installs:
            self.installer = package
            self.inbox_timer = GLib.timeout_add_seconds(2, self.check_inbox)

    # ------------------------------------------------- installing packages

    def check_inbox(self):
        """Asks about what the app wants to install, until app and inbox are done."""
        sessions = inbox.pending(self.installer)
        if sessions and not self.asking:
            self.asking = True
            # copying and checking a large package takes a moment
            threading.Thread(target=self.take, args=(self.installer, sessions[0]),
                             daemon=True).start()
        if self.process or self.asking or sessions:
            return True
        self.inbox_timer = 0
        return False

    def take(self, installer, session):
        try:
            target, info = inbox.take(installer, session)
        except (apk.ApkError, OSError) as error:
            GLib.idle_add(self.refuse, installer, str(error))
        else:
            GLib.idle_add(self.offer, installer, target, info)

    def refuse(self, installer, reason):
        self.asking = False
        self.toast(f"{installer} tried to install an invalid package: {reason}")
        return False

    def offer(self, installer, target, info):
        parts = f", {info.parts} parts" if info.parts > 1 else ""
        dialog = Adw.AlertDialog(
            heading=f"Add {info.package}?",
            body="\n".join([
                f"{installer} wants to install this package.", "",
                f"Version {info.version or 'unknown'}, {info.size / 1e6:.0f} MB{parts}",
                f"Signature: {self.signer_text(info)}",
                *info.warnings(), "",
                "If you add it, it appears in the list. It does not run by itself."]))
        dialog.add_response("reject", "Delete")
        dialog.add_response("add", "Add to list")
        dialog.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_close_response("reject")
        dialog.connect("response", lambda _d, answer: self.answer(answer, target, info))
        self.present()
        dialog.present(self)
        return False

    def answer(self, answer, target, info):
        self.asking = False
        if answer != "add":
            inbox.reject(target)
            return
        try:
            item = str(inbox.accept(target, info))
        except (OSError, RuntimeError) as error:
            inbox.reject(target)
            self.toast(str(error))
            return
        if item not in self.library.items:
            self.library.add(item)
            self.append_row(item)
        self.toast(f"{info.package} was added to the list.")

    # ----------------------------------------------------------- the output

    def read(self, stream, view):
        def done(source, result):
            try:
                data = source.read_bytes_finish(result).get_data()
            except GLib.Error:
                return
            if not data:
                return
            if not self.log_file.closed and self.log_file.tell() < 20_000_000:
                self.log_file.write(data)
                self.log_file.flush()
            buffer = view.get_buffer()
            buffer.insert(buffer.get_end_iter(), data.decode("utf-8", "replace"))
            # Keep the newest part only; apps can be very chatty.
            if buffer.get_char_count() > 200_000:
                buffer.delete(buffer.get_start_iter(), buffer.get_iter_at_offset(
                    buffer.get_char_count() - 150_000))
            self.read(source, view)

        stream.read_bytes_async(4096, GLib.PRIORITY_DEFAULT, None, done)

    def on_exit(self, process, result):
        try:
            process.wait_finish(result)
            if process.get_if_exited() and process.get_exit_status():
                self.toast(f"The app exited with code {process.get_exit_status()}.")
        except GLib.Error:
            pass
        self.process = None
        if self.info:
            self.sync_button()
            # The output may still be arriving when the process has just ended.
            GLib.timeout_add(500, self.advise)

    def advise(self):
        buffer = self.log.get_buffer()
        text = buffer.get_text(*buffer.get_bounds(), False)
        hint = runner.diagnose(text)
        if hint and "[hint]" not in text:
            buffer.insert(buffer.get_end_iter(), f"\n[hint] {hint}\n")
        sdk = runner.suggested_sdk(text, int(self.sdk.get_value()))
        if sdk and not self.patched.get_active():
            self.sdk.set_value(sdk)
            self.toast(f"SDK {sdk} was set, press Run again.")
            buffer.insert(buffer.get_end_iter(),
                          f"\n[hint] SDK {sdk} was set. Press Run again.\n")
        return False

    def on_close(self, *_):
        if self.process:
            self.process.force_exit()
            if self.running_container:
                runner.stop_container(self.running_container)
        return False


class Application(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)

    def window(self):
        window = self.get_active_window() or Window(self)
        window.present()
        return window

    def do_activate(self):
        self.window()

    def do_open(self, files, _count, _hint):
        window = self.window()
        for file in files:
            if file.get_path():
                window.add(file.get_path())


def main():
    return Application().run(sys.argv)
