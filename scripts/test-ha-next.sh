#!/bin/sh
# The agent's tests against Home Assistant's next release — in that release's own image, one command, nothing
# installed on this machine but Docker:
#
#   scripts/test-ha-next.sh                       # the beta (ghcr.io/home-assistant/home-assistant:beta)
#   scripts/test-ha-next.sh dev                   # the development build
#   scripts/test-ha-next.sh 2026.12.0b1 -k theme  # any tag; what follows goes to pytest
#
# The image's own Home Assistant is the one tested: pytest-homeassistant-custom-component is added without its pinned
# homeassistant, only with the test tools it needs.
set -eu

if [ "${1:-}" = "--inside" ]; then
  shift
  cp -r /agent /tmp/agent
  cd /tmp/agent
  # The test plugin's release that is pinned to this image's Home Assistant: each of its releases requires one exact
  # homeassistant, and the newest one often already follows the dev build.
  want=$(python3 -c 'from homeassistant.const import __version__; print(__version__)')
  pick=$(python3 - "$want" <<'PY'
import json, re, subprocess, sys, tempfile, zipfile, pathlib
want = sys.argv[1]
out = subprocess.run([sys.executable, "-m", "pip", "index", "versions", "pytest-homeassistant-custom-component"], capture_output=True, text=True).stdout
versions = re.search(r"Available versions: (.*)", out).group(1).split(", ")
for v in versions[:40]:
    d = tempfile.mkdtemp()
    if subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "-d", d, f"pytest-homeassistant-custom-component=={v}"], capture_output=True).returncode:
        continue
    whl = next(pathlib.Path(d).glob("*.whl"))
    meta = next(n for n in zipfile.ZipFile(whl).namelist() if n.endswith("METADATA"))
    pins = re.findall(r"^Requires-Dist: homeassistant==(\S+)", zipfile.ZipFile(whl).read(meta).decode(), re.M)
    if want in pins:
        print(v); break
else:
    print(f"none: the newest, {versions[0]}, is pinned to another Home Assistant", file=sys.stderr)
PY
)
  if [ -z "$pick" ]; then
    echo "The test plugin has no release for Home Assistant $want yet: nothing to run. Try another tag when it has." >&2
    exit 2
  fi
  echo "pytest-homeassistant-custom-component $pick"
  python3 -m pip install -q --root-user-action=ignore --no-deps "pytest-homeassistant-custom-component==$pick"
  deps=$(python3 -c 'import importlib.metadata as m, re; print(" ".join(r.split(";")[0].strip() for r in m.requires("pytest-homeassistant-custom-component") or () if not re.match(r"homeassistant\b", r)))')
  # shellcheck disable=SC2086 # one word per requirement
  python3 -m pip install -q --root-user-action=ignore $deps
  python3 -c 'from homeassistant.const import __version__; print("Home Assistant", __version__)'
  # Home Assistant first: since 2026.11 it aliases `httpx` to httpx2 on import, and refuses when a pytest plugin's own
  # import of httpx came before it.
  exec python3 -c 'import sys, homeassistant, pytest; sys.exit(pytest.main(["-q", "-p", "no:cacheprovider", *sys.argv[1:]]))' "$@"
fi

TAG="${1:-beta}"
[ $# -gt 0 ] && shift
HERE=$(cd "$(dirname "$0")/.." && pwd)
exec docker run --rm -v "$HERE:/agent:ro" --entrypoint /bin/sh "ghcr.io/home-assistant/home-assistant:$TAG" \
  /agent/scripts/test-ha-next.sh --inside "$@"
