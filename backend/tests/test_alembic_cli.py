"""Regresión de Config construido por CommandLine.main de Alembic instalado."""

from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from alembic.config import CommandLine, Config
from alembic.util import CommandError

from app.db import alembic_environment as env


@pytest.fixture(autouse=True)
def no_alembic_config_environment(monkeypatch):
    monkeypatch.delenv("ALEMBIC_CONFIG", raising=False)


def cli_config(monkeypatch, arguments):
    captured = []

    def capture(self, config, options):
        captured.append(config)
        assert config.cmd_opts is options

    # Parser, selección de INI/TOML y constructor originales. No se despacha
    # ningún comando: el test valida Config explícitamente, sin conexión ni DDL.
    monkeypatch.setattr(CommandLine, "run_cmd", capture)
    CommandLine().main(arguments)
    assert len(captured) == 1
    return captured[0]


@pytest.mark.parametrize("absolute", [False, True])
def test_real_cli_single_ini_with_automatic_toml_is_accepted(monkeypatch, absolute):
    monkeypatch.chdir(env.BACKEND)
    ini = str(env.BACKEND / "alembic.ini") if absolute else "alembic.ini"
    config = cli_config(monkeypatch, ["-c", ini, "history"])
    assert config.config_file_name == ini
    assert config.toml_file_name == "pyproject.toml"
    assert config.config_ini_section == "alembic"
    assert config.cmd_opts.config == [ini]
    assert config.attributes == {}
    assert config.toml_alembic_config == {}
    # Con el validador anterior este objeto real fallaba por toml_file_name.
    env.validate_alembic_config(config)


@pytest.mark.parametrize("with_tool_section", [False, True])
def test_explicit_additional_toml_is_rejected(monkeypatch, tmp_path, with_tool_section):
    candidate = tmp_path / "pyproject.toml"
    candidate.write_text('[tool.alembic]\nscript_location="external"\n' if with_tool_section else "")
    config = cli_config(monkeypatch, [
        "-c", str(env.BACKEND / "alembic.ini"), "-c", str(candidate), "history",
    ])
    with pytest.raises(CommandError, match="TOML externa"):
        env.validate_alembic_config(config)


