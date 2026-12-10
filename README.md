# cipher

an offline credential generator and local encrypted vault written in python with gtk4 and libadwaita. it opens no network sockets and keeps everything on disk.

## generators and vault

- **eleven generator modes:** standard random passwords, passphrases built from multiple words with entropy estimates, numeric pins, networking strings (`mac`, `ipv6 ula`, `wpa2/3` hex, `wireguard`), `uuidv4` and api token shapes, custom template masks, segmented block keys, base24 and base25 windows product keys, modulo 7 windows 95 retail and oem keys (skipping site ids from 333 through 999 to match 1995 checksum rules), and a sequence of eighteen emojis for testing how login forms handle unicode input.
- **encrypted database:** stores entries inside an `aes-256-gcm` file keyed with `pbkdf2-sha256` at 600,000 rounds. supports search, tag, and type filters, json import and export, idle lock timers, clipboard clear timers, and an optional toggle that deletes the vault after three wrong master password attempts in a row.
- **gui and cli:** opens a desktop window following system light or dark settings when passed `--gui`, or runs directly in the terminal when given generator flags or launched without a display server.

## caveats worth knowing

- **wiping after three failed unlocks:** turning on database deletion after three bad attempts leaves zero recovery path. if caps lock is active or you mistype a character three times, the database is deleted with no confirmation dialog and no cloud backup.
- **clipboard timers vs clipboard managers:** the clipboard clear timer drops the current selection after a timeout, though if your desktop runs a separate clipboard history daemon, that daemon will already have saved the copied secret.
- **plaintext json exports:** exporting the vault to json writes unencrypted credentials to disk. delete or shred exported files right after moving or importing them.
- **legacy key formatting:** the windows 95 and base24/base25 generators only produce strings that satisfy offline structural checksums so old vm installs and test setups accept valid key formatting without touching sketchy keygen binaries.

## usage

on nixos (or any machine with `shell.nix`):

```zsh
nix-shell --run "python3 ."
```

### cli

```zsh
python3 . # generates a default password with symbols
python3 . -t passphrase -w 5 --entropy
python3 . -t pin -l 6 -n 4
python3 . -t legacy -n 3
```

### gui

the graphical interface needs `gtk4`, `libadwaita`, and `pygobject3`, while vault encryption relies on `cryptography` (`shell.nix` brings in all four):

```zsh
python3 . --gui
```

do not lose your master password. everything lives locally under `~/.local/share` with no recovery email or reset flow.
