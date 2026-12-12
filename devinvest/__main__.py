"""Entry point for devinvest CLI."""

import sys
from .ui import run_app


def main() -> int:
    try:
        run_app()
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print(f"Erro ao iniciar devinvest: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
