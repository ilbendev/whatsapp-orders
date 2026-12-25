# WhatsApp Orders

Odoo 19 (Community) module to register orders received by WhatsApp and turn them into sales orders, linked to Sales and Inventory.

Orders can be typed in by hand or created from messages received through the official WhatsApp Cloud API.

## Features

- Order model with customer, phone, original message and order lines.
- List, form and search views with filters and grouping, under its own menu.
- **Confirm Order** creates and confirms the sales order, which generates the delivery.
- Missing stock is shown as a warning. It does not block the confirmation.
- Orders can be cancelled while in draft. Confirmed orders cannot be deleted.
- Incoming WhatsApp messages create draft orders. Reply to the customer from the order.

## Access rights

| Group | Can do |
|---|---|
| User | Create, edit and confirm their own orders |
| Manager | See and manage all orders, including deletion |

Assign them in **Settings > Users & Companies > Users**. The administrator is a Manager by default.

A confirmed order is cancelled from its sales order. The WhatsApp order stays as *Confirmed*.

## Requirements

Docker with Docker Compose.

## Installation

Create a database called `demo` with the module and its demo data:

```bash
docker compose run --rm odoo odoo -d demo -i whatsapp_orders --with-demo --stop-after-init
docker compose up -d
```

Open <http://localhost:8069/web/login?db=demo> and log in with `admin` / `admin`.

The credentials in this setup are for local development only.

To install on a real database, leave out `--with-demo`.

## WhatsApp setup

### 1. In Meta

1. Create a Business app at <https://developers.facebook.com> and add the WhatsApp product.
2. Register the business phone number and note its **Phone Number ID**.
3. Create a permanent access token (system user) with the `whatsapp_business_messaging` permission.
4. Copy the **App Secret** from the app settings.

### 2. In Odoo

As an administrator, open **Settings > WhatsApp Orders** and fill in:

- Phone Number ID, Access Token and App Secret from Meta.
- A Verify Token of your own choice.
- The salesperson who receives incoming orders (the administrator if empty).

### 3. Public webhook

Meta needs a public HTTPS address. This setup only listens on `localhost`, so put a reverse proxy or tunnel in front of it.

- Change the `admin` password first.
- Expose only the path `/whatsapp/webhook`.

In the Meta app, set the callback URL to `https://your-domain/whatsapp/webhook`, enter the same Verify Token and subscribe to the `messages` field.

The webhook is served by the database named in `ODOO_DB` (`demo` by default).

### How it works

- A message creates a draft order with the text and no lines: add the products by hand.
- Further messages from the same number join the open draft.
- Images and audio are noted, but the files are not downloaded.
- Replies are only possible within 24 hours of the last message from the customer. Message templates are not supported.

## Updating after a change

```bash
docker compose run --rm odoo odoo -d demo -u whatsapp_orders --stop-after-init
docker compose restart odoo
```

## Tests

Run them on a new database, then remove it:

```bash
docker compose run --rm odoo odoo -d test -i whatsapp_orders --test-enable --test-tags /whatsapp_orders --db-filter='^test$' --stop-after-init
docker compose exec db dropdb --force -U odoo test
```

## Stopping

```bash
docker compose down
```

Add `-v` to also delete the databases.
