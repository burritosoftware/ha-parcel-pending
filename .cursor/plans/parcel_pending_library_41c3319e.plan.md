---
name: Parcel Pending library
overview: Build a small internal async Python client for the Parcel Pending consumer parcel API, shaped for a future custom Home Assistant sensor. It will log in, list parcels still in the locker, and fetch a pickup code. It stays in this repo with no PyPI release. Vacation, billing, and account settings stay out.
todos:
  - id: scaffold
    content: Add the internal parcelpendingplus package (pyproject for local tests only, src layout, aiohttp, Python 3.13) with no publish setup and no changes to the integration blueprint
    status: completed
  - id: auth
    content: "Implement Auth: login, JWT id/exp parsing, bearer requests, renew-on-401, library exceptions"
    status: completed
  - id: parcels
    content: Implement pending-parcel pagination and Parcel model from the tracking-parcel document
    status: completed
  - id: pin
    content: Implement pickup-code GET, including 404 as no code
    status: completed
  - id: tests
    content: Add tests with redacted fixtures for login, empty and populated parcel pages, and pin 200/404
    status: completed
isProject: false
---

# Parcel Pending client library

The signed-in site at `https://myaccount.us.parcelpending.com` is a React app talking to `https://myaccount.us.parcelpending.com/api/consumer`. A replay with only `Authorization: Bearer <jwt>` returned 200, so `Content-Type` and `Authorization` are enough. The site also sends `x-session-id` and `x-correlation-id`; those are not required.

Opening a history parcel (`/parcels/detail/{parcelId}`) did not call a parcel-detail endpoint. The screen renders the object already returned by the list search. The only extra parcel call is a pickup-code GET, and the app enables it only while the parcel is still pending (`LIVCFP`, `LIVEXP`, or `LIVBLK`). This account has no pending parcels, so that GET was not observed with a 200. For a picked-up parcel it returns 404 `{"error":"Not Found"}`. The detail component reads `pinCode` from a successful body.

Leave [custom_components/integration_blueprint](custom_components/integration_blueprint) untouched. Add `parcelpendingplus` at the repo root as an internal package. The product name stays Parcel Pending; PLUS is the name of this newer app and API, which is what the package name records. The client class stays `ParcelPending`.

This is for a custom integration, so the client is not published to PyPI and does not get a release workflow, a public issue tracker, or a manifest `requirements` pin. It also imports nothing from `homeassistant`, so the same code can be copied out and used on its own later. When the custom component is built, vendor this package under `custom_components/<domain>/` so HACS ships it with the integration.

## How it should talk to the network

