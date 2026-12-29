import os
import stat
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePath

from fastmail_sieve.sieve.includes import inline
from fastmail_sieve.sieve.script import BLOCK_NAMES as FRAGMENT_NAMES

CONFIG_FILE = "fastmail-sieve.toml"
ASSEMBLED_FILE = "rules.sieve"
OPTIONS = ("rules-dir", "variables-file")


@dataclass(frozen=True)
class Config:
    rules_dir: str = "rules"
    variables_file: str = "variables.toml"

    @property
    def fragment_files(self):
        return tuple(f"{self.rules_dir}/{name}.sieve" for name in FRAGMENT_NAMES)


def _trusted(directory):
    """Whether this user controls the directory: someone else's, or a world-writable
    one such as /tmp, could plant rules that a push would send to your account."""
    if not hasattr(os, "getuid"):
        return True
    info = directory.stat()
    return info.st_uid == os.getuid() and not info.st_mode & stat.S_IWOTH


def find_root(start):
    """The nearest directory, from `start` upwards, that has a config file or a
    rules fragment. `start` is the user's own choice; a parent must be trusted."""
    fragments = Config().fragment_files
    for directory in (start, *start.parents):
        if directory != start and not _trusted(directory):
            continue
        if (directory / CONFIG_FILE).is_file() or any(
            (directory / name).is_file() for name in fragments
        ):
            return directory
    return None


def _inside(root, key, value):
    """A path from the config file, which a cloned repository controls: it must be
    relative and stay inside the project, so a command cannot write elsewhere."""
    path = PurePath(value)
    inside = (
        value
        and not path.is_absolute()
        and ".." not in path.parts
        and (Path(root) / path).resolve().is_relative_to(Path(root).resolve())
    )
    if not inside:
        raise RuntimeError(
            f"{CONFIG_FILE}: {key} must be a relative path inside the project"
        )
    return value


def load_config(root):
    path = root / CONFIG_FILE
    if not path.is_file():
        return Config()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise RuntimeError(f"{CONFIG_FILE}: {error}") from error
    unknown = sorted(set(data) - set(OPTIONS))
    if unknown:
        raise RuntimeError(
            f"{CONFIG_FILE}: unknown option {', '.join(unknown)} (known: {', '.join(OPTIONS)})"
        )
    for key, value in data.items():
        if not isinstance(value, str):
            raise RuntimeError(f"{CONFIG_FILE}: {key} must be a string")
    defaults = Config()
    return Config(
        rules_dir=_inside(root, "rules-dir", data.get("rules-dir", defaults.rules_dir)),
        variables_file=_inside(
            root,
            "variables-file",
            data.get("variables-file", defaults.variables_file),
        ),
    )


@dataclass(frozen=True)
class Project:
    """A rules project: its root directory and its config. Every project file is
    reached through here, so nothing depends on the working directory."""

    root: Path
    config: Config = field(default_factory=Config)

    @classmethod
    def load(cls, root):
        root = Path(root)
        return cls(root, load_config(root))

    @property
    def fragment_files(self):
        """The three fragments, named relative to the root (as shown to users)."""
        return self.config.fragment_files

    @property
    def variables_file(self):
        return self.config.variables_file

    def path(self, name):
        """Where a project file is. A cloned repository controls its symlinks, so
        one that leads out of the project is refused: commands write to these."""
        path = self.root / name
        if not path.resolve().is_relative_to(self.root.resolve()):
            raise RuntimeError(f"{name} is a link to outside the project")
        return path

    def include_file(self, name):
        """The file of `include "name";`: a script next to the fragments."""
        return f"{self.config.rules_dir}/{name}.sieve"

    def _load(self):
        """The three blocks with their includes replaced by the files they name, and
        name -> text of every file that took, in the order they start."""
        files = {}

        def expand(name):
            files[name] = self._read(name)
            try:
                return inline(files[name], include)
            except ValueError as error:
                raise RuntimeError(f"{name}: {error}") from error

        def include(script):
            name = self.include_file(script)
            if name.casefold() in {file.casefold() for file in files}:
                raise ValueError(f"{name} is already included: include a file once")
            if not self.path(name).is_file():
                raise ValueError(f"it includes {name}, which does not exist")
            return expand(name)

        return tuple(expand(name) for name in self.fragment_files), files

    @property
    def rules_files(self):
        """Every rules file, in the order they run."""
        return tuple(self.read_files())

    @property
    def unused_files(self):
        """Sieve files among the rules that no fragment includes, so that never run.
        The directories are where older versions read a split fragment."""
        used = {self.path(name).resolve() for name in self.rules_files}
        rules = self.root / self.config.rules_dir
        return [
            path.relative_to(self.root).as_posix()
            for directory in (rules, *(rules / name for name in FRAGMENT_NAMES))
            for path in sorted(directory.glob("*.sieve"))
            if path.is_file()
            and not path.name.startswith(".")
            and path.resolve() not in used
            and path != self.root / ASSEMBLED_FILE
        ]

    def read_files(self):
        """name -> text of every rules file, in the order they run."""
        return self._load()[1]

    def read_fragments(self):
        """The text of the three blocks, with their includes inlined."""
        return self._load()[0]

    def _read(self, name):
        try:
            return self.path(name).read_text(encoding="utf-8")
        except FileNotFoundError as error:
            missing = Path(error.filename).relative_to(self.root).as_posix()
            directory = missing.removesuffix(".sieve")
            if any((self.root / directory).glob("*.sieve")):
                raise RuntimeError(
                    f"{missing} not found, and {directory}/ is no longer read: move "
                    f"its files to {self.config.rules_dir}/ and write an "
                    f'`include "name";` line for each in {missing}'
                ) from error
            raise RuntimeError(
                f"{missing} not found: run from your rules project (or use -C DIR), "
                "or create one with `fastmail-sieve init`"
            ) from error
