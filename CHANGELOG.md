# Changelog

## [4.5.0](https://github.com/Avunu/odoo-nix/compare/v4.4.0...v4.5.0) (2027-01-01)


### Features

* **ci:** run Odoo's tests side by side, and on a pull request only those it can reach ([#295](https://github.com/Avunu/odoo-nix/issues/295)) ([b883e75](https://github.com/Avunu/odoo-nix/commit/b883e75636a5ceaa2f9777002b413abf1534a588))


### Bug Fixes

* **cli:** odoo db pull asks for a copy of production as it is now ([#293](https://github.com/Avunu/odoo-nix/issues/293)) ([ec1df16](https://github.com/Avunu/odoo-nix/commit/ec1df16b67917371e8334ebe34493a6f2f81dfea))

## [4.4.0](https://github.com/Avunu/odoo-nix/compare/v4.3.0...v4.4.0) (2027-01-01)


### Features

* **cli:** odoo db pull, a sanitized copy of production by signing in ([#285](https://github.com/Avunu/odoo-nix/issues/285)) ([4af3a8b](https://github.com/Avunu/odoo-nix/commit/4af3a8b31189c55c2921648ba2ab0bf19575eec3))
* **devenv:** run the project on devenv's native process manager ([#291](https://github.com/Avunu/odoo-nix/issues/291)) ([e605556](https://github.com/Avunu/odoo-nix/commit/e6055560fbf300f46c454c1b20432ef2500ab0a4))
* serve several databases from one instance ([#284](https://github.com/Avunu/odoo-nix/issues/284)) ([feda288](https://github.com/Avunu/odoo-nix/commit/feda28831fcd832e6f6c5752e293d0ac6ff7831b))


### Bug Fixes

* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#287](https://github.com/Avunu/odoo-nix/issues/287)) ([2f2bf6c](https://github.com/Avunu/odoo-nix/commit/2f2bf6c79f7327c4894e4693f4532acb24cca00a))
* **deps:** bump https://github.com/astral-sh/ruff-pre-commit ([#286](https://github.com/Avunu/odoo-nix/issues/286)) ([06b45d8](https://github.com/Avunu/odoo-nix/commit/06b45d8948209df43be781ad026e2b5c889ed42b))
* **deps:** bump the nix group with 2 updates ([#289](https://github.com/Avunu/odoo-nix/issues/289)) ([47ce059](https://github.com/Avunu/odoo-nix/commit/47ce059f57391e153f3566752e44eaf28d4f3d48))
* **deps:** bump the ocb group with 3 updates ([#288](https://github.com/Avunu/odoo-nix/issues/288)) ([2b5ccd5](https://github.com/Avunu/odoo-nix/commit/2b5ccd5c2595d1e2a55d7e0463e58eeb7352b49d))

## [4.3.0](https://github.com/Avunu/odoo-nix/compare/v4.2.0...v4.3.0) (2026-12-30)


### Features

* **ci:** add an opt-in autofix workflow ([#280](https://github.com/Avunu/odoo-nix/issues/280)) ([c94f4bd](https://github.com/Avunu/odoo-nix/commit/c94f4bdd2555bd40bd8435d7be532689a39978f1))
* **cli:** add odoo db fork and odoo db sanitize ([#283](https://github.com/Avunu/odoo-nix/issues/283)) ([422b4d6](https://github.com/Avunu/odoo-nix/commit/422b4d653b833573becbd8eda350a9749b1959cf))

## [4.2.0](https://github.com/Avunu/odoo-nix/compare/v4.1.0...v4.2.0) (2026-12-29)


### Features

* **standards:** the addons block on the documentation page too ([#278](https://github.com/Avunu/odoo-nix/issues/278)) ([bbbef15](https://github.com/Avunu/odoo-nix/commit/bbbef151b14e08c344414947418f39e42392603f))

## [4.1.0](https://github.com/Avunu/odoo-nix/compare/v4.0.0...v4.1.0) (2026-12-28)


### Features

* **standards:** render an addon repository's root README from its addons ([#277](https://github.com/Avunu/odoo-nix/issues/277)) ([9e80385](https://github.com/Avunu/odoo-nix/commit/9e803855a3d2def2302f85057d317311cd65754f))


### Bug Fixes

* **deps:** bump the github-actions group with 3 updates ([#275](https://github.com/Avunu/odoo-nix/issues/275)) ([0f51852](https://github.com/Avunu/odoo-nix/commit/0f51852ab6f0074c471474813c677df681e3aad0))

## [4.0.0](https://github.com/Avunu/odoo-nix/compare/v3.8.2...v4.0.0) (2026-12-26)


### ⚠ BREAKING CHANGES

* **node:** a repository's root package-lock.json is replaced by pnpm-lock.yaml. Run `npm` commands there as `pnpm`.

### Features

* **node:** lock the lint tools with pnpm ([#272](https://github.com/Avunu/odoo-nix/issues/272)) ([94b711f](https://github.com/Avunu/odoo-nix/commit/94b711f110f97108ef41758fafbcbf038284c754))


### Bug Fixes

* **standards:** let odoo-nix 4 build against its own test profile ([#274](https://github.com/Avunu/odoo-nix/issues/274)) ([e32c651](https://github.com/Avunu/odoo-nix/commit/e32c651926b2e4755bd79a1554180eea8d96756d))

## [3.8.2](https://github.com/Avunu/odoo-nix/compare/v3.8.1...v3.8.2) (2026-12-26)


### Bug Fixes

* **deps:** bump the nix group with 2 updates ([#262](https://github.com/Avunu/odoo-nix/issues/262)) ([24c50ad](https://github.com/Avunu/odoo-nix/commit/24c50ad956830e5a83bdc866fa2a089c7bad6ae8))
* **nixos:** match /web/static/ as a prefix, not an unanchored regex ([#271](https://github.com/Avunu/odoo-nix/issues/271)) ([b7db3c4](https://github.com/Avunu/odoo-nix/commit/b7db3c4b3003fb7c692fde3a065b1610421409ef))

## [3.8.1](https://github.com/Avunu/odoo-nix/compare/v3.8.0...v3.8.1) (2026-12-24)


### Bug Fixes

* **deps:** bump the ocb group with 3 updates ([#261](https://github.com/Avunu/odoo-nix/issues/261)) ([3623fe0](https://github.com/Avunu/odoo-nix/commit/3623fe0f2bfe0837d3c596fba0186ae9d9fba3a3))
* **odoo-ls:** pin git dependency hashes instead of fetching at eval ([#233](https://github.com/Avunu/odoo-nix/issues/233)) ([80c5203](https://github.com/Avunu/odoo-nix/commit/80c520308ef045f5cf143874e48d48e05bc7ce09))
* **standards:** wrap AGENTS.md as Prettier does with release branches on ([#268](https://github.com/Avunu/odoo-nix/issues/268)) ([37b59f0](https://github.com/Avunu/odoo-nix/commit/37b59f0358d53bd116572bc784ab16bb108268a2))

## [3.8.0](https://github.com/Avunu/odoo-nix/compare/v3.7.0...v3.8.0) (2026-12-24)


### Features

* **standards:** port merged pull requests to the next series ([#266](https://github.com/Avunu/odoo-nix/issues/266)) ([7b241d7](https://github.com/Avunu/odoo-nix/commit/7b241d7f03e0e6c88cac8181eb1f65497b393de4))

## [3.7.0](https://github.com/Avunu/odoo-nix/compare/v3.6.1...v3.7.0) (2026-12-24)


### Features

* **release:** a &lt;series&gt;-release branch that only a release moves ([#264](https://github.com/Avunu/odoo-nix/issues/264)) ([96164bc](https://github.com/Avunu/odoo-nix/commit/96164bc222279dc5f0d7a8fe50a11937ca5b96c5))

## [3.6.1](https://github.com/Avunu/odoo-nix/compare/v3.6.0...v3.6.1) (2026-12-23)


### Bug Fixes

* **deps:** bump googleapis/release-please-action ([#257](https://github.com/Avunu/odoo-nix/issues/257)) ([8a6de1d](https://github.com/Avunu/odoo-nix/commit/8a6de1d119c7c98acf8af4e2e3b597145596994f))
* read odoo-nix's binary cache from the flake, and retry its uploads ([#259](https://github.com/Avunu/odoo-nix/issues/259)) ([afca11d](https://github.com/Avunu/odoo-nix/commit/afca11dee09889c2cff01f033080c3b96546fe9a))

## [3.6.0](https://github.com/Avunu/odoo-nix/compare/v3.5.1...v3.6.0) (2026-12-21)


### Features

* **gate:** a browser-test gate and scheduled runs on the host ([#256](https://github.com/Avunu/odoo-nix/issues/256)) ([25f26e8](https://github.com/Avunu/odoo-nix/commit/25f26e8937b38090b6bde486f520b1eb7feac19a))


### Bug Fixes

* **deps:** bump https://github.com/astral-sh/ruff-pre-commit ([#251](https://github.com/Avunu/odoo-nix/issues/251)) ([77ad532](https://github.com/Avunu/odoo-nix/commit/77ad532043b458f01d8d797a632c873e1d5d211d))
* **deps:** bump the nix group with 2 updates ([#253](https://github.com/Avunu/odoo-nix/issues/253)) ([cf546ec](https://github.com/Avunu/odoo-nix/commit/cf546ecef0e44338b3ffe2ee7283af5cc3665f2b))
* **deps:** bump the ocb group with 2 updates ([#252](https://github.com/Avunu/odoo-nix/issues/252)) ([45fa4ec](https://github.com/Avunu/odoo-nix/commit/45fa4ecb09ed651cb1aa775bb5b983d79f059a7d))

## [3.5.1](https://github.com/Avunu/odoo-nix/compare/v3.5.0...v3.5.1) (2026-12-19)


### Bug Fixes

* **release:** let the pull request that adopts production add release-please's files ([#248](https://github.com/Avunu/odoo-nix/issues/248)) ([50e0bff](https://github.com/Avunu/odoo-nix/commit/50e0bff58b8c317298615f7ec86321725cb2ba80))

## [3.5.0](https://github.com/Avunu/odoo-nix/compare/v3.4.0...v3.5.0) (2026-12-19)


### Features

* openworx repo tracking ([#244](https://github.com/Avunu/odoo-nix/issues/244)) ([81fd01b](https://github.com/Avunu/odoo-nix/commit/81fd01b1db553d44da68c445edaa9e9718deac13))


### Bug Fixes

* **deps:** bump googleapis/release-please-action ([#240](https://github.com/Avunu/odoo-nix/issues/240)) ([4d9f6ca](https://github.com/Avunu/odoo-nix/commit/4d9f6ca67a0f74063ce61ca3ee777fbe37454f4e))
* **deps:** bump the nix group with 2 updates ([#242](https://github.com/Avunu/odoo-nix/issues/242)) ([15ba6a6](https://github.com/Avunu/odoo-nix/commit/15ba6a67c6d5059fed766086e99427ea8925c293))
* **deps:** bump the ocb group with 2 updates ([#241](https://github.com/Avunu/odoo-nix/issues/241)) ([0f6293d](https://github.com/Avunu/odoo-nix/commit/0f6293d318e0b84823f2dfe25fb1dc3a999d056d))
* **release:** wrap the production release rule in AGENTS.md as prettier does ([#246](https://github.com/Avunu/odoo-nix/issues/246)) ([4ef9eb5](https://github.com/Avunu/odoo-nix/commit/4ef9eb59b4a28dcd8392a67b2e1a49120fae291e))

## [3.4.0](https://github.com/Avunu/odoo-nix/compare/v3.3.0...v3.4.0) (2026-12-16)


### Features

* **ci:** niks3 binary caches for projects and odoo-nix's layer ([#236](https://github.com/Avunu/odoo-nix/issues/236)) ([1d1b875](https://github.com/Avunu/odoo-nix/commit/1d1b875761366568af2d6a7faaa9748e46b7519c))
* **module:** track third-party addon repos in the catalog ([#239](https://github.com/Avunu/odoo-nix/issues/239)) ([0181cce](https://github.com/Avunu/odoo-nix/commit/0181ccece424f97c1bbebb4e42a2ed6dd2105a76))
* **release:** release a project to a production branch ([#227](https://github.com/Avunu/odoo-nix/issues/227)) ([b7ea8ad](https://github.com/Avunu/odoo-nix/commit/b7ea8adb2cd83155d258b054575687648cf00296))


### Bug Fixes

* **deps:** bump actions/setup-node ([#230](https://github.com/Avunu/odoo-nix/issues/230)) ([aef3b25](https://github.com/Avunu/odoo-nix/commit/aef3b2546f985d2c4ff4b213e0c3417f414e9f5d))
* **deps:** bump googleapis/release-please-action ([#237](https://github.com/Avunu/odoo-nix/issues/237)) ([1e2a7c6](https://github.com/Avunu/odoo-nix/commit/1e2a7c64c9f5f7d9f481ca3ba98113faaf482c70))
* **deps:** bump the nix group with 3 updates ([#225](https://github.com/Avunu/odoo-nix/issues/225)) ([7cc1c41](https://github.com/Avunu/odoo-nix/commit/7cc1c41403dce1eaae084e456b118b8930b74be4))
* **deps:** bump the ocb group with 2 updates ([#231](https://github.com/Avunu/odoo-nix/issues/231)) ([2a54303](https://github.com/Avunu/odoo-nix/commit/2a543039a2279701f6d8feb45629b8eb271c43ae))
* **deps:** bump the ocb group with 3 updates ([#224](https://github.com/Avunu/odoo-nix/issues/224)) ([a7000c0](https://github.com/Avunu/odoo-nix/commit/a7000c0862a73656d047180306422cc398b79b2f))
* **gate:** keep the CI test database off btrfs copy-on-write ([#228](https://github.com/Avunu/odoo-nix/issues/228)) ([82ef8d2](https://github.com/Avunu/odoo-nix/commit/82ef8d2f1b4bc5a6e61f02430fea687a69cc9233))

## [3.3.0](https://github.com/Avunu/odoo-nix/compare/v3.2.2...v3.3.0) (2026-12-09)


### Features

* **gate:** enforce odoo-ls findings in the test gate under ide.odoo-ls ([#223](https://github.com/Avunu/odoo-nix/issues/223)) ([1b31014](https://github.com/Avunu/odoo-nix/commit/1b310146c4ff0833ac5609ec38f79534573ad1a9))


### Bug Fixes

* **deps:** bump the github-actions group with 2 updates ([#220](https://github.com/Avunu/odoo-nix/issues/220)) ([ff36c79](https://github.com/Avunu/odoo-nix/commit/ff36c792ed53546bc922dd5277eb6e86e14553dc))
* **update:** remove the trees an editable install leaves in addon sources ([#222](https://github.com/Avunu/odoo-nix/issues/222)) ([6a8319d](https://github.com/Avunu/odoo-nix/commit/6a8319d03aeb705e664b4b52b7c125fcea854ad8))

## [3.2.2](https://github.com/Avunu/odoo-nix/compare/v3.2.1...v3.2.2) (2026-12-04)


### Bug Fixes

* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#216](https://github.com/Avunu/odoo-nix/issues/216)) ([d31f788](https://github.com/Avunu/odoo-nix/commit/d31f78830961c286f7bb41515278ea3d3e867eed))
* **deps:** bump https://github.com/astral-sh/ruff-pre-commit ([#215](https://github.com/Avunu/odoo-nix/issues/215)) ([4975273](https://github.com/Avunu/odoo-nix/commit/4975273c2167b96dc3cf2581c823d1193e74ee04))
* **deps:** bump the nix group with 2 updates ([#218](https://github.com/Avunu/odoo-nix/issues/218)) ([8e70ecf](https://github.com/Avunu/odoo-nix/commit/8e70ecf59c113302a0b255506db004cf84213463))
* **deps:** bump the ocb group with 3 updates ([#217](https://github.com/Avunu/odoo-nix/issues/217)) ([2d26606](https://github.com/Avunu/odoo-nix/commit/2d26606c344003c527b4de168f8ee705e4fab734))
* **python:** install a newer-macOS wheel on a Mac rather than a failing sdist ([#214](https://github.com/Avunu/odoo-nix/issues/214)) ([a2cd2a1](https://github.com/Avunu/odoo-nix/commit/a2cd2a1805d114df983315eb62a4666c01860dfd))

## [3.2.1](https://github.com/Avunu/odoo-nix/compare/v3.2.0...v3.2.1) (2026-12-01)


### Bug Fixes

* **deps:** bump actions/create-github-app-token ([#209](https://github.com/Avunu/odoo-nix/issues/209)) ([8441bb9](https://github.com/Avunu/odoo-nix/commit/8441bb9b0dbd85699b49184cfe5870cce1d292a6))
* **deps:** bump https://github.com/astral-sh/ruff-pre-commit ([#208](https://github.com/Avunu/odoo-nix/issues/208)) ([b4435c5](https://github.com/Avunu/odoo-nix/commit/b4435c56c6bcdd60a4a00f0f54691962bc1e33c2))
* **deps:** bump nixpkgs from `d5cc683` to `0490633` in the nix group ([#211](https://github.com/Avunu/odoo-nix/issues/211)) ([843f9f7](https://github.com/Avunu/odoo-nix/commit/843f9f7a84f687787d6ad0cd75d237830732cbab))
* **deps:** bump the github-actions group with 2 updates ([#201](https://github.com/Avunu/odoo-nix/issues/201)) ([45f1919](https://github.com/Avunu/odoo-nix/commit/45f191951beca3fad59a4e440933264a3ab3bf3d))
* **deps:** bump the nix group across 1 directory with 4 updates ([#195](https://github.com/Avunu/odoo-nix/issues/195)) ([58e4e59](https://github.com/Avunu/odoo-nix/commit/58e4e5989a53853d042924b392c35a7182132c44))
* **deps:** bump the ocb group with 3 updates ([#210](https://github.com/Avunu/odoo-nix/issues/210)) ([7b38c14](https://github.com/Avunu/odoo-nix/commit/7b38c147d3ea7c8592227c522c97fec7e7e1174e))
* **python:** grant gevent setuptools so a Mac can build it ([#212](https://github.com/Avunu/odoo-nix/issues/212)) ([b08bff4](https://github.com/Avunu/odoo-nix/commit/b08bff4f472da4c6cb864457936ec3514408a2a2))

## [3.2.0](https://github.com/Avunu/odoo-nix/compare/v3.1.0...v3.2.0) (2026-11-23)


### Features

* **nixos:** render PDFs with pdfkiln, a wkhtmltopdf drop-in on Chromium ([#202](https://github.com/Avunu/odoo-nix/issues/202)) ([979037a](https://github.com/Avunu/odoo-nix/commit/979037a73c3a8ba9036749569b63d980b931423a))


### Bug Fixes

* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#188](https://github.com/Avunu/odoo-nix/issues/188)) ([b4841a9](https://github.com/Avunu/odoo-nix/commit/b4841a96c527084d79643a688f369627ecd1b0b8))
* **deps:** bump the ocb group with 3 updates ([#196](https://github.com/Avunu/odoo-nix/issues/196)) ([dd74c9f](https://github.com/Avunu/odoo-nix/commit/dd74c9fdaabc75f99cd678957999786abcd86249))
* **deps:** generated Dependabot entries use the fix(deps) prefix ([#200](https://github.com/Avunu/odoo-nix/issues/200)) ([b55487d](https://github.com/Avunu/odoo-nix/commit/b55487d5e156eef8e1b0fc599659e3e58de428a0))
* **devenv:** don't link into the core checkout when the link farm is rebuilt twice ([#203](https://github.com/Avunu/odoo-nix/issues/203)) ([db06489](https://github.com/Avunu/odoo-nix/commit/db064896ca84f60264379a332924d740e7f9f45b))

## [3.1.0](https://github.com/Avunu/odoo-nix/compare/v3.0.0...v3.1.0) (2026-11-18)


### Features

* **devenv:** keep editable build roots off the autoreload watcher ([#193](https://github.com/Avunu/odoo-nix/issues/193)) ([59175b6](https://github.com/Avunu/odoo-nix/commit/59175b6f7364ed329bce5de5678f8b25020e7079))

## [3.0.0](https://github.com/Avunu/odoo-nix/compare/v2.9.0...v3.0.0) (2026-11-18)


### Bug Fixes

* **ci:** run the jobs that hold the CI App's key on GitHub-hosted runners ([#184](https://github.com/Avunu/odoo-nix/issues/184)) ([a6fe9ae](https://github.com/Avunu/odoo-nix/commit/a6fe9aed7cd4a4b669f24b3032f01f06f9d32508))
* **deps:** bump https://github.com/astral-sh/ruff-pre-commit ([#187](https://github.com/Avunu/odoo-nix/issues/187)) ([b6e3b8a](https://github.com/Avunu/odoo-nix/commit/b6e3b8a615458126e1bb820797e63c261e79b750))
* **deps:** bump the ocb group with 3 updates ([#189](https://github.com/Avunu/odoo-nix/issues/189)) ([e1d894e](https://github.com/Avunu/odoo-nix/commit/e1d894ec79bd5bb4ccff1f0a73d94157a39f438d))

## [2.9.0](https://github.com/Avunu/odoo-nix/compare/v2.8.1...v2.9.0) (2026-11-17)


### Features

* **release:** ship from a single release branch ([#186](https://github.com/Avunu/odoo-nix/issues/186)) ([438107f](https://github.com/Avunu/odoo-nix/commit/438107f493128e5cf8692a66c8f45ac6c67a7114))


### Bug Fixes

* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#182](https://github.com/Avunu/odoo-nix/issues/182)) ([071c77e](https://github.com/Avunu/odoo-nix/commit/071c77e412a574eeedeea304d149f358f84e1802))
* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#185](https://github.com/Avunu/odoo-nix/issues/185)) ([dec2560](https://github.com/Avunu/odoo-nix/commit/dec2560cba78bc5559fedd4d9969837f2f280360))

## [2.8.1](https://github.com/Avunu/odoo-nix/compare/v2.8.0...v2.8.1) (2026-11-14)


### Bug Fixes

* **deps:** bump the nix group with 6 updates ([#180](https://github.com/Avunu/odoo-nix/issues/180)) ([202a3b2](https://github.com/Avunu/odoo-nix/commit/202a3b2a45b9d8d7b2dc676c1c2cd703b683d0d0))
* **deps:** bump the ocb group with 3 updates ([#179](https://github.com/Avunu/odoo-nix/issues/179)) ([3044b18](https://github.com/Avunu/odoo-nix/commit/3044b188e5f405e4cd16caacfb2c51166de489dd))
* **devenv:** hint at the inotify queue limit when the reload watcher is on ([#181](https://github.com/Avunu/odoo-nix/issues/181)) ([150dddd](https://github.com/Avunu/odoo-nix/commit/150ddddbf7daaf94a22a6b37ea51b93724dcc6ba))
* **standards:** let release-please tag a merged series release PR ([#177](https://github.com/Avunu/odoo-nix/issues/177)) ([f63d136](https://github.com/Avunu/odoo-nix/commit/f63d1367c2333495d701741b4d84de9195352801))

## [2.8.0](https://github.com/Avunu/odoo-nix/compare/v2.7.0...v2.8.0) (2026-11-10)


### Features

* **app-standards:** ide.agents renders AGENTS.md and Claude Code's hooks ([#173](https://github.com/Avunu/odoo-nix/issues/173)) ([7f258bc](https://github.com/Avunu/odoo-nix/commit/7f258bcf572eba73ec2e54357bc8cf5839133249))


### Bug Fixes

* **cli:** give `odoo test` free HTTP and gevent ports of its own ([#176](https://github.com/Avunu/odoo-nix/issues/176)) ([c6fc5a0](https://github.com/Avunu/odoo-nix/commit/c6fc5a0440c857d93fadf1ea51ca0c570735e889))
* **standards:** ignore the generated eslint and prettier configs ([#175](https://github.com/Avunu/odoo-nix/issues/175)) ([9f83388](https://github.com/Avunu/odoo-nix/commit/9f83388881d517a9a7af404a1876c3679794af1c))

## [2.7.0](https://github.com/Avunu/odoo-nix/compare/v2.6.0...v2.7.0) (2026-11-10)


### Features

* **update:** odoo project update leaves submodules on their branches ([#172](https://github.com/Avunu/odoo-nix/issues/172)) ([9ad6c4d](https://github.com/Avunu/odoo-nix/commit/9ad6c4d766d92dba95f151c4ccc8dbd0d9ab71be))


### Bug Fixes

* **app-standards:** let release-please create its branch under series ([#170](https://github.com/Avunu/odoo-nix/issues/170)) ([ba7ed64](https://github.com/Avunu/odoo-nix/commit/ba7ed64b3d39eace39423955cd5f154ad46d7ae9))

## [2.6.0](https://github.com/Avunu/odoo-nix/compare/v2.5.0...v2.6.0) (2026-11-10)


### Features

* **update:** odoo project update ends with odoo-init --sync ([#167](https://github.com/Avunu/odoo-nix/issues/167)) ([21e037c](https://github.com/Avunu/odoo-nix/commit/21e037c88d4c4f49caa2560a6caf0c8eeace8262))


### Bug Fixes

* **ci:** give each odoo-test job a port offset of its own ([#166](https://github.com/Avunu/odoo-nix/issues/166)) ([d013a82](https://github.com/Avunu/odoo-nix/commit/d013a820da474f0cd6909a75b6c574c45fa80fc0))

## [2.5.0](https://github.com/Avunu/odoo-nix/compare/v2.4.1...v2.5.0) (2026-11-09)


### Features

* **sources:** add a repair app for a flake Nix cannot read ([#157](https://github.com/Avunu/odoo-nix/issues/157)) ([6a0e7cf](https://github.com/Avunu/odoo-nix/commit/6a0e7cfa3a3c684430d806359a0664615919406e))

## [2.4.1](https://github.com/Avunu/odoo-nix/compare/v2.4.0...v2.4.1) (2026-11-08)


### Bug Fixes

* **release:** end release-please's config and manifest with one newline ([#163](https://github.com/Avunu/odoo-nix/issues/163)) ([165420b](https://github.com/Avunu/odoo-nix/commit/165420b4cd3eddaa77aaef6d7236d49bbdcf865b))

## [2.4.0](https://github.com/Avunu/odoo-nix/compare/v2.3.4...v2.4.0) (2026-11-08)


### Features

* **release:** tag and package each addon with release-please on parallel series branches ([#161](https://github.com/Avunu/odoo-nix/issues/161)) ([b95cec1](https://github.com/Avunu/odoo-nix/commit/b95cec1b520a21724d561f613b0a56a488f797a9))

## [2.3.4](https://github.com/Avunu/odoo-nix/compare/v2.3.3...v2.3.4) (2026-11-06)


### Bug Fixes

* **ci:** make room for a project's tests on GitHub-hosted runners ([#158](https://github.com/Avunu/odoo-nix/issues/158)) ([7d5b097](https://github.com/Avunu/odoo-nix/commit/7d5b09749bbe2bdefc90c3f9fb4a8975bfd2b29a))

## [2.3.3](https://github.com/Avunu/odoo-nix/compare/v2.3.2...v2.3.3) (2026-11-06)


### Bug Fixes

* **app-standards:** find the CA bundle before importing standards_core ([#154](https://github.com/Avunu/odoo-nix/issues/154)) ([e1d1b91](https://github.com/Avunu/odoo-nix/commit/e1d1b91998df2b245adfd2cb5e79e560f39d502b))
* **tests:** run browser tours without Chromium's zygote ([#156](https://github.com/Avunu/odoo-nix/issues/156)) ([bda2952](https://github.com/Avunu/odoo-nix/commit/bda2952e8ebc11b33b5a2d08b01aa4640adfd1cd))

## [2.3.2](https://github.com/Avunu/odoo-nix/compare/v2.3.1...v2.3.2) (2026-11-06)


### Bug Fixes

* **app-standards:** find a CA bundle when the tools run on uv's Python ([#150](https://github.com/Avunu/odoo-nix/issues/150)) ([4704036](https://github.com/Avunu/odoo-nix/commit/4704036d0a9df32f12948f041719841844a73d52))
* **devguard:** treat an auto_backup job on a local storage as local ([#152](https://github.com/Avunu/odoo-nix/issues/152)) ([c404f75](https://github.com/Avunu/odoo-nix/commit/c404f759da4ca23c893ecd7d0684d90918af92c3))
* **node:** name a built wheel's source after its addon ([#151](https://github.com/Avunu/odoo-nix/issues/151)) ([76c07a7](https://github.com/Avunu/odoo-nix/commit/76c07a7df0487067ceba304dcd7c2c6caf850f92))

## [2.3.1](https://github.com/Avunu/odoo-nix/compare/v2.3.0...v2.3.1) (2026-11-06)


### Bug Fixes

* **app-standards:** count an addon with no development_status as Beta ([#144](https://github.com/Avunu/odoo-nix/issues/144)) ([915afe3](https://github.com/Avunu/odoo-nix/commit/915afe331911c4d351f4d30ed582e6520752cc7c))
* **app-standards:** give odoo-nix a CA bundle for fetching a profile ([#147](https://github.com/Avunu/odoo-nix/issues/147)) ([455d365](https://github.com/Avunu/odoo-nix/commit/455d36580795c56e7a85280b94a4180b0ef0571c))
* **cli:** send `odoo test`'s log to stdout whatever logfile odoo.conf sets ([#149](https://github.com/Avunu/odoo-nix/issues/149)) ([e88a8e0](https://github.com/Avunu/odoo-nix/commit/e88a8e0b48ef4cfa3a333a4a1aee26f77bf85056))
* **deps:** bump the nix group with 2 updates ([#146](https://github.com/Avunu/odoo-nix/issues/146)) ([0b18173](https://github.com/Avunu/odoo-nix/commit/0b181734da757f7b28f36f05a22e82d0a0c3bec3))
* **deps:** bump the ocb group with 3 updates ([#145](https://github.com/Avunu/odoo-nix/issues/145)) ([9dd5466](https://github.com/Avunu/odoo-nix/commit/9dd5466c0c4b4c240080b9e2cf9047b278e8b1c0))
* **deps:** restore the OCB pins and keep them out of Dependabot's cooldown ([#143](https://github.com/Avunu/odoo-nix/issues/143)) ([5708851](https://github.com/Avunu/odoo-nix/commit/57088513cf7dfd92981eeba005536fc09105a3bb))

## [2.3.0](https://github.com/Avunu/odoo-nix/compare/v2.2.0...v2.3.0) (2026-11-05)


### Features

* **addons:** externalSources and addons mode for a repository of addons ([#141](https://github.com/Avunu/odoo-nix/issues/141)) ([029ea84](https://github.com/Avunu/odoo-nix/commit/029ea8429709943448eb2f1e22c2e1bb41aba62d))
* **app-standards:** odoo-nix-tools, the Odoo standards plugin on standards-core ([#135](https://github.com/Avunu/odoo-nix/issues/135)) ([5fb8154](https://github.com/Avunu/odoo-nix/commit/5fb8154d3e6616694cc48098100996e1f26370fd))


### Bug Fixes

* **deps:** bump astral-sh/setup-uv ([#136](https://github.com/Avunu/odoo-nix/issues/136)) ([1642e4b](https://github.com/Avunu/odoo-nix/commit/1642e4b8530cc9b852f6091b936a5f94a9326f5f))
* **deps:** bump https://github.com/astral-sh/ruff-pre-commit ([#138](https://github.com/Avunu/odoo-nix/issues/138)) ([49a5e18](https://github.com/Avunu/odoo-nix/commit/49a5e185507343cacea692a45e7a72d8643cca01))
* **deps:** bump the nix group with 4 updates ([#139](https://github.com/Avunu/odoo-nix/issues/139)) ([e3f930e](https://github.com/Avunu/odoo-nix/commit/e3f930e5cfb19a0a75b4b3af7395fcaf6bb66bc5))
* **devenv:** stop seeding Odoo.serverConfigPath, and filter OCB and OCA diagnostics in odools.toml ([#134](https://github.com/Avunu/odoo-nix/issues/134)) ([3a4ff55](https://github.com/Avunu/odoo-nix/commit/3a4ff55776eed6db445884c8749d24ffe5a5e919))

## [2.2.0](https://github.com/Avunu/odoo-nix/compare/v2.1.0...v2.2.0) (2026-10-31)


### Features

* **node:** addons with a package.json are built into builtOdoo ([#125](https://github.com/Avunu/odoo-nix/issues/125)) ([b15fd4e](https://github.com/Avunu/odoo-nix/commit/b15fd4ecd8adebc0bccd63e0cbed3dd6e8b6058a))


### Bug Fixes

* **deps:** bump https://github.com/astral-sh/ruff-pre-commit ([#129](https://github.com/Avunu/odoo-nix/issues/129)) ([39b42b5](https://github.com/Avunu/odoo-nix/commit/39b42b55c43b9267fda0c6e293fde4c2637c052c))
* **deps:** bump the github-actions group across 1 directory with 2 updates ([#124](https://github.com/Avunu/odoo-nix/issues/124)) ([ecb7bac](https://github.com/Avunu/odoo-nix/commit/ecb7bac092ebc84624439bf6f6c33d7a718778bc))

## [2.1.0](https://github.com/Avunu/odoo-nix/compare/v2.0.0...v2.1.0) (2026-10-29)


### Features

* **lock:** nix run .#relock re-locks a project outside its dev shell ([#115](https://github.com/Avunu/odoo-nix/issues/115)) ([f62db05](https://github.com/Avunu/odoo-nix/commit/f62db05f35e96584498ea868dde7da369283ba52))
* **module:** a bare odoo module add opens the store as its picker ([#123](https://github.com/Avunu/odoo-nix/issues/123)) ([a0835ab](https://github.com/Avunu/odoo-nix/commit/a0835ab0fdf811dc0489d68654c6054627bb65b8))
* **module:** add the OCA catalog for 20.0 ([#117](https://github.com/Avunu/odoo-nix/issues/117)) ([204b198](https://github.com/Avunu/odoo-nix/commit/204b198079881e1d95fe741ec7a3240573a7658b))


### Bug Fixes

* **cli:** name the program odoo in click's usage lines ([#113](https://github.com/Avunu/odoo-nix/issues/113)) ([65cfeca](https://github.com/Avunu/odoo-nix/commit/65cfecaf381acb45793e2508b96864e22891902d))
* **cli:** run Odoo from a source tree without odoo-bin ([#116](https://github.com/Avunu/odoo-nix/issues/116)) ([ec21a41](https://github.com/Avunu/odoo-nix/commit/ec21a417652415e7479d35879a8c4f2c308d2442))

## [2.0.0](https://github.com/Avunu/odoo-nix/compare/v1.1.0...v2.0.0) (2026-10-28)


### Features

* **cli:** odoo ui, the dev shell's menu, with a store for OCA modules and stacks ([#111](https://github.com/Avunu/odoo-nix/issues/111)) ([2e1bacf](https://github.com/Avunu/odoo-nix/commit/2e1bacf383c2502d6e409ba9ccfe81e7dd46a0e1))
* **devenv:** make the dev shell's settings odoo.conf by section (RFC 42) ([d3d4bd5](https://github.com/Avunu/odoo-nix/commit/d3d4bd599c0ce4932a290e4eda487878385d2642))
* **nixos:** make services.odoo-nix.settings odoo.conf by section (RFC 42) ([#91](https://github.com/Avunu/odoo-nix/issues/91)) ([5dfbf9e](https://github.com/Avunu/odoo-nix/commit/5dfbf9ebf001b94bc6db342578364d24a5967d99))
* **nixos:** serve Odoo on unix sockets, and nginx from python-devops-nix's builders ([#104](https://github.com/Avunu/odoo-nix/issues/104)) ([7f18710](https://github.com/Avunu/odoo-nix/commit/7f18710e186a1c2419e9ba4d5c82d9683a308927))
* prefer Python 3.14 for Odoo 20.0, on OCB 20.0's current head ([250665a](https://github.com/Avunu/odoo-nix/commit/250665ac3e55be213734ba763f971fe77f306660))
* remove every 1.x alias, refusing each old name with what replaced it ([86b71a5](https://github.com/Avunu/odoo-nix/commit/86b71a5bf87472accc0dea9264d4b4327495762b))
* turn on the 2.0.0 defaults and add the 1.x to 2.0 migration guide ([994385e](https://github.com/Avunu/odoo-nix/commit/994385eae42188470f329999d6154e20fc329be1))


### Bug Fixes

* **deps:** bump https://github.com/astral-sh/ruff-pre-commit ([#100](https://github.com/Avunu/odoo-nix/issues/100)) ([a2f2118](https://github.com/Avunu/odoo-nix/commit/a2f211889718524788a05de79ff9bf2ac90e0f02))
* **deps:** bump nixpkgs from `7fd4004` to `55bfb4d` in the nix group ([#89](https://github.com/Avunu/odoo-nix/issues/89)) ([4fb9dac](https://github.com/Avunu/odoo-nix/commit/4fb9dac2804f246a2d879598d35132223612d696))
* **deps:** bump the github-actions group across 1 directory with 2 updates ([30816dc](https://github.com/Avunu/odoo-nix/commit/30816dc29161c56ce96d7c5f248af5d058ae7eaf))
* **deps:** bump the github-actions group with 2 updates ([#112](https://github.com/Avunu/odoo-nix/issues/112)) ([e65768d](https://github.com/Avunu/odoo-nix/commit/e65768d3e1a20964411a05d1613d5ac6f920fc35))
* read backups with rclone and build on current nixpkgs ([718c685](https://github.com/Avunu/odoo-nix/commit/718c685705f271e3b59e742f0e925761c686ef7c))

## [1.1.0](https://github.com/Avunu/odoo-nix/compare/v1.0.0...v1.1.0) (2026-10-22)


### Features

* **cli:** manage databases through odoo.modules.db as well as odoo.service.db ([ecd3c9b](https://github.com/Avunu/odoo-nix/commit/ecd3c9b7cfbe2258c327c1e4651404898971097d))
* **cli:** odoo project relock, and project update's relock and pull in Python ([06b155a](https://github.com/Avunu/odoo-nix/commit/06b155a4e182e4678896ad68cb0b934bd05ae868))
* **containers:** OCI labels and a healthcheck, opt-in &lt;name&gt;/odoo name and non-root user ([#81](https://github.com/Avunu/odoo-nix/issues/81)) ([4a9ae6a](https://github.com/Avunu/odoo-nix/commit/4a9ae6ab40358418a9e1521e41f86dd83db7a2aa))
* **init:** odoo-init in Python, with the shared scaffolder conventions ([5e6ae7a](https://github.com/Avunu/odoo-nix/commit/5e6ae7a6a8263ae4ddd3a166e1734b6ca9160013))
* **module:** odoo module remove, and module add and add-bundle in Python ([732aed3](https://github.com/Avunu/odoo-nix/commit/732aed351d0cabdef85926ef7b06b22e5f669d76))
* **nixos:** adopt python-devops-nix's production pieces (Phase 6) ([#73](https://github.com/Avunu/odoo-nix/issues/73)) ([4ecde4e](https://github.com/Avunu/odoo-nix/commit/4ecde4ef8e14bae38e9f2c59f1881cf26054ba20))
* support Odoo 20.0 ([aafa4ac](https://github.com/Avunu/odoo-nix/commit/aafa4acf58e720a7abb5cce44cd850d2ccfdafa9))


### Bug Fixes

* correct stale ports, bundle, migrate and without_demo texts ([80da220](https://github.com/Avunu/odoo-nix/commit/80da220710ea125036362afaa69e07b98cfc2a34))
* **deps:** bump devenv ([#86](https://github.com/Avunu/odoo-nix/issues/86)) ([29aa1e8](https://github.com/Avunu/odoo-nix/commit/29aa1e87415c13711bd43cbcab5865909016a4a8))

## 1.0.0 (2026-10-17)


### ⚠ BREAKING CHANGES

* **shell:** adopt the development shell option tree ([#58](https://github.com/Avunu/odoo-nix/issues/58))
* Track B renames: name, settings, ODOO_NIX_* variables ([#57](https://github.com/Avunu/odoo-nix/issues/57))

### Features

* add third-party git repos via odoo-add-module ([42ccd24](https://github.com/Avunu/odoo-nix/commit/42ccd243b56c9997de8a714403c25302bf759879))
* add third-party git repos via odoo-add-module ([bd4e206](https://github.com/Avunu/odoo-nix/commit/bd4e206759009872f98303b9ad00aac14cca4865))
* coreSource — OCB from a flake input instead of the odoo/ submodule ([3ef9519](https://github.com/Avunu/odoo-nix/commit/3ef951936bace89def3236702876847679f465d1))
* coreSource — OCB from a flake input instead of the odoo/ submodule ([8d2b117](https://github.com/Avunu/odoo-nix/commit/8d2b1177af92cc9d6aa54958752c15494ceebd01))
* demo data control switch ([3e05a97](https://github.com/Avunu/odoo-nix/commit/3e05a9747bc4c18be375827782376c8c7be6a6a5))
* **dev_mailcatch:** catch API-based mail transports; nginx body-size option ([2f9f676](https://github.com/Avunu/odoo-nix/commit/2f9f6760d1c8b74c79c07c7c65ed6a678923073d))
* **dev_mailcatch:** catch API-based mail transports; nginx body-size option ([67742f0](https://github.com/Avunu/odoo-nix/commit/67742f08ed7de5d5f4c6a0334927936e4cefa4b1))
* **devenv:** clone submodules as partial clones that can switch branches ([896d7ce](https://github.com/Avunu/odoo-nix/commit/896d7cea4105f15c7eb1243fb2579f48326f0154))
* **devguard:** adopt python-devops-nix's devguard core ([#56](https://github.com/Avunu/odoo-nix/issues/56)) ([3a1fb0f](https://github.com/Avunu/odoo-nix/commit/3a1fb0f9443fc91c2dff12e6aa678ff2bbb851f9))
* granular logging config ([1f4ef45](https://github.com/Avunu/odoo-nix/commit/1f4ef45e709dd76b42177e3626a1cad6b0576983))
* ide / vscode integration ([b4c4cef](https://github.com/Avunu/odoo-nix/commit/b4c4cef19bb627e92174c4a34949be10a65c4210))
* journald-native logging -- priorities, journal fields, JSON access log ([4dbeae2](https://github.com/Avunu/odoo-nix/commit/4dbeae2c4d5e60e467db7ab67541ab32249ee5aa))
* journald-native logging -- priorities, journal fields, JSON access log ([7196500](https://github.com/Avunu/odoo-nix/commit/7196500a51e01163d148fea5eb9e02cf8f6eb28a))
* mailcatch (mailpit integration) ([92c6128](https://github.com/Avunu/odoo-nix/commit/92c6128f8b4f6907fcacce1e8522318f74ac0b69))
* make browser tours actually run, and refuse to fake it when they cannot ([e4312ec](https://github.com/Avunu/odoo-nix/commit/e4312ec9ad341ce4a4af2d45575671b90a789bf5))
* manage custom postgres extensions ([4ce7f6f](https://github.com/Avunu/odoo-nix/commit/4ce7f6f3b134c6d43c8fc0a848c1116912cc9515))
* migrate the database on every start, updating only what changed ([b2d2373](https://github.com/Avunu/odoo-nix/commit/b2d2373af141e838333e24aa6286954f04429c11))
* migrate the database on every start, updating only what changed ([f25ac1d](https://github.com/Avunu/odoo-nix/commit/f25ac1dc6bb2b772eec354b4f4465abfa0514398))
* modules.txt sorter ([d7ccd34](https://github.com/Avunu/odoo-nix/commit/d7ccd34ac1215d1c5ba59e6ae157e76f0d628816))
* nix test suite against pinned OCB 18.0/19.0 inputs ([6b192b6](https://github.com/Avunu/odoo-nix/commit/6b192b6c56d58748d64e7d5c6b75d4c7e7ecf4a6))
* nix test suite against pinned OCB 18.0/19.0 inputs ([de3eb08](https://github.com/Avunu/odoo-nix/commit/de3eb08b42718edfce2446b4c4ecedfdfe972768))
* **nixos:** nginx.xSendfile serves filestore attachments from nginx ([#42](https://github.com/Avunu/odoo-nix/issues/42)) ([2547d4f](https://github.com/Avunu/odoo-nix/commit/2547d4f018d5b5ec1cb46b907414eb2474e4d8e1))
* OCA bundles ([fec0c06](https://github.com/Avunu/odoo-nix/commit/fec0c06c7a32fce9b99c16d55a30d6bdc2a77bd6))
* odoo language server ([fb5714e](https://github.com/Avunu/odoo-nix/commit/fb5714e4947d536409521aa61d09ba03df9fc35e))
* odoo project backup/restore, OCA auto_backup-compatible ([2864602](https://github.com/Avunu/odoo-nix/commit/2864602d37075a345a935db5d006d5798958b411))
* odoo project backup/restore, OCA auto_backup-compatible ([5a8a163](https://github.com/Avunu/odoo-nix/commit/5a8a16396d6385525f9ed76a45468344eccb4ade))
* odoo-migrate command ([848fae5](https://github.com/Avunu/odoo-nix/commit/848fae59e0eaeccce3a81e23ce6f045b5137bd9c))
* odoo-migrate command ([836f0d8](https://github.com/Avunu/odoo-nix/commit/836f0d89404c62a2a61d30603dccbcc25aa49f26))
* **python:** adopt python-devops-nix's Python environment pieces (Phase 4) ([#59](https://github.com/Avunu/odoo-nix/issues/59)) ([cd10f52](https://github.com/Avunu/odoo-nix/commit/cd10f52673d52e78ee05dd49d1e189755e49104b))
* pythonLibraries native libraries expose ([3ccc1bd](https://github.com/Avunu/odoo-nix/commit/3ccc1bd2e9087fb78336fb40c0c08639ba13e699))
* **release:** release odoo-nix with release-please and a release-1 branch ([#60](https://github.com/Avunu/odoo-nix/issues/60)) ([70b4a42](https://github.com/Avunu/odoo-nix/commit/70b4a42442643ae3304b9e20b7d957cf6c78ac68))
* **restore:** the restore conventions shared with frappe-nix ([#53](https://github.com/Avunu/odoo-nix/issues/53)) ([ca69c71](https://github.com/Avunu/odoo-nix/commit/ca69c71293450a1df85a6476ba96dc890435b8b5))
* **secrets:** adopt python-devops-nix's secrets toolkit and backup layer ([#52](https://github.com/Avunu/odoo-nix/issues/52)) ([510b0f1](https://github.com/Avunu/odoo-nix/commit/510b0f1a2c546be2e5affc11d61399f52ed4b6c2))
* **shell:** adopt python-devops-nix's development shell pieces (Phase 5) ([#62](https://github.com/Avunu/odoo-nix/issues/62)) ([51aad1e](https://github.com/Avunu/odoo-nix/commit/51aad1e851c1cb6d9a3484b809a5bbcd822eba96))
* **shell:** adopt the development shell option tree ([#58](https://github.com/Avunu/odoo-nix/issues/58)) ([f14b2db](https://github.com/Avunu/odoo-nix/commit/f14b2db2846058ea8964ceba8ed619664f64ecf9))
* Track B renames: name, settings, ODOO_NIX_* variables ([#57](https://github.com/Avunu/odoo-nix/issues/57)) ([dec0192](https://github.com/Avunu/odoo-nix/commit/dec019281587f3e58a10022321026c3e3637b9fa))
* unified `odoo` CLI for site maintenance (db/module/project) ([25f4a65](https://github.com/Avunu/odoo-nix/commit/25f4a65e49cd5c40d6915f8dd9dec02191f86c83))
* unified odoo CLI for site maintenance (db/module/project) ([7712dd4](https://github.com/Avunu/odoo-nix/commit/7712dd4059fb17af63db46a9c38f5e9e64a32ce4))


### Bug Fixes

* blas thread caps ([6f48132](https://github.com/Avunu/odoo-nix/commit/6f481325bc439980e48339d036ae3551f7bc9ba5))
* build lxml package overlay to resolve v18 python env error ([16296c0](https://github.com/Avunu/odoo-nix/commit/16296c0618982908cca767f5ef4bdace88a995c3))
* **containers:** prefix the image name with containers.registry ([#50](https://github.com/Avunu/odoo-nix/issues/50)) ([31075a7](https://github.com/Avunu/odoo-nix/commit/31075a78e922a59ffa629a4573491a11d36a0870))
* **deps:** bump the ocb group with 2 updates ([#63](https://github.com/Avunu/odoo-nix/issues/63)) ([2cf6a75](https://github.com/Avunu/odoo-nix/commit/2cf6a75032ca5bb998b5c1dd80c7ab88a8396f82))
* **devenv:** check out only submodules a clone has never had ([a834619](https://github.com/Avunu/odoo-nix/commit/a83461967cd57d823a70a9a1adeeb8d81c5faac2))
* **devenv:** don't force dotenv.enable under flake integration ([dea4f53](https://github.com/Avunu/odoo-nix/commit/dea4f53f653226d7c4a2c4dce99dc843ca343396))
* **devguard:** match egress hostname entries against what resolved ([#46](https://github.com/Avunu/odoo-nix/issues/46)) ([0b42a97](https://github.com/Avunu/odoo-nix/commit/0b42a97e9401afb44b7b3223f21c0bf72692a7d4))
* force update submodules to specified branches ([b084d71](https://github.com/Avunu/odoo-nix/commit/b084d71a88b3ed59c69e95c25a92ad3eccd5aa17))
* **lock:** move ocb-18 past a revision without pyproject.toml ([7381eb3](https://github.com/Avunu/odoo-nix/commit/7381eb33e81d82af11922891f2afc05594c3710d))
* **lock:** move ocb-19 past a revision without pyproject.toml ([e3f99d6](https://github.com/Avunu/odoo-nix/commit/e3f99d6f7d6f1b2700c231c0b1511f65be3e10f3))
* **module:** a database not named after the role is still owned by it ([3181cdf](https://github.com/Avunu/odoo-nix/commit/3181cdfb458385ba0466dc5623c0066af02ed08c))
* **module:** a database not named after the role is still owned by it ([0a6faab](https://github.com/Avunu/odoo-nix/commit/0a6faab5dfda841d11b7554916be632a226cf43a))
* **nixos:** keep backups and pre-migrate snapshots owner-only ([#51](https://github.com/Avunu/odoo-nix/issues/51)) ([8638f08](https://github.com/Avunu/odoo-nix/commit/8638f0889170a290661ed7fdcc7c154d6abea177))
* **nixos:** root `odoo` runs as the service; python-magic finds libmagic ([#40](https://github.com/Avunu/odoo-nix/issues/40)) ([024d871](https://github.com/Avunu/odoo-nix/commit/024d871bfcee04157a760198945dc891e2565bed))
* **oca_sources:** don't emit unpackaged modules as uv path sources ([#38](https://github.com/Avunu/odoo-nix/issues/38)) ([ec26c11](https://github.com/Avunu/odoo-nix/commit/ec26c11b502adc29fe868be88a721eaddbc6d14a))
* odoo CLI wrapper shadowed by OCB's own console script ([d0db2c1](https://github.com/Avunu/odoo-nix/commit/d0db2c18a26ab102be6af2c77050f3f80bc0f887))
* odoo CLI wrapper shadowed by OCB's own console script in dev shells ([d837b14](https://github.com/Avunu/odoo-nix/commit/d837b14a868117012680ffb4b1104d937403c837))
* series-derived python default, warning mailcatch aliases, real negative assertions ([#54](https://github.com/Avunu/odoo-nix/issues/54)) ([29417df](https://github.com/Avunu/odoo-nix/commit/29417dfbfb87a1b9319698cb5eca02b0b4a88323))
* silence docutils' unlogged RST noise during module update ([4b7f6fd](https://github.com/Avunu/odoo-nix/commit/4b7f6fddf321090788a39060f90e246ce3932ebd))
* silence docutils' unlogged RST noise during module update ([d5576da](https://github.com/Avunu/odoo-nix/commit/d5576da1a2ca326bf1b271822599314b399643e4))
* **submodules:** stop partial clones re-downloading history and piling up packs ([#39](https://github.com/Avunu/odoo-nix/issues/39)) ([bf7978b](https://github.com/Avunu/odoo-nix/commit/bf7978bf9a840e5111ef3df5544a0b414afe2c93))
* **tooling:** skip rich's racy test_brokenpipeerror ([#55](https://github.com/Avunu/odoo-nix/issues/55)) ([ae29436](https://github.com/Avunu/odoo-nix/commit/ae29436cd08449602f413ee0de0fdf0cb8d829c3))
* unscoped `git submodule update` silently reset other submodules ([349d144](https://github.com/Avunu/odoo-nix/commit/349d144826ced55911c5cf37d667355e11e4803a))
* unscoped git submodule update silently reset other submodules ([ed7a8fe](https://github.com/Avunu/odoo-nix/commit/ed7a8fe587555874f87ac4f965c0f444c732f25a))


### Performance Improvements

* **devenv:** first shell entry clones a submodule's paired branch only ([#45](https://github.com/Avunu/odoo-nix/issues/45)) ([a9e8f48](https://github.com/Avunu/odoo-nix/commit/a9e8f48d5ecd9678e46b548789e6f6ec0fd5cb8f))
* **devenv:** keep the dev PostgreSQL datadir off btrfs copy-on-write ([#41](https://github.com/Avunu/odoo-nix/issues/41)) ([19b78a5](https://github.com/Avunu/odoo-nix/commit/19b78a550392e843c5633b238baeca2e7b262285))
