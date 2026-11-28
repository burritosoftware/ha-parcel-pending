# Parcel Pending for Home Assistant

Track [Parcel Pending](https://www.parcelpending.com/) lockers in Home Assistant, and know when parcels are ready for pickup. Sensors are created for each locker you have access to, and each pending parcel gets an entity with its description.

<!-- ha-marketplace:exclude-start -->
## Installation

### Marketplace / HACS (Recommended)

Install this repository from the Home Assistant Marketplace/HACS with the My button below, then restart Home Assistant if it asks you to.

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=burritosoftware&repository=ha-parcel-pending&category=integration)

<!-- TODO: Change the instructions to search for the integration, pending approval -->
Alternatively, you can add it to Marketplace/HACS manually:
1. Open **Settings -> Marketplace** (or **HACS**).
2. Press **Add from link** (or **three dots -> Custom repositories -> Add from link**)
3. Enter `https://github.com/burritosoftware/ha-parcel-pending`
4. Click **Download** / **Install**.
5. Restart Home Assistant if necessary.

### Manual

1. Copy the `custom_components/parcel_pending` directory to your `config/custom_components` directory.
2. Restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Configuration

Go to **Settings → Devices & services → Add integration** and choose **Parcel Pending**. Sign in with the email and password for your Parcel Pending account.

The integration polls every 5 minutes while at least one of its entities is in use. If the login is rejected later, Home Assistant asks for the password again. You can change the email and password from the integration's Reconfigure option.

## Usage

A sensor for a locker is added the first time a parcel is seen there. This is to ensure only active lockers get sensors created.
> [!IMPORTANT]  
> **This also means that if there are no pending parcels, the integration won't have any sensors;** if you would like to configure sensors ahead of time, consider placing a parcel in each locker using a courier code temporarily, then retrieving it when finished with setup (ensuring to "pickup" before any late fees are incurred).

### Lockers
Each locker sensor contains the following attributes:

| Attribute | Description |
|-----------|-------------|
| `icon` | The icon of the locker, where an open box indicates pending parcels, and a closed box with a check indicates no pending parcels. |
| `location` | The location of the locker described in text. |
| `parcels` | A list of each parcel in the locker (explained below)  |

### Parcels
Each parcel (both its entity attributes and each entry in a locker sensor's `parcels` list) exposes:

| Attribute | Description |
|-----------|-------------|
| `id` | Parcel Pending's internal parcel id. |
| `carrier` | The carrier of the parcel (Amazon, USPS, OnTrac, SpeedX, etc.) |
| `tracking_number` | The tracking number of the parcel, or Parcel Pending's tracking number. |
| `status` | The parcel status code from Parcel Pending. |
| `location` | The locker location clue described in text. |
| `box_number` | What locker box number the parcel is located in.  |
| `box_size` | The size of the locker box the parcel is located in (S, M, or L) |
| `delivery_date` | The date the parcel was delivered to the locker. |
| `expiration_date` | The date the parcel will be removed from the locker. |
| `perishable` | Whether the parcel is marked perishable. |

Each pending parcel also gets an entity named `Parcel {tracking_number}` with the courier logo. Logos are cached to the `cache` directory.

> [!NOTE]  
> Pickup codes are sensitive since anyone with the code can unlock the locker, so they are **not** exposed as an attribute. Admin users in Home Assistant can fetch one on demand with the `parcel_pending.get_pickup_code` action, which returns `parcel_id`, `pickup_code`, and `pin_type` as a response.

> [!TIP]
> For easy access to the locker, it's recommended to use the [Parcel Pending mobile app](https://www.parcelpending.com/en-us/mobile-app/) and **get your personal QR code, that allows for unlocking all boxes associated with your account at once.** This can be turned into an Apple/Google Wallet pass, so you don't need to rely on individual parcel pickup codes.

## Development

```bash
python3 -m pip install -r requirements_dev.txt
python3 -m pytest tests
python3 -m pytest parcelpendingplus/tests -m "not live"
```
