---
name: Parcel Pending integration
overview: Turn the integration blueprint into a Parcel Pending custom component that logs in with an email and password, polls pending locker parcels through the existing parcelpendingplus client, and exposes a count sensor plus one sensor per parcel. The library directory is not modified. Vacation mode stays out.
todos:
  - id: rename
    content: Rename the blueprint to parcel_pending / Parcel Pending, set a Marketplace-valid manifest, and drop the sample switch and binary sensor
    status: completed
  - id: vendor
    content: Ship the unchanged parcelpendingplus package inside the custom component, without PyPI or edits under parcelpendingplus/, and wire login, token storage, and a 15-minute coordinator
    status: completed
  - id: entities
    content: Add the pending-count sensor, one sensor per parcel, arrival/collected events, reconfigure, and redacted diagnostics
    status: completed
  - id: tests
    content: Add pytest-homeassistant-custom-component tests for config flow and sensors, rewrite the README, and keep the existing hassfest and HACS workflows passing
    status: completed
isProject: false
---

# Parcel Pending integration

The product name is Parcel Pending. The old system is deprecated, so the integration does not use the PLUS name. The Python package stays `parcelpendingplus`, and this work does not change anything under [`parcelpendingplus/`](parcelpendingplus/).

Rename the blueprint in place. Do not open a dev container and do not run [`scripts/develop`](scripts/develop). Verification is `pytest` plus your own install on the live Home Assistant instance.

## Rename

Follow the blueprint’s rename steps in [`README.md`](README.md):

