# GoDoo billing library

Odoo modules for GoDoo channel partners, to bill their own clients for what GoDoo
hosts.

This branch holds the modules for Odoo 16.0.

| Module | Needs | What it does |
| --- | --- | --- |
| [`sale_subscription_godoo`](modules/sale_subscription_godoo) | Odoo Enterprise, Subscriptions | Bills subscription lines for what GoDoo reports each instance used. |

Each module's `readme/` directory documents it: `DESCRIPTION.md`, `CONFIGURE.md`,
`USAGE.md` and `KNOWN_ISSUES.md`.

## Tests

Add `modules/` to the addons path of an Odoo 16.0 Enterprise server, then:

```bash
odoo-bin -d <database> -i sale_subscription_godoo --test-enable --stop-after-init \
  --test-tags /sale_subscription_godoo
```

The tests need `freezegun`.
