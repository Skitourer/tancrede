"""`tancrede config init | check | show | path | edit`: create and inspect the configuration.

Every subcommand applies the profile rules first: with `real`, nothing is read or
written from a VS Code or Claude Code terminal (T-DEV-02).
"""

from __future__ import annotations

import argparse
import getpass
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from tancrede.adapters.outlook import outlook_installed
from tancrede.app.bootstrap import bootstrap, load_profile_settings
from tancrede.app.connectors import (
    DECLINED_FILE,
    ConnectorOffers,
    OutlookFinder,
    TameFinder,
    detect,
    find_tame,
    read_declined,
)
from tancrede.app.destinations import ConfirmOpen, destination, destinations_text
from tancrede.app.gateway_check import check_gateways
from tancrede.app.index_command import run_index
from tancrede.app.terminal import Terminal, Tone
from tancrede.config.connector_offers import Offer, configured
from tancrede.config.profiles import (
    Profile,
    ProfilePaths,
    check_profile,
    ensure_real_allowed_here,
    repo_root,
    resolve_paths,
)
from tancrede.config.settings import Settings, parse_settings
from tancrede.config.template import DEFAULT_BASE_URL, ConfigAnswers, render_config
from tancrede.domain.errors import ConfigError, ModelUnavailable, TancredeError
from tancrede.domain.modes import Mode
from tancrede.i18n import t
from tancrede.models import list_models
from tancrede.persistence.database import open_database
from tancrede.persistence.mode_repository import ModeRepository
from tancrede.policy.mode_guard import check_settings
from tancrede.policy.network import is_loopback

YES_ANSWERS = frozenset({"oui", "o", "yes", "y"})
OPEN_ANSWERS = frozenset({"ouvert", "open"})

ModelLister = Callable[[str, str | None], list[str]]


class Console(Protocol):
    """Terminal dialogue, replaced by a script in tests."""

    def say(self, text: str, tone: Tone | None = None) -> None: ...
    def ask(self, question: str, default: str = "") -> str: ...
    def secret(self, question: str) -> str: ...
    def interactive(self) -> bool: ...
    def progress(self, text: str) -> None: ...
    def end_progress(self) -> None: ...


class TerminalConsole:
    def __init__(self, terminal: Terminal | None = None) -> None:
        self._terminal = terminal or Terminal()

    def say(self, text: str, tone: Tone | None = None) -> None:
        self._terminal.say(text, tone)

    def ask(self, question: str, default: str = "") -> str:
        suffix = f" [{default}]" if default else ""
        prompt = self._terminal.paint(f"{question}{suffix} :", Tone.TITLE)
        return input(f"{prompt} ").strip() or default

    def secret(self, question: str) -> str:
        return getpass.getpass(f"{self._terminal.paint(question + ' :', Tone.TITLE)} ").strip()

    def interactive(self) -> bool:
        return sys.stdin.isatty()

    def progress(self, text: str) -> None:
        self._terminal.progress(text)

    def end_progress(self) -> None:
        self._terminal.end_progress()


def add_config_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:  # pyright: ignore[reportPrivateUsage]
    config = sub.add_parser("config", help=t("cli.config_cmd_help"))
    actions = config.add_subparsers(dest="config_command", required=True)
    init = actions.add_parser("init", help=t("cli.config_init_help"))
    init.add_argument("--force", action="store_true", help=t("cli.config_force_help"))
    check = actions.add_parser("check", help=t("cli.config_check_help"))
    check.add_argument("--gateway", help=t("cli.gateway_help"))
    actions.add_parser("show", help=t("cli.config_show_help"))
    actions.add_parser("path", help=t("cli.config_path_help"))
    actions.add_parser("edit", help=t("cli.config_edit_help"))
    actions.add_parser("connectors", help=t("cli.config_connectors_help"))
    actions.metavar = (
        "{init,check,show,path,edit,connectors}"  # named in errors instead of `config_command`
    )


def _list_models(base_url: str, api_key: str | None) -> list[str]:
    return list_models(base_url, api_key=api_key)


