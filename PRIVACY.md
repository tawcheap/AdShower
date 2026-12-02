# AdShower privacy policy

*Last updated: 2026-11-21.*

**AdShower collects no data.** It has no analytics, no telemetry, no accounts and no server of its own.

## What it reads

On a site you have switched on, AdShower reads the page's structure (elements, class names, sizes, text of short labels such as "Sponsored") to find ads. This happens **inside your browser** and nothing from the page is sent anywhere.

## What it stores (on your device only)

In the browser's extension storage (`chrome.storage.local`):

- the list of sites you switched on, and your settings;
- the ad / not-an-ad selections you made with the picker or typed into the options page, per site;
- the downloaded EasyList filter list (indexed).

Remove the extension, or its site data, and all of it is deleted. None of it is synced or uploaded.

## What it sends over the network

Only this: to update its filter list, AdShower downloads **EasyList** from `https://easylist.to` (and, if that fails, from the EasyList folder on `https://raw.githubusercontent.com`) when its copy has expired (about every 4 days, as the list itself says). AdShower asks the server "has it changed?" first, so an unchanged list costs almost nothing. The request contains no information about you or the sites you visit. As with any web request, those servers can see your **IP address and browser version**, and their own privacy policies apply.

## Diagnostics

"Copy diagnostics" in the popup puts a report on **your clipboard when you click it**. It lists tag names, ids, classes, sizes and rule names of the ads on the page, plus your settings and your browser version. It contains no page text, no links and no host name, and nothing is sent anywhere unless you paste it into a bug report yourself.

## What it does not do

- It does **not** block ads or trackers. Ads and trackers on a page load exactly as they normally would; AdShower only changes what you see. It is not a privacy tool.
- It does not click ads, load extra ads, or modify ad content.
- It does not run remote code. The only thing downloaded is plain-text filter data.

## Permissions

Access to a site is requested **one site at a time**, when you switch that site on. Other permissions are listed, with reasons, in the [README](README.md#permissions).

## Contact

Open an issue in the project repository: https://github.com/tawcheap/AdShower.
For security problems, see [SECURITY.md](SECURITY.md).
