"""`tancrede config init | check | show | path | edit` (fictitious data, local fake server)."""

from __future__ import annotations

import sys
import tomllib
from collections.abc import Iterable
from pathlib import Path

import pytest

from tancrede.app.cli import build_parser, main
from tancrede.app.config_commands import editor_command, init_config, run_config
from tancrede.app.destinations import refuse_open
from tancrede.app.terminal import Tone
from tancrede.config.profiles import Profile, resolve_paths
from tancrede.config.settings import parse_settings
from tancrede.domain.errors import ModelUnavailable

LABEL = "FICTIVE-SECRET"


class ScriptedConsole:
    """Answers questions from a script; fails if a question is not expected."""

    def __init__(self, answers: Iterable[str], interactive: bool = True) -> None:
        self._answers = list(answers)
        self._interactive = interactive
        self.lines: list[str] = []
        self.progress_lines: list[str] = []

    def say(self, text: str, tone: Tone | None = None) -> None:
        self.lines.append(text)

    def ask(self, question: str, default: str = "") -> str:
        self.lines.append(question)
        if not self._answers:
            raise EOFError
        return self._answers.pop(0) or default

    def secret(self, question: str) -> str:
        return self.ask(question)

    def interactive(self) -> bool:
        return self._interactive

    def progress(self, text: str) -> None:
        self.progress_lines.append(text)

    def end_progress(self) -> None:
        pass

    @property
    def output(self) -> str:
        return "\n".join(self.lines)

    @property
    def unused(self) -> list[str]:
        return self._answers


def _no_models(_url: str, _key: str | None) -> list[str]:
    raise ModelUnavailable("gateway_unavailable", name="test")


def _run(argv: list[str], env: dict[str, str], console: ScriptedConsole, **kwargs: object) -> int:
    args = build_parser().parse_args(argv)
    profile = Profile(args.profile or "real")
    kwargs.setdefault("tame_finder", lambda: None)
    kwargs.setdefault("outlook_finder", lambda: False)
    return run_config(args, profile, env, console, refuse_open, **kwargs)  # type: ignore[arg-type]


def _config_file(env: dict[str, str]) -> Path:
    return Path(env["TANCREDE_HOME"]) / "config.toml"


