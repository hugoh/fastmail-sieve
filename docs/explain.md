# Reading `explain`

Rules are numbered in the order they run: your `top` and `middle` rules, then
Fastmail's UI rules, then your `bottom` rules. Each section has its own
heading. Output is coloured on a terminal; `NO_COLOR=1` or `--color never`
turns it off, and `--width N` sets the table width.

| Marker | Meaning |
|--------|---------|
| 📌 | Pin (flag) the message |
| 📁 | Move: file into a folder and stop |
| 🔖 | Label: copy into a folder and keep going |
| 🚮 | Trash |
| 🚫 | Junk / spam |
| 🛑 | Stop applying further rules |
| ❗ | Duplicate UI rule, or your rule overlaps a UI rule |

In conditions the wording is dim and the values being matched (addresses,
domains, subjects) are shown at normal brightness; with `explain script`,
Fastmail's own rules are dim throughout. Variable wording comes from `variables.toml`.
