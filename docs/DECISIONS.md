# Locked design decisions

These decisions come from the build specification ("Dealer Paperwork MVP —
Build Specification"). They are settled. If one needs to change, change the
specification first, then the code — the code follows the spec, never the
other way round.

1. **Dealer-neutral. No dealer is pinned to this build.** Dealer identity
   (name, address, contact, licence, franchise), title-filing method, and
   all store fee amounts are entered by the user during setup (Step 0.2)
   and approved by a manager. A fresh install contains no dealer identity
   or fee values anywhere. Sample values in `config/sample_preset.json`
   and in the tests are test data only.
2. **Preset → edit → approve.** Everything the app needs to run a deal is a
   preset the dealer can see and edit. An approved preset set is the
   dealer's certified configuration; deals run only on the last approved
   set. Approval is a named act (approver + timestamp) and is recorded.
3. **The user certifies before anything prints clean.** Per deal, a named
   user is walked through entry, reviews the money worksheet, and
   certifies the calculations under their name and role. An uncertified
   deal can only be saved or printed as a watermarked DRAFT. Editing a
   certified deal's money, buyer, vehicle, or trade clears the
   certification.
4. **Windows only.** No Mac support. One Windows machine in the store
   hosts the app; workstations reach it over the store's local network;
   printing runs through the Windows print spooler on the host (tray
   selection and long-stock handling depend on it).
5. **Local network only. No internet dependency, no external
   connections.** No lender platforms, credit bureaus, EFS/ETR, DMS, CRM,
   or cloud services; no phone-home. The app must install, run, save, back
   up, and print with the internet disconnected. Customer data never
   leaves the building through this app.
6. **Repo handoff.** Delivery is this repository, handed to the dealer's
   IT team, who deploy it. Updates (tax tables, presets, form versions)
   arrive as deliberate release packages the IT team installs and the
   dealer approves — never silent pushes.
7. **The dealer handles legal and technical gates.** Legal review,
   security review, deployment, user accounts, and go-live approval are
   the dealer's and its IT team's responsibility. The app fits the
   dealer's FTC SOPs; it does not replace them.
8. **Deterministic calculation engine; no AI in the numbers.** The
   Florida retail engine implements the specification's 12-step order
   exactly, with the Section 9 sample fixture as an acceptance test
   ($26,199 taxable base → $1,571.94 state tax + $75.00 surtax =
   $1,646.94 total tax). Money is `Decimal`, rounded to cents at the
   steps the spec fixes.
9. **The dealer adds its own documents.** Upload, name, tick when it
   prints, click the spots, pick the fields, save into the pack. Fields
   come only from the deal's data list — a document can never invent its
   own math. The app populates dealer-supplied forms; it never composes
   contract language.
10. **Four items are flagged unverified in spec Section 16 — do not
    hard-code any of them:** surtax base when a trade drops the taxable
    base below $5,000; the plate-transfer fee ($4.10 vs $4.60 conflict);
    lease taxation of upfront amounts (gated the Build 2 lease path —
    RESOLVED by decision 13, Lane's 2026-11-02 ruling, which see);
    current-year revisions (DR-15DSS rates, HSMV forms, statutes must be
    re-pulled at build time). County surtax rates are preset data loaded
    from the current-year DR-15DSS, never hard-coded.
11. **Equipment is the user's responsibility.** The LAW-type long
    contract is extremely long; the setup wizard's equipment preflight
    requires a named user to attest, on the store's actual long stock,
    that the printer handles it. Setup does not complete past a printer
    that fails the preflight.
12. **All documents are letter size (2026-11-01, Stage 5).** Because
    of the migration to digital contracting, every document in the
    pack — the LAW retail installment contract included — is now
    standard 8.5x11 letter; there are no long contracts to print.
    This retires the long-stock machinery the earlier stages built
    around decision 11: the contract's separate long-stock document
    class, the setup tray assignment for long stock, the preflight's
    long-stock attestation (now: a letter test print the user attests
    prints the full page legibly — the named attestation itself stays
    mandatory), and the print pipeline's stock-loaded confirmation
    gate for the contract. The generic machinery stays — multi-tray
    printers, per-document tray/paper presets, and calibration are
    still real — and the confirmation callback remains available in
    the pipeline for a future special-stock document, but nothing in
    the standard pack is gated on it. Decision 11's principle stands:
    having the right printing equipment is the store's responsibility,
    proven by the preflight before an outage does.
13. **Lease tax is charged on the base monthly payment only (Lane,
    2026-11-02).** In a lease, nothing is taxed item-by-item. The
    Florida lease tax rule is one rule: tax = base monthly payment ×
    combined rate — the 6% state rate plus the buyer's
    residence-county surtax rate — applied to the FULL payment. Each
    lease payment is its own taxable transaction, so the retail
    engine's $5,000 surtax cap (spec Section 9, step 9) does NOT apply
    to leases and the lease engine must not inherit it. Fees,
    products, and every other capitalized amount are taxed only
    through the payment they sit inside, because they change the
    adjusted cap cost and therefore the payment; an amount collected
    at signing is worksheet arithmetic (first payment with its tax,
    plus entered upfront charges and any security deposit), never a
    second tax calculation. This ruling resolves the lease item in
    decision 10's unverified list: the Stage 6 lease path never needs
    an item-by-item ruling on the taxation of upfront amounts. It is
    confirmed in production data: two real DMS lease worksheets
    supplied 2026-11-02 show Monthly Tax at exactly the combined
    rate × the base payment, with the worksheets' own "Cap Taxes"
    line at 0.00 (the Stage 6 acceptance fixtures, now synthetic per
    decision 17). Related: the
    Florida rental surcharge (§212.0606, $2/day for the first 30
    days = $60) is handled as a dealer-entered capitalized fee line
    (a preset value on the lease preset, e.g. the worksheet's cap
    fees line) — the amount is preset data, never hard-coded.
14. **The electronic registration filing fee is taxed (Lane,
    2026-11-02).** The electronic filing fee is a dealer charge for a
    private tag service, not a government agency fee, so it belongs
    in the retail taxable base with the other step 3 taxable
    dealer-required charges — not added after tax at step 12. This
    supersedes the spec's original step-12 treatment of the fee
    (outside the tax lines, per the Section 9 fixture's "not used in
    the tax lines" wording) as implemented in the retail engine. The
    fee's face value is counted once, inside the gross price; the net
    effect on a deal's amount due is exactly the tax on the fee (6% ×
    $199 = $11.94 at the sample amount). Confirmed against production
    data: a real DMS used-vehicle retail worksheet (details kept with
    the project) reproduces exactly; a synthetic deal in the same
    layout stands as the engine's regression fixture (decision 17). The bare Section 9 acceptance fixture in
    decision 8 carries no tag fee in its inputs and is unchanged. The
    lease path is untouched: lease tax is charged on the payment
    (decision 13), so a capitalized fee there is taxed only through
    the payment it sits inside.
15. **Standalone island mode: direct-attached printer, no LAN
    required (Lane, 2026-11-02).** Printing goes through the local
    Windows spooler (printers.py), so a printer connected directly
    to the workstation (e.g. USB) is indistinguishable from a
    network printer to the app. A single workstation with a
    direct-attached printer is therefore a complete deployment: no
    LAN, no network trust, no shared printer. This is the
    ransomware-mode configuration raised by a pilot store's
    scenario (the store's network isolated or untrusted): the dealer
    designates the machine in its incident plan and keeps it
    clean. The LAN in the original design serves multi-workstation
    sharing only; it was never a dependency of the print path. No
    code change — this records a deployment fact the setup
    guidance should state plainly.
    Implementation note (2026-11-18): setup Step 0.1 still refused a
    PC with no store network address, which contradicted this
    decision. Step 0.1 now also offers "This computer runs by
    itself", recorded by name in the setup file. The plain-words
    guidance is `docs/SETUP-ONE-PC.md`.

16. **Full-page form images; JPEG-only intake for v1 (Lane,
    2026-11-02).** At setup, the dealer exports each blank form page
    once from the store's DocuSign template or Acrobat at 300 DPI.
    The document library stores one full-page JPEG image per form
    page, in page order; the dealer's source PDF does not remain
    a PDF inside the app for new documents. There is no PDF merge.
    The existing overlay writer composes each page itself: form
    image first, mapped values and required markings on top, one
    pass onto blank letter paper. JPEG-only intake is confirmed for
    v1. Placement coordinates, certification rules, the spooler
    print path and calculation engines retain their existing
    contracts. This supersedes the old proposed PDF-merge task.

17. **Open-source preparation: synthetic fixtures, Apache 2.0 (Lane,
    2026-11-03).** To keep the option of publishing the code, the
    repo holds no real deal, stock, store, or customer data. The real
    DMS worksheets that first proved the engines (two lease, one
    used retail) are replaced in the tests by synthetic deals in the
    same layout; every expected figure was recomputed by hand from
    the worksheet formulas, independently of the engine. The pilot
    store is not named. The license is Apache 2.0 (patent grant and
    no-warranty terms). Publication, if it happens, uses a fresh git
    history, because this repo's history still holds the original
    fixtures. Publishing itself and the product name remain open.

18. **Bootstrap disclaimer acceptance is the first audit entry (Lane,
    2026-11-12, recorded during the native safety build).** A fresh
    installation creates only its first admin identity before acceptance.
    Acceptance is recorded first; the bootstrap account-creation record
    follows with the original creation time. Preserve existing audit
    history on existing installations and IT recovery; never rewrite it
    to manufacture a new first entry. All work follows named acceptance.
19. **Separately supplied paper forms may be checked off (Lane,
    2026-11-12, recorded during the native safety build).** If a required
    packaging form is absent from the resolved app pack, show the missing
    item and permit a named acknowledgment of a separately supplied paper
    form. Record actor, time and the paper-form acknowledgment; printing
    a generated summary is never evidence that the actual form exists.
    Secure-stock forms remain manual originals, never substitutes printed
    by the app. No new forms are bundled by this ruling.
20. **Name and release: Dealership Revenue Rescue, open source plus a
    download (Lane, 2026-11-19).** The product is "Dealership Revenue
    Rescue", always paired with the line "Print your deal paperwork when
    the DMS is down." The short form "Revenue Rescue" names the window,
    the desktop shortcut, the install folder (`C:\RevenueRescue`) and the
    release zip. The Python package keeps its name, `dealerpaperwork`.
    Release 1.0.0 is published as a public repository with a fresh
    one-commit history (decision 17), plus a download on nowislate.com.
    The public tree is written by `scripts/public_tree.py`, which leaves
    out internal build notes and runs `scripts/scan_public_tree.py` with
    the private term list; CI runs the same export and scan on every
    change. The first print test runs on a Windows PC and printer the
    owner provides.
21. **Setup proves the math against the store's own DMS (Lane,
    2026-11-19).** Setup gains two steps before approval. Step 0.6: the
    store enters its own county surtax rates from the current DR-15DSS
    (typed as percents, one county per line), confirms the state rate,
    and says whether it writes leases; if it does, it enters the lessor
    and title holder. Step 0.7, "Check the math against your DMS": a
    manager types in one recent real finance deal from the store's DMS,
    and the DMS's own total sales tax, amount financed and monthly
    payment. The app runs that deal through the same code a deal runs,
    with the store's own fees and county rates, and shows each figure
    line by line, matching or different, to the cent. A store that
    leases does the same for one lease (base payment, monthly tax,
    monthly payment). Setup cannot finish until every figure matches,
    or a named manager records why not in a full sentence. That record
    is audit-logged (`setup_math_check_override`) and kept in the local
    setup file; it is tied to the exact figures, so a later fee, rate or
    entry change re-opens the check. The check deal carries no customer
    name, VIN or stock number, and never leaves the PC. Florida only
    at the time; decision 22 widens this to any US state. Found while building it: before this ruling no setup screen
    entered county rates or the lessor, so setup in the window could
    never finish and a lease could never start. Version stays 1.0.0,
    because nothing was released.
22. **Any US store sets up its own tax and tag rules; release waits for
    it (Lane, 2026-11-20).** Lane: "Hold the release for all states."
    Onboarding "should include their taxation and tag rules which would
    mean that while Florida is already done the process would make it
    available to any dealer in the United States." This replaces the
    Florida-only line in decision 21. Setup gains a step, "Your state's
    tax and tag rules": a rule sheet of plain questions (what tax the
    state charges on a vehicle sale, the state rate, whose address picks
    the local rate, local rates and any limit on them, a most-tax cap,
    trade-in credit, whether the rebate comes off before tax, which
    charges are taxed, title and plate fees, how a lease is taxed, and
    a required disclosure line). Florida is a built-in sheet and its
    answers do not change: every Florida figure must stay the same to
    the cent. No other state ships pre-filled, because that would claim
    a state's law no one has proven against a real worksheet; a state
    joins the built-in list only the way Florida did. A rule the sheet
    cannot say stops setup with a plain message, never a guess. The
    math check (decision 21) proves typed rules against the store's own
    DMS deals before the app runs. Lane, 2026-11-20 (card): a store
    with typed rules must match its DMS on two retail deals, one with a
    trade and one without, plus one lease if it leases, with no manager
    override. Florida keeps decision 21 as built. Version 1.0.0 is not released until this
    ships. The home paper test still stands.
23. **Name: Dealer Revenue Rescue, never shortened (Lane, 2026-11-19;
    recorded 2026-11-24).** Lane: "revenue rescue has some collisions in
    product names, so we have updated that to dealer revenue rescue."
    This amends decision 20. The product is "Dealer Revenue Rescue" in
    every window title, the desktop shortcut, the launcher, the install
    folder (`C:\DealerRevenueRescue`), the release zip
    (`DealerRevenueRescue-<version>.zip`) and the docs. The short form
    "Revenue Rescue" is retired. The job line means the DMS, CRM or
    internet is down; it reads "Print your deal paperwork when the DMS,
    CRM or internet is down." until the owner words it otherwise. The
    Python package keeps its name, `dealerpaperwork`. Lane, 2026-11-23:
    the public repository is renamed `dealer-revenue-rescue`. Version
    stays 1.0.0, because nothing was released.
24. **v1.0.0 ships without the owner's paper test (Lane, 2026-11-23).**
    The owner has no Windows PC. The Windows test on GitHub's Windows
    computers (install from the release zip, the full suite, the
    installed app driven screen by screen, a store's own contracts
    printed to PDF) stands in for the PC part of decisions 20 and 22.
    Paper on a laser printer is not proven before release. The README
    names the printer need (PDF direct print), and the store's own
    practice drill is its paper test before an outage. This replaces
    the "home paper test still stands" line in decision 22.
25. **Copyright holder and release 1.0.1 (Lane, 2026-11-24).** The
    copyright holder is Now is Late, Inc., named in `NOTICE`; `LICENSE`
    stays the verbatim Apache 2.0 text. Release 1.0.1 publishes the
    review fixes: the network check's wording says exactly what it does
    (one lookup of the PC's own name, no connection), the install guides
    give the SHA-256 check as the only proof of where the zip came from,
    and `install.json` records whether the installer's tests ran. The
    public repository takes 1.0.1 as a new commit on its one-commit
    history; no private history is published.
26. **Release 1.0.2 (Lane, 2026-11-24).** Release 1.0.2 publishes the
    installer fix from an outside review: the installer refuses any file
    its manifest does not list and copies only the listed program files.
    The README names what an IT approver should know (the installer runs
    the release's code, data files are plain text, backups are not
    encrypted). The public repository takes 1.0.2 as a new commit on its
    history; no private history is published.
27. **Release 1.0.3 (Lane, 2026-11-24).** Release 1.0.3 publishes the
    restore fix: a restore reads and checks the whole backup before it
    moves the store aside, so the installer's before-install backup in
    `store\backups` restores as the administrator guide says. It also
    carries four README corrections. The public repository takes 1.0.3
    as a new commit on its history; no private history is published.
28. **Printing through the printer's Windows driver; no support line
    (Lane, 2026-11-24).** Lane: any laser printer on plain 8.5 x 11
    paper must work, so the app draws each page through the printer's
    own Windows driver (GDI and GDI+) instead of sending a raw PDF job;
    the printer no longer has to read PDF (replaces decision 24's
    "PDF direct print" need). Printing on pre-printed form stock or on
    an impact printer is a custom setup: contact Now is Late. The free
    download has no support line: bugs go to GitHub issues, and setup
    help is a paid service. Lenders and states accept letter-paper
    printing; wet signatures are outside the app.
29. **A forgotten PIN (Lane, 2026-11-24).** The app and its guides say
    plainly: "Don't lose or forget your PIN." An admin resets a staff
    PIN. If every admin forgets, IT renames `store\data\users.json` and
    the accounts are made again; setup, deals and forms stay. A
    re-install does not reset a PIN, because the installer keeps the
    store's data; deleting the install folder clears PINs and deletes
    every deal and the setup. Lane chose this over "delete the app and
    download it again" once shown that a re-download keeps the PIN.
30. **State tax shapes beyond the twelve questions (Lane, 2026-11-24).**
    Lane: "All automotive tax rates are published. If it doesn't fit,
    let's fix it." The rule sheet gains five optional questions for
    retail deals: 13, an extra state tax on a dollar range of the
    taxable amount (Tennessee's single article tax); 14, a state rate
    set by the selling price after the dealer discount, for all or used
    vehicles (Arkansas); 15, vehicle classes with their own state rate,
    picked on the deal (Mississippi); 16, a least tax per deal
    (Virginia); 17, tax on the state's value for the vehicle, or the
    greater of price and that value, typed on the deal from the state's
    own tool (Georgia). Blank answers change nothing, and a sheet saved
    before this decision saves and fingerprints as it did. The two-deal
    math check still proves every typed sheet. Leases keep the lease
    questions.
31. **Release 1.1.0 (Lane, 2026-11-24).** Lane picked "Publish v1.1.0
    now" on the card in the project thread, 19:40 UTC. Release 1.1.0
    publishes decisions 28-30: printing through the printer's Windows
    driver, the five tax shapes, the PIN warning and the support line.
    The public repository takes 1.1.0 as a new commit on its history; no
    private history is published.
32. **Built-in Florida county rates and the buyer's ZIP; release 1.2.0
    (Lane, 2026-11-24).** Lane asked: "Now that we have the taxation
    rules and regs available, can't it calculate based on zip and
    county of the customer information?" He picked A in the project
    thread, 22:43 UTC: merge it and publish 1.2.0. This amends decision
    10's last sentence. Florida county surtax rates ship as dated data,
    one table per calendar year, each naming its source (the DR-15DSS,
    or the Department's notices until the next form is out), in
    `src/dealerpaperwork/tables/`. A manager loads a year's table at
    setup and approves it by name (decision 2); nothing in it reaches a
    deal before approval, and the code holds no rate. A table loaded
    unchanged carries its year, and a deal dated in another year cannot
    be certified until a manager loads that year's table; any edit
    makes it the store's own typed table, with no year. The buyer's
    Florida ZIP fills the county when the ZIP sits in one county; when
    it crosses a county line the clerk picks from its counties and the
    app never picks. The tax always comes from the approved rate for the
    county on the deal. The setup math check (decision 21) is unchanged.
    The public repository takes 1.2.0 as a new commit on its history; no
    private history is published.
33. **The buyer's registration ZIP presets tax and registration in every
    state and DC; the launch waits for it (Lane, 2026-11-30).** Lane:
    "I'm not approving anything that doesn't preset the tax and
    registration by the buyer's registration zip code. Subject to the
    user's approval so let's prioritize that." This replaces decision
    22's line "No other state ships pre-filled". On every retail and
    lease deal, the buyer's registration ZIP fills the state, the county
    when the ZIP sits in one, the state's rule sheet and rate, and the
    title, registration and plate fees a dealer collects at the sale,
    for all 50 states and DC. Lane picked on the card (00:33 UTC): the
    person who certifies the deal approves the filled figures in the
    same step as decision 3; no second sign-off per deal. Managers still
    approve each table at setup (decision 2). Each state ships as a
    dated data file in `src/dealerpaperwork/tables/states/`, citing an
    official state source for every rate and fee. Lane (00:36 UTC): "any
    nuance in this rule is an alert for the certifier to confirm or
    override ... They need to know and log that they're certifying the
    process. We're not the referee." So a nuance (a figure no source
    proves yet, an edge case, a document a state needs) is an alert,
    not a block: the certifier confirms the filled figure or keeps their
    own amount, by name, and the log records it. The app never asks or
    judges why; a note is optional. This replaces decision 10's "flag and
    block" for these tables. A stop stays a stop only where the app
    cannot figure an amount at all: a fee that needs a fact the deal
    has not given (weight, price, MSRP, model year, plate transfer,
    financed) asks for it and never assumes one. A ZIP that
    crosses a county or state line waits for the clerk's pick, as in
    decision 32. Fees a town bills after the sale (property and excise
    taxes the dealer never collects) are left out. The setup math check
    (decisions 21 and 22) stays. Out-of-state buyers (Lane, 00:35 UTC):
    "This requires an extra step of diligence because there's a lot of
    nuance and it's wheels on the ground. If I buy a car from out of
    state and I don't have a bill of lading that it's shipped to me to
    my registration state..." Out-of-state deals are built after the
    in-state layer. Each deal says how the car leaves (carrier with a
    bill of lading, driven out by the buyer, picked up for the buyer, or
    delivered by the dealer), and each selling state's rule is keyed to
    that answer from an official source, with an edge-case register
    Lane reviews before that code ships. Release waits until every
    jurisdiction has a table (`us_tables.missing_states()` is empty) and
    the out-of-state layer is done.
    Format growth under this decision (2026-11-30, no new ruling; these
    follow the sources): (a) a trade-in credit for a new vehicle only
    (rule sheet `new_only`; Ohio, OAC 5703-9-36), so a used Ohio deal
    carries no credit instead of full credit and an alert; (b) a state
    whose local rate follows the dealership, not the buyer (TN, UT, NV,
    AL, AZ, IL, KS, WA, by their own sources) ships its table with
    `local_by: dealer` and no place; the store names its own county or
    area on the rule sheet at setup, and until it does the local rate is
    a stop; (c) a table's trade nuances (`trade_nuances`) show only when
    the deal has a trade; (d) when the store's approved rule sheet and
    the built-in table differ on the trade-in credit, a deal with a
    trade carries an alert for the certifier; (e) a fee may carry its
    own amount per county (`by_county`; a $0 base means only the listed
    counties charge it), and a weight tax per pound is its own fee kind
    (`per_pound`, one rate or a rate per weight band), so county fees and
    weight taxes preset instead of sitting in alerts; (f) a trade-in
    credit may lower only part of the state rate (rule sheet
    `trade_credit_rate`; Oklahoma, whose 3.25% excise takes no credit
    and whose 1.25% sales tax is figured after the trade, SB 984
    (2023)), so an Oklahoma deal with a trade presets the source figure
    instead of 4.5% with no credit and an alert. It runs only on a sheet
    with no local rate and no extra taxes.
    Out-of-state layer (Lane cleared the register on the card,
    2026-11-30 22:50 UTC: "Cleared, build it"): a retail deal whose buyer
    registers in another state runs on `tables/out_of_state.json`, built
    from `docs/out-of-state-register/` by
    `scripts/build_out_of_state_table.py`. The deal says how the car
    leaves (carrier with a bill of lading, buyer drives out, picked up
    for the buyer, dealer delivers); the store's state's rule for that
    way out sets the tax: none, its own state rate, a fixed rate (by home
    state where its chart lists one), or the buyer's home-state rate up
    to a cap, with any most-tax limit. No local tax is built for these
    deals. Every open item in the register (222), the state's document,
    and the way-out rule are alerts the certifier confirms or overrides;
    where the register does not prove a rule, the filled tax is the
    closest named case (an agent's pickup is filled as the buyer driving
    out) and its alert says so. The stops are missing facts only: how
    the car leaves, and the home-state rate where the store's state
    collects at that rate. The home state's own title, registration and
    tax stay the buyer's; the clerk types any fees the store collects
    for them. A lease to an out-of-state buyer is not built: it carries
    one alert and keeps the store's rates.
34. **Release 1.3.0 (Lane, 2026-11-30).** Lane picked "Publish v1.3.0
    now" on the card in the project thread, 23:20 UTC. Release 1.3.0
    publishes decision 33: the buyer's registration ZIP presets tax and
    registration in all 50 states and the District of Columbia, the
    certifier confirms or overrides each nuance in the certify step, and
    out-of-state retail deals follow the store's state rule for how the
    car leaves. The public repository takes 1.3.0 as a new commit on its
    history; no private history is published.
