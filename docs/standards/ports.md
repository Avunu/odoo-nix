---
title: Ports between series
description: How a pull request merged on one Odoo series reaches the next one, what to do with a port that needs work, and how to set it up.
order: 6
tags: [standards, ports, series, branching, migrations]
updated: 2026-12-24
---

# Ports between series

An addon repository has a branch per Odoo series: `18.0`, `19.0`, `20.0`. With the `ports` module on, a change is made once, on the oldest series that needs it, and a robot carries it to the next one as a pull request of its own. nix-devops's [Branching across versions](https://github.com/Avunu/nix-devops/blob/main/docs/branching.md) has the model, the labels and the rules for what is ported. This page has what is particular to Odoo.

```
 #41 merges to 18.0 ──► port/19.0/41 ──checks green──► merges to 19.0 ──► port/20.0/42 ──► …
                              │
                              └─ conflict, or a check failed ──► labelled port-needs-work
```

## Turn it on

On each series branch, name the next one:

```toml
# nix/pyproject.toml on 18.0
[tool.odoo-nix.ports]
enable = true
to = ["19.0"]
```

On the newest series, set `enable = true` and leave `to` out. Then a `port 18.0` label can still send a change back.

It needs:

- the [CI App](ci.md) with Contents, Pull requests and Workflows write. With Issues write too, it can file an issue for an addon the next series does not have;
- [`repo-policy`](fleet.md) on for every series. A port merges by itself only where the checks are required;
- `port.yml` on the repository's default branch, whatever the series. GitHub reads the trigger that follows a port's checks from there only.

## A port that needs work

Run the `port` skill in Claude Code (`/port`), or do by hand what `.claude/skills/port/SKILL.md` says. For Odoo:

- **An addon the series does not have** is not ported. The issue labelled `port-migrate` asks for the whole addon, which OCA's [oca-port](https://github.com/OCA/oca-port) brings with its history. Set its version prefix to the new series.
- **Compare with OCA.** The same addon or its dependency on OCA's branch of the target series usually shows what changed.
- **Manifest versions and `CHANGELOG.md`** are the release pull request's. Keep the target's.

## Migration scripts

A script in `migrations/next/` names no series, so it is ported as it is, and each series' release gives it that series' version ([Versioning](versioning.md)).

A database that ran it on 18.0 runs it again when it is upgraded to 19.0. Write scripts that are safe to run twice: check for the column before renaming it, and update only the rows that still need it.