def test_explicit_default_named_toml_is_rejected_even_when_empty(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text("")
    config = cli_config(monkeypatch, [
        "-c", str(env.BACKEND / "alembic.ini"), "-c", "pyproject.toml", "history",
    ])
    assert config.toml_file_name == "pyproject.toml"
    assert config.toml_alembic_config == {}
    with pytest.raises(CommandError, match="TOML externa"):
        env.validate_alembic_config(config)


@pytest.mark.parametrize("content,accepted", [
    ('[project]\nname="synthetic"\n', True),
    ('[tool.alembic]\n', True),
    ('[tool.alembic]\nscript_location="external"\n', False),
    ('[tool.alembic]\n"sqlalchemy.url"="postgresql://localhost/other"\n', False),
    ('[tool.alembic]\ncustom="value"\n', False),
    ('[tool.alembic\ninvalid', False),
    ('[tool]\nalembic="invalid"\n', False),
])
def test_automatic_candidate_cannot_supply_effective_options(monkeypatch, tmp_path, content, accepted):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(content)
    config = cli_config(monkeypatch, ["-c", str(env.BACKEND / "alembic.ini"), "history"])
    if accepted:
        env.validate_alembic_config(config)
    else:
        with pytest.raises(CommandError):
            env.validate_alembic_config(config)


@pytest.mark.parametrize("change", ["ini", "section", "url", "connection", "engine", "attribute", "script", "pythonpath", "x", "tag"])
def test_real_cli_configuration_overrides_stay_rejected(monkeypatch, tmp_path, change):
    ini = env.BACKEND / "alembic.ini"
    arguments = ["-c", str(ini)]
    if change == "ini":
        alternate = tmp_path / "alembic.ini"
        shutil.copyfile(ini, alternate)
        arguments = ["-c", str(alternate)]
    elif change == "section":
        arguments += ["-n", "external"]
    elif change == "x":
        arguments += ["-x", "url=external"]
    config = cli_config(monkeypatch, arguments + ["history"])
    if change == "url":
        config.set_main_option("sqlalchemy.url", "postgresql://localhost/other")
    elif change in {"connection", "engine", "attribute"}:
        config.attributes[change] = object()
    elif change == "script":
        config.set_main_option("script_location", str(tmp_path))
    elif change == "pythonpath":
        config.set_main_option("prepend_sys_path", str(tmp_path))
    elif change == "tag":
        # history no admite --tag. Se utiliza su parser real sin despachar el
        # subcomando, que solo queda representado en Namespace.
        parser = CommandLine().parser
        config.cmd_opts = parser.parse_args(["-c", str(ini), "stamp", "--tag", "external", "head"])
    with pytest.raises(CommandError):
        env.validate_alembic_config(config)


def test_programmatic_toml_without_cli_provenance_stays_rejected():
    config = Config(str(env.BACKEND / "alembic.ini"), toml_file="pyproject.toml")
    with pytest.raises(CommandError, match="TOML externa"):
        env.validate_alembic_config(config)


def test_alembic_config_environment_cannot_select_toml(monkeypatch, tmp_path):
    candidate = tmp_path / "pyproject.toml"
    candidate.write_text("")
    monkeypatch.setenv("ALEMBIC_CONFIG", str(candidate))
    config = cli_config(monkeypatch, ["-c", str(env.BACKEND / "alembic.ini"), "history"])
    assert config.toml_file_name == str(candidate)
    with pytest.raises(CommandError, match="TOML externa"):
        env.validate_alembic_config(config)


def test_temporary_flat_copy_uses_effective_backend_path(monkeypatch, tmp_path):
    # Misma raíz app/, alembic/, alembic.ini; no nivel backend adicional.
    shutil.copytree(env.BACKEND / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(env.BACKEND / "alembic.ini", tmp_path / "alembic.ini")
    shutil.copytree(env.BACKEND / "alembic", tmp_path / "alembic", ignore=shutil.ignore_patterns("__pycache__"))
    script = '''
from unittest.mock import patch
import psycopg
from sqlalchemy.engine import Engine
from alembic.config import CommandLine
from app.db.alembic_environment import BACKEND, validate_alembic_config
from pathlib import Path
assert BACKEND == Path.cwd()
def capture(self, config, options):
    assert config.config_file_name == "alembic.ini"
    assert config.toml_file_name == "pyproject.toml"
    validate_alembic_config(config)
with patch.object(psycopg, "connect", side_effect=AssertionError("DB")), patch.object(Engine, "connect", side_effect=AssertionError("SQL")), patch.object(CommandLine, "run_cmd", capture):
    CommandLine().main(["-c", "alembic.ini", "history"])
'''
    result = subprocess.run([sys.executable, "-c", script], cwd=tmp_path,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_real_cli_config_passes_validation_before_connection_without_opening_it(monkeypatch):
    config = cli_config(monkeypatch, ["-c", str(env.BACKEND / "alembic.ini"), "history"])
    context = SimpleNamespace(config=config, is_offline_mode=lambda: False)
    factory = MagicMock(side_effect=RuntimeError("stop before connection"))
    monkeypatch.setattr(env, "migration_connection", factory)
    with pytest.raises(RuntimeError, match="stop before connection"):
        env.run_environment(context)
    factory.assert_called_once_with()


@pytest.mark.parametrize("key", ["PGHOST", "PGPASSWORD", "DATABASE_URL"])
def test_real_cli_does_not_bypass_connection_environment_guard(monkeypatch, key):
    from app.db import migrations

    config = cli_config(monkeypatch, ["-c", str(env.BACKEND / "alembic.ini"), "history"])
    env.validate_alembic_config(config)
    monkeypatch.setenv(key, "synthetic")
    monkeypatch.setattr(migrations, "require_migration_user", lambda: None)
    connect = MagicMock(side_effect=AssertionError("No debe abrir conexión"))
    monkeypatch.setattr(migrations.psycopg, "connect", connect)
    context = MagicMock(config=config)
    context.is_offline_mode.return_value = False
    with pytest.raises(CommandError, match="Migraciones detenidas"):
        env.run_environment(context)
    connect.assert_not_called()
    context.configure.assert_not_called()
