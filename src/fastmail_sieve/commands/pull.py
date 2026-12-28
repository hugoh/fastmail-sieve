import click

from fastmail_sieve.commands._options import confirm, invoke, progress_console
from fastmail_sieve.fastmail.blocks import NO_BLOCKS
from fastmail_sieve.project import FRAGMENT_HEADERS
from fastmail_sieve.remote import load_remote
from fastmail_sieve.sieve.script import split, split_files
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
    """name -> text of the files that the blocks become. A block you keep split goes
    back into the files its comments name."""
    files = {}
    for fragment, content in zip(project.fragment_files, blocks, strict=True):
        if not project.split_names(fragment):
            files[fragment] = content
            continue
        directory = fragment.removesuffix(".sieve")
        try:
            parts = split_files(content)
        except RuntimeError as error:
            raise RuntimeError(
                f"cannot pull into {directory}/: Fastmail's block does not say which "
                f"file its rules belong to ({error}). Push your files first, or "
                f"replace the directory with an empty {fragment} to pull it whole"
            ) from error
        files |= {f"{directory}/{name}": text for name, text in parts.items()}
    return files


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
        for name in project.split_names(fragment)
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
