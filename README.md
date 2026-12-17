# client_diff

[Русская версия](README.ru.md)

Tools that show what differs between two World of Tanks clients, for example the live client and the Common Test one.

| Script | What it does |
|---|---|
| `diff.py` | lists added, removed and changed files and new text strings |
| `icons.py` | extracts icons of new vehicles |
| `compare.py` | builds an HTML report of new vehicles and stat changes |

Requires Python 3, no extra packages. The game folders are only read.

## Quick start

The order matters: old client first, new client second.

```bash
G="$HOME/Library/Application Support/Wargaming.net Game Center/Bottles/wargaminggamecenter64/drive_c/Games"
S="/Users/silhouette/projects/wotmods/scripts/client_diff"
python3 -I "$S/diff.py" "$G/World_of_Tanks_EU" "$G/World_of_Tanks_CT"
python3 -I "$S/icons.py" "$G/World_of_Tanks_EU" "$G/World_of_Tanks_CT"
python3 -I "$S/compare.py" "$G/World_of_Tanks_EU" "$G/World_of_Tanks_CT"
open "$S/output/reports/report.html"
```

`~` is not expanded inside quotes, so use `"$HOME/..."`.

## Output folder

```
output/
  diff/      file lists and new strings
  icons/     <nation>/<tag>/ and 600x450/
  lists/     added_vehicles.txt, added_vehicles_short.txt
  reports/   report.html, report.en.html
```

## diff.py

```bash
python3 -I diff.py <old_client> <new_client>
```

The terminal shows file counts, new packages, new, changed and removed vehicle files, and the number of new text strings. These files are written to `output/diff/` and overwritten on every run:

| File | Content |
|---|---|
| `added.txt` | files only in the new client |
| `removed.txt` | files only in the old client |
| `changed.txt` | files whose size or CRC differs |
| `new_strings.txt` | new text keys: `.mo` file, key, text |

- With a wrong path `diff.py` does not report an error: it prints zeros and overwrites these files with empty ones.
- Only `res/packages/*.pkg` and `res/text/lc_messages/*.mo` are compared.
- Only new text keys are listed, not edits to existing text.
- A large `removed` count is probably because the clients have different sets of installed resources.

## icons.py

```bash
python3 -I icons.py <old_client> <new_client> [output_folder]
```

Saves to `output/icons/<nation>/<tag>/` unless an output folder is given:

| File | Icon |
|---|---|
| `big.png`, `small.png`, `contour.png` | in-game vehicle icons |
| `shop_180x135.png`, `shop_360x270.png`, `shop_600x450.png` | shop images |

The 600x450 images are also copied into one folder, `output/icons/600x450/<nation>-<tag>.png`. Some vehicles may lack some or all icons. Existing files with the same names are overwritten.

## compare.py

```bash
python3 -I compare.py <old_client> <new_client> [report.html]
```

Writes `report.html` (Russian) and `report.en.html` (English) to `output/reports/`, or to the given path and its `.en.html` twin. Each is a single offline page; `ui.html` is their template.

- Only new vehicles and vehicles with at least one changed value are listed. Siege mode is a separate entry.
- You can search by name and filter by status, nation and tier.
- The top table shows the top configuration (highest level module of each kind) without crew, equipment or perks. Damage and penetration are for the gun's first shell.
- The list of all changes includes shared modules and shells. Some parameter names are left as in the game files.
- Looks, sounds and track physics are filtered out.

### New vehicles list

Each run also writes `output/lists/added_vehicles.txt`: every new vehicle with its tag, nation, class, tier, game tags and key stats, in English. `added_vehicles_short.txt` is a compact list to paste into Discord: name, tier, class and subclass (from the `role_*` tag), grouped by nation.

### Colours

Green ✓ means better, red ✗ worse. More is better except for reload, aiming, dispersion and stabilisation, other times and delays, weight, fire chance, costs and terrain resistance. Changes with no clear direction stay uncoloured. The rules for the full list are `verdict()` in `compare.py`; for the top table they are `LOWER` in `ui.html`.

## Reading the results

- A file in the client does not mean the content is available to players, or ever will be.
- A changed vehicle XML does not necessarily mean a balance change.

## Where the data is

| What | Where |
|---|---|
| vehicle stats and game scripts | `res/packages/scripts.pkg` |
| maps | packages in `res/packages` named after the maps |
| vehicle models and textures | mostly `res/packages/vehicles_level_*.pkg` |
| icons | `res/packages/gui-part*.pkg` |
| names and descriptions | `res/text/lc_messages/*.mo` (not inside a `.pkg`) |

A `.pkg` is a ZIP archive, so a single file can be extracted. Run from the game folder and extract outside of it:

```bash
unzip res/packages/scripts.pkg 'scripts/item_defs/vehicles/czech/Cz42_Drak.xml' -d "$HOME/wot_unpacked"
```

- Vehicle XML is in the binary BigWorld format; `unpack()` in `compare.py` reads it.
- `.pyc` is compiled Python and needs a decompiler.
