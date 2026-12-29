import click

from fastmail_sieve.commands._options import confirm, invoke, progress_console
from fastmail_sieve.fastmail.blocks import NO_BLOCKS
from fastmail_sieve.project import FRAGMENT_HEADERS
from fastmail_sieve.remote import load_remote
from fastmail_sieve.sieve.includes import extract, included_names
from fastmail_sieve.sieve.script import split
from fastmail_sieve.ui.tables import echo


@click.command(
    "pull",
    short_help="overwrite the rules/ fragments with Fastmail's managed blocks "
    "(asks first when that would replace local changes)",
)
@click.option("--yes", is_flag=True, help="replace local changes without asking")
@click.pass_context
def command(ctx, **options):
    """Overwrite the rules/ fragments with Fastmail's managed blocks. It asks
    first when that would replace local changes."""
    invoke(ctx, run, options)


def _incoming(project, blocks):
    """name -> text of the files that the blocks become."""
    files = {}
    for fragment, content in zip(project.fragment_files, blocks, strict=True):
        try:
            text, included = extract(content)
            for name in included:
                if project.include_file(name) in files:
                    raise ValueError(f"{name!r} is also included by another block")
        except ValueError as error:
            raise RuntimeError(
                f"cannot pull {fragment}: the include comments in Fastmail's block "
                f"are damaged ({error}). Push your files, or repair the comments"
            ) from error
        if not included and _included_files(project, fragment):
            raise RuntimeError(
                f"cannot pull {fragment}: it includes other files, but Fastmail's "
                "block has no include comments to say which file its rules belong "
                f"to. Push your files first, or empty {fragment} to pull it whole"
            )
        files[fragment] = text
        files |= {project.include_file(name): body for name, body in included.items()}
    return files


def _included_files(project, name, seen=()):
    """The files that a local file includes, directly or not. Ones that do not
    exist are skipped: a pull can bring them back."""
    try:
        names = included_names(_read(project, name) or "")
    except ValueError as error:
        raise RuntimeError(f"{name}: {error}") from error
    found = []
    for file in map(project.include_file, names):
        if file not in (*seen, *found) and _read(project, file) is not None:
            found += [file, *_included_files(project, file, (*seen, *found, file))]
    return found


def _read(project, name):
    path = project.path(name)
    return path.read_text(encoding="utf-8") if path.is_file() else None


def _local_changes(project, incoming):
    """Files whose content differs from Fastmail's and is more than an empty or
    untouched scaffold file."""
    headers = dict(zip(project.fragment_files, FRAGMENT_HEADERS.values(), strict=True))
    changed = []
    for name, content in incoming.items():
        existing = _read(project, name) or ""
        if existing in (content, headers.get(name)) or not existing.strip():
            continue
        changed.append(name)
    return changed


def run(args, project):
    console = progress_console()
    try:
        blocks = split(load_remote(console=console))
    except ValueError as error:
        raise RuntimeError(f"{NO_BLOCKS} ({error})") from error
    incoming = _incoming(project, blocks)
    removed = [
        name
        for fragment in project.fragment_files
        for name in _included_files(project, fragment)
        if name not in incoming
    ]
    at_risk = [
        *_local_changes(project, incoming),
        *(f"{name} (deleted)" for name in removed),
    ]
    if at_risk and not args.yes:
        echo("Pulling would replace local changes in:")
        for name in at_risk:
            echo(f"  {name}")
        if not confirm("Replace them with Fastmail's blocks?"):
            echo("✗ Not pulled", style="red")
            return 1
    if not removed and all(_read(project, n) == t for n, t in incoming.items()):
        console.print("✓ Already up to date", style="green", markup=False)
        return 0
    for name, content in incoming.items():
        project.path(name).write_text(content, encoding="utf-8")
    for name in removed:
        project.path(name).unlink()
    console.print(
        f"✓ Pulled the managed blocks into {', '.join(incoming)}",
        style="green",
        markup=False,
    )
    return 0
