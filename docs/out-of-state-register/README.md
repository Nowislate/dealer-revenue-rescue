# Out-of-state edge-case register (Decision 33)

Lane, 2026-11-30: "This requires an extra step of diligence because there's a lot of
nuance and it's wheels on the ground. If I buy a car from out of state and I don't have
a bill of lading that it's shipped to me to my registration state..."

One file per **selling** state (the store's state), `<ST>.md`. Each file answers the
same questions from official sources. Lane reviews the register before any
out-of-state code ships.

## Questions every file answers

1. **What the selling state charges a buyer who registers elsewhere,** for each way the
   car leaves:
   - (a) shipped by a carrier with a bill of lading to the registration state;
   - (b) driven out by the buyer;
   - (c) picked up for the buyer by someone else;
   - (d) delivered out of state by the dealer.
2. **The document the selling state requires,** such as an affidavit, a bill of lading,
   or a delivery receipt, with its form number.
3. **Temporary tag or in-transit permit:** who issues it, for how long, and its fee.
4. **Trade-in on a nonresident sale:** whose rule applies, the selling state's or the
   home state's.
5. **Credit and reciprocity:** any chart the selling state publishes of other states'
   rates and credits.
6. **Business buyers and other special cases,** such as a nonresident corporation with
   in-state officers, military buyers, or leases.
7. **Open items:** anything not proven. Each one becomes a certifier alert, never a
   guess and never a block.

Every answer cites an official source with a link and the date it was checked.

Lane cleared the register on 2026-11-30. The app reads it as
`src/dealerpaperwork/tables/out_of_state.json`; after a file here
changes, run `python scripts/build_out_of_state_table.py` (a test fails
until the two agree).