Custom components run inside Home Assistant, so keep the runtime habits from [Build a Python library](https://contributors.home-assistant.io/core/integrations/api-library/), [async dependency](https://contributors.home-assistant.io/core/quality-scale/async-dependency/), and [inject-websession](https://contributors.home-assistant.io/core/quality-scale/inject-websession/). Skip the core-only publishing rules.

- `aiohttp`, not `requests`. The caller passes a `ClientSession` and the library never creates or closes it. The future integration will pass `async_get_clientsession(hass)`.
- Put timeouts on each request (`ClientTimeout(total=30)` by default). Do not change the shared session.
- Keep TLS verification on.
- Split authentication from parcel models. Return tokens as a JSON-serializable dict so a config entry can store them.
- Keep the API’s field names, including odd ones such as `additionnalInformation`. Do not convert dates or invent status labels inside the library.
- Raise library exceptions (`ParcelPendingError`, `ParcelPendingAuthError`, `ParcelPendingConnectionError`) so the integration can start reauth or retry.

## API the library will wrap

```mermaid
sequenceDiagram
  participant Lib as parcelpendingplus
  participant Api as consumer_API
  Lib->>Api: POST /login JSON login and password
  Api-->>Lib: token JWT
  Lib->>Api: GET /tracking-parcel/parcels pending filter
  Api-->>Lib: page of parcel documents
  Lib->>Api: GET /account-holders/id/consumerPinCode/parcelId
  Api-->>Lib: pinCode or 404
```

Base URL: `https://myaccount.us.parcelpending.com/api/consumer`.

**Login.** `POST /login` with `Content-Type: application/json` and `{"login","password"}`. Response is `{"token"}`. The website sends `Authorization: Bearer null` before login; omit that header. The token is an HS256 JWT, claims include `id`, `exp`, and `iat`, and `exp - iat` was 7200 seconds. Read `id` and `exp` from the payload without verifying the signature. The account-holder id for the pin URL is the JWT `id` claim, so the profile endpoint is unnecessary.

**Renew.** `GET /renew` with the bearer token. The app stores the response body as the next access token and retries once after a 401. Expose `async_renew()`. If renew fails, raise `ParcelPendingAuthError`.

**Pending parcels (the sensor source).** `GET /tracking-parcel/parcels` with:

- `size=100`
- `from=0` and then page until `from >= total`
- `fterms_events.status.keyword=LIVCFP,LIVEXP,LIVBLK`
- `fterms_current.phase.name.keyword=delivered`
- `sortfield=attributes.deliveryDate`
- `sortorder=asc`

Empty result, as captured: `{"code":200,"message":"OK","size":100,"from":0,"total":0,"totalPages":0,"data":[]}`.

Each `data[]` item is an Elasticsearch hit (`_id`, `_source`). The same document shape is used for history; the clicked Sep 26 parcel was `COLCFM` / phase `pickedup` and showed status, location clue, delivery time, pickup time, carrier, tracking number, and box size. Pending vs history is only the query filter. Model a `Parcel` from that hit and keep `raw`.

Useful `_source` fields for a later sensor, left as properties over the raw document:

- `_id`
- `attributes.parcelNumber`, `attributes.deliveryDate`, `attributes.expirationDate`, `attributes.perishable`, `attributes.hasPinCode`
- `attributes.logistician.name`, `attributes.logistician.deviceLocationClue`
- `current.phase.name`, `current.event.status`, `current.event.locker` (`boxNumber`, `size`, `boxAlias`)
- `trackingEvent.status`, `trackingEvent.isInDevice`, `trackingEvent.isBlocked`, `trackingEvent.isExpired`, `trackingEvent.boxAllocated`

**Pickup code.** `GET /account-holders/{accountHolderId}/consumerPinCode/{parcelId}` with the bearer token. Call it only for pending parcels. Success JSON includes `pinCode`. 404 means there is no code (expected for picked-up parcels). Do not implement the bulk `POST /consumerPinCode` existence check; the sensor can read `hasPinCode` from the parcel and then GET the code.

## Package layout

- [parcelpendingplus/pyproject.toml](parcelpendingplus/pyproject.toml) — local package metadata only, so tests can install it in editable mode. Depends on `aiohttp`. Python 3.13, matching Home Assistant. No publish config.
- [parcelpendingplus/src/parcelpendingplus/auth.py](parcelpendingplus/src/parcelpendingplus/auth.py) — `Auth` holds the session, host, and token dict; `request()` sets `Authorization` and `Content-Type: application/json` when there is a body.
- [parcelpendingplus/src/parcelpendingplus/api.py](parcelpendingplus/src/parcelpendingplus/api.py) — `ParcelPending` with `async_login`, `async_renew`, `async_get_pending_parcels`, and `async_get_pin_code`.
- [parcelpendingplus/src/parcelpendingplus/models.py](parcelpendingplus/src/parcelpendingplus/models.py) — `Parcel` and `PinCode`.
- [parcelpendingplus/src/parcelpendingplus/exceptions.py](parcelpendingplus/src/parcelpendingplus/exceptions.py)
- Tests with `aiohttp` plus `aioresponses` (or a stub `ClientSession`) and redacted fixtures from the captured list and 404 pin responses. No live credentials.

Out of scope: PyPI publishing, vacation, account profile, payments, registration, sub-accounts, history listing, and the Home Assistant integration itself.
