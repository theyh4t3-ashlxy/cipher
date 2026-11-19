# cipher

a libadwaita password and credential generator with local encrypted vault storage.

runs as either a gtk4/adwaita desktop app or a standalone terminal cli.

## features

- multiple generation modes: passwords, passphrases, pins, tokens, product keys, and custom masks.
- local encrypted stash backed by aes-256-gcm with pbkdf2 key derivation.
- headless cli interface for scripts or environments without a display server.
- configurable clipboard auto-clear and auto-lock timeouts.

## usage

### cli

```bash
# generate a random 20-character password
python3 -m keygen

# generate a 5-word passphrase
python3 -m keygen -t passphrase -l 5

# generate 4 numeric pins with entropy stats
python3 -m keygen -t pin -l 6 -n 4 --entropy
```

### gui

requires gtk4 and libadwaita.

```bash
python3 -m keygen --gui
```

on nixos:

```bash
nix-shell --run "python3 -m keygen"
```
