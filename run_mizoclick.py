"""PyInstaller entry point (absolute import so the frozen app starts cleanly)."""
from mizoclick.app import main

if __name__ == '__main__':
    raise SystemExit(main())
