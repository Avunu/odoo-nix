---
title: Serve several databases
description: Run several separate Odoo databases behind one URL with services.odoo-nix, with a database selector on the sign-in screen, provisioning, migrations and backups for each.
nav_title: Several databases
order: 3
tags: [nixos, postgresql, multi-database, deploy]
updated: 2026-12-30
---

One instance can serve several databases that share nothing but the code: each has its own users, passwords, installed modules, data, settings and filestore. That is not multi-company, which is one database.

```nix
services.odoo-nix = {
  enable = true;
  package = projectFlake.packages.x86_64-linux.default;
  databases = {
    acme = { };                                  # modules.txt's install set
    globex.modules = [ "sale_management" "crm" ];
  };
  database.createLocally = true;
  adminPasswordFile = "/run/secrets/odoo-admin";      # the master password
  initialPasswordFile = "/run/secrets/odoo-initial";  # admin's, in a new database
  nginx = {
    enable = true;
    domain = "erp.example.com";
  };
};
```

`databases` takes the place of `dbName`. It sets `db_name` and a `dbfilter` that matches exactly the names given.

## Adding a database

Add its name and deploy. Before Odoo starts, `odoo-migrate` creates it, installs `base` and its `modules`, and sets the `admin` password from `initialPasswordFile`. Without that file a new database accepts `admin` / `admin`, and the selector lists it to anyone.

`modules` is read once, when the database is provisioned. Install more later from the database's Apps screen.

To bring in an existing database instead, set `autoInit = false`, or restore over the provisioned one with `odoo db restore <NAME> <FILE>` while `odoo.service` is stopped.

## Removing a database

Removing a name stops serving and migrating it. The database and its filestore stay until you drop them: `odoo db drop <NAME>`.

## Signing in

With more than one database, `databaseSelector.enable` is on: a visitor with no database yet is sent to `/web/database/selector`, and the sign-in form has a button back to it. `/web/login?db=<NAME>` goes straight to one.

A browser session belongs to one database, so switching signs in again. Databases share no accounts; for one sign-on, point each at the same OAuth or LDAP provider.

The selector needs `list_db`, which also turns on Odoo's database manager. nginx answers 404 for the rest of `/web/database/` and for the XML-RPC `db` service, and sends the manager's link back to the selector. The JSON-RPC `db` service is on the same path as every other call, so what guards it is the master password, which is why `adminPasswordFile` is required. Database names are public.

## Migrations

`odoo-migrate` updates every declared database before Odoo starts, each behind its own snapshot. It is all or nothing: when one fails, those already migrated in that run are restored too, and Odoo stays down, so no database is left ahead of a build you roll back to. See [Migrations on deploy](operations.md#migrations-on-deploy).

## Operating

Commands take the database's name: `odoo shell acme`, `odoo db backup acme`, or every one with `odoo db backup --all`.

## What they share

- **Code.** One Odoo version and one addons path. A module upgrade must suit every database that installed it.
- **Server-wide modules** and `settings`, `queue_job`'s channels included.
- **Workers, memory and cron threads.** Size them for the total.

## Requests that carry no session

A webhook, an inbound mail route or an API client has no database chosen. Odoo cannot route it among several: give it `?db=<NAME>` on routes that accept it, sign in first, on 19.0 and later send the `X-Odoo-Database` header, or keep that integration on an instance of its own. [Browser tests](../development/browser-tests.md) likewise have to open `/web/login?db=<NAME>`.

## In a development shell

Set `odoo-nix.dbName = null;` and Odoo lists every database the shell's PostgreSQL has. Create them with `odoo db provision <NAME>`.

## The container image

`ODOO_NIX_DB_NAME=acme,globex` with `ODOO_NIX_LIST_DB=True` offers both. The image provisions and migrates nothing by itself, and has no nginx: refuse `/web/database/*`, all but the selector, at your proxy.