def run_config(
    args: argparse.Namespace,
    profile: Profile,
    environ: Mapping[str, str],
    console: Console,
    confirm_mode: ConfirmOpen,
    lister: ModelLister = _list_models,
    tame_finder: TameFinder = find_tame,
    outlook_finder: OutlookFinder = outlook_installed,
) -> int:
    repo = repo_root()
    config_path: Path | None = args.config
    try:
        if profile is Profile.REAL:
            ensure_real_allowed_here(environ)  # before reading or writing anything real
        paths = resolve_paths(profile, environ, repo)
        if config_path is not None:
            paths = ProfilePaths(paths.root, config_path, paths.database, paths.logs_dir)
        command: str = args.config_command
        if command == "path":
            return _path(paths, console)
        if command == "show":
            return _show(profile, paths, repo, config_path, console)
        if command == "edit":
            return _edit(profile, paths, repo, config_path, environ, console)
        if command == "connectors":
            if profile is not Profile.REAL:  # dev uses fixtures, never real tools
                raise ConfigError("config_connectors_real_only")
            return _connectors(paths, console, tame_finder, outlook_finder)
        if command == "init":
            if profile is not Profile.REAL:
                raise ConfigError("config_init_real_only")
            init_config(
                paths,
                console,
                lister,
                force=args.force,
                tame_finder=tame_finder,
                outlook_finder=outlook_finder,
            )
        return _check(
            profile,
            environ,
            config_path,
            getattr(args, "gateway", None),
            console,
            confirm_mode,
            offer_index=command == "init",
        )
    except (EOFError, KeyboardInterrupt):
        console.say(t("config.cancelled"), Tone.WARN)
        return 1
    except TancredeError as exc:
        console.say(t("config.error", message=exc), Tone.ERROR)
        return 2


def _check(
    profile: Profile,
    environ: Mapping[str, str],
    config_path: Path | None,
    gateway: str | None,
    console: Console,
    confirm_mode: ConfirmOpen,
    *,
    offer_index: bool = False,
) -> int:
    ctx = bootstrap(profile, environ=environ, config_path=config_path, confirm_mode=confirm_mode)
    try:
        console.say(t("config.check.valid", path=ctx.paths.config_file), Tone.OK)
        for folder in ctx.settings.allowed_folders:
            if not folder.is_dir():
                console.say(t("config.check.missing_folder", path=folder), Tone.WARN)
        if ctx.mode_overridden:
            console.say(t("mode.stays_enclave"), Tone.WARN)
        status = check_gateways(ctx, gateway, console.say)
        # Right after `init`, so the person does not need a second command (maintainer ask).
        if (
            offer_index
            and ctx.settings.allowed_folders
            and _yes(console, t("config.init.index_now"), default=t("config.init.yes"))
        ):
            status = max(status, run_index(ctx, console))
        return status
    finally:
        ctx.close()


def _path(paths: ProfilePaths, console: Console) -> int:
    for key, path in (
        ("config", paths.config_file),
        ("database", paths.database),
        ("logs", paths.logs_dir),
    ):
        state = t("config.path.exists") if path.exists() else t("config.path.absent")
        console.say(t(f"config.path.{key}", path=path, state=state))
    return 0


def _recorded_mode(database: Path) -> Mode | None:
    if not database.is_file():
        return None
    conn = open_database(database)
    try:
        return ModeRepository(conn).current()
    finally:
        conn.close()


def _names(values: list[str]) -> str:
    return ", ".join(values) or t("config.show.none")


def _show(
    profile: Profile,
    paths: ProfilePaths,
    repo: Path | None,
    config_path: Path | None,
    console: Console,
) -> int:
    settings = load_profile_settings(profile, paths, repo, config_path)
    recorded = _recorded_mode(paths.database)
    say = console.say
    say(t("config.show.file", profile=profile.value, path=paths.config_file))
    say(t("config.show.mode", mode=settings.mode, recorded=recorded or t("config.show.none")))
    say(t("config.show.folders", folders=_names([str(p) for p in settings.allowed_folders])))
    say(t("config.show.excluded_paths", paths=_names([str(p) for p in settings.excluded_paths])))
    say(t("config.show.default_gateway", name=settings.default_gateway or t("config.show.none")))
    for name, gateway in settings.gateways.items():
        secret = t("config.show.key_set") if gateway.api_key else t("config.show.key_unset")
        say(
            t(
                "config.show.gateway",
                name=name,
                type=gateway.type,
                url=gateway.base_url or "-",
                model=gateway.model or "-",
                secret=secret,
            )
        )
        if gateway.ca_bundle is not None:
            say(t("config.show.ca_bundle", name=name, path=gateway.ca_bundle))
    routing = [f"{kind.value} → {name}" for kind, name in settings.routing.items()]
    say(t("config.show.routing", routing=_names(routing)))
    say(t("config.show.hosts", hosts=_names(settings.enclave.allowed_hosts)))
    say(t("config.show.plugins", plugins=_names(settings.enclave.allowed_plugins)))
    classification = settings.classification
    say(t("config.show.excluded", labels=_names([r.name for r in classification.excluded_labels])))
    say(t("config.show.included", labels=_names([r.name for r in classification.included_labels])))
    journal = t("config.show.on") if settings.eval_journal else t("config.show.off")
    say(t("config.show.journal", state=journal))
    say(t("config.show.language", language=settings.language))
    return 0


