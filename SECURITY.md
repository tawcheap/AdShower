# Security policy

AdShower runs on websites you switch it on for, so security reports are taken seriously.

## Reporting a vulnerability

Please **do not open a public issue** for a security problem. Use GitHub's private
"Report a vulnerability" (Security tab → Advisories) on this repository, and include the steps to reproduce.
I aim to answer within 7 days.

## What is in scope

- Anything that lets a web page (or another extension) make AdShower do something the user did not ask for:
  reading or changing data on other sites, starting the picker, triggering list updates, reading stored picks.
- Anything that makes AdShower break the page it runs on, beyond hiding content.
- Remote code: AdShower downloads only plain-text filter data (EasyList) and never evaluates it as code.

## Design points

- Access to a site is requested one site at a time; it is given back when the site is switched off.
- Messages that start the picker or an update are accepted only from AdShower's own popup.
- No telemetry, no accounts, no data leaves the browser except the EasyList download. See [PRIVACY.md](PRIVACY.md).
