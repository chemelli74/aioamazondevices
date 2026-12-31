# Changelog

## v18.6.2 (2026-12-31)

### Bug fixes

- Update dependency @commitlint/config-conventional to ^21.3.0 ([`70dc164`](https://github.com/chemelli74/aioamazondevices/commit/70dc164b4dfd0f4118402b47e08c14ff39dc7c3f))


### Build system

- Bump npm ranges along with the lock file ([`015eebe`](https://github.com/chemelli74/aioamazondevices/commit/015eebe594d1e241e97087b331e34c9bc01a0f15))


## v18.6.1 (2026-12-31)

### Bug fixes

- Update dependency langcodes to >=3.5.2 ([`05d84ad`](https://github.com/chemelli74/aioamazondevices/commit/05d84ad9b2412b53541ff22208fdc1334ebeb50a))


### Build system

- Keep devcontainer-lock.json up to date ([`ddc993e`](https://github.com/chemelli74/aioamazondevices/commit/ddc993e4608ad42e35666d6d5d93839619a26c22))
- Add lower bounds to all dependencies ([`26a5171`](https://github.com/chemelli74/aioamazondevices/commit/26a51716b12c06527022c1eeeb5eb39739bd505e))


### Documentation

- Contrib-readme-action has updated readme ([`a5f4a07`](https://github.com/chemelli74/aioamazondevices/commit/a5f4a0717e67e05dafb785ba370173174cad8f9b))


## v18.6.0 (2026-12-25)

### Features

- Add support for japanese amazon smart plug ([`160b010`](https://github.com/chemelli74/aioamazondevices/commit/160b0102de8c4347534dbf0ed1ad23dca766f97d))


## v18.5.0 (2026-12-25)

### Features

- Add amazon basics smart plug ([`8561d34`](https://github.com/chemelli74/aioamazondevices/commit/8561d347831b6449dc1c7cb9f4bbc7b3f6c6a246))


## v18.4.1 (2026-12-22)

### Bug fixes

- Use sessions for media state updates ([`31be7ca`](https://github.com/chemelli74/aioamazondevices/commit/31be7ca030ac6b64bdd2e14108624491dcf397eb))


## v18.4.0 (2026-12-21)

### Features

- Add shuffle option ([`36dc035`](https://github.com/chemelli74/aioamazondevices/commit/36dc03560943513396ad352ae72f1ca4405b82ef))


## v18.3.3 (2026-12-21)

### Bug fixes

- Skip communications preferences for non-amazon devices ([`842b060`](https://github.com/chemelli74/aioamazondevices/commit/842b0605dc6c02010ec2264f3409038fa556e279))


## v18.3.2 (2026-12-21)

### Bug fixes

- Prevent music playback on speaker groups ([`fd8e9e8`](https://github.com/chemelli74/aioamazondevices/commit/fd8e9e84ce3f15eb1490bd1785c2daf3a60f8d1f))


## v18.3.1 (2026-12-16)

### Documentation

- Contrib-readme-action has updated readme ([`e7e3b83`](https://github.com/chemelli74/aioamazondevices/commit/e7e3b838fbecf48039e9b34f07906e95efcd6b61))


### Bug fixes

- Do not send sequences to unknown cluster members ([`6320418`](https://github.com/chemelli74/aioamazondevices/commit/6320418330000e5c6cf4e06c34aef17655334c71))


## v18.3.0 (2026-12-15)

### Documentation

- Contrib-readme-action has updated readme ([`93cee14`](https://github.com/chemelli74/aioamazondevices/commit/93cee1435a3906ed6d4d54895520932d4a26d494))


### Features

- Add support for amazon plug gen2 ([`2c189f6`](https://github.com/chemelli74/aioamazondevices/commit/2c189f62d0d86b6ecd38c1ab0fec50ff5386aca2))


## v18.2.1 (2026-12-11)

### Bug fixes

- Replace orjson with meteorjson ([`3bbcdc1`](https://github.com/chemelli74/aioamazondevices/commit/3bbcdc1f948a6a81ec6c9ca5331dabde801fca7b))


## v18.2.0 (2026-12-10)

### Features

- Add ip address, mac address and connection type to devices ([`07c7b3d`](https://github.com/chemelli74/aioamazondevices/commit/07c7b3df65b668a96df4e62c8478b493f50f393f))


## v18.1.2 (2026-12-10)

### Bug fixes

- Build the alexa app user agent from amazon_app_name ([`bf52bfe`](https://github.com/chemelli74/aioamazondevices/commit/bf52bfecd2821389154e0b4aa5d4ac65b37bf2a9))


## v18.1.1 (2026-12-10)

### Bug fixes

- Use the real alexa app name and add library_app_name for registration ([`6872429`](https://github.com/chemelli74/aioamazondevices/commit/6872429abf012d3b77db9c93ca8ca2b1f84ca97a))


## v18.1.0 (2026-12-08)

### Features

- Add devices count to noonlinedeviceserror ([`087f081`](https://github.com/chemelli74/aioamazondevices/commit/087f081af25304e3bd5fb692d83066a09a375d4e))


## v18.0.5 (2026-12-04)

### Bug fixes

- Update dependency anyio to v4.16.0 ([`d22e4f1`](https://github.com/chemelli74/aioamazondevices/commit/d22e4f1e280c52beac1d1e3a391dc9479ccbb97e))


## v18.0.4 (2026-11-30)

### Bug fixes

- Only redact name where it is known to be sensitive ([`eeb2463`](https://github.com/chemelli74/aioamazondevices/commit/eeb246307b695bcef737c29c3b7a3182deba4220))


## v18.0.3 (2026-11-30)

### Bug fixes

- Additional redaction fields ([`cda1b7f`](https://github.com/chemelli74/aioamazondevices/commit/cda1b7ff6ff25516b4aeb93f0bb5ffee4ab0c380))


## v18.0.2 (2026-11-25)

### Bug fixes

- Log expected errors in push event handlers without traceback ([`80911a9`](https://github.com/chemelli74/aioamazondevices/commit/80911a9f1f1dd3f60e9449fa41684f5757d2978e))


### Documentation

- Forbid type: ignore and noqa suppressions in all code ([`e87a4b3`](https://github.com/chemelli74/aioamazondevices/commit/e87a4b3b1a08f380f0926d678af18ba63a99cc73))


## v18.0.1 (2026-11-23)

### Bug fixes

- Cache and emit dnd state after a successful set ([`ff0d6af`](https://github.com/chemelli74/aioamazondevices/commit/ff0d6afbcc61e461d573e3dcda286a199dfe7608))


## v18.0.0 (2026-11-22)

### Features

- Push notification updates ([`e43e85c`](https://github.com/chemelli74/aioamazondevices/commit/e43e85c4841ba3c65da328e1067b38b6262fe1aa))


## v17.5.1 (2026-11-21)

### Bug fixes

- Avoid comms calls for unsupported devices ([`1233100`](https://github.com/chemelli74/aioamazondevices/commit/1233100624d0194cb3fe7c65970788aab410f3fb))


## v17.5.0 (2026-11-18)

### Features

- Add amazon smart plug support ([`75ddc36`](https://github.com/chemelli74/aioamazondevices/commit/75ddc36eb47fbe878fb844d35e75276f4e45d683))


## v17.4.0 (2026-11-18)

### Features

- Add amazon thermostat support ([`2cf338d`](https://github.com/chemelli74/aioamazondevices/commit/2cf338d35217eb16527d7a55efdbd0a35ba18715))


## v17.3.2 (2026-11-17)

### Bug fixes

- Flag invalid input as separate error ([`081fa99`](https://github.com/chemelli74/aioamazondevices/commit/081fa9964ecefd3cbcf01d139ddd57023f580a34))


## v17.3.1 (2026-11-17)

### Bug fixes

- Scrub sensitive fields from logged push payloads ([`323b886`](https://github.com/chemelli74/aioamazondevices/commit/323b88615ba485edc6f19317dc38fdc96932ca89))


## v17.3.0 (2026-11-17)

### Features

- Obfuscation enhancements ([`cdecb29`](https://github.com/chemelli74/aioamazondevices/commit/cdecb29284ccf52e363595710aa9609343946dee))


## v17.2.12 (2026-11-14)

### Bug fixes

- Don't warn about empty json data for an empty array reply ([`d65792c`](https://github.com/chemelli74/aioamazondevices/commit/d65792cc57f8048425002587aad93038631031d8))


### Testing

- Cover missing branches ([`9a17dad`](https://github.com/chemelli74/aioamazondevices/commit/9a17dad8e2900591196c6b007ce9469348d7fbb9))
- Cover missing branches ([`52d31fd`](https://github.com/chemelli74/aioamazondevices/commit/52d31fdea6d556d7b3a5a7e9b8a5ae4265b3dce7))
- Cover missing branches ([`78a490e`](https://github.com/chemelli74/aioamazondevices/commit/78a490e92cbb41776bb9f49e81ebe23aa71a579b))
- Cover the sounds list ([`42b4d60`](https://github.com/chemelli74/aioamazondevices/commit/42b4d60d767db540e18d64d3c66814ba720e492a))
- Cover missing branches ([`8055b6a`](https://github.com/chemelli74/aioamazondevices/commit/8055b6a05c59fe6457165ec57945f7a4216eeb59))
- Cover missing branches ([`4a65771`](https://github.com/chemelli74/aioamazondevices/commit/4a657712a48ab22d0dfeba09249be59eac5646bd))
- Cover missing branches ([`17c1764`](https://github.com/chemelli74/aioamazondevices/commit/17c176417882bb91ffa7efc8ffa5a0b265cbd3fb))
- Apply standards to existing tests ([`948d194`](https://github.com/chemelli74/aioamazondevices/commit/948d194ea5aaa9338341504a16ea2832b4fabbdf))
- Clean up feature tests ([`8489ab4`](https://github.com/chemelli74/aioamazondevices/commit/8489ab46b2567bf46e2679ee563df7633b4e0a1a))
- Remove branching and await counts from tests ([`a264636`](https://github.com/chemelli74/aioamazondevices/commit/a2646365b52a7c6cc0a6b44dc0365dcdc0ce0c9a))
- Remove duplicated tests and move http2 client tests ([`72276e4`](https://github.com/chemelli74/aioamazondevices/commit/72276e460a839050623b32905f0056431f3ef465))
- Give every parametrize case a kebab-case id ([`8579742`](https://github.com/chemelli74/aioamazondevices/commit/857974286779f37f22bccc2fe75a6e77170caa1e))
- Use shared constants and fixtures ([`f6bfd8b`](https://github.com/chemelli74/aioamazondevices/commit/f6bfd8b4a8c434388f6c7f643cf5e5f376da6d47))
- Http2 tests ([`8c5fed8`](https://github.com/chemelli74/aioamazondevices/commit/8c5fed8743ad07536560127fb91c82cfa1799376))
- Notification tests ([`5ef50cc`](https://github.com/chemelli74/aioamazondevices/commit/5ef50cc44b679d28d54a6cb54cf5dd167d1ea010))
- Dnd, history and todo tests ([`cd3ae00`](https://github.com/chemelli74/aioamazondevices/commit/cd3ae00ed1886f09907c29a01cca074c5b926027))
- Login tests ([`619893e`](https://github.com/chemelli74/aioamazondevices/commit/619893e573af24e227876e2e6b414b4e6d82c904))
- Media tests ([`37fffa5`](https://github.com/chemelli74/aioamazondevices/commit/37fffa50af2511063a34157728b799a705822d56))
- Sequence tests ([`cbcee5b`](https://github.com/chemelli74/aioamazondevices/commit/cbcee5b786c88db0ca6ba7b29d69af1376dfbf93))


### Refactoring

- Remove unreachable code ([`8c92600`](https://github.com/chemelli74/aioamazondevices/commit/8c9260003d6495308ed379bd677a0881928f485e))


## v17.2.11 (2026-11-10)

### Bug fixes

- Store friendly name in supported modes ([`f680d0b`](https://github.com/chemelli74/aioamazondevices/commit/f680d0b66eadc2ddf6c154d54381165819dd3e0a))


## v17.2.10 (2026-11-10)

### Bug fixes

- Country codes should be lowercase ([`78486a4`](https://github.com/chemelli74/aioamazondevices/commit/78486a4bb9932e098dd7730624a953bf1dabfbe9))


## v17.2.9 (2026-11-10)

### Bug fixes

- Avoid unecessary graphql call ([`6c786c1`](https://github.com/chemelli74/aioamazondevices/commit/6c786c1c4e9bfdbe5fedf6eebb82be22611ff166))


### Build system

- Make cleanup scripts safer to run ([`5faee3e`](https://github.com/chemelli74/aioamazondevices/commit/5faee3e4f358c5b69b24dccafbb459ed494805e7))
- Stop grouping python dependency bumps ([`f09df15`](https://github.com/chemelli74/aioamazondevices/commit/f09df1551576ce056a2e50e25c4127c87840eef0))


## v17.2.8 (2026-11-05)

### Bug fixes

- Restore echo glow hardcoded model metadata ([`3b7a3c3`](https://github.com/chemelli74/aioamazondevices/commit/3b7a3c3b5a0108190586eb6a564b2c12c6670729))


## v17.2.7 (2026-11-05)

### Bug fixes

- Errors on comms endpoint ([`c708020`](https://github.com/chemelli74/aioamazondevices/commit/c708020fef268b5a022f06a5dcff80462dc184e3))


## v17.2.6 (2026-11-03)

### Bug fixes

- Key and scale defaults for device specific sensors ([`a0345b3`](https://github.com/chemelli74/aioamazondevices/commit/a0345b368c9979d1030941c82cce73a3bfce853d))


## v17.2.5 (2026-11-02)

### Documentation

- Contrib-readme-action has updated readme ([`5b755ed`](https://github.com/chemelli74/aioamazondevices/commit/5b755ed07b0107523dda6ff069996d6ea8bca4f6))


### Bug fixes

- Report temperature calibration placeholder as an error ([`4ad0d83`](https://github.com/chemelli74/aioamazondevices/commit/4ad0d8304ed6298500f3de27aa332b7a0a7ff367))


### Testing

- Load fixtures with orjson ([`7f25041`](https://github.com/chemelli74/aioamazondevices/commit/7f25041007480fc5af66b3e25fd3b31a45da36bb))


## v17.2.4 (2026-11-02)

### Bug fixes

- Handle comms endpoint failures ([`3caf59d`](https://github.com/chemelli74/aioamazondevices/commit/3caf59da587639d553b0f9e7fc4ab16d01a98fbb))


### Build system

- Drop support for python 3.12 ([`1453709`](https://github.com/chemelli74/aioamazondevices/commit/1453709ed5ff7db1445a38dec5d49f8f00756a85))


### Refactoring

- Build avs directive urls with yarl ([`8eaeb82`](https://github.com/chemelli74/aioamazondevices/commit/8eaeb82e24576fdfaafef2084e4a2303907127b5))


## v17.2.3 (2026-10-26)

### Bug fixes

- Update sensor keys ([`efa88fa`](https://github.com/chemelli74/aioamazondevices/commit/efa88fa624b3d7bd8da652add41d6690e7eb3066))


### Refactoring

- Rename generic fields ([`f7d32ce`](https://github.com/chemelli74/aioamazondevices/commit/f7d32ce9c2dda01a95739c53c06cb7502c687628))


## v17.2.2 (2026-10-26)

### Bug fixes

- Prefer voice devices as default device ([`aa3444b`](https://github.com/chemelli74/aioamazondevices/commit/aa3444b268c3d128d57b61fce76f010763e75855))


## v17.2.1 (2026-10-26)

### Bug fixes

- Floor speaker group volume average to match alexa mobile app ([`f07abc5`](https://github.com/chemelli74/aioamazondevices/commit/f07abc5477b9e2c06d2061cb94a7bcdcd44993cb))


### Build system

- Target python 3.12 in pyupgrade ([`f91cd6c`](https://github.com/chemelli74/aioamazondevices/commit/f91cd6c5e26c79c5615bbe417f7c017e78e90c87))


## v17.2.0 (2026-10-25)

### Features

- Add support for echo glow ([`f1b0631`](https://github.com/chemelli74/aioamazondevices/commit/f1b06318233193e2af1790bdc954089a9abe939d))


## v17.1.1 (2026-10-25)

### Bug fixes

- Error on endpoint update failure ([`10b3bb6`](https://github.com/chemelli74/aioamazondevices/commit/10b3bb6c2e6b4d2b97d38eb85f09d519168130e7))


## v17.1.0 (2026-10-25)

### Features

- Add aqm led control ([`59ffc5c`](https://github.com/chemelli74/aioamazondevices/commit/59ffc5cef67649a37d9d3cdd86f75987fdfec1a3))


## v17.0.0 (2026-10-25)

### Features

- Allow push updates for sensors ([`0bb3652`](https://github.com/chemelli74/aioamazondevices/commit/0bb36523b5b79e7e03e83b12e1a9d5a1537db104))


## v16.12.0 (2026-10-25)

### Features

- Device control through graphql ([`3207626`](https://github.com/chemelli74/aioamazondevices/commit/32076262799cbe5f6bbb77547bc25df18e76fd38))


## v16.11.4 (2026-10-25)

### Bug fixes

- Update python dependencies ([`bf9b201`](https://github.com/chemelli74/aioamazondevices/commit/bf9b20160d72a6ff5c5e1a5e4206943bc388ce15))


### Build system

- Bump certifi from 2026.10.18 to 2026.10.19 in the uv group across 1 directory ([`feba5ed`](https://github.com/chemelli74/aioamazondevices/commit/feba5ed713f3d5dacd3321ef9790a252e2d8e759))


## v16.11.3 (2026-10-24)

### Bug fixes

- Use global comms endpoint ([`92f6fd3`](https://github.com/chemelli74/aioamazondevices/commit/92f6fd3fff0d61702a81707d47733130cf1aeb7e))


### Documentation

- Contrib-readme-action has updated readme ([`429bb0b`](https://github.com/chemelli74/aioamazondevices/commit/429bb0bf4bb4a02cfaf473fe5f835ba343245ea8))


## v16.11.2 (2026-10-24)

### Documentation

- Contrib-readme-action has updated readme ([`071569c`](https://github.com/chemelli74/aioamazondevices/commit/071569c366865f04082e9e1f066b0a4201fc7a35))


### Bug fixes

- Use alexa app user-agent for communications preferences ([`00ee4c6`](https://github.com/chemelli74/aioamazondevices/commit/00ee4c675daac7b74b692e64eda926d1192f0495))


## v16.11.1 (2026-10-24)

### Bug fixes

- Relax anyio and orjson minimum versions ([`1325168`](https://github.com/chemelli74/aioamazondevices/commit/13251681662d509b657b2ee5ea2fd92a27f070bf))


## v16.11.0 (2026-10-23)

### Features

- Store primary display category ([`0ff7e0b`](https://github.com/chemelli74/aioamazondevices/commit/0ff7e0b856261486742685a4195e66cdb09ed2ab))


## v16.10.0 (2026-10-23)

### Features

- Add templates for additional features ([`80437eb`](https://github.com/chemelli74/aioamazondevices/commit/80437eb3549e4b64134ce8c4bba2317b9609fae7))


### Testing

- Standardise tests ([`a0f6134`](https://github.com/chemelli74/aioamazondevices/commit/a0f61349f553d71039cad306e766632249581645))


## v16.9.4 (2026-10-22)

### Bug fixes

- Resync dnd and media state after http2 reconnect ([`148f4c7`](https://github.com/chemelli74/aioamazondevices/commit/148f4c763d5264fd01ef0c8e8e3b26a756ca8cc4))


### Refactoring

- Derive online status separately from sensor update ([`61feef9`](https://github.com/chemelli74/aioamazondevices/commit/61feef926bd684b15cdc7dcf5c7c2270253613de))
- Move notification and communication settings ([`5ca0beb`](https://github.com/chemelli74/aioamazondevices/commit/5ca0beb455c8d4cee6d6eec75320361a0cca9ba4))


## v16.9.3 (2026-10-22)

### Bug fixes

- Raise when endpoint features cannot be retrieved ([`011585a`](https://github.com/chemelli74/aioamazondevices/commit/011585afa9b741097be54e55f9640aacb1b356f3))


### Refactoring

- Rename sensor spec to feature property definition ([`e59b06c`](https://github.com/chemelli74/aioamazondevices/commit/e59b06c773ee61c7750f526c8b8c2b49fa84c594))


## v16.9.2 (2026-10-22)

### Bug fixes

- Improve wording on login errors ([`2ee7172`](https://github.com/chemelli74/aioamazondevices/commit/2ee7172192d16caffc8356e37e68fcf7bb710930))


## v16.9.1 (2026-10-22)

### Bug fixes

- Update login for new process ([`5411dee`](https://github.com/chemelli74/aioamazondevices/commit/5411dee920b058d9cebdf6bac1e9684d6a7fbc80))


### Build system

- Stop bumping the python minor/major version ([`10530ca`](https://github.com/chemelli74/aioamazondevices/commit/10530cad6b7fa10654cc912fe210bac9e0fa2ac7))


## v16.9.0 (2026-10-19)

### Features

- Split supported features ([`002d51b`](https://github.com/chemelli74/aioamazondevices/commit/002d51b2cbae37b47da2492d5ecd37d763a2ec83))


### Build system

- Always use the repository .venv for uv ([`d114493`](https://github.com/chemelli74/aioamazondevices/commit/d114493e6b6689a76c543913199c0a59d34aa604))


## v16.8.1 (2026-10-15)

### Bug fixes

- Validate country of residence is set ([`da622bd`](https://github.com/chemelli74/aioamazondevices/commit/da622bd5dabdc894340f19e40ef97b4d8e83c5ad))


### Build system

- Don't sync into an inherited uv_project_environment ([`3d0d71d`](https://github.com/chemelli74/aioamazondevices/commit/3d0d71d30aece33b12eec7e1fb9f72f5d311c706))


## v16.8.0 (2026-10-14)

### Features

- Allow name overide on sensors ([`f78ebeb`](https://github.com/chemelli74/aioamazondevices/commit/f78ebeb689bceb1e38e87c4405a626590f325a18))


## v16.7.0 (2026-10-14)

### Documentation

- Contrib-readme-action has updated readme ([`e0ffac0`](https://github.com/chemelli74/aioamazondevices/commit/e0ffac026be3c413ab55ec377789de510b5f83b1))


### Features

- Support optional display text for announcements ([`2116186`](https://github.com/chemelli74/aioamazondevices/commit/211618634f936fa2610c1d805580a0023f44d6cd))


## v16.6.0 (2026-10-13)

### Features

- Store device feature metadata ([`a8fd5da`](https://github.com/chemelli74/aioamazondevices/commit/a8fd5da6c141101c7eb49276423864e64d1dc9df))


### Refactoring

- Validation of endpoint response ([`b813a7a`](https://github.com/chemelli74/aioamazondevices/commit/b813a7a915b26f207976fbe0216a3a8c1b56df7d))
- Tidy up graphql error logging ([`e94004d`](https://github.com/chemelli74/aioamazondevices/commit/e94004d6fe486d30bc84067bc85782990f8e5b9c))


## v16.5.0 (2026-10-11)

### Features

- Make sensor parsing generic ([`5add2d9`](https://github.com/chemelli74/aioamazondevices/commit/5add2d9ad31c8350ea2fbb8e9fca10bc848e7dca))


## v16.4.0 (2026-10-11)

### Features

- Add smart home push events ([`c7edba8`](https://github.com/chemelli74/aioamazondevices/commit/c7edba88f8d6ededaea273c28cbb8c1fb3798157))


### Build system

- Bump node feature to 2.1.1 ([`efa6a97`](https://github.com/chemelli74/aioamazondevices/commit/efa6a97113e6fbc93dc1d2ef4c722c0af358d698))
- Bump multidict from 6.7.1 to 6.9.1 in the uv group across 1 directory ([`b0581f2`](https://github.com/chemelli74/aioamazondevices/commit/b0581f2d6ae5de882825a4fe0e6ee65f073a866a))


## v16.3.4 (2026-10-11)

### Bug fixes

- Update dependency aiohttp to v3.14.5 ([`311729a`](https://github.com/chemelli74/aioamazondevices/commit/311729acb5039a77b236ec4568b5052812883f8e))


### Build system

- Add gh cli to devcontainer ([`c4591a5`](https://github.com/chemelli74/aioamazondevices/commit/c4591a507be2feea051a385219f15772f2bed055))
- Avoid bumping package.json when building environment ([`96e4570`](https://github.com/chemelli74/aioamazondevices/commit/96e4570a1c8e7a25fbff08e974d95c702227ddc6))


## v16.3.3 (2026-10-07)

### Bug fixes

- Update python dependencies ([`6c18d5e`](https://github.com/chemelli74/aioamazondevices/commit/6c18d5e4aeaf3838859d777ed8c2f0126084b62c))


### Build system

- Bump lower bounds, lockfile and mypy hook pins ([`ff95183`](https://github.com/chemelli74/aioamazondevices/commit/ff9518359f87959164e21594af105b7743992916))


## v16.3.2 (2026-10-07)

### Bug fixes

- Cookie handling in aiohttp ([`f3318d1`](https://github.com/chemelli74/aioamazondevices/commit/f3318d15faee9a652427c4afe8b55e41a62babac))


## v16.3.1 (2026-09-30)

### Bug fixes

- Improve online/offline state ([`6edb263`](https://github.com/chemelli74/aioamazondevices/commit/6edb263b080785754859f2a3a3e8d07b66b46b19))


### Build system

- Format version_variables on one line ([`d0fef23`](https://github.com/chemelli74/aioamazondevices/commit/d0fef239491453676c336c52d644af9fa88fa3eb))
- Pin mypy hook deps for local and ci alignment ([`b25a54d`](https://github.com/chemelli74/aioamazondevices/commit/b25a54df72409b125ef28a9db5fa94b26f0a577a))
- Remove unused ruff ignores ([`5a9fc6e`](https://github.com/chemelli74/aioamazondevices/commit/5a9fc6ed6cc8093bddfc2e84363d53f2c57feebe))
- Remove stale codespell skip list ([`534b396`](https://github.com/chemelli74/aioamazondevices/commit/534b396f7e5888d0d26159c144f74e8f1d6a3bcb))
- Measure coverage on all modules ([`c9e2a3c`](https://github.com/chemelli74/aioamazondevices/commit/c9e2a3c89ff6dd2432f91293f0f7808359d67b2b))
- Fix ruff known-first-party package name ([`cb3a61a`](https://github.com/chemelli74/aioamazondevices/commit/cb3a61a425261ef23bbd1d9bac719ed49d4e385d))
- Replace unmaintained labels tool ([`8b2105b`](https://github.com/chemelli74/aioamazondevices/commit/8b2105ba8bb61484d3ea01bcbb94077264026786))


### Refactoring

- Drop dead httpx code ([`0095712`](https://github.com/chemelli74/aioamazondevices/commit/0095712ad4a46635e74460589b343e914bac0e66))
- Drive devices from graphql ([`5bc9028`](https://github.com/chemelli74/aioamazondevices/commit/5bc90285f2ac6fc3568fc029cb62f0bd8ea18be5))


## v16.3.0 (2026-09-15)

### Features

- Expose sensor timestamps ([`c7a8cac`](https://github.com/chemelli74/aioamazondevices/commit/c7a8cac4e855b2de74b35f3be37dcc0728251bb9))


## v16.2.0 (2026-09-15)

### Documentation

- Contrib-readme-action has updated readme ([`26f8152`](https://github.com/chemelli74/aioamazondevices/commit/26f8152dbf7964dd54330cb097d16a82f64f1d84))


### Features

- Expose recognised speaker from personsinfo ([`ab2373e`](https://github.com/chemelli74/aioamazondevices/commit/ab2373e9cd81023deb53783555ef65f0e48971c9))


## v16.1.0 (2026-09-14)

### Features

- Store account customer id ([`702937e`](https://github.com/chemelli74/aioamazondevices/commit/702937ee024a51ad2ac7b3b08243e80f686fc8ed))


## v16.0.0 (2026-09-14)

### Refactoring

- Move dnd to push events ([`894abcb`](https://github.com/chemelli74/aioamazondevices/commit/894abcb6240dc29c001ba8b214d5a206e61b7b3f))
- Extract device creation into a helper ([`fbf869a`](https://github.com/chemelli74/aioamazondevices/commit/fbf869accc10f3be9dd7fbc53c75c7bc93f6b422))
- Allow multiple properties in graphql sensors ([`901b019`](https://github.com/chemelli74/aioamazondevices/commit/901b01974f40af0dca0480211d4a81b67c0f207b))


## v15.2.0 (2026-09-13)

### Features

- Add voice_control_supported property ([`544c301`](https://github.com/chemelli74/aioamazondevices/commit/544c3010d1bf0b09419a8072b2ea80bfb89a07e0))


## v15.1.3 (2026-09-09)

### Documentation

- Contrib-readme-action has updated readme ([`daac9d6`](https://github.com/chemelli74/aioamazondevices/commit/daac9d690cc44c5addef542e783706642378cf90))


### Bug fixes

- Skip vocal history fetch when nothing subscribes ([`e49d810`](https://github.com/chemelli74/aioamazondevices/commit/e49d81070c06ab11ac4ab49f208827e2ae5e50f5))


## v15.1.2 (2026-09-09)

### Bug fixes

- Don't raise noonlinedeviceserror on aqm-only accounts ([`9a48f47`](https://github.com/chemelli74/aioamazondevices/commit/9a48f47d2d304e725d3823117db1bbafd9207c70))


## v15.1.1 (2026-09-09)

### Bug fixes

- Update cluster volume on member volume update ([`f3ee8df`](https://github.com/chemelli74/aioamazondevices/commit/f3ee8dfe14e933b3eb156b0c7bec156901f3d188))


## v15.1.0 (2026-08-24)

### Features

- Persist default device ([`948a566`](https://github.com/chemelli74/aioamazondevices/commit/948a566fa2e8951dab95faba389905671eedd188))


## v15.0.0 (2026-08-24)

### Bug fixes

- Make script executable ([`e3bc7da`](https://github.com/chemelli74/aioamazondevices/commit/e3bc7da1634ef9f4e4aaa4f1a8fe8566d020b58b))


### Refactoring

- Replace save_to_file with save_data ([`cd4acc0`](https://github.com/chemelli74/aioamazondevices/commit/cd4acc07158178bf2e4acedc7cec9a5907b761e5))


### Build system

- Bump h2 from 4.4.0 to 4.4.1 in the uv group across 1 directory ([`8b85861`](https://github.com/chemelli74/aioamazondevices/commit/8b85861f1c950b28b3c55c6122b45c9781921872))
- Fix python classifiers ([`33872b6`](https://github.com/chemelli74/aioamazondevices/commit/33872b60b22a918f01b15b1fe9bdfe6bf470a109))
- Improve update system ([`a227737`](https://github.com/chemelli74/aioamazondevices/commit/a227737d2e1c4ddad2e4c76c14df2a52cd734e77))
- Fix ruff configuration ([`a862121`](https://github.com/chemelli74/aioamazondevices/commit/a86212178e7a78291b2eebfc69854ec829d75564))
- Force lf ([`3625cf9`](https://github.com/chemelli74/aioamazondevices/commit/3625cf96aaa6d5a25f148902e3f0f44c85a17e22))
- Bump pypa/gh-action-pypi-publish from 1.14.1 to 1.14.2 ([`e6d6779`](https://github.com/chemelli74/aioamazondevices/commit/e6d6779baa36795536b008b986aa00603e1fe6cf))


## v14.2.2 (2026-07-29)

### Bug fixes

- Allow more retries for customer account id lookup ([`13ed3d3`](https://github.com/chemelli74/aioamazondevices/commit/13ed3d338bac3a90e35e443445b5659ae3664375))


## v14.2.1 (2026-07-24)

### Bug fixes

- Ensure http2 retry sleep checks if stop_event was set during sleep ([`bc9cd7c`](https://github.com/chemelli74/aioamazondevices/commit/bc9cd7caf6de6f5209ff02110c74eb3ed842663c))


### Build system

- Bump actions/setup-python from 6.3.0 to 7.0.0 ([`e734a55`](https://github.com/chemelli74/aioamazondevices/commit/e734a556ac1fd0b386e03a389fdd4542b8177cd7))
- Bump astral-sh/setup-uv from 8.3.2 to 9.0.0 ([`b0e65ad`](https://github.com/chemelli74/aioamazondevices/commit/b0e65add2266685002792f45d6ecbd2a4b89ee99))


## v14.2.0 (2026-07-04)

### Features

- Add device restart method ([`1fb145d`](https://github.com/chemelli74/aioamazondevices/commit/1fb145dd9bd72f1881c8c5cba3d0ec4bf2d6a78f))


## v14.1.9 (2026-07-03)

### Bug fixes

- Skip media state updates when no supported devices exist ([`2512707`](https://github.com/chemelli74/aioamazondevices/commit/25127071ef2f243b78a10f3ec5c82b56699af813))


## v14.1.8 (2026-06-26)

### Bug fixes

- Reduce number of retries ([`d2bcb18`](https://github.com/chemelli74/aioamazondevices/commit/d2bcb18440c4b04a3069940ce4336b2de8499657))


## v14.1.7 (2026-06-26)

### Bug fixes

- Skip comms calls for devices that cannot be controlled ([`7f624fb`](https://github.com/chemelli74/aioamazondevices/commit/7f624fb703c207e282eabd082a6cfc9a47e8195d))


## v14.1.6 (2026-06-25)

### Bug fixes

- Bypass comms unavailable error ([`a49d8b2`](https://github.com/chemelli74/aioamazondevices/commit/a49d8b28c22343ed672357bfa98271c668f60c10))


### Refactoring

- Improve http2 logging ([`0ce2a71`](https://github.com/chemelli74/aioamazondevices/commit/0ce2a718ce514642f07dd1adc2e8eaf450862552))


## v14.1.5 (2026-06-25)

### Bug fixes

- Add cookies for global sites ([`87ba630`](https://github.com/chemelli74/aioamazondevices/commit/87ba630fed38aa09f0f65156dbc2c7ef0d8e9979))


## v14.1.4 (2026-06-25)

### Bug fixes

- Only return 'allowed' comms preferences ([`1d976b9`](https://github.com/chemelli74/aioamazondevices/commit/1d976b9e6f7cd6515b4a8b66ecc6ae951c7cf13c))


### Refactoring

- Cleanup url's leftovers ([`2d2b975`](https://github.com/chemelli74/aioamazondevices/commit/2d2b97569040b62d33ba8236ca57bd54e46d5ad9))
- Logging ([`44c4521`](https://github.com/chemelli74/aioamazondevices/commit/44c452154938f4f07abd6d6c1e72fc045158d1f3))
- Move raw media command ([`a424c07`](https://github.com/chemelli74/aioamazondevices/commit/a424c075204c5e9e355c783119b7387f6e91a2fc))


## v14.1.3 (2026-06-17)

### Bug fixes

- Communication preferences ([`4f468b2`](https://github.com/chemelli74/aioamazondevices/commit/4f468b2d02442d0228413d8db8eb5d191652f0f2))


## v14.1.2 (2026-06-17)

### Bug fixes

- Propagate ping errors ([`eb83144`](https://github.com/chemelli74/aioamazondevices/commit/eb83144f66b8e74dd9920f53e2dd61a29876e031))


## v14.1.1 (2026-06-17)

### Bug fixes

- Convert str to url for communication module ([`e67a318`](https://github.com/chemelli74/aioamazondevices/commit/e67a31816278ca53cb4cab653ca275615516e58c))


### Testing

- Fix library_test shutdown ([`cbbc9ee`](https://github.com/chemelli74/aioamazondevices/commit/cbbc9ee51febafc52723d37408ad3842acf32c15))


## v14.1.0 (2026-06-17)

### Features

- Comms and announcement enablement ([`35b0e13`](https://github.com/chemelli74/aioamazondevices/commit/35b0e1324284b44e79c2ab1c218114f69133542b))


### Refactoring

- Cleanup http2 restart and exception handling ([`7cf8d3c`](https://github.com/chemelli74/aioamazondevices/commit/7cf8d3cdff05b50541f52ac3a9bb3d2d19f8187c))
- Split http2 restart and run task logic ([`6a6364f`](https://github.com/chemelli74/aioamazondevices/commit/6a6364f8d71775b3291cc1e315d79fb203b326ff))


## v14.0.5 (2026-06-16)

### Bug fixes

- Avoid errors when parsing todo item changes ([`858e896`](https://github.com/chemelli74/aioamazondevices/commit/858e8969cb3243c3a7d5f7cb617df85407ed6e9b))


### Refactoring

- Use yarl url builder ([`5f3178e`](https://github.com/chemelli74/aioamazondevices/commit/5f3178ea57bf6f9783ce055e863f4a7ebc0808ad))
- Remove async where not needed ([`f082f81`](https://github.com/chemelli74/aioamazondevices/commit/f082f81f10de9960934df48dfbb4c04d5d7bfec9))
- Tidy up http2 event handler ([`9a39a21`](https://github.com/chemelli74/aioamazondevices/commit/9a39a2162e2248a69a3fb6a10a40800c3aba2075))
- Change none returns to exceptions ([`65af18c`](https://github.com/chemelli74/aioamazondevices/commit/65af18ca1ee30c9e3efa02e4e60ac0cb8febed37))
- Docstrings ([`440c037`](https://github.com/chemelli74/aioamazondevices/commit/440c037d048c88d1692a91c095c65eb4dc45b665))


## v14.0.4 (2026-06-12)

### Bug fixes

- Move device capabilities registration during login ([`eb7d8d9`](https://github.com/chemelli74/aioamazondevices/commit/eb7d8d976f521a77c860d1b609b8460b4c4e3fee))


## v14.0.3 (2026-06-10)

### Bug fixes

- Use the correct avs site ([`7f498f4`](https://github.com/chemelli74/aioamazondevices/commit/7f498f43b6c9fe02416a0e9d0375554a5b6ec3d8))


## v14.0.2 (2026-06-10)

### Bug fixes

- Handle csrf token expiry ([`26bc18d`](https://github.com/chemelli74/aioamazondevices/commit/26bc18d279c7e8775fa38b4d5c7474541645dc6c))


## v14.0.1 (2026-06-10)

### Bug fixes

- Reduce calls to vocal history ([`8e34fba`](https://github.com/chemelli74/aioamazondevices/commit/8e34fba9f0d9b420cd80d9275388fb389ae5c54c))


## v14.0.0 (2026-06-02)

### Bug fixes

- Handle recordtype history records ([`fac1d01`](https://github.com/chemelli74/aioamazondevices/commit/fac1d011af169f065a1a46e8382847f7a2bd8a2d))


## v13.8.2 (2026-06-01)

### Bug fixes

- Capture more request errors ([`15900ef`](https://github.com/chemelli74/aioamazondevices/commit/15900ef8ca6ef49b46b99cc49b22c5f6a9c75b08))


## v13.8.1 (2026-05-27)

### Bug fixes

- Improve filter for history records ([`cdfed8a`](https://github.com/chemelli74/aioamazondevices/commit/cdfed8a15653058417ac4e98312e777ce86c4176))


## v13.8.0 (2026-05-26)

### Documentation

- Contrib-readme-action has updated readme ([`faefee8`](https://github.com/chemelli74/aioamazondevices/commit/faefee821a2842ce9d646fc4cd3bf409bc0d7ff2))


### Features

- Implement todo lists ([`619971f`](https://github.com/chemelli74/aioamazondevices/commit/619971f3945ab21f9af40b1f85fb0a4d8b2dfa31))


## v13.7.2 (2026-05-21)

### Bug fixes

- Consider starting date when applying recurrence rules ([`f22e643`](https://github.com/chemelli74/aioamazondevices/commit/f22e643e2b9c610be540b2236ec018881325bf44))


## v13.7.1 (2026-05-21)

### Bug fixes

- Routine asking for a device ([`b745460`](https://github.com/chemelli74/aioamazondevices/commit/b74546084a05468e3f3f39d0ba5cbbfdfb40daa7))


## v13.7.0 (2026-05-16)

### Features

- Add default_device setter ([`cbdf8d7`](https://github.com/chemelli74/aioamazondevices/commit/cbdf8d71d5b77d5ec2d5cb1ce1f64ecc8ae13b89))


## v13.6.0 (2026-05-16)

### Features

- Voice history ([`2e5c468`](https://github.com/chemelli74/aioamazondevices/commit/2e5c4682ca713f42bfbc5fbef0956dc950075bbe))


### Refactoring

- Move http2 restart into library ([`b306fd4`](https://github.com/chemelli74/aioamazondevices/commit/b306fd4cf4c355e8a6c15a6c6e3bcc6e1dfe1d4b))


## v13.5.1 (2026-05-14)

### Bug fixes

- Enhance logging ([`a66d30a`](https://github.com/chemelli74/aioamazondevices/commit/a66d30a1e3424bf15f8115f35199a1693d139ea5))


## v13.5.0 (2026-05-07)

### Features

- Add server-sent-events via http2 ([`7345dad`](https://github.com/chemelli74/aioamazondevices/commit/7345dad57320d3512aff9c811316204973d27e1b))


### Build system

- Fix uv upgrade ([`a64b7f9`](https://github.com/chemelli74/aioamazondevices/commit/a64b7f920d5ac84c5fd3cfb1c2cf553eefb926f1))
- Auto-update uv.lock ([`1be7b3b`](https://github.com/chemelli74/aioamazondevices/commit/1be7b3befc85f30cacf77196f90d053169dd8f67))


### Refactoring

- Store media state in handler ([`856aa9c`](https://github.com/chemelli74/aioamazondevices/commit/856aa9c03d9abd02b68d628c22aabd8b9a01e68a))


## v13.4.3 (2026-04-19)

### Bug fixes

- No routine configured ([`192dbd0`](https://github.com/chemelli74/aioamazondevices/commit/192dbd09c1cef7c0c4de13fce9b005f00e338835))


## v13.4.2 (2026-04-14)

### Bug fixes

- Batch sequence operations ([`8daa1c7`](https://github.com/chemelli74/aioamazondevices/commit/8daa1c745913756e5b4ee7d96182c2b80f574ede))


## v13.4.1 (2026-04-13)

### Bug fixes

- Improve routine management ([`291b4ca`](https://github.com/chemelli74/aioamazondevices/commit/291b4ca171d925db36b5a58ee977dc0b358e397d))


## v13.4.0 (2026-04-11)

### Features

- Get supported music providers ([`e4565ed`](https://github.com/chemelli74/aioamazondevices/commit/e4565ed75a305ef8efc12cbd5d1e31719da3d1ee))


### Refactoring

- Internal method to clarify refresh job ([`f77d4da`](https://github.com/chemelli74/aioamazondevices/commit/f77d4da4f32c750a580411c31cb92b61dfd00f7e))
- Device and sensor implementation ([`93434e5`](https://github.com/chemelli74/aioamazondevices/commit/93434e5e8187b1613fe48fd752984e1ab8125f4c))


### Build system

- Allow uv updated in pyproject.toml ([`b7ea4cb`](https://github.com/chemelli74/aioamazondevices/commit/b7ea4cbb7d122ea8c39c7227ef66819f5e131672))
- Improve environment ([`221a16e`](https://github.com/chemelli74/aioamazondevices/commit/221a16e8e6c512bf788162ae13279b99d50c64fb))
- Improved scripts ([`745f60e`](https://github.com/chemelli74/aioamazondevices/commit/745f60ea7e0c2099b3d2cc96ee960920864ff7e7))
- Switch from pre-commit to prek ([`1b9cd13`](https://github.com/chemelli74/aioamazondevices/commit/1b9cd13e876d2348e934c55122e10e2d7d67160e))
- Switch from poetry to uv ([`0aa2050`](https://github.com/chemelli74/aioamazondevices/commit/0aa20504881ea2acde45dce48cde2516bf564e18))


### Documentation

- Fix python badge ([`08621e6`](https://github.com/chemelli74/aioamazondevices/commit/08621e6b43de6678779e5de7b791584f75a5b9b4))


## v13.3.2 (2026-04-01)

### Bug fixes

- Hardcode data for fire tv cube (3rd generation) ([`dc75675`](https://github.com/chemelli74/aioamazondevices/commit/dc75675d90f3eefc15563eb1f44d8129a9197e33))


### Refactoring

- Sort devices by type ([`9a7754c`](https://github.com/chemelli74/aioamazondevices/commit/9a7754c845c00f8b47a2ac2f845511427cc77cfe))
- Move graphql error parser to utils ([`d075e75`](https://github.com/chemelli74/aioamazondevices/commit/d075e75b07c38542ede6ad5f15e7daaca891bfc6))


### Build system

- Bump pygments from 2.19.2 to 2.20.0 ([`11ce004`](https://github.com/chemelli74/aioamazondevices/commit/11ce0047739e6a7f5d5f5dc0f57220d29ea2306b))
- Bump aiohttp from 3.13.3 to 3.13.4 ([`327a56f`](https://github.com/chemelli74/aioamazondevices/commit/327a56f49e4ff05fe6870bf03e5a89a670a38348))
- Bump anyio from 4.12.1 to 4.13.0 ([`5ef9eb8`](https://github.com/chemelli74/aioamazondevices/commit/5ef9eb842f229a288e8391b4b653dc152b1542d2))
- Bump codecov/codecov-action from 5 to 6 ([`56c8453`](https://github.com/chemelli74/aioamazondevices/commit/56c8453c1c7eeba30f6a5280f339d829349f64ee))


## v13.3.1 (2026-03-25)

### Bug fixes

- Old devices have no 'alexaenabledmetadata' ([`97309ee`](https://github.com/chemelli74/aioamazondevices/commit/97309eef3309048001d15e5298aff7759df6dbf4))


## v13.3.0 (2026-03-24)

### Features

- Add routines support ([`d07a0f2`](https://github.com/chemelli74/aioamazondevices/commit/d07a0f2a10410d4745e24cb0cf13379353f348fe))


### Testing

- Refactor library_test params for selective testing ([`4564bfc`](https://github.com/chemelli74/aioamazondevices/commit/4564bfc65e3fcce5e79ee1ed2e89e73e18958e5b))


### Refactoring

- Fix pylance errors ([`c5b8745`](https://github.com/chemelli74/aioamazondevices/commit/c5b8745d469da09afd0d960229d703c96359fe3c))
- Make send_message more readable ([`84d26c6`](https://github.com/chemelli74/aioamazondevices/commit/84d26c603137fbe6eb56ec87b67c872cd85dc575))


### Build system

- Bump types-python-dateutil from 2.9.0.20260305 to 2.9.0.20260323 ([`a79c3ae`](https://github.com/chemelli74/aioamazondevices/commit/a79c3aee46cec6b8296d07730fed417fb85a2e69))
- Bump pytest-cov from 7.0.0 to 7.1.0 ([`c4ee2fa`](https://github.com/chemelli74/aioamazondevices/commit/c4ee2fa13ff80c7180e366929523e612b7ef6b75))


## v13.2.0 (2026-03-19)

### Features

- Sync media state ([`5bf6d7e`](https://github.com/chemelli74/aioamazondevices/commit/5bf6d7e1175bd1e7597a442145ee599f38276312))


### Refactoring

- Revert pr#725 ([`107bf8f`](https://github.com/chemelli74/aioamazondevices/commit/107bf8f81ebc2f42e3b1660d2e690b30bf641bd5))
- Cleanup imports ([`b544e28`](https://github.com/chemelli74/aioamazondevices/commit/b544e28efe2c0a6e6c8798e3921c134843afb1e6))


## v13.1.0 (2026-03-14)

### Features

- Media player controls ([`9182ed8`](https://github.com/chemelli74/aioamazondevices/commit/9182ed853cf23c50debb3511bbb8e1f138a82ebf))


## v13.0.1 (2026-03-14)

### Bug fixes

- Improve software version parsing strategy ([`3438af3`](https://github.com/chemelli74/aioamazondevices/commit/3438af39615ce8bf78ff5b6dd9d150c129815409))


### Refactoring

- Cleanup unused device details ([`d8cbf32`](https://github.com/chemelli74/aioamazondevices/commit/d8cbf32aa58622c95172c3f7c92fb4036b9beed1))
- Clarify const name ([`9661e1d`](https://github.com/chemelli74/aioamazondevices/commit/9661e1d183edb88227107bc0b01671af13d343c9))


### Build system

- Improve and cleanup ([`3590ede`](https://github.com/chemelli74/aioamazondevices/commit/3590ede6cb2a4a4eca209b13ee7e21f2da6eeb5f))
- Bump types-python-dateutil from 2.9.0.20260302 to 2.9.0.20260305 ([`67762c1`](https://github.com/chemelli74/aioamazondevices/commit/67762c19c28d1f41936afcff37df74b83b612f39))
- Poetry & dependencies ([`2cf2216`](https://github.com/chemelli74/aioamazondevices/commit/2cf22162c93f41d40104cfea867e7172552226b0))


## v13.0.0 (2026-03-03)

### Bug fixes

- Move speaker group device type to const ([`2616110`](https://github.com/chemelli74/aioamazondevices/commit/261611044ea6d408a01bfa1ccaff99edbcc293e7))


### Testing

- Optime library_test output ([`6bd6d45`](https://github.com/chemelli74/aioamazondevices/commit/6bd6d45181b35ce97c3f610d7cd18d9709368113))


## v12.0.3 (2026-03-02)

### Bug fixes

- Login for fe countries and exception for japan ([`fffa8ec`](https://github.com/chemelli74/aioamazondevices/commit/fffa8ec8ba31bcff0144542881cf7b0d287ba9d3))


### Refactoring

- Get device models from api ([`52301d3`](https://github.com/chemelli74/aioamazondevices/commit/52301d31d907191167aa102e58ffe7910fc66a0c))


### Documentation

- Contrib-readme-action has updated readme ([`fbd10d5`](https://github.com/chemelli74/aioamazondevices/commit/fbd10d5a52ddcf34147476106ff818cf15a68446))


### Build system

- Bump types-python-dateutil from 2.9.0.20260124 to 2.9.0.20260302 ([`e8e9226`](https://github.com/chemelli74/aioamazondevices/commit/e8e92265a38cff199c1b86e4b442ee57825160cf))


## v12.0.2 (2026-03-01)

### Bug fixes

- Add daily recurring pattern ([`d5e3b2b`](https://github.com/chemelli74/aioamazondevices/commit/d5e3b2b317bc09f632de9c41fe6ec1324d1f2681))


### Testing

- Fix asyncio in library_test.py ([`01618cd`](https://github.com/chemelli74/aioamazondevices/commit/01618cd39dc9f9742b3ade3b1e22aaf2a6bebe8a))


### Refactoring

- Make login variables clearer ([`c0db5f4`](https://github.com/chemelli74/aioamazondevices/commit/c0db5f4d17c920b11a07cfc2c848a6df3a41f63e))


## v12.0.1 (2026-02-11)

### Bug fixes

- Store dnd domain to reflect current value ([`5eda679`](https://github.com/chemelli74/aioamazondevices/commit/5eda6793ae707885746247eed02ec4138f9eb4f9))


## v12.0.0 (2026-02-10)

### Refactoring

- Revert info_skill dict changes ([`d7dacb8`](https://github.com/chemelli74/aioamazondevices/commit/d7dacb887c02e07759df8d7c61cc9aa592c2cd46))


### Build system

- Bump orjson from 3.11.6 to 3.11.7 ([`4478000`](https://github.com/chemelli74/aioamazondevices/commit/44780005fa038c36ac7a43dbbca497c4860319d0))


## v11.1.3 (2026-02-06)

### Bug fixes

- Ignore non amazon aqm devices ([`45e28dc`](https://github.com/chemelli74/aioamazondevices/commit/45e28dc7de20b12b854bfb8d6c89e120198eeaef))


## v11.1.2 (2026-02-02)

### Bug fixes

- Expand group sequence call to separate calls per cluster member ([`0d4bb9c`](https://github.com/chemelli74/aioamazondevices/commit/0d4bb9ce3fc89671de02194892ec1ef95c4d89c3))


### Refactoring

- Make info skills a dict to allow for translation ([`f15eaa0`](https://github.com/chemelli74/aioamazondevices/commit/f15eaa0d993383c63429918fc9065423a214454c))


### Build system

- Bump orjson from 3.11.5 to 3.11.6 ([`3d51077`](https://github.com/chemelli74/aioamazondevices/commit/3d51077f43e8c26c86b5439d576f1d09383e3f4f))
- Bump types-python-dateutil from 2.9.0.20251115 to 2.9.0.20260124 ([`5b191d7`](https://github.com/chemelli74/aioamazondevices/commit/5b191d7e3d7ec9bc34eafe459969a58f211749f2))


### Testing

- Add date to saved debug files ([`ce26c1a`](https://github.com/chemelli74/aioamazondevices/commit/ce26c1a254c4e26cac0a30c0824f0a9f2ca36ab9))


## v11.1.1 (2026-01-06)

### Bug fixes

- Base notification data on device capabilities ([`1824b72`](https://github.com/chemelli74/aioamazondevices/commit/1824b721a2d5f74786544ead7942748585e56086))


## v11.1.0 (2026-01-05)

### Features

- Add support for aqm devices ([`3e47826`](https://github.com/chemelli74/aioamazondevices/commit/3e478267b6b55d5cddb12cbeb584f3e33b123f00))


## v11.0.3 (2026-01-05)

### Bug fixes

- Add connectivity to graphql sensors ([`eda51b8`](https://github.com/chemelli74/aioamazondevices/commit/eda51b8fb91a22dbeafcef7625fea1fccee977b5))


### Build system

- Bump aiohttp from 3.13.2 to 3.13.3 ([`a064bd3`](https://github.com/chemelli74/aioamazondevices/commit/a064bd359953988e291998d55958b0afad715c90))


## v11.0.2 (2025-12-30)

### Bug fixes

- Log response content on error ([`887ae6d`](https://github.com/chemelli74/aioamazondevices/commit/887ae6d9026dba3d80af755dc485b0d9e626c620))


## v11.0.1 (2025-12-30)

### Bug fixes

- User agent ([`1015fdf`](https://github.com/chemelli74/aioamazondevices/commit/1015fdf3b48eae07c0b8ec2ef5c60ca06a63d89a))


### Refactoring

- Http refresh_data method ([`e4896bc`](https://github.com/chemelli74/aioamazondevices/commit/e4896bce6555a2a4e57069f42bace200daef8098))


## v11.0.0 (2025-12-19)

### Refactoring

- Introduce dnd.py ([`202de63`](https://github.com/chemelli74/aioamazondevices/commit/202de6355489c0ece731beaf61bd9f8ee5c7cfb7))


### Build system

- Bump python-semantic-release/python-semantic-release from 10.5.2 to 10.5.3 ([`b927b4d`](https://github.com/chemelli74/aioamazondevices/commit/b927b4de4c3534e31fdae80dc19f430be25a40c6))
- Bump pytest from 9.0.1 to 9.0.2 ([`4dabdb3`](https://github.com/chemelli74/aioamazondevices/commit/4dabdb31af2def7e19eefae353e174ce1c2d451f))
- Bump orjson from 3.11.4 to 3.11.5 ([`998f7ec`](https://github.com/chemelli74/aioamazondevices/commit/998f7ecde1ec8cafa319ce9622ad7cad9303dad7))


## v10.0.0 (2025-11-25)

### Refactoring

- Introduce sequence.py ([`1270cb0`](https://github.com/chemelli74/aioamazondevices/commit/1270cb0fde474e118b885ddba493a5edb15d81ad))
- Introduce notification.py ([`699676f`](https://github.com/chemelli74/aioamazondevices/commit/699676f9d78c67444db7ec83b05b09379f674f00))


## v9.0.3 (2025-11-24)

### Bug fixes

- Handle rate limit errors on notification endpoint ([`86bd19e`](https://github.com/chemelli74/aioamazondevices/commit/86bd19e99a0f5cbf663ded366588e367a11b6a0b))
- Retry if customer account not found ([`05a34e4`](https://github.com/chemelli74/aioamazondevices/commit/05a34e44916723f7331beab2572949c94e11fe28))


### Build system

- Bump actions/checkout from 5 to 6 ([`a3ed5c7`](https://github.com/chemelli74/aioamazondevices/commit/a3ed5c7d0510e3297aa10c9f50156fec467ee098))


## v9.0.2 (2025-11-20)

### Bug fixes

- Incorrect logic in notification checks ([`9df1c42`](https://github.com/chemelli74/aioamazondevices/commit/9df1c42add71b79cfb49319852a8d5973927f765))


## v9.0.1 (2025-11-20)

### Documentation

- Contrib-readme-action has updated readme ([`9fd06d3`](https://github.com/chemelli74/aioamazondevices/commit/9fd06d34c529b91bfba534aacbd76c6ec80d879d))


### Bug fixes

- Add marshall uxbridge model ([`afd0747`](https://github.com/chemelli74/aioamazondevices/commit/afd07471e87d263c240fe1271c373fd9628ad69c))


### Build system

- Bump types-python-dateutil from 2.9.0.20251108 to 2.9.0.20251115 ([`7070037`](https://github.com/chemelli74/aioamazondevices/commit/7070037039b7137fe7478a269775a657c3b15308))
- Bump pytest from 9.0.0 to 9.0.1 ([`2f68931`](https://github.com/chemelli74/aioamazondevices/commit/2f689312a8c3d5339b9b59c680b9791cd6d4e7da))
- Bump python-semantic-release/python-semantic-release from 10.5.1 to 10.5.2 ([`832b3a3`](https://github.com/chemelli74/aioamazondevices/commit/832b3a3864a639d66f1568c01838f38ad3c2aeb0))
- Bump python-semantic-release/python-semantic-release from 10.4.1 to 10.5.1 ([`0919d68`](https://github.com/chemelli74/aioamazondevices/commit/0919d6816abf902d109e244dc372bb35011c088d))


## v9.0.0 (2025-11-10)

### Refactoring

- Introduce login.py ([`d43ee5c`](https://github.com/chemelli74/aioamazondevices/commit/d43ee5c1a52616d5e8bf25b7f460e4ef3438255b))
- Introduce http_wrapper ([`9078ed2`](https://github.com/chemelli74/aioamazondevices/commit/9078ed26cd4dae101a36f823871d5224f72c6f0f))


### Build system

- Bump pytest from 8.4.2 to 9.0.0 ([`816c428`](https://github.com/chemelli74/aioamazondevices/commit/816c428e6a529ef69d812597666c3965bd02dee0))


## v8.0.1 (2025-11-06)

### Bug fixes

- Temporary remove auth check ([`68766fa`](https://github.com/chemelli74/aioamazondevices/commit/68766fa62ae010ba0c63fb60f450c06ae35b87a8))


### Refactoring

- Logger ([`c6349b5`](https://github.com/chemelli74/aioamazondevices/commit/c6349b515945d1f4b3b5e916aa8c0b673ca57af6))


## v8.0.0 (2025-11-04)

### Refactoring

- Split const by usage ([`329bb51`](https://github.com/chemelli74/aioamazondevices/commit/329bb511758edcae272e4cef7db22bbcca71941a))
- Remove testing constants from api ([`e596916`](https://github.com/chemelli74/aioamazondevices/commit/e596916ebd71d64c88c470d7ede3efb68bb4cc1b))
- Remove save_to_file() method ([`bdd6863`](https://github.com/chemelli74/aioamazondevices/commit/bdd6863250d7a8995a4e616475057c42b313d1eb))


## v7.0.0 (2025-11-03)

### Refactoring

- Move dataclasses ([`2c9a7bc`](https://github.com/chemelli74/aioamazondevices/commit/2c9a7bce72b5995dd8ec55393e93699a0a8d7803))


### Build system

- Bump orjson from 3.11.3 to 3.11.4 ([`747ef4a`](https://github.com/chemelli74/aioamazondevices/commit/747ef4a153e89961c4ca741d31f550fdd9497b1a))
- Bump aiohttp from 3.13.0 to 3.13.2 ([`fa53ee7`](https://github.com/chemelli74/aioamazondevices/commit/fa53ee75c179d3e67e4a87321ae235293de1fb42))


## v6.5.6 (2025-10-31)

### Bug fixes

- Move connectivity to graphql ([`9e8a021`](https://github.com/chemelli74/aioamazondevices/commit/9e8a021982127503232fa3c7322e69cbe79e0c89))


## v6.5.5 (2025-10-27)

### Documentation

- Contrib-readme-action has updated readme ([`0a4ee2a`](https://github.com/chemelli74/aioamazondevices/commit/0a4ee2a4bb5d0d2ab5a1da59966dd0483ce513ff))


### Bug fixes

- Do not query sensors if endpoint list is empty ([`0c9a1e4`](https://github.com/chemelli74/aioamazondevices/commit/0c9a1e40c30d8de1e4a0de497ae179ac37b84cde))


## v6.5.4 (2025-10-26)

### Bug fixes

- Filter unsupported notifications ([`e92d001`](https://github.com/chemelli74/aioamazondevices/commit/e92d001e039c940dab0c26b7a2cdd27fe152d389))


## v6.5.3 (2025-10-26)

### Bug fixes

- Handle cancelled notifications ([`e4f0299`](https://github.com/chemelli74/aioamazondevices/commit/e4f02998a7334ace9bd4b977c031675b2890a4fa))


### Refactoring

- Add missing and normalize logging ([`dca1e2c`](https://github.com/chemelli74/aioamazondevices/commit/dca1e2c1de46b426301e3a3250a9f374bd9ae026))


## v6.5.2 (2025-10-25)

### Bug fixes

- Add filters by capabilities ([`ba9e003`](https://github.com/chemelli74/aioamazondevices/commit/ba9e0038f7006de419a6cbf6ac05205da9cc33ac))


## v6.5.1 (2025-10-24)

### Bug fixes

- Switch graphql endpoint ([`5ce05b6`](https://github.com/chemelli74/aioamazondevices/commit/5ce05b6424117c3b2ccb5eba72313d0d1f2f5dcc))


## v6.5.0 (2025-10-22)

### Features

- Add times,reminders,alarms data ([`63e94c9`](https://github.com/chemelli74/aioamazondevices/commit/63e94c918934ad682063c7b7a297a74f45920590))


## v6.4.6 (2025-10-20)

### Bug fixes

- Refresh endpoints only if missing ([`aed8630`](https://github.com/chemelli74/aioamazondevices/commit/aed86307a31e30094bd2b54adc5b563ad7f09e9b))


## v6.4.5 (2025-10-20)

### Bug fixes

- Allow specific user-agent ([`0e2ab63`](https://github.com/chemelli74/aioamazondevices/commit/0e2ab633750c0e6d48074f6abd32b2094ee1778e))


## v6.4.4 (2025-10-15)

### Bug fixes

- Account owner customer id not detected ([`ff73ce0`](https://github.com/chemelli74/aioamazondevices/commit/ff73ce006196d24d23cc75a1ea5342dd2737fcca))


### Build system

- Bump browniebroke/hacktoberfest-labeler-action from 2.4.2 to 2.6.0 ([`de41cb9`](https://github.com/chemelli74/aioamazondevices/commit/de41cb9c64993053b422859049807fbbd430d886))
- Fix checkout for pr from forks ([`9384068`](https://github.com/chemelli74/aioamazondevices/commit/938406867727e8a7a997856e84b20170b070097c))


## v6.4.3 (2025-10-12)

### Bug fixes

- Add more models ([`973eebe`](https://github.com/chemelli74/aioamazondevices/commit/973eebeb44191c81724fafde6962751ad393ad97))


## v6.4.2 (2025-10-12)

### Bug fixes

- Sporadic error nonetype ([`0451aff`](https://github.com/chemelli74/aioamazondevices/commit/0451aff758eb0fdcdf38a6f46307d936eef29541))


## v6.4.1 (2025-10-11)

### Bug fixes

- Refresh device and endpoints data ([`8dfe29c`](https://github.com/chemelli74/aioamazondevices/commit/8dfe29cbd9c50350a02507fc4e4e2b4d4fc28451))


### Refactoring

- File format ([`7774623`](https://github.com/chemelli74/aioamazondevices/commit/77746237d10e788db97f22d2f6b24f1c199227e7))
- Small cleanup ([`62782af`](https://github.com/chemelli74/aioamazondevices/commit/62782affad8ae6d59040748c88357060dbfeadbd))


### Build system

- Fix semantic-release verbosity ([`24fc859`](https://github.com/chemelli74/aioamazondevices/commit/24fc8590f8f2b8917d2148216f1520f5c8846d6c))
- Update syntax for semantic-release v10 ([`bb19533`](https://github.com/chemelli74/aioamazondevices/commit/bb195337d30691512a5d2cec9012224d13359611))


## v6.4.0 (2025-10-09)

### Features

- Bump version ([`d4eeb51`](https://github.com/chemelli74/aioamazondevices/commit/d4eeb5126094d73138db810a7114bff9a4a0f9a1))


### Refactoring

- Update only dynamic data ([`26d1ebc`](https://github.com/chemelli74/aioamazondevices/commit/26d1ebcb9c33592c5200a12a3bc4c1abd591e965))


### Build system

- Bump browniebroke/hacktoberfest-labeler-action from 2.4.0 to 2.4.2 ([`b14db2c`](https://github.com/chemelli74/aioamazondevices/commit/b14db2c43b394135933dc03c83f4dfd230dd0e7f))


## v6.2.9 (2025-10-05)

### Bug fixes

- Improve owner id retrieval logic ([`d1a5e42`](https://github.com/chemelli74/aioamazondevices/commit/d1a5e4281d33eb15d500b7d57a4ccc0b480eef82))


## v6.2.8 (2025-10-03)

### Bug fixes

- Improve sensor error handling ([`b4cef6a`](https://github.com/chemelli74/aioamazondevices/commit/b4cef6ae30b3dc5672b9a72ecf7b6eb9f155bd10))


### Build system

- Bump browniebroke/hacktoberfest-labeler-action from 2.3.0 to 2.4.0 ([`eb49c3e`](https://github.com/chemelli74/aioamazondevices/commit/eb49c3e615e24ad1a03b406ad9cdff5b2ce1e53b))
- Bump tiangolo/issue-manager from 0.5.1 to 0.6.0 ([`90ef8b9`](https://github.com/chemelli74/aioamazondevices/commit/90ef8b948544c0fb7267917789cfccfbe8b51493))


## v6.2.7 (2025-09-29)

### Bug fixes

- Household devices ([`91c9988`](https://github.com/chemelli74/aioamazondevices/commit/91c99889b14482435c73253f3c74bded62a871ca))


### Refactoring

- Cleanup and optimize ([`1ab907d`](https://github.com/chemelli74/aioamazondevices/commit/1ab907d12c68a13c18bdcb7ed2ed218ba3dceb57))


## v6.2.6 (2025-09-19)

### Bug fixes

- Correct source of sensor error flag ([`115eaf6`](https://github.com/chemelli74/aioamazondevices/commit/115eaf65c0c907804c1261b280c406852dc768ab))


## v6.2.5 (2025-09-17)

### Bug fixes

- Sensors sporadic errors ([`61fca02`](https://github.com/chemelli74/aioamazondevices/commit/61fca028e32c09338f29b22c875428d99451ab34))


### Refactoring

- Remove redundant code ([`ae4a2e5`](https://github.com/chemelli74/aioamazondevices/commit/ae4a2e583a4efe4385dedb70983e8260e14f1844))


## v6.2.4 (2025-09-17)

### Bug fixes

- List/filter more models ([`9bf477d`](https://github.com/chemelli74/aioamazondevices/commit/9bf477de21d28a087d819809261123e1ea6767f0))


### Build system

- Bump python-semantic-release/python-semantic-release from 10.4.0 to 10.4.1 ([`fad04e7`](https://github.com/chemelli74/aioamazondevices/commit/fad04e74f0ac27f4385b267a6d8cf2ca102bc061))
- Bump pytest-cov from 6.3.0 to 7.0.0 ([`2a7db6c`](https://github.com/chemelli74/aioamazondevices/commit/2a7db6cd85898ec037b9c6f850c0e247ea5fc1eb))


### Refactoring

- Remove redundant code ([`6d4013e`](https://github.com/chemelli74/aioamazondevices/commit/6d4013ed020b9963dfa8a8be46d202fea02613c1))


## v6.2.3 (2025-09-13)

### Bug fixes

- Align sensor logic to new amazon query output ([`fe6d6cd`](https://github.com/chemelli74/aioamazondevices/commit/fe6d6cded8139c03d7577de78ed4cf91aa1e8eca))


## v6.2.2 (2025-09-13)

### Bug fixes

- Consider errors from sensors ([`54df175`](https://github.com/chemelli74/aioamazondevices/commit/54df175717d1dc28e025dce3178643cb36b9ba82))


## v6.2.1 (2025-09-11)

### Bug fixes

- Correct raised exceptions ([`19976fa`](https://github.com/chemelli74/aioamazondevices/commit/19976fad6b81b57296432bc1f958d974da83be02))


## v6.2.0 (2025-09-10)

### Features

- Alexa info skills ([`011a28b`](https://github.com/chemelli74/aioamazondevices/commit/011a28b943eb73f91ff6f95f48a2d60f8e9988b6))


## v6.1.3 (2025-09-10)

### Bug fixes

- Manage json exception ([`7a09052`](https://github.com/chemelli74/aioamazondevices/commit/7a090528654837a858040cb55962b6809a395b9d))


### Build system

- Bump pytest from 8.4.1 to 8.4.2 ([`a327a60`](https://github.com/chemelli74/aioamazondevices/commit/a327a6089308794259698b193bc3d019998b219b))
- Bump pytest-cov from 6.2.1 to 6.3.0 ([`acff310`](https://github.com/chemelli74/aioamazondevices/commit/acff310f876d8d2124f430d1d7d480ccf7b28b21))
- Bump python-semantic-release/python-semantic-release from 10.3.1 to 10.4.0 ([`5738a93`](https://github.com/chemelli74/aioamazondevices/commit/5738a932a64f39c2807ca7032f84010fcd666111))


## v6.1.2 (2025-09-05)

### Bug fixes

- Check auth status at startup ([`80ce741`](https://github.com/chemelli74/aioamazondevices/commit/80ce741ab9f533be2af3011340c4ead60ae76ed2))


### Build system

- Bump actions/setup-python from 5 to 6 ([`20d207e`](https://github.com/chemelli74/aioamazondevices/commit/20d207ec2014d993318d8cb0b7ad597978ed1c89))


## v6.1.1 (2025-09-04)

### Bug fixes

- Standardise locale ([`c5cbb67`](https://github.com/chemelli74/aioamazondevices/commit/c5cbb67e17314470899bbbe24579f1090840a297))


## v6.1.0 (2025-09-04)

### Features

- Reimplement sensors ([`6c6775e`](https://github.com/chemelli74/aioamazondevices/commit/6c6775e1ff4544d2deb6e6305954732895097d41))


## v6.0.0 (2025-08-31)

### Bug fixes

- Switch url for sounds list ([`3dae0b6`](https://github.com/chemelli74/aioamazondevices/commit/3dae0b6164a30b165473d42dbe9c9e71dc78500a))


## v5.0.1 (2025-08-27)

### Bug fixes

- More models ([`07836f0`](https://github.com/chemelli74/aioamazondevices/commit/07836f096b5ebb8efb01642b8926d79840a270ff))


### Documentation

- Small update ([`3432096`](https://github.com/chemelli74/aioamazondevices/commit/34320962633b5c856b05213f09782bc76f61a4f0))


## v5.0.0 (2025-08-21)

### Features

- Enable global login ([`60b6636`](https://github.com/chemelli74/aioamazondevices/commit/60b66369c3e82b3cb4e954966ababd48d099f4db))


## v4.0.2 (2025-08-21)

### Bug fixes

- Add new models ([`d03997f`](https://github.com/chemelli74/aioamazondevices/commit/d03997f7b672a830b7c570ea5d217b20ca495c10))


## v4.0.1 (2025-08-19)

### Documentation

- Contrib-readme-action has updated readme ([`623aaa7`](https://github.com/chemelli74/aioamazondevices/commit/623aaa742aa44aaf187500e4a209914c9faf893d))
- Contrib-readme-action has updated readme ([`c928c10`](https://github.com/chemelli74/aioamazondevices/commit/c928c1070839eab5533d4a8c2de11b12d5770dde))


### Bug fixes

- Add proper configuration for poland ([`b22894c`](https://github.com/chemelli74/aioamazondevices/commit/b22894c81f98440730e0480da274def699d7ea32))


### Build system

- Bump actions/checkout from 4 to 5 ([`eb1e1e4`](https://github.com/chemelli74/aioamazondevices/commit/eb1e1e46b34b1c234e37b68f9a2954ab1fd2641c))
- Bump python-semantic-release/python-semantic-release from 10.3.0 to 10.3.1 ([`65e62f3`](https://github.com/chemelli74/aioamazondevices/commit/65e62f3af12631a629ebef92963f2f15ecd2228f))
- Bump python-semantic-release/python-semantic-release from 10.2.0 to 10.3.0 ([`de4d5c8`](https://github.com/chemelli74/aioamazondevices/commit/de4d5c8351403b49f3a946c5259d30b254c31825))


## v4.0.0 (2025-07-30)

### Features

- Use external aiohttp clientsession ([`9bb6189`](https://github.com/chemelli74/aioamazondevices/commit/9bb618912d9cea73193780cd7e1df5cd193b96d0))


## v3.7.0 (2025-07-29)

### Features

- Add samsung soundbar details ([`5aabffc`](https://github.com/chemelli74/aioamazondevices/commit/5aabffcdf83ec98f879361dbaf5f518e2894e18b))


### Build system

- Bump akhilmhdh/contributors-readme-action from 2.3.10 to 2.3.11 ([`2b65ec2`](https://github.com/chemelli74/aioamazondevices/commit/2b65ec222a1eda881273af4441d9a794dbdcf693))


## v3.6.0 (2025-07-27)

### Features

- Add ability to launch skills ([`0711ffb`](https://github.com/chemelli74/aioamazondevices/commit/0711ffbe8f94cbde6d9d6b5708c32320bd5cd864))


## v3.5.3 (2025-07-27)

### Bug fixes

- Add model model details ([`e5670d6`](https://github.com/chemelli74/aioamazondevices/commit/e5670d681c8d6b9bc36ffc8de268fe5ba7430dcc))


## v3.5.2 (2025-07-25)

### Bug fixes

- Add more device data ([`0324732`](https://github.com/chemelli74/aioamazondevices/commit/03247322606f2ab4f267d2311488983ef5f0d9e3))


## v3.5.1 (2025-07-24)

### Bug fixes

- Change country logic for fixing brasil and netherland ([`63b074b`](https://github.com/chemelli74/aioamazondevices/commit/63b074b30fb6f15508eeb3ba570d0c19b9991b34))


### Build system

- Pump poetry requirement ([`597c20a`](https://github.com/chemelli74/aioamazondevices/commit/597c20ada10a996f00f00c73f4e507824b3a3c8b))


### Testing

- Improve cleanup script ([`ebf221b`](https://github.com/chemelli74/aioamazondevices/commit/ebf221b02607cdfbf653dd7e7d1d9a965d86c6bf))
- Remove wrong default for store_true ([`7b69fe5`](https://github.com/chemelli74/aioamazondevices/commit/7b69fe5f92c41e190931f9bba80c7400bd188c86))


## v3.5.0 (2025-07-17)

### Features

- Queues api calls to avoid hitting the limit ([`1f9377a`](https://github.com/chemelli74/aioamazondevices/commit/1f9377a2b29b9bbeefded394f6053e1002ece2a0))


## v3.4.0 (2025-07-17)

### Documentation

- Move docs to wiki ([`2d3d096`](https://github.com/chemelli74/aioamazondevices/commit/2d3d096815fcc79a9033c59b4a52abb8a3acf14c))
- Contrib-readme-action has updated readme ([`16a87b6`](https://github.com/chemelli74/aioamazondevices/commit/16a87b66fdb610b05efd13659db47b80c91576a6))


### Features

- Ask for login password using getpass ([`9f86a63`](https://github.com/chemelli74/aioamazondevices/commit/9f86a63fa39477a431901efe64404d4d327ccf23))


## v3.3.2 (2025-07-16)

### Bug fixes

- Add norway and south africa details ([`ce348f3`](https://github.com/chemelli74/aioamazondevices/commit/ce348f30fcad46f0a8664487f03540dd3a2e46e7))


### Refactoring

- Country details for reuse ([`5d04ad1`](https://github.com/chemelli74/aioamazondevices/commit/5d04ad123c7885c96ddb13fcd135e95e1a2140a1))
- Improve dev container settings ([`ae6c6ff`](https://github.com/chemelli74/aioamazondevices/commit/ae6c6ff1fe55d0c01ebdc692b88221ec328f76ed))


### Documentation

- Contrib-readme-action has updated readme ([`d7899ee`](https://github.com/chemelli74/aioamazondevices/commit/d7899ee290fbc210db9d0bbce49c077fa3336ca2))
- Automate contributors list ([`2a77341`](https://github.com/chemelli74/aioamazondevices/commit/2a77341571648a311c4709d8aeed0627e78c0d17))
- Add roadmap section to readme ([`3896fa9`](https://github.com/chemelli74/aioamazondevices/commit/3896fa9e829f870e4eacdaae6e91ff297ab89ea2))


### Build system

- Bump aiohttp from 3.12.13 to 3.12.14 ([`c7b9aac`](https://github.com/chemelli74/aioamazondevices/commit/c7b9aace0b15fb53376c81a6bf014e18cad44ad1))


## v3.3.1 (2025-07-15)

### Bug fixes

- Update openid.assoc_handle for au and nz ([`a33fbeb`](https://github.com/chemelli74/aioamazondevices/commit/a33fbebd8296b592cb2081c36a79542a91f770d0))


## v3.3.0 (2025-07-14)

### Features

- Use cookiejar instead of simplecookie ([`af68555`](https://github.com/chemelli74/aioamazondevices/commit/af68555b72cb73dbf5a704d7c407f8827c694fdc))


## v3.2.10 (2025-07-13)

### Bug fixes

- Limit sensor data missing warning ([`8beb9f6`](https://github.com/chemelli74/aioamazondevices/commit/8beb9f6a4659fd159eda4856075f44d2301c363d))


## v3.2.9 (2025-07-13)

### Bug fixes

- Correct show 5 gen 1 model ([`81096ae`](https://github.com/chemelli74/aioamazondevices/commit/81096ae39037ea5c565f9e4fe4ca71cbe03399fd))


## v3.2.8 (2025-07-07)

### Bug fixes

- Ignore sensors if not available ([`134058f`](https://github.com/chemelli74/aioamazondevices/commit/134058f466951bbdd04dae372b834e50f72c4f4a))


## v3.2.7 (2025-07-07)

### Bug fixes

- Improve language settings ([`2dcafc8`](https://github.com/chemelli74/aioamazondevices/commit/2dcafc86fd7cf11bbcd3d4bbe1782c7a5d54ac4f))


## v3.2.6 (2025-07-06)

### Bug fixes

- Add more models ([`d6a76b9`](https://github.com/chemelli74/aioamazondevices/commit/d6a76b9dd4c7bd395935ff93fc36a7e8dd22f677))


## v3.2.5 (2025-07-06)

### Bug fixes

- Add israel settings ([`1311fef`](https://github.com/chemelli74/aioamazondevices/commit/1311fefb9dc05e6f3a15f3ee19dc4a5879f3c3b4))


## v3.2.4 (2025-07-06)

### Bug fixes

- Handle deprecated https statuses ([`b1f1680`](https://github.com/chemelli74/aioamazondevices/commit/b1f168086ae8aafcd5196a38f0731895087782c1))


## v3.2.3 (2025-07-03)

### Bug fixes

- Exception for austria ([`b3cf4b5`](https://github.com/chemelli74/aioamazondevices/commit/b3cf4b5f6d031551bf8354e089d22045772ee673))


## v3.2.2 (2025-07-02)

### Bug fixes

- Store csrf cookie at the right time ([`b882c90`](https://github.com/chemelli74/aioamazondevices/commit/b882c90d904c35bf230a48e56a71d56f7a5924f5))


## v3.2.1 (2025-07-01)

### Bug fixes

- Update call for phoenix endpoint ([`7737421`](https://github.com/chemelli74/aioamazondevices/commit/7737421331ac84dbd019140174bf74742cf7b6e8))


## v3.2.0 (2025-07-01)

### Features

- Check country setting ([`a7ebe66`](https://github.com/chemelli74/aioamazondevices/commit/a7ebe6691736f8b02741c871d6983dfe32e44a04))


### Build system

- Bump python-semantic-release/python-semantic-release from 10.1.0 to 10.2.0 ([`5064fb9`](https://github.com/chemelli74/aioamazondevices/commit/5064fb9db08cd35d0cc52768f27fd2b5c5a79dff))


## v3.1.23 (2025-06-30)

### Bug fixes

- Align signin payload to mobile app ([`64b608c`](https://github.com/chemelli74/aioamazondevices/commit/64b608c4fab116779a351284cff844a420027659))


## v3.1.22 (2025-06-27)

### Bug fixes

- Pyproject versioning ([`4761955`](https://github.com/chemelli74/aioamazondevices/commit/47619554d90d56823950bfb22d1e2c2298887bab))


## v3.1.21 (2025-06-27)

### Bug fixes

- Redact sensitive data from debug logs - part ii ([`031f166`](https://github.com/chemelli74/aioamazondevices/commit/031f166f21778b3d796ad246b1ffb31def44a614))


## v3.1.20 (2025-06-26)

### Bug fixes

- Inspect sensors for old devices ([`eb4fab1`](https://github.com/chemelli74/aioamazondevices/commit/eb4fab1af6e9bef3929d0fc3944c60750b43c676))


## v3.1.19 (2025-06-24)

### Bug fixes

- Re-release ([`d634be6`](https://github.com/chemelli74/aioamazondevices/commit/d634be6c120c2b558c3d8e8a2aebfcbf960133ce))


## v3.1.18 (2025-06-24)

### Bug fixes

- Ignore devices earlier ([`a38e839`](https://github.com/chemelli74/aioamazondevices/commit/a38e839d170e7d4dcb962432d263b69602552c25))


## v3.1.17 (2025-06-24)

### Bug fixes

- Project classifier ([`6eb3a27`](https://github.com/chemelli74/aioamazondevices/commit/6eb3a27b89d70dc55a01f3c33221d8cc34eb360b))


## v3.1.16 (2025-06-24)

### Bug fixes

- Redact sensitive data from debug logs ([`0d1b912`](https://github.com/chemelli74/aioamazondevices/commit/0d1b912e212e5dabc7b3b5f17944d9faae499c7c))


## v3.1.15 (2025-06-24)

### Bug fixes

- Pyproject syntax ([`9316387`](https://github.com/chemelli74/aioamazondevices/commit/931638764fadf7248e9d06b1126d290ae4cca0b0))
- Add more models ([`7260921`](https://github.com/chemelli74/aioamazondevices/commit/72609219f938f56d24e9b56e5c52e3f5c74b3450))
- Ignore android mobile app ([`82c6169`](https://github.com/chemelli74/aioamazondevices/commit/82c61698437c8437575d0d7370937c6213d5fd4f))
- Change library for language detection ([`553b246`](https://github.com/chemelli74/aioamazondevices/commit/553b2463b48aa42cb5ce5426e2d492ac2e4fedbe))


### Build system

- Bump pytest from 8.4.0 to 8.4.1 ([`0fbb433`](https://github.com/chemelli74/aioamazondevices/commit/0fbb4335b720b325a6598aa923c70cbafd9fcaeb))


### Refactoring

- Update pyproject.toml ([`2545297`](https://github.com/chemelli74/aioamazondevices/commit/254529798e35ffd98947cc0e8e214c9a1c11b323))


## v3.1.14 (2025-06-21)

### Bug fixes

- Add more countries settings ([`1972a76`](https://github.com/chemelli74/aioamazondevices/commit/1972a7653a0db7bd546ca543338ecc9b359c7c7c))


## v3.1.13 (2025-06-21)

### Bug fixes

- Add mexico settings ([`9a71a14`](https://github.com/chemelli74/aioamazondevices/commit/9a71a14aaec320231cd4b541d4be88ad2f3f4593))


### Refactoring

- Improve typing ([`e61dc16`](https://github.com/chemelli74/aioamazondevices/commit/e61dc16690fd9c35331f5f529e668fbf55ad8fa0))


## v3.1.12 (2025-06-17)

### Bug fixes

- Add argentina and austria settings ([`00e0ed6`](https://github.com/chemelli74/aioamazondevices/commit/00e0ed67aa76ca6af005ccee109c15607a303600))


## v3.1.11 (2025-06-17)

### Bug fixes

- Add more models ([`1679531`](https://github.com/chemelli74/aioamazondevices/commit/1679531f13f648ea51ce4e8f3f0ba7134e8b2656))


### Testing

- Improve library test script ([`ed50a2f`](https://github.com/chemelli74/aioamazondevices/commit/ed50a2fbf7c6af0da1adc65c91bcfc1f5630ff44))


## v3.1.10 (2025-06-17)

### Bug fixes

- Login uri typo ([`8eba423`](https://github.com/chemelli74/aioamazondevices/commit/8eba423aa0bf4a42f8c3802be624eb2970090f48))


## v3.1.9 (2025-06-17)

### Bug fixes

- Missing sensor key for very old devices ([`6dbde8a`](https://github.com/chemelli74/aioamazondevices/commit/6dbde8abbf522addf52cf20b5723e73d79303b60))


## v3.1.8 (2025-06-17)

### Bug fixes

- Update user-agent ([`6178187`](https://github.com/chemelli74/aioamazondevices/commit/6178187f70b55bdb66d716b1581b8ff29a114106))


## v3.1.7 (2025-06-16)

### Bug fixes

- Ignore signin logic ([`7636e3a`](https://github.com/chemelli74/aioamazondevices/commit/7636e3a1811f59f1879456f32b72b4af7d375c7d))


### Build system

- Bump aiohttp from 3.12.11 to 3.12.13 ([`90d6947`](https://github.com/chemelli74/aioamazondevices/commit/90d69470fdbfd164596f5643e880733bb08fbe23))
- Bump pytest-cov from 6.1.1 to 6.2.1 ([`30bbcf3`](https://github.com/chemelli74/aioamazondevices/commit/30bbcf31039501624fc39d77b7ca4a5834188d76))


## v3.1.6 (2025-06-16)

### Bug fixes

- Add new zealand and fix australia ([`f6e06d6`](https://github.com/chemelli74/aioamazondevices/commit/f6e06d61c591e3e2eb0c4e193a5dbe6c5f22a8c6))


## v3.1.5 (2025-06-16)

### Bug fixes

- Optimize exception handling ([`8a9d091`](https://github.com/chemelli74/aioamazondevices/commit/8a9d091516fd2dc77c17529b490a81bd1714d120))


### Build system

- Cleanup httpx leftover ([`2bdd73a`](https://github.com/chemelli74/aioamazondevices/commit/2bdd73a6bfc434c23d609f97857a42492ee3d154))


## v3.1.4 (2025-06-15)

### Bug fixes

- Missing await in response error ([`516451f`](https://github.com/chemelli74/aioamazondevices/commit/516451fbd381baa61251bee4090677bd94bc6021))


## v3.1.3 (2025-06-14)

### Bug fixes

- Add sensors only for linked devices ([`d40b96e`](https://github.com/chemelli74/aioamazondevices/commit/d40b96e56fa3837257ceef899608663d4f05b477))


## v3.1.2 (2025-06-13)

### Bug fixes

- Handle account with old devices only ([`91ba802`](https://github.com/chemelli74/aioamazondevices/commit/91ba80211df033b04a7269917893b6b812e5b01a))


## v3.1.1 (2025-06-12)

### Bug fixes

- Update models list ([`5408d4a`](https://github.com/chemelli74/aioamazondevices/commit/5408d4a2b3c9bf56847513be1cd72bd9401a6239))


## v3.1.0 (2025-06-12)

### Features

- Retrieve available sensors data ([`5fe258a`](https://github.com/chemelli74/aioamazondevices/commit/5fe258ae01d2f5e3f058ea649d2b909367f3d1ee))


### Build system

- Bump python-semantic-release/python-semantic-release from 10.0.2 to 10.1.0 ([`fbe9dab`](https://github.com/chemelli74/aioamazondevices/commit/fbe9dab283bab178117b9cbe33bdcd3a0432c2b6))


## v3.0.10 (2025-06-12)

### Bug fixes

- Ignore alexa app for pc ([`fcfb674`](https://github.com/chemelli74/aioamazondevices/commit/fcfb6748d07c184c6233d08537026dec416c9488))


## v3.0.9 (2025-06-12)

### Bug fixes

- Multibyte characters encoding ([`6016a0f`](https://github.com/chemelli74/aioamazondevices/commit/6016a0f8e74cd6ab13a8f060e4f2b64eaa81264f))


## v3.0.8 (2025-06-10)

### Bug fixes

- Handle requests response errors ([`24ebb1d`](https://github.com/chemelli74/aioamazondevices/commit/24ebb1d4542943fdb9727a261fcc1186b686bb1f))


## v3.0.7 (2025-06-10)

### Bug fixes

- Add ecobee switch+ ([`f2ff7d2`](https://github.com/chemelli74/aioamazondevices/commit/f2ff7d23df9cb47806214b31b9e6aa42bb42e152))


### Build system

- Bump pytest from 8.3.5 to 8.4.0 ([`ae3ad6a`](https://github.com/chemelli74/aioamazondevices/commit/ae3ad6aef9e931fe0061338716e176df08833e61))
- Bump aiohttp from 3.12.6 to 3.12.11 ([`99b0698`](https://github.com/chemelli74/aioamazondevices/commit/99b0698cda4124fce137e31842a1799bb90fc5de))


## v3.0.6 (2025-06-08)

### Bug fixes

- Add more device models ([`9c5df13`](https://github.com/chemelli74/aioamazondevices/commit/9c5df130fab42c6676b28f44f98dd571019138bb))


### Documentation

- Add more details for unknown device issues ([`d34d371`](https://github.com/chemelli74/aioamazondevices/commit/d34d371eb9228dee8718f2f5cf53c54055e61c11))


### Refactoring

- Use httpmethod ([`03d5463`](https://github.com/chemelli74/aioamazondevices/commit/03d546315bc4b7ae7bb8cd7fc1d02a1639e4e4a9))
- Drop httpx support ([`23a082f`](https://github.com/chemelli74/aioamazondevices/commit/23a082f54233edea9a44e9e40a2677ea958bf4be))


### Testing

- Add no test feature to library_test ([`640afd6`](https://github.com/chemelli74/aioamazondevices/commit/640afd6e7bfa828fd74ca630138dd5b0bddadf39))


## v3.0.5 (2025-06-02)

### Bug fixes

- Cookies for aiohttp ([`58f5bfc`](https://github.com/chemelli74/aioamazondevices/commit/58f5bfcb65a0be0f249d0d7b38e350046f4b543d))


### Build system

- Bump aiohttp from 3.11.18 to 3.12.6 ([`482e467`](https://github.com/chemelli74/aioamazondevices/commit/482e467be974ecdb4107b3d1df6aaf8cd6e21c90))


## v3.0.4 (2025-06-01)

### Bug fixes

- Openid.assoc_handle for uk accounts ([`e9f3123`](https://github.com/chemelli74/aioamazondevices/commit/e9f31237f79d4215989d77cd764d54b17dc99d55))


## v3.0.3 (2025-06-01)

### Bug fixes

- Add more models ([`3931401`](https://github.com/chemelli74/aioamazondevices/commit/39314018a92894130a865d60731406abf4e38376))


### Testing

- Update cleanup script ([`9a6f01f`](https://github.com/chemelli74/aioamazondevices/commit/9a6f01f12c195bfa38a7d8e180fc0e58e6e3be49))
- Improve library_test script ([`614de28`](https://github.com/chemelli74/aioamazondevices/commit/614de28414126423a9a82f1982c0ffaa4cdc8f3d))


### Refactoring

- Authcode ([`f9b5346`](https://github.com/chemelli74/aioamazondevices/commit/f9b5346dddbefa982d3b5f168ef3923a9fcb7103))
- Align requests between httpx and aiohttp ([`f2cd615`](https://github.com/chemelli74/aioamazondevices/commit/f2cd61557466bbe6cccfac14d2316acbff471bcc))
- Pylance warnings ([`459e0d6`](https://github.com/chemelli74/aioamazondevices/commit/459e0d6a6a597be2dd76f75e9f95447c0cfbc097))


## v3.0.2 (2025-05-29)

### Bug fixes

- Add more models and sort them ([`26c3519`](https://github.com/chemelli74/aioamazondevices/commit/26c3519a716a955535ec245425ac6bb905a1e295))


## v3.0.1 (2025-05-29)

### Bug fixes

- Link typo ([`1c961d5`](https://github.com/chemelli74/aioamazondevices/commit/1c961d5412b6c433bd4d43b1a3f95eab2634e996))


## v3.0.0 (2025-05-28)

### Features

- Improve amazon sounds management ([`ed0e2d3`](https://github.com/chemelli74/aioamazondevices/commit/ed0e2d38fe18c95ff1436f2193ccc1faf3ebb82e))


## v2.2.1 (2025-05-28)

### Bug fixes

- Add missing models ([`c8c2de5`](https://github.com/chemelli74/aioamazondevices/commit/c8c2de540f533080d95ba3964d17387196161b9a))


## v2.2.0 (2025-05-26)

### Features

- Add sounds_list ([`15aadd9`](https://github.com/chemelli74/aioamazondevices/commit/15aadd92381b6bd376d6f0d694ba18658c3f8819))


## v2.1.1 (2025-05-26)

### Bug fixes

- Make get_model_details() sync ([`cb53712`](https://github.com/chemelli74/aioamazondevices/commit/cb537123bc1219953ade01e4268eeecfa4462625))


## v2.1.0 (2025-05-26)

### Features

- Add get_model_details() method ([`294a257`](https://github.com/chemelli74/aioamazondevices/commit/294a2575122b8585acb60d912ea30d413012e10f))


### Build system

- Bump python-semantic-release/python-semantic-release from 9.21.1 to 10.0.2 ([`f976153`](https://github.com/chemelli74/aioamazondevices/commit/f976153c21d701b30964dfebce3b0a60b3e089b5))


## v2.0.1 (2025-05-25)

### Bug fixes

- Speaker group typo ([`edb3d2c`](https://github.com/chemelli74/aioamazondevices/commit/edb3d2cced441ec97a0b37b07b0361b96072dbf1))


## v2.0.0 (2025-05-25)

### Features

- Model and hw_version details ([`24708bb`](https://github.com/chemelli74/aioamazondevices/commit/24708bb84ddc18c7085cafb9cf280306190d5b95))


## v1.10.0 (2025-05-21)

### Features

- Add set_do_not_disturb() method ([`19d42f1`](https://github.com/chemelli74/aioamazondevices/commit/19d42f15613ea195d36cf4b57eb9117b31f562cd))


## v1.9.0 (2025-05-19)

### Features

- Allow easy swap of libraries ([`e67b3e6`](https://github.com/chemelli74/aioamazondevices/commit/e67b3e63c414831615e87327a4736125afbe0573))


### Build system

- Switch to python 3.13 ([`66f55f2`](https://github.com/chemelli74/aioamazondevices/commit/66f55f24e695edb7141094f4fc43b730d197d6b5))


## v1.8.0 (2025-05-06)

### Features

- Add call_alexa_text_command() method ([`5aa730e`](https://github.com/chemelli74/aioamazondevices/commit/5aa730eb990800d4c0f4c2319589d5c4c12f64b2))


## v1.7.0 (2025-05-05)

### Features

- Add call_alexa_music() method ([`9131e5c`](https://github.com/chemelli74/aioamazondevices/commit/9131e5c4323444bc75ce9eef033e1eb3f5048515))


### Testing

- Fix find device in library_test ([`8afc7a7`](https://github.com/chemelli74/aioamazondevices/commit/8afc7a73f45b71a83a923e8697858b23d368b2b1))


## v1.6.0 (2025-05-05)

### Features

- Add call_alexa_sound() method ([`d304d14`](https://github.com/chemelli74/aioamazondevices/commit/d304d14fefc195fc510727e86496b8eee8483083))


### Refactoring

- Introduce amazonsequencetype and optimize library_test code ([`dffbcdc`](https://github.com/chemelli74/aioamazondevices/commit/dffbcdcd2bd7dc933cfaf453adedccbbb8059267))
- Introduce base_payload ([`51177ae`](https://github.com/chemelli74/aioamazondevices/commit/51177ae0bea90090712e7d7c7d3e1b4724a2a04b))


### Build system

- Bump python-semantic-release/python-semantic-release from 9.21.0 to 9.21.1 ([`a8cee32`](https://github.com/chemelli74/aioamazondevices/commit/a8cee327f7fbf3da73720936be85d9a4891255c0))
- Bump orjson from 3.10.16 to 3.10.18 ([`6bcfc64`](https://github.com/chemelli74/aioamazondevices/commit/6bcfc64d7ec716a1f5fe33b8983e696adfeb71bc))


## v1.5.0 (2025-05-04)

### Features

- Add call_alexa_announcement() method ([`047b335`](https://github.com/chemelli74/aioamazondevices/commit/047b3357d56387cfd2102ee9d41fd67cc40fc8f4))


## v1.4.2 (2025-05-03)

### Bug fixes

- Improve aiohttp support ([`8ffdc7f`](https://github.com/chemelli74/aioamazondevices/commit/8ffdc7f746848db15fd3affcdca68a04bc196db3))


## v1.4.1 (2025-05-02)

### Bug fixes

- Force file encoding for windows compatibility ([`e0b952c`](https://github.com/chemelli74/aioamazondevices/commit/e0b952c62c0c8e8383999c29ec4a285771460c2b))


### Build system

- Add more files to cleanup script ([`9895f4a`](https://github.com/chemelli74/aioamazondevices/commit/9895f4a5aa5c86906c00dfeef862ec410fb69ecd))
- Cleanup script ([`1b5c22f`](https://github.com/chemelli74/aioamazondevices/commit/1b5c22f8669a218cc64074f1f747de1476433b7b))


## v1.4.0 (2025-04-29)

### Features

- Move from httpx to aiohttp ([`7471c2b`](https://github.com/chemelli74/aioamazondevices/commit/7471c2b1a25726be2b3b23f1a109115f27a36ec8))


### Build system

- Cleanup after #134 ([`c7bc2dd`](https://github.com/chemelli74/aioamazondevices/commit/c7bc2dd846052559dfab1272d2941608885040f8))


## v1.3.0 (2025-04-27)

### Features

- Add call_alexa_speak() method ([`1e83769`](https://github.com/chemelli74/aioamazondevices/commit/1e8376985d6ee9e5ad6624c06be1ea412ca57ef2))


## v1.2.0 (2025-04-26)

### Features

- Add session auth status ([`d91cc50`](https://github.com/chemelli74/aioamazondevices/commit/d91cc5034d4be05931420bacbe433e85c4f67491))


### Unknown

## v1.1.0 (2025-04-25)

### Features

- Replace session.post with _session_request ([`55aa4eb`](https://github.com/chemelli74/aioamazondevices/commit/55aa4eb29123dd98bc5facc8d7d097bf6bc9bdfc))


### Build system

- Bump h11 from 0.14.0 to 0.16.0 ([`e3b90e1`](https://github.com/chemelli74/aioamazondevices/commit/e3b90e10bcd654f47dee7cc81596fdce9ac095d6))
- Improve environment ([`718dd03`](https://github.com/chemelli74/aioamazondevices/commit/718dd03c258864335ead34cec080228773e87f25))
- Bump rsa from 4.9 to 4.9.1 ([`4d7ed78`](https://github.com/chemelli74/aioamazondevices/commit/4d7ed78e46f149897ee179b582df02b277ca35d8))
- Bump beautifulsoup4 from 4.13.3 to 4.13.4 ([`23a15c9`](https://github.com/chemelli74/aioamazondevices/commit/23a15c9891e35867b18ce10acd8e4dc963387980))
- Bump pytest-cov from 6.0.0 to 6.1.1 ([`0c5e05c`](https://github.com/chemelli74/aioamazondevices/commit/0c5e05c9e741742bda06694c46ad68590118de6c))
- Bump orjson from 3.10.15 to 3.10.16 ([`5d5aeec`](https://github.com/chemelli74/aioamazondevices/commit/5d5aeecacd6133b2fcbb0bfddce9f0e6426ba89c))
- Ruff rules update ([`62f92fb`](https://github.com/chemelli74/aioamazondevices/commit/62f92fb86bd9599dda0652d5fcda67ab11a3e3ef))
- Bump pytest from 8.3.4 to 8.3.5 ([`99264b6`](https://github.com/chemelli74/aioamazondevices/commit/99264b6ef309e7b314cafe0b6c4cd96ef7ee02bd))
- Bump python-semantic-release/python-semantic-release from 9.20.0 to 9.21.0 ([`fcae1ba`](https://github.com/chemelli74/aioamazondevices/commit/fcae1ba30692c5b5dd0236464eeaca240123e81f))
- Bump python-semantic-release/python-semantic-release from 9.19.1 to 9.20.0 ([`6c8fe74`](https://github.com/chemelli74/aioamazondevices/commit/6c8fe749c83e0642f46de9538df49768c9b23ca1))
- Bump python-semantic-release/python-semantic-release from 9.19.0 to 9.19.1 ([`b7034ee`](https://github.com/chemelli74/aioamazondevices/commit/b7034ee8baba22aaf0ed23f16ba4f17de6fcda2c))
- Bump python-semantic-release/python-semantic-release from 9.18.0 to 9.19.0 ([`d36c277`](https://github.com/chemelli74/aioamazondevices/commit/d36c2771227d9e07d5286dfe064271bc0732fc79))
- Bump beautifulsoup4 from 4.13.0 to 4.13.3 ([`483ae44`](https://github.com/chemelli74/aioamazondevices/commit/483ae446f913ce7d1e07f934cda20190697fad44))
- Bump python-semantic-release/python-semantic-release from 9.17.0 to 9.18.0 ([`2f18c9a`](https://github.com/chemelli74/aioamazondevices/commit/2f18c9acf3798835645ade2dbd949c05bbff650d))
- Bump beautifulsoup4 from 4.12.3 to 4.13.0 ([`04e3c8c`](https://github.com/chemelli74/aioamazondevices/commit/04e3c8c33853702e14540717559191bf1aba8974))
- Bump python-semantic-release/python-semantic-release from 9.16.1 to 9.17.0 ([`e5f147c`](https://github.com/chemelli74/aioamazondevices/commit/e5f147cd50d4e0c072b034124a974249d7723dcd))
- Bump orjson from 3.10.14 to 3.10.15 ([`fd3c424`](https://github.com/chemelli74/aioamazondevices/commit/fd3c424999e0b634dec72d927befe2881d6b95b2))
- Bump wagoid/commitlint-github-action from 6.2.0 to 6.2.1 ([`43cc69a`](https://github.com/chemelli74/aioamazondevices/commit/43cc69ad50e163d99bbe3cdb61ecff08ec870c0b))
- Bump python-semantic-release/python-semantic-release from 9.15.2 to 9.16.1 ([`799a6a4`](https://github.com/chemelli74/aioamazondevices/commit/799a6a4ec773fd4ac045029fb45e1af6d83f25da))
- Bump orjson from 3.10.13 to 3.10.14 ([`e721a89`](https://github.com/chemelli74/aioamazondevices/commit/e721a8996c0a967791376a54f9b309302e4b4b7c))
- Bump orjson from 3.10.12 to 3.10.13 ([`42c4703`](https://github.com/chemelli74/aioamazondevices/commit/42c4703f524a4b86829a478cc96dc2c3bc1c1cc1))
- Bump wagoid/commitlint-github-action from 6.1.2 to 6.2.0 ([`9d976f0`](https://github.com/chemelli74/aioamazondevices/commit/9d976f00a1df3bf5484d7f3a35244732cbcc4571))
- Bump python-semantic-release/python-semantic-release from 9.15.1 to 9.15.2 ([`312f6a0`](https://github.com/chemelli74/aioamazondevices/commit/312f6a08415274eabf1649d123d53ef4441eb064))


### Refactoring

- Removed unneeded auth ([`e90e87d`](https://github.com/chemelli74/aioamazondevices/commit/e90e87d8e8c37ccf0b6017dad838a71529a65b4b))


### Testing

- Fix library_test args ([`a317ee0`](https://github.com/chemelli74/aioamazondevices/commit/a317ee0b44a8c13493c845172a1346b2b870be65))


## v1.0.0 (2024-12-09)

### Bug fixes

- Use iso 3166 standard for country codes ([`0fa4e96`](https://github.com/chemelli74/aioamazondevices/commit/0fa4e968678e13c34d1352e7b53cd5224b533779))


### Build system

- Bump httpx from 0.28.0 to 0.28.1 ([`c853dc3`](https://github.com/chemelli74/aioamazondevices/commit/c853dc3fe5c0e75491152f7cd9592ff03c79a717))


## v0.13.0 (2024-12-03)

### Features

- Load login data from dict ([`d881d16`](https://github.com/chemelli74/aioamazondevices/commit/d881d16d5d4331217b323f80ee69a6c357a16028))


### Build system

- Bump python-semantic-release/python-semantic-release from 9.15.0 to 9.15.1 ([`ef13a01`](https://github.com/chemelli74/aioamazondevices/commit/ef13a012a0e46468547be4b01952c49fcc90a4f6))


## v0.12.0 (2024-12-02)

### Features

- Return parsed devices data ([`114da17`](https://github.com/chemelli74/aioamazondevices/commit/114da17ce89a5c521eeff91f8590cfe61a55fce9))


## v0.11.1 (2024-12-02)

### Bug fixes

- Properties for amazondevice class ([`a0a2af6`](https://github.com/chemelli74/aioamazondevices/commit/a0a2af69d53433a351ed468f5b607dd562f3319e))


## v0.11.0 (2024-12-02)

### Features

- Add device models ([`8baaa6b`](https://github.com/chemelli74/aioamazondevices/commit/8baaa6ba47059b00c38afb4d2ae2716219ac8fa9))


### Build system

- Bump python-semantic-release/python-semantic-release from 9.14.0 to 9.15.0 ([`d20c580`](https://github.com/chemelli74/aioamazondevices/commit/d20c5802c9438dda1172e616978eda356f4d6ad3))
- Bump pytest from 8.3.3 to 8.3.4 ([`711373d`](https://github.com/chemelli74/aioamazondevices/commit/711373df071b22463742ce6b4af744b385ff59e1))
- Bump httpx from 0.27.2 to 0.28.0 ([`923ed8c`](https://github.com/chemelli74/aioamazondevices/commit/923ed8c9c9e9e052cfc87818d365e5b82e6ca33d))
- Bump orjson from 3.10.11 to 3.10.12 ([`71482db`](https://github.com/chemelli74/aioamazondevices/commit/71482db191ce4a46b5d6ac3ce7bfe78ae4a2aa6b))
- Bump codecov/codecov-action from 4 to 5 ([`c92c4f2`](https://github.com/chemelli74/aioamazondevices/commit/c92c4f2ce38d0d4783d103a6cbd275047b9f70d0))


## v0.10.0 (2024-11-13)

### Features

- Add login from stored data ([`36af872`](https://github.com/chemelli74/aioamazondevices/commit/36af8723723ef7a4257230cb548d416614a82b8c))
- Add login from stored data ([`36af872`](https://github.com/chemelli74/aioamazondevices/commit/36af8723723ef7a4257230cb548d416614a82b8c))


### Build system

- Bump python-semantic-release/python-semantic-release ([`b39e995`](https://github.com/chemelli74/aioamazondevices/commit/b39e995e5d74adb3098f6a1049244021d087fccc))


### Refactoring

- Small headers cleanup ([`e4fafe1`](https://github.com/chemelli74/aioamazondevices/commit/e4fafe1b18889413249fe51d1d680eb0eb7856a5))


## v0.9.0 (2024-11-10)

### Features

- Devices cleanup and data consolidation ([`d6a911c`](https://github.com/chemelli74/aioamazondevices/commit/d6a911cc1a28fa269fa158bf1ee60860a421be4a))
- Add library_test data saving ([`12f0cc8`](https://github.com/chemelli74/aioamazondevices/commit/12f0cc88bef2a8b88e4f4fc44b5243ade5b1c303))


### Refactoring

- Renamed param and var to a better naming ([`d5f4da6`](https://github.com/chemelli74/aioamazondevices/commit/d5f4da677c26b419c959c9b1b925f09afaf21f8e))


### Testing

- Add more vscode launch options ([`fdac075`](https://github.com/chemelli74/aioamazondevices/commit/fdac075e54ad78600db4e3069e71c5f0051ec803))
- Add .coveragerc ([`d3cbc5e`](https://github.com/chemelli74/aioamazondevices/commit/d3cbc5e5e279c08491bb3d93851f5703b0e2b053))


### Build system

- Bump python-semantic-release/python-semantic-release ([`520b94a`](https://github.com/chemelli74/aioamazondevices/commit/520b94a29e3aeff2668ce47d152daf97e7911340))
- Bump python-semantic-release/python-semantic-release ([`61b9c65`](https://github.com/chemelli74/aioamazondevices/commit/61b9c655af1f5252e521c2b3c9656b432aace1c4))
- Bump orjson from 3.10.10 to 3.10.11 ([`850e41f`](https://github.com/chemelli74/aioamazondevices/commit/850e41ff986c28d1ad00c78235f78ff4240388ae))
- Bump pytest-cov from 5.0.0 to 6.0.0 ([`5871ed5`](https://github.com/chemelli74/aioamazondevices/commit/5871ed5dc8d68b08aa78b021ad77bcb904beaf9a))
- Bump colorlog from 6.8.2 to 6.9.0 ([`29a9c7b`](https://github.com/chemelli74/aioamazondevices/commit/29a9c7b5273454651d4b0eeb7312ba81fbfdc1ad))


## v0.8.0 (2024-11-01)

### Build system

- Revert to standard semantic release ([`874b330`](https://github.com/chemelli74/aioamazondevices/commit/874b330d0faf4c8248fb007f9c67ad61bceadfd8))


### Features

- Drop python 3.11 support ([`317ba8d`](https://github.com/chemelli74/aioamazondevices/commit/317ba8d90ca55bac1c344170762e799a22cca449))
- Drop python 3.11 support ([`317ba8d`](https://github.com/chemelli74/aioamazondevices/commit/317ba8d90ca55bac1c344170762e799a22cca449))


## v0.7.3 (2024-10-31)

### Bug fixes

- Fix license classifier ([`f5af1f8`](https://github.com/chemelli74/aioamazondevices/commit/f5af1f859ea60ddcdf0d5e599b38e147f172bfe7))


### Build system

- Add python 3.13 ([`21b0e3b`](https://github.com/chemelli74/aioamazondevices/commit/21b0e3b2b6c9bed3185287588f2ff08f496b698c))
- Bump orjson from 3.10.9 to 3.10.10 ([`2540404`](https://github.com/chemelli74/aioamazondevices/commit/25404040807718998efd6ed5a0765879e0a04948))


## v0.7.2 (2024-10-22)

### Bug fixes

- Avoid registering a new device at each login cicle ([`0681a85`](https://github.com/chemelli74/aioamazondevices/commit/0681a8566b8856f940ef1bc910bdc9f6adb8a905))


## v0.7.1 (2024-10-22)

### Bug fixes

- Allow different openid.assoc_handle by country ([`c0b7249`](https://github.com/chemelli74/aioamazondevices/commit/c0b724908298f06b30352fb9b83c52eea5129517))


### Build system

- Bump orjson from 3.10.7 to 3.10.9 ([`5062556`](https://github.com/chemelli74/aioamazondevices/commit/5062556efa2b6cecab4fecdbf339ffd69cb82ded))
- Pre-commit migrate-config ([`07ae187`](https://github.com/chemelli74/aioamazondevices/commit/07ae187e21e91546b7ac9bd33b256ede8f3b3550))
- Exclude out folder ([`5065cd4`](https://github.com/chemelli74/aioamazondevices/commit/5065cd45461d250ebb7693c7577b3dd8282b3874))
- Add commitlint to devcontainer ([`8eeeed6`](https://github.com/chemelli74/aioamazondevices/commit/8eeeed6fe83c4a82fe05dcb9a5241fea60bf1f05))
- Adding a shell.nix so you can do nix-shell to work on this repo ([`57dfa5a`](https://github.com/chemelli74/aioamazondevices/commit/57dfa5a40ada28cf9ce2eb78b63d212a042017b5))


## v0.7.0 (2024-10-08)

## v0.6.0 (2024-10-08)

### Bug fixes

- Restore .gitignore from main branch ([`1c620c5`](https://github.com/chemelli74/aioamazondevices/commit/1c620c5363cc610fed2ca76f6265175890b225b4))


### Features

- Rebase onto main ([`dc09f14`](https://github.com/chemelli74/aioamazondevices/commit/dc09f1451d0a9525abe0abc9541c294f2288724c))
- Updated logic to find form ([`8322efc`](https://github.com/chemelli74/aioamazondevices/commit/8322efcf15cfa307bf8ebf8152f93b4e775bff2d))


## v0.5.1 (2024-10-08)

### Bug fixes

- Removed .idea directory - was accidently committetd ([`716b221`](https://github.com/chemelli74/aioamazondevices/commit/716b221d2082880a88767f367db3a1676a99371d))


## v0.5.0 (2024-10-08)

### Features

- Adding commitlint hook ([`96d9fc4`](https://github.com/chemelli74/aioamazondevices/commit/96d9fc41341c0b13851a17622e99368c7a90f954))


## v0.4.0 (2024-10-08)

### Features

- Modified output functionality ([`141e57a`](https://github.com/chemelli74/aioamazondevices/commit/141e57a9d9145bb4ec5f6ff484336c3f82cec083))


## v0.3.0 (2024-10-08)

### Features

- Update gitignore information for pycharm ([`8701548`](https://github.com/chemelli74/aioamazondevices/commit/8701548d2a06c8c9ded7cc6d277a0bcb4905c832))
- Device registration ([`d66a054`](https://github.com/chemelli74/aioamazondevices/commit/d66a05462f16caa35e94532301a42f519922354c))


## v0.2.0 (2024-10-03)

### Features

- Save html response code to disk ([`2c54b4b`](https://github.com/chemelli74/aioamazondevices/commit/2c54b4b5db16e9cb706cef47a98112c2ba0101fc))


### Build system

- Bump pytest from 8.3.2 to 8.3.3 ([`75abdc5`](https://github.com/chemelli74/aioamazondevices/commit/75abdc5d7095ee656d4f3acf562e2b3c43bb4239))
- Bump tiangolo/issue-manager from 0.5.0 to 0.5.1 ([`f8a4c86`](https://github.com/chemelli74/aioamazondevices/commit/f8a4c86709e151b355be20cc1d786649a4a28ddf))
- Bump wagoid/commitlint-github-action from 6.1.1 to 6.1.2 ([`fb8156c`](https://github.com/chemelli74/aioamazondevices/commit/fb8156c99bc31f2ace979b3532f05a4af9dae84d))
- Bump httpx from 0.27.0 to 0.27.2 ([`18fe00f`](https://github.com/chemelli74/aioamazondevices/commit/18fe00f07108829463256851ba18bb6d4bef269a))
- Bump wagoid/commitlint-github-action from 6.0.2 to 6.1.1 ([`dbb2d2e`](https://github.com/chemelli74/aioamazondevices/commit/dbb2d2ef32005930d12beb2168b8f7280128b5a8))
- Bump orjson from 3.10.6 to 3.10.7 ([`8652e0d`](https://github.com/chemelli74/aioamazondevices/commit/8652e0dd50ce8fee3406da575691ae9247152133))
- Bump wagoid/commitlint-github-action from 6.0.1 to 6.0.2 ([`4ea8e37`](https://github.com/chemelli74/aioamazondevices/commit/4ea8e37fab352aed837fe90dd73d7609d6914eee))
- Bump snok/install-poetry from 1.3.4 to 1.4.1 ([`6d448c4`](https://github.com/chemelli74/aioamazondevices/commit/6d448c4367141025986f651986e3e84babac3562))
- Bump pytest from 8.3.1 to 8.3.2 ([`4e95b0c`](https://github.com/chemelli74/aioamazondevices/commit/4e95b0ceb3192ffb30ee2b42bb45786a657f1e17))
- Bump pytest from 8.2.2 to 8.3.1 ([`3d9958a`](https://github.com/chemelli74/aioamazondevices/commit/3d9958a6bf5e3943f1daee0746f95434388d7ad7))
- Bump orjson from 3.10.5 to 3.10.6 ([`afd2a6a`](https://github.com/chemelli74/aioamazondevices/commit/afd2a6afe617eb150866941b0c98fbdb43f03a18))
- Bump certifi from 2024.6.2 to 2024.7.4 ([`585a3c1`](https://github.com/chemelli74/aioamazondevices/commit/585a3c126fd6bc8047ffd16c2a582ed64a3424fd))
- Bump orjson from 3.10.3 to 3.10.5 ([`1ce4a95`](https://github.com/chemelli74/aioamazondevices/commit/1ce4a95a57f71327194803dfa8d014384bf18f71))


## v0.1.1 (2024-05-22)

### Bug fixes

- Force country code lower case ([`8951bf9`](https://github.com/chemelli74/aioamazondevices/commit/8951bf93c9f80e3fa5a6da23fcaeceb71ca457e2))


### Build system

- Bump pytest from 8.2.0 to 8.2.1 ([`404fe7f`](https://github.com/chemelli74/aioamazondevices/commit/404fe7fbc195d653437f60ec4db651cac69af82b))


## v0.1.0 (2024-05-07)

### Features

- First coding ([`a407a5e`](https://github.com/chemelli74/aioamazondevices/commit/a407a5e66d48ba4ea6307a5fd161ab8397f7b54b))


### Build system

- Bump pytest from 8.1.1 to 8.2.0 ([`025f860`](https://github.com/chemelli74/aioamazondevices/commit/025f8603fe123514f5b967138133871160db60c2))


## v0.0.0 (2024-04-24)

### Build system

- Cleanup ([`1828b57`](https://github.com/chemelli74/aioamazondevices/commit/1828b57f314940c2679d700dad5950c359d0aeaf))
- Bump codecov/codecov-action from 3 to 4 ([`552b4d9`](https://github.com/chemelli74/aioamazondevices/commit/552b4d9f1d80b59f05c65681da13ab84d9a9145e))
- Bump pytest-cov from 3.0.0 to 5.0.0 ([`4834921`](https://github.com/chemelli74/aioamazondevices/commit/48349214aadf5309bb671a8abd6ad3b6c2ff676b))
- Bump pytest from 7.4.4 to 8.1.1 ([`9e12952`](https://github.com/chemelli74/aioamazondevices/commit/9e12952a785f269437d33f65eba0481481a3d075))
- Mypy and prettier fixes ([`e9a1903`](https://github.com/chemelli74/aioamazondevices/commit/e9a1903d9cace7984b264dad44586f4b4bb53e46))
- Configure base tools ([`ff0481b`](https://github.com/chemelli74/aioamazondevices/commit/ff0481be810f5c7a10265ad86e7299d6d023b727))
