import os
import logging
import string
try:
    from gi.repository import GLib
    DATA_DIR = GLib.get_user_data_dir()
    CONF_DIR = GLib.get_user_config_dir()
except Exception:
    DATA_DIR = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    CONF_DIR = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))

APP_NAME = "cipher"
APP_VERSION = "5.0"

ALPHA_B24 = "BCDFGHJKMPQRTVWXY2346789"
ALPHA_B25 = "BCDFGHJKMNPQRTVWXY2346789"
AMBIGUOUS = "Il1O0|"
PBKDF2_ITERATIONS = 600_000
AUTO_LOCK_POLL_SECONDS = 15

WORDLIST = (
    "absurd", "acid", "alien", "amber", "anchor", "arcade", "arrow", "atomic", "bandit", "beacon",
    "binary", "blaze", "bullet", "bypass", "cactus", "carbon", "cipher", "cobalt", "cosmic", "crater",
    "crypto", "cypher", "dagger", "danger", "diesel", "dragon", "dynamo", "echo", "eclipse", "engine",
    "falcon", "filter", "flame", "fossil", "fusion", "galaxy", "ghost", "glitch", "gravity", "hazard",
    "helium", "horizon", "hybrid", "hyper", "impact", "inferno", "iron", "jaguar", "joker", "jungle",
    "karma", "kinetic", "krypton", "laser", "legacy", "liquid", "lunar", "magma", "matrix", "meteor",
    "mutant", "nebula", "neon", "nexus", "ninja", "nitro", "nuclear", "obsidian", "omega", "orbit",
    "outlaw", "oxygen", "phantom", "phoenix", "pixel", "plasma", "poison", "pulsar", "quantum", "radar",
    "radium", "raptor", "rebel", "relic", "rocket", "rogue", "savage", "shadow", "signal", "silver",
    "sniper", "solar", "specter", "static", "stealth", "strike", "syntax", "target", "titan", "toxic",
    "turbo", "ultra", "vacuum", "vapor", "vector", "velocity", "venom", "viper", "virus", "vortex",
    "vulcan", "warp", "weapon", "wraith", "xenon", "zenith", "zero", "zombie"
)

LOG_FILE      = os.path.join(DATA_DIR, "vaultforge.log")
CONFIG_PATH   = os.path.join(CONF_DIR, "vaultforge_settings.json")
DEFAULT_VAULT = os.path.join(DATA_DIR, "vaultforge_db.dat")