def editor_command(environ: Mapping[str, str], platform: str = sys.platform) -> list[str] | None:
    """`$VISUAL`, `$EDITOR`, then Notepad on Windows or nano / vi elsewhere."""
    for name in ("VISUAL", "EDITOR"):
        value = environ.get(name, "").strip()
        if value:
            if platform != "win32":
                return shlex.split(value)
            # Windows paths keep their backslashes; quotes only group words.
            return [part.strip('"') for part in shlex.split(value, posix=False)]
    if platform == "win32":
        return ["notepad"]
    for candidate in ("nano", "vi"):
        if shutil.which(candidate):
            return [candidate]
    return None


def _edit(
    profile: Profile,
    paths: ProfilePaths,
    repo: Path | None,
    config_path: Path | None,
    environ: Mapping[str, str],
    console: Console,
) -> int:
    if not paths.config_file.is_file():
        raise ConfigError("config_missing", path=paths.config_file)
    command = editor_command(environ)
    if command is None:
        console.say(t("config.edit.no_editor", path=paths.config_file), Tone.WARN)
        return 2
    # The editor comes from the user's own environment, the path from the profile.
    subprocess.run([*command, str(paths.config_file)], check=False)  # noqa: S603
    settings = load_profile_settings(profile, paths, repo, config_path)
    check_profile(profile, settings, paths, repo)
    check_settings(settings)
    console.say(t("config.check.valid", path=paths.config_file), Tone.OK)
    return 0


# --- config init -------------------------------------------------------------


def init_config(
    paths: ProfilePaths,
    console: Console,
    lister: ModelLister,
    *,
    force: bool = False,
    tame_finder: TameFinder = lambda: None,
    outlook_finder: OutlookFinder = lambda: False,
) -> Path:
    """Ask the questions, write `config.toml`, return its path."""
    target = paths.config_file
    if target.exists() and not force:
        raise ConfigError("config_exists", path=target)
    if not console.interactive():
        raise ConfigError("config_init_needs_terminal")
    console.say(t("config.init.intro", path=target), Tone.TITLE)
    mode = _ask_mode(console)
    folders = _ask_folders(console)
    while True:
        base_url, hosts, api_key, names = _ask_server(console, mode, lister)
        model = _ask_model(console, names)
        if mode == "enclave" or _confirm_open(console, base_url, model):
            break
        # Open mode refused: enclave mode, so a remote server must be allowed (SPEC §4).
        mode = "enclave"
        host = urlsplit(base_url).hostname or ""
        if is_loopback(host):
            break
        if _yes(console, t("config.init.allow_host", host=host)):
            hosts = [host.lower()]
            break
    labels = _ask_labels(console, mode)
    tame = tame_finder()
    use_tame = tame is not None and _yes(console, t("config.init.use_tame", path=tame))
    use_outlook = outlook_finder() and _yes(console, t("config.init.use_outlook"))
    text = render_config(
        ConfigAnswers(
            mode=mode,
            base_url=base_url,
            model=model,
            allowed_folders=folders,
            excluded_labels=labels,
            allowed_hosts=hosts,
            api_key=api_key,
            tame_command=tame if use_tame else None,
            outlook=use_outlook,
        )
    )
    _validate(text)
    _write(target, text, console)
    return target


def _connectors(
    paths: ProfilePaths, console: Console, tame_finder: TameFinder, outlook_finder: OutlookFinder
) -> int:
    """Status of each connector; offers to activate the installed ones (issue #47)."""
    if not paths.config_file.is_file():
        raise ConfigError("config_missing", path=paths.config_file)
    settings = _validate(paths.config_file.read_text(encoding="utf-8"))
    declined = read_declined(paths.root / DECLINED_FILE)
    setup = ConnectorOffers(paths.config_file, paths.root, ())
    for connector, location in detect(tame_finder, outlook_finder).items():
        name = t(f"connectors.name.{connector.value}")
        if configured(settings, connector):
            console.say(t("config.connectors.configured", name=name), Tone.OK)
            continue
        if location is None:
            console.say(t("config.connectors.missing", name=name), Tone.MUTED)
            continue
        hidden = t("config.connectors.declined") if connector in declined else ""
        console.say(t("config.connectors.available", name=name) + hidden)
        if console.interactive() and _yes(console, t("config.connectors.ask", name=name)):
            backup = setup.activate(Offer(connector, location))
            console.say(t("config.connectors.activated", name=name, backup=backup), Tone.OK)
    return 0


