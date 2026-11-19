import sys
import os
import signal

try:
    from .cli import build_parser, run_cli
except (ImportError, ValueError):
    from cli import build_parser, run_cli

def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    parser = build_parser()

    if len(sys.argv) > 1 and sys.argv[1] != "--gui":
        args = parser.parse_args()
        if not args.gui:
            sys.exit(run_cli(args))

    has_display = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    try:
        if not has_display:
            raise RuntimeError("no display server found (DISPLAY/WAYLAND_DISPLAY unset)")
        try:
            from .app import VaultForgeUI
        except (ImportError, ValueError):
            from app import VaultForgeUI
        app = VaultForgeUI()
        sys.exit(app.run([sys.argv[0]]))
    except (ImportError, RuntimeError) as exc:
        print(f"[notice] GUI unavailable: {exc}", file=sys.stderr)
        print("[notice] on NixOS, run with: nix-shell --run \"python3 -m keygen\"", file=sys.stderr)
        print("[notice] falling back to CLI generator:\n", file=sys.stderr)
        args = parser.parse_args(["--entropy"])
        sys.exit(run_cli(args))
    except KeyboardInterrupt:
        sys.exit(130)

if __name__ == "__main__":
    main()
