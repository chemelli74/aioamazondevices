# aioamazondevices

<p align="center">
  <a href="https://github.com/chemelli74/aioamazondevices/actions/workflows/ci.yml?query=branch%3Amain">
    <img src="https://img.shields.io/github/actions/workflow/status/chemelli74/aioamazondevices/ci.yml?branch=main&label=CI&logo=github&style=flat-square" alt="CI Status" >
  </a>
  <a href="https://codecov.io/gh/chemelli74/aioamazondevices">
    <img src="https://img.shields.io/codecov/c/github/chemelli74/aioamazondevices.svg?logo=codecov&logoColor=fff&style=flat-square" alt="Test coverage percentage">
  </a>
</p>
<p align="center">
  <a href="https://docs.astral.sh/uv/">
    <img src="https://img.shields.io/badge/packaging-uv-2A5BFF?style=flat-square" alt="uv">
  </a>
  <a href="https://github.com/ambv/black">
    <img src="https://img.shields.io/badge/code%20style-black-000000.svg?style=flat-square" alt="black">
  </a>
  <a href="https://pypi.org/project/prek/">
    <img src="https://img.shields.io/badge/prek-enabled-brightgreen?style=flat-square" alt="prek">
  </a>
</p>
<p align="center">
  <a href="https://pypi.org/project/aioamazondevices/">
    <img src="https://img.shields.io/pypi/v/aioamazondevices.svg?logo=python&logoColor=fff&style=flat-square" alt="PyPI Version">
  </a>
  <a href="https://pypi.org/project/aioamazondevices/">
    <img src="https://img.shields.io/pypi/pyversions/aioamazondevices.svg?style=flat-square&amp;logo=python&amp;logoColor=fff" alt="Supported Python versions">
  </a>
  <img src="https://img.shields.io/pypi/l/aioamazondevices.svg?style=flat-square" alt="License">
</p>

---

**Source Code**: <a href="https://github.com/chemelli74/aioamazondevices" target="_blank">https://github.com/chemelli74/aioamazondevices </a>

---

Python library to control Amazon devices

## Installation

Install this via pip (or your favourite package manager):

`pip install aioamazondevices`

## Test

Run the test script from a source checkout with its dependencies installed:

```sh
python library_test.py --help
python library_test.py --email user@example.com
```

For a new login, the script prompts for the password and one-time password (OTP)
without terminal echo. It requires an interactive terminal that supports hidden
input. Passwords and OTP codes are no longer accepted as command-line options or
JSON configuration fields. Do not put them in shell history, configuration files,
or logs.

Without `--test`, the script authenticates, retrieves device information, prints
summary counts and starts HTTP/2 processing. Press Ctrl+C to exit. With `--test`,
it can perform real device actions (including changing volume, playing audio,
sending announcements and executing routines). Only use this option with devices
and actions you intend to test. Omitted individual test flags default to enabled
when `--test` is selected.

### Configuration file

Use `python library_test.py --configfile library_test.json` to explicitly load a
JSON configuration. Command-line options take precedence. The file is not loaded
automatically. For example, to enable only the speech test:

```json
{
  "email": "user@example.com",
  "single_device_name": "My test device",
  "test": true,
  "tests": {
    "01_test_volume": false,
    "02_test_speak": true,
    "03_test_announcement": false,
    "04_test_sound": false,
    "05_test_info_skill": false,
    "06_test_music": false,
    "07_test_text_command": false,
    "08_test_skill": false,
    "09_test_media_controls": false,
    "10_test_routines": false
  }
}
```

The supported options are:

| Command-line option             | JSON key              | Purpose                                |
| ------------------------------- | --------------------- | -------------------------------------- |
| `--email`, `-e`                 | `email`               | Login email address                    |
| `--single_device_name`, `-sdn`  | `single_device_name`  | Single test device                     |
| `--cluster_device_name`, `-cdn` | `cluster_device_name` | Test speaker group                     |
| `--routine_name`, `-rn`         | `routine_name`        | Exact routine name                     |
| `--test`, `-t`                  | `test`                | Enable device test actions             |
| `--login_data_file`, `-ld`      | `login_data_file`     | Explicit login data input file         |
| `--save-login-data`             | `save_login_data`     | New login data output file             |
| `--diagnostics-dir`             | `diagnostics_dir`     | Existing private diagnostics directory |
| `--configfile`, `-cf`           | —                     | Explicit JSON configuration file       |
| —                               | `tests`               | Individual test flags                  |

JSON option values must be strings, except `test` and the individual `tests`
flags, which must be booleans. Unknown keys and incorrect types are rejected.
Configuration and login data JSON files are limited to 1 MiB. Although configuration
files must not contain credentials, email addresses, device names, routine names
and paths may still be private.

### Optional login data persistence

Login data is not automatically saved or loaded from a default cache. To reuse a
login, explicitly request a new output file and later select that file as input.
For example, on Linux or WSL, using a private directory on the Linux filesystem:

