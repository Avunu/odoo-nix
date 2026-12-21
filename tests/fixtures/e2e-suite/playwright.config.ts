// The suite tests/nginx.nix runs on services.odoo-nix.e2e's timer.
import {defineConfig} from "@playwright/test";

export default defineConfig({testDir: "./e2e", timeout: 30_000});
