# Contributing

Bug reports and ideas are welcome as [issues](https://github.com/ijtan/pixoo-claude-hacs/issues/new/choose). For a larger change, open an issue first, so that no work is lost.

## Set up

You need Python 3.14.

```bash
pip install -r requirements-test.txt
pytest
```

To work on pages only, Python and Pillow are enough. [Widgets, pages and themes](docs/widgets.md) shows how to draw pages on your computer and how to add a widget. [Design](docs/DESIGN.md) explains how it all fits together and which rules the code keeps.

## Before a pull request

CI runs these checks:

```bash
ruff check .
ruff format --check .
mypy custom_components/pixoo_claude
pytest
```

- **Did a page change on purpose?** Look at it with `python scripts/preview.py`, then accept the new pixels with `pytest tests/pure --update-golden`.
- **Did the look change?** Redraw the pictures of the documentation with `python scripts/preview.py --docs`.
- **Is there a new option?** Add its text to `translations/en.json` and to the [guide](docs/guide.md).
- **Use made-up data** in examples and tests. Do not put your own entity ids or addresses in them.
- **Leave the Claude critter as it is.** Its shape and colours are fixed. It may only move.

## Releases

A push to `main` that changes the integration is released after all tests pass. The last number of the version goes up by itself. For a larger step, write the version in `manifest.json` and add a section to [CHANGELOG.md](CHANGELOG.md): breaking changes first, in a warning, then what is new and what is fixed. It becomes the top of the release notes.

The first line of each commit also becomes a line in the [release notes](https://github.com/ijtan/pixoo-claude-hacs/releases). Write it for users, in the style of the ones before it, such as `fix: a cleared alert leaves on time`.

## License

What you contribute is shared under the [license](LICENSE) of this project.
