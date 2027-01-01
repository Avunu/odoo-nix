---
title: Fork and sanitize a database
description: Give each branch its own database with odoo db fork, instantly on PostgreSQL 18, and take the personal data out of a copy with odoo db sanitize and the data/sanitize.toml rules of each module.
order: 10
tags: [database, postgresql, btrfs, privacy]
updated: 2026-12-30
---

## Fork

```bash
odoo db fork                          # the project's database, named after the git branch
odoo db fork try-this --from acme     # another name, another source
odoo server -d try-this               # run Odoo on it
odoo db drop try-this
```

The fork is a database of its own, with a new `database.uuid` and `database.secret`. Connections to the source are closed while it is made, and a running server opens new ones.

On PostgreSQL 18 and a filesystem with copy-on-write clones (btrfs, XFS, APFS) the two share their blocks until one side changes them. The time depends on the number of tables, not on the data: on btrfs, with the data directory [off copy-on-write](memory-and-disk.md#postgresql-off-copy-on-write) as the dev shell has it, an Odoo database with 62 modules forks in about 2 seconds, and a 460 MB table added 0.2 seconds and less than 1 MB. The first fork of a freshly restored database takes longer, because it runs `VACUUM (FREEZE)` on the source: without it, reading a row for the first time would rewrite its page and stop sharing it. On an older PostgreSQL or another filesystem, the fork is a full copy and the command says so.

The filestore is hard-linked, whatever the filesystem. Attachments that a restore moved to `.devenv/state/odoo-nix/attachments/` are not part of it: every database of the checkout uses that one directory.

### PostgreSQL 18

```nix
odoo-nix.postgres.package = pkgs.postgresql_18;
```

A data directory belongs to one major version, and the server refuses another's. In a workspace that already has databases:

1. `odoo project backup`, while the old version runs.
2. Stop `devenv up` and move `.devenv/state/postgres` aside.
3. Set the option, run `direnv reload` and `devenv up`.
4. `odoo db restore <DB> <BACKUP>` for each database.

## Pull a sanitized copy

```bash
odoo db pull                    # the project's database, from production as it is now
odoo db pull acme_copy          # into another database
odoo db pull --at 2026-12-29    # a copy made before
odoo db pull --list             # the copies made before
```

It opens the browser, you sign in, and the service makes a copy, which can take minutes. One made in the last 15 minutes is given again. The copy is then downloaded, restored over the database (`--no-force` refuses instead) and migrated to your checkout's modules. There is no key to have: whoever is in the project's group at the identity provider may pull. Every user's password in it is `admin`.

The copies are sanitized where they are made, on the server, so no real data reaches your machine. They have no attachments. The last two downloads stay in `.devenv/state/odoo-nix/restore/`.

The project names the service, and itself there when its app has another name:

```nix
odoo-nix.devData = {
  url = "https://dev-data.example.com";
  project = "odoo-acme";
};
```

The service is part of a [nixos-cluster-orchestration](https://github.com/Avunu/nixos-cluster-orchestration) site (its "Development data"), or runs from nix-devops's `lib.devData.server`.

- **Over SSH**, forward the port the sign-in comes back to: `odoo db pull --port 8765`, with `ssh -L 8765:127.0.0.1:8765`, and open the printed address in your own browser.
- **"pg_restore cannot read"**: production's PostgreSQL is newer than the dev shell's. Set `odoo-nix.postgres.package` to its version, as for [PostgreSQL 18](#postgresql-18).

## Sanitize

`odoo neutralize` stops a copy from sending mail, running jobs or taking payments. It leaves every name and record as it was. `odoo db sanitize` removes those:

```bash
odoo db restore acme_copy --from acme  # neutralized by default
odoo db sanitize acme_copy --plan      # what each text column gets; changes nothing
odoo db sanitize acme_copy
odoo db backup acme_copy               # the file to hand on
```

> [!WARNING]
> It destroys data, in place. It refuses a database that is not neutralized, which production never is.

> [!IMPORTANT]
> Hand on the backup it leaves, not the data directory. PostgreSQL's files and write-ahead log can still hold old values; a dump cannot.

What happens to each column that can hold text, first match first:

| | |
| --- | --- |
| Rows go altogether | Messages, attachments, activities, logs, sessions, API keys, payment tokens. The filestore is deleted too. |
| Fakes | Names, emails, phone numbers, streets, bank accounts, partner references. One real value becomes the same fake everywhere, and a different one on the next run. |
| Kept | Odoo's own definitions, settings and reference data, product names, document numbers. |
| Everything else | **Blanked**, or `sale order line 42` where the column is required. |

So a field that no rule names loses its text. Numbers, dates, selections and relations are kept, except coordinates and birth dates. In `ir_config_parameter`, only values that are a boolean or a short number stay. Every user signs in with the password `admin`, the administrator as `admin`.

Before it commits, it searches the text it kept for the names, streets, emails, codes, phone and account numbers it replaced. If it finds one, it undoes everything and says in which column, never which value.

### Rules for a module

Ship `data/sanitize.toml` in the module, the way Odoo modules ship `data/neutralize.sql`. Rules apply once the module is installed, and win over odoo-nix's and those of the modules it depends on:

```toml
keep = ["acme_plan.name", "acme_stage.*"]   # configuration: not about a person
clear = ["acme_member.joined_on"]           # goes, whatever its type
empty = ["acme_letter"]                     # every row
allow = ["Acme Benefits"]                   # not a leak when found in kept text

[fake]
"acme_member.nickname" = "name"
```

The kinds are `name`, `firstname`, `lastname`, `email`, `phone`, `street`, `city`, `zip`, `number`, `code` and `blank`. The three name kinds agree with one another. `code` keeps the shape, `STZ-41` becoming `KQM-07`. In a unique column, the row's id is added to a name, a street or a code. Patterns are `table.column`, with `*` and `?`. Within a file, `clear` beats `fake`, and `fake` beats `keep`.

### What it does not do

- **It does not hide a pattern.** Amounts, dates and relations are real. Someone who knows a customer may recognize them by an unusual invoice.
- **The search is a safety net.** It misses a name of one word, a misspelt one, and anything that was not in a faked column to begin with. Read `--plan` for a project's own tables before handing out its first copy, `keep` most of all.
- **Product names, website pages, templates and customized views are kept.** A project that writes customers' names there needs rules for them.