def configure_logging() -> None:
    root = logging.getLogger()
    if root.handlers:
        return
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        logging.basicConfig(filename=LOG_FILE, level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    except OSError:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

configure_logging()

ENGINES = [
    "password",
    "passphrase",
    "pin / passcode",
    "network credentials",
    "uuid / api tokens",
    "custom mask",
    "block key",
    "modern product key",
    "classic product key",
    "legacy mod7 key",
    "emoji sequence",
]

PALETTES = [
    ("custom hex", ""),
    ("synthwave neon", "#ff2a5f"),
    ("matrix terminal", "#00ff66"),
    ("cyber cyan", "#00f0ff"),
    ("dracula violet", "#bd93f9"),
    ("nord ice", "#88c0d0"),
    ("monokai gold", "#e6db74"),
    ("emerald lime", "#a6e22e"),
    ("crimson red", "#ff3333"),
    ("monochrome", "#d4d4d4"),
]

TYPE_FILTERS = [
    "all",
    "favorites ⭐",
    "passwords",
    "passphrases",
    "pins & passcodes",
    "product keys",
    "api tokens",
    "network configs",
    "custom blocks",
    "masked keys",
]

def _parse_hex_rgb(accent: str) -> tuple[str, int, int, int]:
    cleaned = accent.strip()
    if not cleaned.startswith("#"):
        cleaned = f"#{cleaned}"
    try:
        if len(cleaned) == 4:
            r, g, b = tuple(int(cleaned[i] * 2, 16) for i in (1, 2, 3))
            return f"#{r:02x}{g:02x}{b:02x}", r, g, b
        if len(cleaned) == 7:
            r, g, b = tuple(int(cleaned[i:i+2], 16) for i in (1, 3, 5))
            return f"#{r:02x}{g:02x}{b:02x}", r, g, b
    except ValueError:
        pass
    return "#ff2a5f", 255, 42, 95


def _contrast_safe_accent(r: int, g: int, b: int, is_dark: bool) -> str:
    lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
    if not is_dark and lum > 0.45:
        scale = 0.45 / lum
        return f"#{int(r * scale):02x}{int(g * scale):02x}{int(b * scale):02x}"
    if is_dark and lum < 0.25:
        boost = lambda c: min(255, int(c + (255 - c) * 0.35))
        return f"#{boost(r):02x}{boost(g):02x}{boost(b):02x}"
    return f"#{r:02x}{g:02x}{b:02x}"


def get_css(accent, glow, font, radius, is_dark: bool = True):
    accent, r, g, b = _parse_hex_rgb(accent)
    ink = _contrast_safe_accent(r, g, b, is_dark)
    bg_alpha = 0.09 if is_dark else 0.11
    border_alpha = 0.35 if is_dark else 0.42
    shadow_css = f"text-shadow: 0 0 {glow}px rgba({r}, {g}, {b}, 0.4);" if is_dark else "text-shadow: none;"

    if is_dark:
        badges = """
        .badge-blue   { background: rgba(59, 130, 246, 0.16); color: #60a5fa; border: 1px solid rgba(59, 130, 246, 0.45); }
        .badge-green  { background: rgba(16, 185, 129, 0.16); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.45); }
        .badge-amber  { background: rgba(245, 158, 11, 0.16); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.45); }
        .badge-red    { background: rgba(239, 68, 68, 0.16); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.45); }
        .badge-purple { background: rgba(168, 85, 247, 0.16); color: #c084fc; border: 1px solid rgba(168, 85, 247, 0.45); }
        .badge-cyan   { background: rgba(6, 182, 212, 0.16); color: #22d3ee; border: 1px solid rgba(6, 182, 212, 0.45); }
        .badge-gold   { background: rgba(234, 179, 8, 0.2); color: #facc15; border: 1px solid rgba(234, 179, 8, 0.55); }
        .fav-star     { color: #facc15; }
        """
    else:
        badges = """
        .badge-blue   { background: rgba(37, 99, 235, 0.12); color: #1d4ed8; border: 1px solid rgba(37, 99, 235, 0.35); }
        .badge-green  { background: rgba(5, 150, 105, 0.12); color: #047857; border: 1px solid rgba(5, 150, 105, 0.35); }
        .badge-amber  { background: rgba(217, 119, 6, 0.12); color: #b45309; border: 1px solid rgba(217, 119, 6, 0.35); }
        .badge-red    { background: rgba(220, 38, 38, 0.12); color: #b91c1c; border: 1px solid rgba(220, 38, 38, 0.35); }
        .badge-purple { background: rgba(124, 58, 237, 0.12); color: #6d28d9; border: 1px solid rgba(124, 58, 237, 0.35); }
        .badge-cyan   { background: rgba(8, 145, 178, 0.12); color: #0e7490; border: 1px solid rgba(8, 145, 178, 0.35); }
        .badge-gold   { background: rgba(202, 138, 4, 0.14); color: #a16207; border: 1px solid rgba(202, 138, 4, 0.4); }
        .fav-star     { color: #d97706; }
        """

    return f"""
    .key-display {{
        font-family: '{font}', monospace;
        font-size: 1.45rem;
        font-weight: 900;
        letter-spacing: 0.06em;
        color: {ink};
        background: rgba({r}, {g}, {b}, {bg_alpha});
        border: 1px solid rgba({r}, {g}, {b}, {border_alpha});
        border-radius: {radius}px;
        padding: 18px 20px;
        {shadow_css}
    }}
    .badge {{
        font-family: '{font}', monospace;
        font-size: 0.72rem;
        font-weight: 700;
        padding: 2px 8px;
        border-radius: {max(4, radius - 4)}px;
        text-transform: lowercase;
    }}
    {badges}
    .entropy-meta {{ opacity: 0.78; font-family: '{font}', monospace; font-size: 0.82rem; }}
    .crack-label  {{ opacity: 0.88; font-family: '{font}', monospace; font-size: 0.82rem; color: {ink}; }}
    .danger-label {{ color: {ink}; font-weight: 900; }}
    .bulk-mono    {{ font-family: '{font}', monospace; font-size: 0.9rem; }}
    .vault-secret {{ font-family: '{font}', monospace; font-size: 0.88rem; opacity: 0.82; }}
    levelbar.ent-weak block.filled   {{ background-color: #e01b24; }}
    levelbar.ent-mid block.filled    {{ background-color: #e5a50a; }}
    levelbar.ent-strong block.filled {{ background-color: #2ec27e; }}
    """.encode('utf-8')



