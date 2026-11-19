import sys
import argparse
from typing import Dict, Any

try:
    from .crypto import VaultManager
    from .engines import ENGINE_FUNCS, estimate_crack_time
    from .constants import ENGINES
except (ImportError, ValueError):
    from crypto import VaultManager
    from engines import ENGINE_FUNCS, estimate_crack_time
    from constants import ENGINES

ENGINE_MAP = {
    "password": 0, "pass": 0,
    "passphrase": 1, "phrase": 1,
    "pin": 2,
    "net": 3, "network": 3, "mac": 3, "wireguard": 3,
    "uuid": 4, "token": 4, "api": 4, "hex": 4,
    "mask": 5, "regex": 5,
    "block": 6, "custom": 6,
    "b25": 7, "windows": 7,
    "b24": 8, "oem": 8,
    "legacy": 9, "retro": 9, "win95": 9,
    "emoji": 10,
}

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keygen",
        description="vaultforge cli // generate passwords, tokens, and cryptographic keys without gui bloat",
    )
    parser.add_argument("--gui", action="store_true", help="force launch libadwaita gui")
    parser.add_argument("-t", "--type", default="password", choices=list(ENGINE_MAP.keys()), help="generation engine type")
    parser.add_argument("-l", "--len", type=int, default=20, help="length for password or pin")
    parser.add_argument("-n", "--count", type=int, default=1, help="number of keys to generate")
    parser.add_argument("-w", "--words", type=int, default=4, help="word count for passphrase")
    parser.add_argument("-s", "--sep", default="-", help="separator for passphrase or block keys")
    parser.add_argument("-m", "--mask", default="AAAA-####-@@@@", help="mask template for regex nightmare")
    parser.add_argument("--no-upper", action="store_true", help="exclude uppercase in password")
    parser.add_argument("--no-lower", action="store_true", help="exclude lowercase in password")
    parser.add_argument("--no-digits", action="store_true", help="exclude digits in password")
    parser.add_argument("--no-symbols", action="store_true", help="exclude symbols in password")
    parser.add_argument("--ambiguous", action="store_true", help="filter ambiguous characters (Il1O0|)")
    parser.add_argument("--exclude", default="", help="custom characters to exclude")
    parser.add_argument("--entropy", action="store_true", help="display entropy bits and estimated crack time")
    return parser

def run_cli(args: argparse.Namespace) -> int:
    state = dict(VaultManager.DEFAULTS)
    mode_idx = ENGINE_MAP.get(args.type, 0)
    state["engine_mode"] = mode_idx

    # Apply cli overrides
    if args.len:
        state["pwd_len"] = args.len
        state["pin_len"] = args.len
        state["pin_preset"] = 2
        state["phrase_words"] = args.len
    if args.no_upper: state["pwd_u"] = False
    if args.no_lower: state["pwd_l"] = False
    if args.no_digits: state["pwd_d"] = False
    if args.no_symbols: state["pwd_s"] = False
    if args.ambiguous: state["pwd_ambig"] = True
    if args.exclude: state["pwd_exclude"] = args.exclude
    if args.words: state["phrase_words"] = args.words
    if args.sep: state["phrase_sep"] = state["ckb_sep"] = args.sep
    if args.mask: state["mask_fmt"] = args.mask

    gen_func = ENGINE_FUNCS[mode_idx] if 0 <= mode_idx < len(ENGINE_FUNCS) else ENGINE_FUNCS[0]
    for _ in range(max(1, args.count)):
        val, type_name, bits = gen_func(state)
        if args.entropy:
            crack = estimate_crack_time(bits)
            print(f"{val}  [{type_name} | {int(bits)} bits | crack: {crack}]")
        else:
            print(val)

    return 0

if __name__ == "__main__":
    parser = build_parser()
    sys.exit(run_cli(parser.parse_args()))
