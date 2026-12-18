# job-harvest — devShell with the toolchain and nothing else.
# The Python dependencies are pinned by uv.lock (`uv sync --frozen`), not by Nix.
{
  description = "job-harvest: a list of target companies and a watch on their ATS/careers pages";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";

  outputs =
    { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = import nixpkgs { inherit system; };
      # The formatters in treefmt.toml and the pre-commit hook's secret detector.
      fmtTools = with pkgs; [
        treefmt
        ruff
        nixfmt
        shfmt
        fish # fish_indent
        taplo
        gitleaks
      ];
    in
    {
      formatter.${system} = pkgs.writeShellApplication {
        name = "treefmt";
        runtimeInputs = fmtTools;
        text = ''exec treefmt "$@"'';
      };

      devShells.${system}.default = pkgs.mkShell {
        packages = [
          pkgs.python312
          pkgs.uv
        ]
        ++ fmtTools;
        env = {
          UV_PYTHON = "${pkgs.python312}/bin/python3";
          UV_PYTHON_DOWNLOADS = "never";
          # check.sh: nixpkgs' ruff, not the one in uv.lock, which does not start without nix-ld.
          RUFF = "${pkgs.ruff}/bin/ruff";
        };
        # Links .githooks/pre-commit into git's hooks (link-pre-commit.sh).
        shellHook = ''
          [ -d .venv ] || uv sync --frozen --quiet
        ''
        + builtins.readFile ./link-pre-commit.sh;
      };
    };
}
