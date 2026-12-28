"""Run the CLI from a source checkout with v3 runtime dependencies installed."""
if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
    from pacs_client.cli import main

    raise SystemExit(main())
