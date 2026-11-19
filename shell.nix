{ pkgs ? import <nixpkgs> {} }:

pkgs.mkShell {
  packages = [
    (pkgs.python3.withPackages (ps: [
      ps.pygobject3
      ps.cryptography
    ]))
    pkgs.gobject-introspection
    pkgs.gtk4
    pkgs.libadwaita
  ];
}