def _write_config(env: dict[str, str], text: str) -> Path:
    path = _config_file(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_init_writes_config_then_checks_the_model(
    clean_env: dict[str, str], tmp_path: Path, fake_server: str
) -> None:
    notes = tmp_path / "Notes"
    notes.mkdir()
    answers = ["", str(notes), "", fake_server, "2", f"{LABEL}, {LABEL}", "non"]
    console = ScriptedConsole(answers)
    assert _run(["config", "init"], clean_env, console) == 0, console.output
    assert console.unused == []
    data = tomllib.loads(_config_file(clean_env).read_text(encoding="utf-8"))
    settings = parse_settings(data)
    assert settings.mode == "enclave"
    assert settings.allowed_folders == [notes.resolve()]
    assert settings.gateways["local"].model == "tiny"  # models are listed sorted: base, tiny
    assert [r.name for r in settings.classification.excluded_labels] == [LABEL]
    assert "1. base" in console.output
    assert "Passerelle local (127.0.0.1) : OK" in console.output and "pong" in console.output


def test_init_indexes_the_folders_when_asked(
    clean_env: dict[str, str], tmp_path: Path, fake_server: str
) -> None:
    # Asked by the maintainer: no separate `tancrede index` after the installation.
    notes = tmp_path / "Notes"
    notes.mkdir()
    (notes / "orion.md").write_text("Orion bench booked on Thursday.", encoding="utf-8")
    answers = ["", str(notes), "", fake_server, "2", LABEL, ""]  # Enter: index now
    console = ScriptedConsole(answers)
    assert _run(["config", "init"], clean_env, console) == 0, console.output
    assert console.unused == []
    assert "Indexer maintenant" in console.output
    assert "indexés : 1" in console.output
    assert console.progress_lines == ["Fichiers lus : 1 — orion.md"]


def test_init_refuses_to_overwrite_without_force(clean_env: dict[str, str]) -> None:
    path = _write_config(clean_env, "# mine\n")
    console = ScriptedConsole([])
    assert _run(["config", "init"], clean_env, console) == 2
    assert "config init --force" in console.output
    assert path.read_text(encoding="utf-8") == "# mine\n"


def test_init_force_keeps_a_backup(clean_env: dict[str, str]) -> None:
    path = _write_config(clean_env, "# mine\n")
    paths = resolve_paths(Profile.REAL, clean_env, None)
    console = ScriptedConsole(["", "", "", "non", "tiny", LABEL])
    init_config(paths, console, _no_models, force=True)
    backups = list(path.parent.glob("config.toml.*.bak"))
    assert len(backups) == 1 and backups[0].read_text(encoding="utf-8") == "# mine\n"
    assert "Liste des modèles indisponible" in console.output


def test_init_asks_for_outlook_only_when_installed(clean_env: dict[str, str]) -> None:
    paths = resolve_paths(Profile.REAL, clean_env, None)
    console = ScriptedConsole(["", "", "", "non", "tiny", LABEL, "oui"])
    target = init_config(paths, console, _no_models, outlook_finder=lambda: True)
    assert "Outlook classique est installé" in console.output and console.unused == []
    assert parse_settings(tomllib.loads(target.read_text(encoding="utf-8"))).outlook.enabled

    console = ScriptedConsole(["", "", "", "non", "tiny", LABEL])
    target = init_config(paths, console, _no_models, force=True)
    assert "Outlook" not in console.output
    assert not parse_settings(tomllib.loads(target.read_text(encoding="utf-8"))).outlook.enabled


def test_remote_host_must_be_allowed_in_enclave(clean_env: dict[str, str]) -> None:
    paths = resolve_paths(Profile.REAL, clean_env, None)
    remote = "https://gateway.example.com/v1"
    answers = ["", "", remote, "non", remote, "oui", "sk-fictive", "non", "m", LABEL]
    console = ScriptedConsole(answers)
    init_config(paths, console, _no_models)
    settings = parse_settings(tomllib.loads(paths.config_file.read_text(encoding="utf-8")))
    assert settings.enclave.allowed_hosts == ["gateway.example.com"]
    assert settings.gateways["local"].api_key is not None
    assert console.output.count("n'est pas sur cette machine") == 2


def test_enclave_requires_an_excluded_label(clean_env: dict[str, str]) -> None:
    paths = resolve_paths(Profile.REAL, clean_env, None)
    console = ScriptedConsole(["", "", "", "non", "m", "", LABEL])
    init_config(paths, console, _no_models)
    assert "exige au moins un marquage exclu" in console.output


def test_open_mode_needs_confirmation_and_no_label(clean_env: dict[str, str]) -> None:
    paths = resolve_paths(Profile.REAL, clean_env, None)
    console = ScriptedConsole(["ouvert", "", "", "non", "m", "oui", "", "oui"])
    init_config(paths, console, _no_models)
    text = paths.config_file.read_text(encoding="utf-8")
    assert parse_settings(tomllib.loads(text)).mode == "open"
    # The confirmation names the model and its address.
    assert "« m » à l'adresse http://localhost:11434/v1" in console.output


def test_open_mode_refused_for_a_remote_server_asks_to_allow_it(
    clean_env: dict[str, str],
) -> None:
    paths = resolve_paths(Profile.REAL, clean_env, None)
    url = "https://models.example.test/v1"
    console = ScriptedConsole(["ouvert", "", url, "", "non", "m", "non", "oui", LABEL])
    init_config(paths, console, _no_models)
    settings = parse_settings(tomllib.loads(paths.config_file.read_text(encoding="utf-8")))
    assert settings.mode == "enclave"
    assert settings.enclave.allowed_hosts == ["models.example.test"]
    assert url in console.output


def test_open_mode_not_confirmed_stays_enclave(clean_env: dict[str, str]) -> None:
    paths = resolve_paths(Profile.REAL, clean_env, None)
    console = ScriptedConsole(["ouvert", "", "", "non", "m", "", LABEL])
    init_config(paths, console, _no_models)
    text = paths.config_file.read_text(encoding="utf-8")
    assert parse_settings(tomllib.loads(text)).mode == "enclave"


def test_missing_folder_is_asked_again(clean_env: dict[str, str], tmp_path: Path) -> None:
    paths = resolve_paths(Profile.REAL, clean_env, None)
    console = ScriptedConsole(["", str(tmp_path / "nope"), "", "", "non", "m", LABEL])
    init_config(paths, console, _no_models)
    assert "Dossier introuvable" in console.output


def test_init_cancelled_writes_nothing(clean_env: dict[str, str]) -> None:
    console = ScriptedConsole(["", ""])  # runs out of answers: EOF
    assert _run(["config", "init"], clean_env, console) == 1
    assert "rien n'a été écrit" in console.output
    assert not _config_file(clean_env).exists()


def test_init_needs_a_terminal(clean_env: dict[str, str]) -> None:
    console = ScriptedConsole([], interactive=False)
    assert _run(["config", "init"], clean_env, console) == 2
    assert "terminal interactif" in console.output


def test_init_is_for_the_real_profile(clean_env: dict[str, str]) -> None:
    console = ScriptedConsole([])
    assert _run(["--profile", "dev", "config", "init"], clean_env, console) == 2
    assert "profil real" in console.output


def test_t_dev_02_config_refused_from_coding_terminal(clean_env: dict[str, str]) -> None:
    env = {**clean_env, "CLAUDECODE": "1"}
    for command in ("init", "check", "show", "path", "edit"):
        console = ScriptedConsole([])
        assert _run(["config", command], env, console) == 2
        assert "VS Code ou Claude Code" in console.output
    assert not Path(env["TANCREDE_HOME"]).exists()


def test_check_without_config_suggests_init(clean_env: dict[str, str]) -> None:
    console = ScriptedConsole([])
    assert _run(["config", "check"], clean_env, console) == 2
    assert "tancrede config init" in console.output


def test_check_reports_missing_folder(clean_env: dict[str, str], tmp_path: Path) -> None:
    missing = (tmp_path / "gone").as_posix()
    _write_config(
        clean_env,
        f'allowed_folders = ["{missing}"]\ndefault_gateway = "m"\n[gateways.m]\ntype = "mock"\n'
        f'[[classification.excluded_labels]]\nname = "{LABEL}"\n',
    )
    console = ScriptedConsole([])
    assert _run(["config", "check"], clean_env, console) == 0
    assert "Configuration valide" in console.output
    assert "dossier autorisé introuvable" in console.output


def test_show_masks_the_api_key(clean_env: dict[str, str]) -> None:
    _write_config(
        clean_env,
        'default_gateway = "local"\n[gateways.local]\ntype = "openai"\n'
        'base_url = "http://localhost:1/v1"\nmodel = "tiny"\napi_key = "sk-fictive-secret"\n'
        f'[[classification.excluded_labels]]\nname = "{LABEL}"\n',
    )
    console = ScriptedConsole([])
    assert _run(["config", "show"], clean_env, console) == 0
    assert "sk-fictive-secret" not in console.output
    assert "clé API définie (masquée)" in console.output
    assert f"Marquages exclus : {LABEL}" in console.output
    assert "dernier mode confirmé : aucun" in console.output


def test_show_dev_uses_fictitious_defaults(clean_env: dict[str, str]) -> None:
    console = ScriptedConsole([])
    assert _run(["--profile", "dev", "config", "show"], clean_env, console) == 0
    assert "type mock" in console.output


def test_path_lists_the_profile_files(clean_env: dict[str, str]) -> None:
    console = ScriptedConsole([])
    assert _run(["config", "path"], clean_env, console) == 0
    assert str(_config_file(clean_env)) in console.output
    assert "(absent)" in console.output


def test_edit_opens_the_editor_then_validates(clean_env: dict[str, str], tmp_path: Path) -> None:
    path = _write_config(clean_env, f'[[classification.excluded_labels]]\nname = "{LABEL}"\n')
    script = tmp_path / "editor.py"
    script.write_text(
        "import sys, pathlib\n"
        "p = pathlib.Path(sys.argv[1])\n"
        "p.write_text(p.read_text() + '# edited\\n')\n",
        encoding="utf-8",
    )
    env = {**clean_env, "EDITOR": f'"{sys.executable}" "{script}"'}
    console = ScriptedConsole([])
    assert _run(["config", "edit"], env, console) == 0, console.output
    assert "# edited" in path.read_text(encoding="utf-8")
    assert "Configuration valide" in console.output


def test_edit_reports_an_invalid_result(clean_env: dict[str, str], tmp_path: Path) -> None:
    path = _write_config(clean_env, f'[[classification.excluded_labels]]\nname = "{LABEL}"\n')
    script = tmp_path / "editor.py"
    script.write_text(
        "import sys, pathlib\npathlib.Path(sys.argv[1]).write_text('mode = [')\n", encoding="utf-8"
    )
    env = {**clean_env, "EDITOR": f'"{sys.executable}" "{script}"'}
    console = ScriptedConsole([])
    assert _run(["config", "edit"], env, console) == 2
    assert "pas un TOML valide" in console.output
    assert path.exists()


@pytest.mark.parametrize(
    ("environ", "platform", "expected"),
    [
        ({"VISUAL": "code --wait", "EDITOR": "vi"}, "linux", ["code", "--wait"]),
        ({"EDITOR": "vi"}, "linux", ["vi"]),
        ({}, "win32", ["notepad"]),
        (
            {"EDITOR": '"C:\\Program Files\\Ed\\ed.exe" -w'},
            "win32",
            ["C:\\Program Files\\Ed\\ed.exe", "-w"],
        ),
    ],
)
def test_editor_command(environ: dict[str, str], platform: str, expected: list[str]) -> None:
    assert editor_command(environ, platform) == expected


def test_main_routes_config_commands(clean_env: dict[str, str]) -> None:
    assert main(["--profile", "real", "config", "path"], environ=clean_env) == 0


def test_unreachable_server_asks_for_another_address(
    clean_env: dict[str, str], fake_server: str
) -> None:
    paths = resolve_paths(Profile.REAL, clean_env, None)
    calls: list[str] = []

    def lister(url: str, _key: str | None) -> list[str]:
        calls.append(url)
        if url != fake_server:
            raise ModelUnavailable("gateway_connection", name="localhost", error="ConnectError")
        return ["tiny"]

    console = ScriptedConsole(["", "", "", "", fake_server, "", LABEL])
    init_config(paths, console, lister)
    assert calls == ["http://localhost:11434/v1", fake_server]
    assert "Saisir une autre adresse" in console.output
    settings = parse_settings(tomllib.loads(paths.config_file.read_text(encoding="utf-8")))
    assert settings.gateways["local"].base_url == fake_server
    assert settings.gateways["local"].model == "tiny"


def test_home_folder_needs_confirmation(clean_env: dict[str, str]) -> None:
    paths = resolve_paths(Profile.REAL, clean_env, None)
    home = str(Path.home())
    console = ScriptedConsole(["", home, "", home, "oui", "", "", "non", "m", LABEL])
    init_config(paths, console, _no_models)
    settings = parse_settings(tomllib.loads(paths.config_file.read_text(encoding="utf-8")))
    assert settings.allowed_folders == [Path.home().resolve()]
    assert console.output.count("dossier très large") == 2


def test_open_mode_without_label_asks_again_when_refused(clean_env: dict[str, str]) -> None:
    paths = resolve_paths(Profile.REAL, clean_env, None)
    console = ScriptedConsole(["ouvert", "", "", "non", "m", "oui", "", "", LABEL])
    init_config(paths, console, _no_models)
    assert "aucun contenu ne sera filtré" in console.output
    text = paths.config_file.read_text(encoding="utf-8")
    assert [r.name for r in parse_settings(tomllib.loads(text)).classification.excluded_labels] == [
        LABEL
    ]


def test_command_line_errors_are_in_french(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["config"])
    err = capsys.readouterr().err
    assert "arguments obligatoires manquants : {init,check,show,path,edit,connectors}" in err
    assert "utilisation :" in err


def test_show_lists_the_extra_certificate_authority(
    clean_env: dict[str, str], tmp_path: Path
) -> None:
    bundle = (tmp_path / "ca.pem").as_posix()
    _write_config(
        clean_env,
        'default_gateway = "local"\n[gateways.local]\ntype = "openai"\n'
        f'base_url = "https://gateway.example.com/v1"\nmodel = "m"\nca_bundle = "{bundle}"\n'
        f'[[classification.excluded_labels]]\nname = "{LABEL}"\n',
    )
    console = ScriptedConsole([])
    assert _run(["config", "show"], clean_env, console) == 0
    assert "autorité de certification supplémentaire" in console.output