```sh
mkdir -m 700 "$HOME/.aioamazondevices-private"
python library_test.py --email user@example.com \
  --save-login-data "$HOME/.aioamazondevices-private/login.json"
python library_test.py \
  --login_data_file "$HOME/.aioamazondevices-private/login.json"
```

Login files contain sensitive authentication tokens and cookies in plaintext JSON,
not an encrypted credential store. Protect them as credentials. The optional
persistent file features require POSIX ownership and permissions: the immediate
parent directory and input file must be owned by the current user with no group
or other permissions (normally directory mode `0700` and file mode `0600`). Input
files must be regular files with one hard link; final symlinks are rejected. New
files are created exclusively with mode `0600` and never overwrite existing files.
Use trusted parent directories and a filesystem that enforces these permissions.
Native Windows is not supported for these optional persistent file features;
WSL users should prefer their Linux home directory over Windows-mounted drives.

To explicitly save a new login snapshot when reusing an existing file, specify
both `--login_data_file` and `--save-login-data` with different paths. The script
saves the login result at authentication time, not continuously on token refresh
or shutdown. It does not silently fall back to password login if stored data is
invalid. Remove obsolete files securely according to your storage environment.
Never commit or share login files. Older credential or diagnostic dumps are not
automatically removed; review them privately and revoke exposed credentials or
sessions as appropriate.

### Optional HTTP diagnostics

The standalone script disables Python logging and does not dump HTTP responses.
To explicitly save limited HTTP metadata, use an existing private directory:

```sh
mkdir -m 700 "$HOME/.aioamazondevices-diagnostics"
python library_test.py --email user@example.com \
  --diagnostics-dir "$HOME/.aioamazondevices-diagnostics"
```

The directory must satisfy the same POSIX ownership and permission requirements.
Each diagnostic file has a generated `http-*.json` name and contains only an HTTP
status code and a validated origin, for example:

```json
{
  "status": 200,
  "origin": "https://alexa.amazon.com"
}
```

No response bodies, headers, cookies, URL paths or query strings are included in
these files. This is not a full HTTP trace. Metadata, console output and device
names may still be sensitive; review before sharing. The script uses temporary
settings storage and attempts to close its clients and background processing on
normal exit or cancellation. Forced termination cannot guarantee cleanup.

## Security and integration notes

### Authentication and storage

- `AmazonEchoApi` copies supplied `login_data`; do not rely on mutations of the
  original dictionary to persist refreshed authentication data. Login methods
  return live session data. Take a separate copy before persisting a snapshot,
  and arrange persistence of refreshed data explicitly in the consuming app.
- Interactive login clears the library's password reference after the credential
  phase or on failure. A new interactive attempt requires a new instance with
  credentials. This is not a guarantee of physical memory erasure, nor does it
  remove references held by the caller or HTTP stack.
- The API settings file stores only the default device identifier and uses a
  temporary file followed by replacement. Supply a trusted settings directory.
  This is not an encrypted storage mechanism or a guarantee of crash durability.

### Transport and diagnostics

- Use trusted caller-owned `aiohttp.ClientSession` and `httpx.AsyncClient` instances
  with TLS certificate verification enabled. Disable environment-derived proxy
  settings (`trust_env=False`) unless explicitly required and trusted. Do not use
  untrusted transports, middleware, authentication hooks or tracing callbacks.
- Requests are restricted to recognized HTTPS Amazon service hosts and validated
  service roles. Redirects are checked before following them; arbitrary redirects
  and credential forwarding to unrelated origins are not supported. The library
  cannot secure a caller-supplied transport that bypasses these checks.
- For HTTP/2 push processing, enable HTTP/2 on the HTTPX client and configure
  timeouts appropriate for long-lived streams (the API documents `timeout=None`).
  Stop processing with `await api.stop_http2_processing()` before closing the
  caller-owned clients. AVS events and directives require identity encoding and
  the library bounds its own response/parser buffers to 512 KiB; these are not
  global memory limits.
- `AmazonSaveDataConfig.callback` retains its four-argument signature (output path,
  diagnostic data, target identifier, content type). HTTP diagnostics now supply
  JSON containing only `status`, a validated origin as target, and
  `application/json` as content type. Callbacks must not expect raw response data
  and should treat even this reduced metadata as private.
- Normal API return values still contain user data, including device identifiers,
  media information, history, schedules and authentication material. Reduced
  library logging and field-based scrubbing do not sanitize arbitrary text or
  logs produced by consuming applications or dependencies.

### Compatibility and limitations

- Stricter input and response validation can reject previously accepted malformed
  values. In particular, volume values must be integers in range, communication
  switches require booleans, drop-in writes require the existing enum, and restart
  and communication path identifiers use a restricted character alphabet.
- Invalid response envelopes may fail an update or retain previous cached data;
  malformed individual entries may be skipped. Cached values are not proof of
  current device state or permissions, and a valid but incomplete response can
  still replace previously known data.
- Zone-less sensor sample timestamps are interpreted as UTC. Structured sensor
  values and nested routine operations are not exhaustively validated. Media
  artwork URLs are returned as strings; consumers must validate them before use.