def _validate(text: str) -> Settings:
    settings = parse_settings(tomllib.loads(text))
    check_settings(settings)
    return settings


def _write(target: Path, text: str, console: Console) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        backup = target.with_name(f"{target.name}.{stamp}.bak")
        target.replace(backup)
        console.say(t("config.init.backup", path=backup))
    target.write_text(text, encoding="utf-8")
    if os.name == "posix":
        target.chmod(0o600)  # may hold an API key
    console.say(t("config.init.written", path=target), Tone.OK)


def _yes(console: Console, question: str, default: str = "non") -> bool:
    return console.ask(question, default).lower() in YES_ANSWERS


def _ask_mode(console: Console) -> Mode:
    """Open mode is confirmed later, once the model and its address are known."""
    answer = console.ask(t("config.init.mode"), "enclave").lower()
    if answer in OPEN_ANSWERS:
        console.say(t("config.init.open_later"))
        return "open"
    return "enclave"


def _confirm_open(console: Console, base_url: str, model: str) -> bool:
    target = destination(base_url, model, "openai")
    console.say(t("mode.first_launch_open", destinations=destinations_text([target])))
    return _yes(console, t("config.init.confirm_open"))


def _ask_folders(console: Console) -> list[Path]:
    console.say(t("config.init.folders"), Tone.TITLE)
    folders: list[Path] = []
    while answer := console.ask(t("config.init.folder")):
        folder = Path(answer).expanduser()
        if not folder.is_dir():
            console.say(t("config.init.folder_missing", path=folder), Tone.WARN)
            continue
        resolved = folder.resolve()
        if _too_broad(resolved) and not _yes(console, t("config.init.broad_folder", path=resolved)):
            continue
        if resolved not in folders:
            folders.append(resolved)
    if not folders:
        console.say(t("config.init.no_folder"), Tone.WARN)
    return folders


def _too_broad(folder: Path) -> bool:
    """The whole home folder or a drive / file-system root."""
    return folder == Path.home().resolve() or folder.parent == folder


def _ask_server(
    console: Console, mode: Mode, lister: ModelLister
) -> tuple[str, list[str], str | None, list[str]]:
    """Endpoint, enclave hosts, API key and the models it lists; asked again on failure."""
    while True:
        base_url, hosts, api_key = _ask_endpoint(console, mode)
        try:
            return base_url, hosts, api_key, lister(base_url, api_key)
        except ModelUnavailable as exc:
            console.say(t("config.init.probe_failed", error=exc), Tone.WARN)
        if console.ask(t("config.init.retry_endpoint"), t("config.yes")).lower() not in YES_ANSWERS:
            return base_url, hosts, api_key, []


def _ask_endpoint(console: Console, mode: Mode) -> tuple[str, list[str], str | None]:
    console.say(t("config.init.endpoint_intro"), Tone.TITLE)
    while True:
        base_url = console.ask(t("config.init.endpoint"), DEFAULT_BASE_URL)
        parts = urlsplit(base_url)
        host = parts.hostname
        if parts.scheme not in {"http", "https"} or not host:
            console.say(t("config.init.bad_url"), Tone.WARN)
            continue
        if is_loopback(host):
            return base_url, [], None
        # A remote host must be allowed explicitly in enclave mode (SPEC §4).
        if mode == "enclave" and not _yes(console, t("config.init.allow_host", host=host)):
            continue
        api_key = console.secret(t("config.init.api_key")) or None
        return base_url, [host.lower()] if mode == "enclave" else [], api_key


def _ask_model(console: Console, names: list[str]) -> str:
    if names:
        console.say(t("config.init.models_found", count=len(names)))
        for number, name in enumerate(names, start=1):
            console.say(f"  {number}. {name}")
    while True:
        answer = console.ask(t("config.init.model"), "1" if names else "")
        if answer.isdigit() and 1 <= int(answer) <= len(names):
            return names[int(answer) - 1]
        if answer and not answer.isdigit():
            return answer
        console.say(t("config.init.model_required"), Tone.WARN)


def _ask_labels(console: Console, mode: Mode) -> list[str]:
    console.say(t("config.init.labels_intro"), Tone.TITLE)
    while True:
        answer = console.ask(t("config.init.labels"))
        labels = list(dict.fromkeys(part.strip() for part in answer.split(",") if part.strip()))
        if labels:
            return labels
        if mode == "enclave":
            console.say(t("config.init.labels_required"), Tone.WARN)
        elif _yes(console, t("config.init.open_without_label")):
            return labels
