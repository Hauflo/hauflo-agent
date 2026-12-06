# Contributing

Thanks for taking the time. The agent is the Home Assistant side of Hauflo; its source of truth lives in a private
repository, and this public copy is refreshed with every release. Pull requests here are still welcome — we port them
back by hand and credit you in the release notes.

## Bugs and ideas

- Search the open issues first; add to an existing one rather than opening a twin.
- Use the issue forms: a bug report needs the agent version, the Home Assistant version and the steps that reproduce
  it. The diagnostics download (Settings → Devices & services → Hauflo → ⋮ → Download diagnostics) is redacted and
  usually saves a round of questions.
- Security problems go by email, never to a public issue: see [SECURITY.md](SECURITY.md).

## Pull requests

- Keep a change to one thing. Separate refactoring from behaviour.
- Python follows `ruff.toml` (`ruff check . && ruff format .`); the rules are the Home Assistant core subset.
- Every behaviour change comes with a test. The suite runs on `pytest-homeassistant-custom-component`; the private
  repository runs it before each release, so a pull request that breaks it will come back with the failing test named.
- Texts shown to people exist in both English and Russian (`translations/en.json`, `translations/ru.json`).
- The agent never writes to the KNX bus on its own and never changes a dashboard, automation or entity the user
  edited by hand without asking. Changes that bend either rule need a discussion first.

## Local setup

```sh
pip install -r requirements_test.txt   # from the private repository's pytest image, or:
pip install pytest-homeassistant-custom-component ruff
pytest -q
```

Copy `custom_components/hauflo` into the `custom_components` folder of a test Home Assistant and restart it to try a
change live. Pairing needs a Hauflo account; a free account covers one site.

Against Home Assistant's next release (its beta or dev image, Docker only):

```sh
scripts/test-ha-next.sh          # beta; `dev` or a tag as the first argument, pytest arguments after it
```

## Home Assistant internals

Where Home Assistant has a public way, the agent uses it: its actions, its registries, and its websocket commands run
in-process on a connection of the agent's own user (`ha_ws.py`, the same schema and admin checks as HA's frontend).
A read through a command falls back to HA's own data only when the command can't answer (its integration not loaded).
What still reaches into Home Assistant, and why:

| Internal | Where | Why | Public way, status |
|---|---|---|---|
| `hass.data["frontend_themes"]`, the default theme keys | `theme.py` | An integration can't add a theme: HA reads themes only from YAML (`frontend.reload_themes`). The agent adds its own to that list and re-applies a saved default once its theme is there. | None in HA 2026.10. Reads moved to `frontend/get_themes` (`theme_defaults.py`). |
| `LOVELACE_DATA.resources` (collection writes + an immediate save) | `keep.py` | `lovelace/resources/create\|update\|delete` save after a delay: a restart right after removing the integration lost the resources and every card. HA has no public "save now"; `tests/test_keep_canary.py` fails when the private name changes. | Reads moved to `lovelace/resources` (`cards.py`). |
| `LOVELACE_DATA.dashboards` | `stock.py`, `dashmerge/store_core.py`, `policy/dashboards.py`, `notify/ring.py` | Synchronous checks inside a tunnel command's policy decision, and dashboard writes paired with the agent's own record of what it wrote. | `lovelace/dashboards/list`, `lovelace/config`, `lovelace/config/save`: reads moved in `order.py`; the rest next. |
| `frontend.storage.async_user_store` | `sidebar.py`, `guest/pages.py` | The sidebar of *another* person (each family member, a guest): `frontend/set_user_data` writes only the caller's own. | None. The system data (HA's start page) moved to `frontend/get_system_data` / `set_system_data`, panels to `get_panels`. |
| KNX's `KNXModule` (`config_store`, `group_address_entities`, `xknx`) | `policy/knx.py`, `policy/marks.py`, `policy/own.py`, `season/common.py`, `journal/knx.py` | The KNX address and ownership checks run synchronously in each tunnel command's policy decision and need every UI entity's addresses at once. | `knx/get_entity_config` (one entity), `knx/get_entities_by_group`, `knx/get_base_data` (connection state); no bulk read of UI entity configs in HA 2026.10. |
| `hass.data["cloud"]` preferences | `exposure.py` | Whether Alexa / Google through Home Assistant Cloud are on, read synchronously when an entity is exposed. | `cloud/status` (websocket, admin). |

A shape the agent doesn't expect skips the feature; KNX's data and the policy's reads also say it once in Repairs
(`issues.degrade`). `scripts/test-ha-next.sh` is how a new Home Assistant release is checked before it ships.