- RFC recurrence rules are limited to 16 rules per notification, 512 characters per
  RFC rule and 24 daily time combinations per rule. Supported RFC frequencies are
  daily, weekly, monthly and yearly. These limits do not guarantee a maximum
  computation time. Existing local time and daylight saving behavior remains.
- Stored cookie data uses the existing flat format and cannot reconstruct every
  original cookie scope. Regional login, AVS and device compatibility depend on
  Amazon's services and require real-world verification. Passing automated tests
  does not establish complete security or live compatibility.

## Known Issues & Limitations

See [wiki](https://github.com/chemelli74/aioamazondevices/wiki/Known-Issues-and-Limitations)

## Unknown device type

See [wiki](https://github.com/chemelli74/aioamazondevices/wiki/Unknown-Device-Types)

## Roadmap

See [wiki](https://github.com/chemelli74/aioamazondevices/wiki/Roadmap)

## Contributors ✨

Thanks goes to these wonderful people ([emoji key](https://allcontributors.org/docs/en/emoji-key)):

<!-- prettier-ignore-start -->
<!-- readme: contributors -start -->
<table>
	<tbody>
		<tr>
            <td align="center">
                <a href="https://github.com/chemelli74">
                    <img src="https://avatars.githubusercontent.com/u/57354320?v=4" width="100;" alt="chemelli74"/>
                    <br />
                    <sub><b>Simone Chemelli</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/jamesonuk">
                    <img src="https://avatars.githubusercontent.com/u/1040621?v=4" width="100;" alt="jamesonuk"/>
                    <br />
                    <sub><b>jameson_uk</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/jeeftor">
                    <img src="https://avatars.githubusercontent.com/u/6491743?v=4" width="100;" alt="jeeftor"/>
                    <br />
                    <sub><b>Jeef</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/francescolf">
                    <img src="https://avatars.githubusercontent.com/u/14892143?v=4" width="100;" alt="francescolf"/>
                    <br />
                    <sub><b>Francesco Lo Faro</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/ivanfmartinez">
                    <img src="https://avatars.githubusercontent.com/u/677001?v=4" width="100;" alt="ivanfmartinez"/>
                    <br />
                    <sub><b>Ivan F. Martinez</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/alepee">
                    <img src="https://avatars.githubusercontent.com/u/205357?v=4" width="100;" alt="alepee"/>
                    <br />
                    <sub><b>Antoine Lépée</b></sub>
                </a>
            </td>
		</tr>
		<tr>
            <td align="center">
                <a href="https://github.com/BoBiene">
                    <img src="https://avatars.githubusercontent.com/u/23037659?v=4" width="100;" alt="BoBiene"/>
                    <br />
                    <sub><b>Bo Biene</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/danielbrunt57">
                    <img src="https://avatars.githubusercontent.com/u/49846893?v=4" width="100;" alt="danielbrunt57"/>
                    <br />
                    <sub><b>Daniel</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/eyadkobatte">
                    <img src="https://avatars.githubusercontent.com/u/16541074?v=4" width="100;" alt="eyadkobatte"/>
                    <br />
                    <sub><b>Eyad Kobatte</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/AzonInc">
                    <img src="https://avatars.githubusercontent.com/u/11911587?v=4" width="100;" alt="AzonInc"/>
                    <br />
                    <sub><b>Flo</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/lchavezcuu">
                    <img src="https://avatars.githubusercontent.com/u/22165856?v=4" width="100;" alt="lchavezcuu"/>
                    <br />
                    <sub><b>Luis Chavez</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/lonlazer">
                    <img src="https://avatars.githubusercontent.com/u/19411776?v=4" width="100;" alt="lonlazer"/>
                    <br />
                    <sub><b>Léon</b></sub>
                </a>
            </td>
		</tr>
		<tr>
            <td align="center">
                <a href="https://github.com/maxmati">
                    <img src="https://avatars.githubusercontent.com/u/509560?v=4" width="100;" alt="maxmati"/>
                    <br />
                    <sub><b>Mateusz Nowotyński</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/stefan-schweiger">
                    <img src="https://avatars.githubusercontent.com/u/3532342?v=4" width="100;" alt="stefan-schweiger"/>
                    <br />
                    <sub><b>Stefan Schweiger</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/uholland">
                    <img src="https://avatars.githubusercontent.com/u/133651?v=4" width="100;" alt="uholland"/>
                    <br />
                    <sub><b>Uwe Holland</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/tronikos">
                    <img src="https://avatars.githubusercontent.com/u/9987465?v=4" width="100;" alt="tronikos"/>
                    <br />
                    <sub><b>tronikos</b></sub>
                </a>
            </td>
		</tr>
	<tbody>
</table>
<!-- readme: contributors -end -->
<!-- prettier-ignore-end -->

This project follows the [all-contributors](https://github.com/all-contributors/all-contributors) specification. Contributions of any kind welcome!

## Credits

This package was created with
[Copier](https://copier.readthedocs.io/) and the
[browniebroke/pypackage-template](https://github.com/browniebroke/pypackage-template)
project template.
