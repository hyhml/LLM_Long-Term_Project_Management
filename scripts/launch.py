"""Call a manager command in UTF-8 mode without importing from the project."""
import re
import runpy
import sys
from pathlib import Path


def main():
    scripts = Path(__file__).resolve().parent
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):
        print('Usage: run <command> [arguments], e.g. run read_context rules')
        return
    name = sys.argv.pop(1).removeprefix("scripts/").removesuffix(".py")
    if not re.fullmatch('[a-z][a-z0-9_]*', name) or name == 'launch':
        raise SystemExit('Expected an LTPM command name.')
    target = scripts / (name + '.py')
    if not target.is_file() or target.is_symlink():
        raise SystemExit('Unknown LTPM command: ' + name)
    sys.path.insert(0, str(scripts))
    sys.argv[0] = str(target)
    runpy.run_path(str(target), run_name='__main__')


if __name__ == '__main__':
    main()
