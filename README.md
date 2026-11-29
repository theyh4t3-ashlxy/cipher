# cipher

a gtk4/libadwaita password forge, product-key archaeology kit, and local encrypted stash.

hey did you hear about this libad..- (*pan!*)
anyway, it generates keys offline, refuses to sync anything to anyone's cloud, and locks itself when you wander off.

## what's inside

- **eleven engines**: standard high-entropy passwords, multi-word passphrases, pins, networking junk (`mac`, `ipv6 ula`, `wpa2/3` hex, `wireguard`), `uuidv4` / api-shaped secrets, custom template masks, segmented block keys, base24/base25 modern & classic windows product keys, mod-7 windows 95 retail/oem fossils (still skipping `333`-`999` site IDs because 1995 microsoft deserves the accuracy), and an 18-emoji panic sequence when ascii stops feeling oppressive enough.
- **local encrypted stash**: `aes-256-gcm` vault file on disk keyed via `pbkdf2-sha256` (`600,000` rounds), complete with search/tag/type filters, json import/export, idle auto-lock, clipboard auto-clear timers, and an optional 3-strike nuke toggle that deletes the database if you mistype your own magic word three times in a row.
- **adaptive adwaita ui & headless cli**: follows system light/dark preferences cleanly in gtk4/libadwaita (`--gui` or default launch), or runs headless from the terminal when spinning up a window server feels like too much commitment.

## usage

on nixos (or anywhere with `shell.nix`):

```zsh
nix-shell --run "python3 ."
```

### cli

```zsh
# default 20-character password with symbols
python3 .

# 5-word passphrase with entropy math
python3 . -t passphrase -w 5 --entropy

# 4 numeric 6-digit pins
python3 . -t pin -l 6 -n 4

# retro mod-7 win95 keys, for educational nostalgia exclusively
python3 . -t legacy -n 3
```

### gui

requires `gtk4`, `libadwaita`, `pygobject3`, and `cryptography` (or `nix-shell`):

```zsh
python3 . --gui
```

remember your master password. there is no forgot-password link because nobody wants an account recovery email server living inside `~/.local/share`.
