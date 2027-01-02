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

Test the library with:

`python library_test.py`

The script accept command line arguments or a library_test.json config file:

```json
{
  "email": "<my_address@gmail.com>",
  "password": "<my_password>",
  "single_device_name": "<my_device_name>",
  "cluster_device_name": "<my_everywhere_group>",
  "routine_name": "<my_routine_name>",
  "login_data_file": "out/login_data.json",
  "test": true,
  "tests": {
    "01_test_volume": false,
    "02_test_speak": true,
    "03_test_announcement": false,
    "04_test_sound": true,
    "05_test_info_skill": false,
    "06_test_music": false,
    "07_test_text_command": false,
    "08_test_skill": false,
    "09_test_media_controls": false,
    "10_test_routines": false
  }
}
```

## Optional smart-home change notifications

Consumers that only need smart-home state invalidations can pass an asynchronous
callback as the keyword-only argument `on_smart_home_change` to
`start_http2_processing`. The callback receives an endpoint identifier for a
valid smart-home change, or `None` when the push connection opens or reconnects.
The consumer must fetch authoritative state itself and should debounce repeated
invalidations. This mode does not dispatch the normal device, sensor, media or
notification updates and does not perform their reconnect resync. Omitting the
callback preserves the existing behavior. Stop HTTP/2 processing before changing
the callback or mode.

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
                <a href="https://github.com/mnhr">
                    <img src="https://avatars.githubusercontent.com/u/6426532?v=4" width="100;" alt="mnhr"/>
                    <br />
                    <sub><b>Owada Munehiro</b></sub>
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
                <a href="https://github.com/WaldenL">
                    <img src="https://avatars.githubusercontent.com/u/7796467?v=4" width="100;" alt="WaldenL"/>
                    <br />
                    <sub><b>Walden Leverich</b></sub>
                </a>
            </td>
            <td align="center">
                <a href="https://github.com/midsummerred32">
                    <img src="https://avatars.githubusercontent.com/u/70781465?v=4" width="100;" alt="midsummerred32"/>
                    <br />
                    <sub><b>midsummerred32</b></sub>
                </a>
            </td>
		</tr>
		<tr>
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