- `integration_blueprint` becomes the domain `parcel_pending`, under [`custom_components/parcel_pending`](custom_components/parcel_pending).
- User-facing name becomes `Parcel Pending`.
- Remove the sample binary sensor and switch platforms. This integration is sensors only.
- Point `manifest.json`, `hacs.json`, and the README at [burritosoftware/ha-parcel-pending-plus](https://github.com/burritosoftware/ha-parcel-pending-plus). `codeowners` becomes `@burritosoftware`. `iot_class` stays `cloud_polling`.

The existing [hassfest and HACS jobs](.github/workflows/validate.yml) already match what the [Marketplace](https://contributors.home-assistant.io/marketplace/guides/integrations/) requires. Keep both green. From Home Assistant 2026.11 the Marketplace replaces HACS, and it installs only the first folder under `custom_components/`. After the rename that folder is `parcel_pending`, and every file the integration runs must live there.

`manifest.json` keys are `domain`, then `name`, then the rest in alphabetical order. Set:

- `version` to `0.1.0`. The Marketplace refuses an install without a version the loader accepts.
- `config_flow` true, `documentation` to the repository, and `issue_tracker` to its issues.
- `integration_type` to `service`. One config entry is one Parcel Pending account.
- `categories` to `["productivity_information"]`. Package tracking is in that category. A missing category is only a warning. An unknown one fails the HACS check.
- No `requirements`. `aiohttp` already ships with Home Assistant, and the client is vendored rather than published.
- No `quality_scale`. The [Marketplace](https://contributors.home-assistant.io/marketplace/guides/integrations/) and the [jpawlowski blueprint](https://github.com/jpawlowski/ha-integration-blueprint) both leave that key off for custom integrations. Setting one would make hassfest require every rule in that tier, including brand images.

Ship text in [`translations/en.json`](custom_components/integration_blueprint/translations/en.json) only. Custom integrations do not use `strings.json`. Cover the user step, the reauth step, field descriptions, and the errors `invalid_auth`, `cannot_connect`, and `unknown`, plus abort reason `already_configured`. Use Home Assistant’s common config-flow strings where they exist.

## Library

Login, token renewal, pending parcels, and `pinCode.value` are already enough. Do not edit [`parcelpendingplus/`](parcelpendingplus/), and do not publish it. A PyPI requirement is what [core asks for](https://contributors.home-assistant.io/core/integrations/api-library/). A custom integration is allowed to ship its client in the repository. The [jpawlowski blueprint](https://github.com/jpawlowski/ha-integration-blueprint) states that directly, and the Marketplace will not install a package that lives only at the repository root.

Copy `parcelpendingplus/src/parcelpendingplus` unchanged into `custom_components/parcel_pending/parcelpendingplus/`. Before importing it, add that parent directory to `sys.path` so the package’s existing `parcelpendingplus.*` imports resolve. Leave `requirements` empty. `aiohttp` already ships with Home Assistant.

Vacation mode is not included. Setting it would need library methods to read a locker plan and set or clear vacation dates, and those live responses were never captured.

## Setup and polling

The config flow asks for email and password, calls `async_login` with `async_get_clientsession(hass)`, and stores the email, password, and token dict in `ConfigEntry.data`. Nothing user-tunable goes in options, and the 15-minute poll is a constant. The blueprint and the [appropriate-polling](https://contributors.home-assistant.io/core/quality-scale/appropriate-polling/) rule both reject a polling-interval field. The flow checks the login before creating the entry. The config entry unique id is the token’s `account_holder_id`, and a second entry for that account aborts. A reconfigure step lets the user replace the password without deleting the entry. Logged lines use lazy `%s` formatting and never include the password, token, or pickup code.

A `DataUpdateCoordinator` is created with `config_entry` and `name` set to the domain. Runtime objects live on `entry.runtime_data`, not in `hass.data`. `async_setup_entry` awaits the first refresh before forwarding platforms, and `async_unload_entry` unloads them. The coordinator polls every 15 minutes, which is often enough for a locker and only runs while an entity is listening. It calls the library and does not build HTTP requests itself:

- Reuse the stored token. The client already renews it once after a 401.
- Load pending parcels, then each pickup code.
- If the token string changed, write it back with `async_update_entry`.
- Authentication failure starts a reauth flow. Other client errors mark the update failed.

Keep the large `pinCode.data` image out of Home Assistant state. Entities use `pin_code` and `pin_type` only.

```mermaid
sequenceDiagram
  participant Flow as ConfigFlow
  participant Coord as Coordinator
  participant Lib as parcelpendingplus
  Flow->>Lib: login email and password
  Lib-->>Flow: token dict
  Coord->>Lib: pending parcels and pin codes
  Lib-->>Coord: parcels
  Coord-->>Coord: count sensor and one sensor per parcel
```

## Entities

One device per account, identified by the domain and `account_holder_id`. Entity names use `has_entity_name`, so they are “Parcels pending” and the parcel’s tracking number, not a repeat of the integration name. Every entity has a unique id.

- **Parcels pending**: state is the count, with a parcels unit. Attribute `parcels` is a list of id, carrier, tracking number, raw status, location clue, locker box number and size, delivery and expiration times, perishable, pickup code, and pin type.
- **One sensor per parcel**: unique id is the parcel id. The state is the raw status (`LIVCFP`, `LIVEXP`, or `LIVBLK`), and `translations/en.json` supplies Ready for pickup, Expiring, and Blocked. Automations keep a stable value. The same parcel fields are attributes. A parcel that disappears is removed.

`diagnostics.py` downloads coordinator data with the password, token, pickup code, and `pinCode.data` image redacted. That matches the blueprint’s diagnostics rule and keeps a support dump from leaking locker codes.

Keep the ludeeus layout: `config_flow.py`, `coordinator.py`, `entity.py`, and `sensor.py`. Home Assistant’s docs name those files. The jpawlowski blueprint’s `config_flow_handler/`, `coordinator/`, and `entity/` packages are an accepted equivalent, and this integration is too small to need them. Do not copy its sample platforms or its dev container. Its in-repo API client is the same choice this plan already made for a custom integration.

When the polled id set changes, fire `parcel_pending_new_parcel` or `parcel_pending_parcel_collected` with the parcel id and carrier. That is the notification hook used by locker integrations such as Luxer One and the parcel-sensor contract, and it does not need more API calls.

## Tests and README

Add `pytest-homeassistant-custom-component` and integration tests under [`tests/`](tests/). Cover a successful config flow, each error (`invalid_auth`, `cannot_connect`, `unknown`) recovering into a later success, the already-configured abort, reauth, the count sensor, a parcel sensor’s attributes, removal of a collected parcel, and unloading the entry. Mock the client. Do not change the library tests.

Replace the blueprint README with install and configuration instructions, the entities, the two events, and this My Home Assistant badge:

```md
[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=burritosoftware&repository=ha-parcel-pending&category=integration)
``` Leave brand images, the GitHub release, the forum post, and the Marketplace submission for you. Until `custom_components/parcel_pending/brand/icon.png` and `logo.png` exist, leave `ignore: brands` in the HACS job. The catalog asks for those images. An install does not.
