# Dealer Revenue Rescue @VERSION@

Print your deal paperwork when the DMS, CRM or internet is down.

A small Windows app a dealership sets up ahead of time on one PC. On the
bad day, staff walk each retail or lease deal through it, a manager
certifies the numbers, and the store prints the deal on its own forms and
blank letter paper. No AI. No internet connection. A fresh install holds
no dealer name, fee or rate.

## What changed in 1.3.0

- **Every state's tax and registration from the buyer's ZIP.** All 50
  states and the District of Columbia now ship a built-in table. On a
  retail or lease deal, the buyer's registration ZIP fills the state and
  local tax rate and the title, registration and plate fees, each from
  the state's own published source. Where a ZIP crosses a local tax
  line, the clerk picks the area; the app never picks.
- **The certifier confirms or overrides each nuance.** A rule with an
  exception, a fee that turns on a fact, or a typed number that differs
  from the table becomes a line in the certify step. The certifier
  confirms it or types the right amount, by name. A changed answer voids
  the certification, the same as any other edit.
- **Out-of-state buyers.** When the buyer registers the car in another
  state, the deal asks how the car leaves: shipped by a carrier with a
  bill of lading, driven out by the buyer, picked up for the buyer, or
  delivered by the dealer. The store's state rule for that answer sets
  the tax the store collects: none, its own rate, a fixed rate, or the
  buyer's home-state rate up to a cap. Each open question in the rule is
  a line for the certifier.
- **Exact trade-in credit.** Each state's trade-in rule is built in,
  including a credit on new vehicles only and Oklahoma's credit on one
  part of its tax.
- A store that typed its own rule sheet keeps it. Where the sheet and
  the built-in table differ, the certifier sees the difference.

## What changed in 1.2.0

- **The buyer's ZIP fills the county.** On a Florida store's retail or
  lease deal, a ZIP inside one county fills the county box. A ZIP that
  crosses a county line lists only those counties, and the clerk picks
  the one where the buyer registers the vehicle; the app never picks. A
  county the ZIP does not touch gets a warning line.
- **Florida county rates are built in.** At setup, a manager clicks a
  year to fill all 67 county surtax rates from the Florida DR-15DSS
  table, checks them and approves them by name. The 2026 table comes from
  the 2026 form. The 2027 table comes from that form plus the Florida
  Department of Revenue's notices of 20 November 2026 (Broward, Gadsden,
  Gilchrist and Gulf change on 1 January 2027); it will be checked
  against the 2027 form when the Department posts it.
- **Rates follow the calendar.** County rates change on 1 January. A
  deal dated in a year other than the loaded table's year cannot be
  certified until a manager loads that year's table. Rates typed by hand
  work as before. Your setup math check stays passed unless your check
  deal's county rate changed.

## What changed in 1.1.0

- **Any printer Windows can print to.** The app now draws each page
  through the printer's own Windows driver, the way any Windows program
  prints. Before, it sent a PDF file straight to the printer, so only
  printers that read PDF themselves could print. Pre-printed form stock
  and impact printers remain a custom setup: contact Now is Late.
- **More state tax shapes.** Setup has five new optional questions for
  retail deals: an extra tax on a dollar range of the price, a state rate
  set by the selling price, vehicle classes with their own rate, a least
  tax per deal, and tax on the state's own value for the vehicle (typed
  on the deal from the state's lookup). Blank answers change nothing; an
  existing setup keeps its approval and its math check.
- **"Don't lose or forget your PIN."** The first-admin screen and the
  guides say it plainly. Re-installing does not reset a PIN; if every
  admin forgets, IT resets the accounts file (see the admin guide).
- **Support.** There is no support line. Report bugs as GitHub issues.
  Setup help is a paid service from Now is Late, Inc.

## What changed in 1.0.3

- Restoring the backup the installer makes before each install now
  works. Before, a restore from a zip inside the store folder stopped
  partway and left the app empty; the data stayed safe in the folder
  beside the store. A backup restored from a USB stick was not affected.
- The README corrects four points: one demo form ships, the installer
  runs the release's own tests, PINs have no minimum length or lockout,
  and the audit log is a plain file.

## What changed in 1.0.2

- The installer refuses any file in the unzipped folder that its
  manifest does not list, and names each one. Before, it checked only
  the listed files.
- The installer copies only the program files the manifest lists.
- The README has a section for IT approvers: what the installer runs,
  plain-text data files, unencrypted backups, the copy a restore keeps,
  printing through Windows, and no automatic update.

## What changed in 1.0.1

- The setup network check's description now says exactly what it does:
  one lookup of this PC's own name, only when you press "Run network
  check". It opens no connection. The code did not change.
- The install guides give the PowerShell command that checks the zip's
  SHA-256. That check is the only proof the zip came from this project.
- A `NOTICE` file names the copyright holder, Now is Late, Inc.
- The installer records in `app\install.json` whether its tests ran.

## Download

`DealerRevenueRescue-@VERSION@.zip`, below.

SHA-256: `@SHA256@`

Check it before you install. In PowerShell:

    Get-FileHash .\DealerRevenueRescue-@VERSION@.zip -Algorithm SHA256

The zip is reproducible: the same commit builds the same bytes on
Windows and on Linux, and this release was refused unless both matched.

## Install

Follow `READ-ME-FIRST.txt` inside the zip (the same steps as
`docs/SETUP-ONE-PC.md`). In short: install Python 3.10 or newer, extract
the zip, double-click `INSTALL.cmd`. The installer checks every file,
runs the release's test suite on that PC, and installs to
`C:\DealerRevenueRescue`.

## Before you rely on it

- **Any printer Windows can print to,** on plain 8.5 x 11 paper.
- **Run the practice drill on paper** before an outage. It is the store's
  own print test: every page prints SAMPLE.
- **Florida's tax rules are built in.** A store in another state answers
  the rule sheet in setup, and setup proves the answers against two of
  its own DMS deals before the app runs.
- Have your controller or accountant check the figures against your DMS.
  The software is provided "as is" under the Apache License 2.0.

Built by Now is Late, Inc. (nowislate.com).
