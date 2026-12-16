<a id="readme-top"></a>

<div align="center">

# Market Matchup

**Search once. See both carts.**

A web app that searches Trader Joe's and Vons for the same grocery item and compares the prices side by side.

[Run it](#getting-started) · [Usage](#usage) · [Known limits](#known-limits) · [Report a bug](https://github.com/AvocadoGG1/tj-vs-vons/issues/new)

</div>

![Market Matchup comparing greek yogurt at both stores, with the cheaper one marked](docs/screenshot.png)

*Sample products and prices, not real store data.*

<details>
<summary>Table of contents</summary>

1. [About the project](#about-the-project)
2. [Built with](#built-with)
3. [Getting started](#getting-started)
4. [Usage](#usage)
5. [Known limits](#known-limits)
6. [Browser profile mode](#browser-profile-mode)
7. [Run the tests](#run-the-tests)
8. [Contributing](#contributing)
9. [Contact](#contact)
10. [Acknowledgments](#acknowledgments)

</details>

## About the project

Type in a grocery item and Market Matchup looks it up at both stores, then pairs up the products that match.

- **Side-by-side prices** with the cheaper product marked
- **Unit prices** when the store lists them
- **Direct links** to each product page
- **Nothing hidden:** products found at only one store still show up, and so do search errors

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Built with

[![Python][python-badge]][python-url]
[![Flask][flask-badge]][flask-url]
[![Playwright][playwright-badge]][playwright-url]
[![Selenium][selenium-badge]][selenium-url]
[![Beautiful Soup][bs4-badge]][bs4-url]

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Getting started

You need Python 3.10 or later. These steps are for Windows PowerShell.

1. Get the code:
   ```powershell
   git clone https://github.com/AvocadoGG1/tj-vs-vons.git
   cd tj-vs-vons
   ```
2. Create a virtual environment:
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
3. Install what it needs:
   ```powershell
   pip install -r requirements.txt
   python -m playwright install chromium
   ```
4. Start the app:
   ```powershell
   python app.py
   ```
5. Open `http://127.0.0.1:5000`.

`.\run-app.ps1` does steps 2 to 4 for you.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Usage

1. Search for an item, such as `greek yogurt` or `almond milk`.
2. Compare the matches. A **Cheaper** label marks the lower price when both stores list one.
3. Open **Additional single-store results** to see products without a match.

If a store blocks the search, use its **Open store search** link to look there yourself.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Known limits

- **Trader Joe's often blocks automated searches.** When that happens, the app says so and links to the store's own search.
- **Vons searches sometimes fail.** Searching again can fix it.
- **Site changes can break it.** The app reads both stores' websites, so it may need updates when they change.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Browser profile mode

This mode is off by default. If Trader Joe's keeps blocking your searches, you can let the app open the site in your own Chrome or Edge profile.

> [!WARNING]
> This gives the app your real browser profile, including its cookies and saved logins.

If that browser is already open, the app makes a temporary copy of the profile and deletes it when the search finishes.

To use your profile only after a block, run `$env:TJ_AUTO_SELENIUM_PROFILE = "1"` before you start the app.

To use it for every Trader Joe's search:

```powershell
$env:TJ_USE_SELENIUM_PROFILE = "1"
$env:TJ_BROWSER = "chrome"
$env:TJ_USER_DATA_DIR = "$env:LOCALAPPDATA\Google\Chrome\User Data"
$env:TJ_PROFILE_DIR = "Default"
$env:TJ_MANUAL_WAIT_SECONDS = "15"
python app.py
```

| Setting | What it does |
| --- | --- |
| `TJ_AUTO_SELENIUM_PROFILE` | `1` tries your profile after Trader Joe's blocks a search |
| `TJ_USE_SELENIUM_PROFILE` | `1` uses your profile for every Trader Joe's search |
| `TJ_BROWSER` | `chrome` or `edge` |
| `TJ_USER_DATA_DIR` | The browser's user data folder, not the profile folder inside it. Setting this also turns the mode on |
| `TJ_PROFILE_DIR` | The profile folder name, usually `Default` or `Profile 1` |
| `TJ_MANUAL_WAIT_SECONDS` | How long the browser waits so you can solve a challenge or close a banner |
| `TJ_HEADLESS` | `1` hides the browser window. This is experimental, so leave it unset for normal use |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Run the tests

```powershell
python -m unittest discover -s tests
```

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Contributing

1. Create a branch: `git checkout -b feature/your-change`
2. Commit your change: `git commit -m "Describe your change"`
3. Push it: `git push origin feature/your-change`
4. Open a pull request into `main`

Found a bug or have an idea? [Open an issue](https://github.com/AvocadoGG1/tj-vs-vons/issues).

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Contact

Andrew Garcia Leopold - [@AvocadoGG1](https://github.com/AvocadoGG1) - [andrewleopold.com](https://andrewleopold.com)

Project link: [github.com/AvocadoGG1/tj-vs-vons](https://github.com/AvocadoGG1/tj-vs-vons)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Acknowledgments

- [Best-README-Template](https://github.com/othneildrew/Best-README-Template)
- [Shields.io](https://shields.io)

This project isn't affiliated with Trader Joe's or Vons.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- Badge images and links -->
[python-badge]: https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white
[python-url]: https://www.python.org
[flask-badge]: https://img.shields.io/badge/Flask-3BABC3?style=for-the-badge&logo=flask&logoColor=white
[flask-url]: https://flask.palletsprojects.com
[playwright-badge]: https://img.shields.io/badge/Playwright-2EAD33?style=for-the-badge
[playwright-url]: https://playwright.dev/python/
[selenium-badge]: https://img.shields.io/badge/Selenium-43B02A?style=for-the-badge&logo=selenium&logoColor=white
[selenium-url]: https://www.selenium.dev
[bs4-badge]: https://img.shields.io/badge/Beautiful_Soup-4B5563?style=for-the-badge
[bs4-url]: https://www.crummy.com/software/BeautifulSoup/
