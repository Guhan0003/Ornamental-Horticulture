# Will it thrive at your address?

Before someone orders, they already type a PIN code for delivery. The same box should also say whether that plant suits their area and their home. The point is to tell them before they buy, so a plant that was never going to live there is not a surprise three weeks later.

This is the feature sketched in [ACCOUNTS_AND_ORDERS.md](../ACCOUNTS_AND_ORDERS.md) §7.1. It is not built yet.

## What the customer sees

On the plant page, the PIN box that already answers with a delivery window also answers with one of three bands:

- **Good fit here.** Suits this area, and the spot they picked.
- **Possible, with care.** One or two concrete reasons. Example: "Summers here go past 40 °C. Keep it off an open west balcony from April to June."
- **Not a good fit here.** The reason, plus one other plant from the catalogue that does suit the PIN.

A pet answer overrides the climate line. If they have a cat and the plant is toxic to cats, the box says so even when the weather is perfect. That matches the promise already on the site: say when a plant is wrong for their light, their pets, or their PIN, even when it loses the sale.

They can still order. If the band is poor, they tap once to say they understand. That line is copied into the WhatsApp order, with the PIN and the band, so the person reading the order can see the buyer was told.

Under the box, in plain words: this is advice from the area's climate and what they told us. How the plant does still depends on its spot, water, and care. A lawyer should check that sentence before it goes live. The returns page already says a plant is not a warranty, and the box must not contradict it.

Show the band and the reasons. Keep any numeric score in the logs, for tuning. Do not show a survival percentage. "60% chance this plant will survive" will be screenshotted and read as a promise. There is no outcome data yet that could make such a number true.

## Two questions, both optional

If they skip both, the box says the result is from the area's climate only.

1. **Where will it live?** Inside, away from a window / by a bright window / open balcony with afternoon sun / air-conditioned room.
2. **Cats or dogs at home?** Yes / No.

Guests still order from the plant page on WhatsApp, so this page is the one that has to tell them. Once checkout and saved addresses are in daily use, the cart can repeat the same check against the address the order will actually ship to. Same rules, no second questionnaire.

## What a PIN code can decide

Most potted plants that die are killed by the home, not the district: overwatering, a dark corner, a pot that never dries. A PIN describes a delivery area, often many kilometres, and in the hills a large change in height. It can describe the region's summer, winter, and monsoon. It cannot see the flat.

| Input | How to use it |
|---|---|
| Temperature | Use it. Compare the area's hottest days and coldest nights with what that plant can take. This is the hard check a PIN can support, mainly for balcony and outdoor plants. Indoor plants are buffered by the room. |
| Humidity | Use it only for thin-leaved plants (calathea, ferns, peace lily). High humidity is not good for every plant. Succulents rot in wet mix, not in humid air. |
| Water only in the evenings | Keep the concern, change the question. The clock does not kill the plant. The gap between waterings does. Store how many dry days the plant can take. Ask "Can you water it every 2–3 days?" only for the thirsty plants. |
| Cats and dogs | Safety, separate from the climate score. Match on the scientific name. A peace lily is not the lily that destroys a cat's kidneys. |
| Plant allergies | Not part of the score. A few plants irritate skin or trigger latex allergy. Say so in the care notes for everyone. Do not collect health answers. |
| Nearby big plants | Leave out. For a pot, a big tree only means shade, and "where will it live?" already covers shade. |
| Groundwater, salts, fluoride | Real, and easy to overstate. District well water is often nothing like the tap in a flat (municipal supply, a tanker, or an RO machine). Later, a warning on sensitive plants only: "If you water from a borewell, this one browns at the tips." Not in the first version. |

## How the band is chosen

Permutations and combinations count arrangements. They do not say whether a plant lives. There is also no history of which plants lived or died at which addresses, so there is nothing to train a model on yet.

Each condition the plant cares about — heat, cold, humidity, light, dry days — gets a mark from 0 to 1. The mark is high when the place sits inside the plant's comfortable range, and falls as conditions approach the limit. The marks are weighted and added. The total is cut into the three bands. Pet toxicity never enters that sum. It is its own stop sign.

Light already exists as the four-step scale on the plant page. Reuse it.

## What to store on each plant

A short tolerance card, filled by hand:

- where it may live: indoors, covered balcony, open balcony
- lowest night temperature it can take
- highest day temperature before it needs shade
- humidity: not fussy, or needs moist air
- how many days it can go dry
- whether rain on an open balcony is a problem
- toxic to cats, toxic to dogs, or fine for both

Addresses already store a PIN, and latitude and longitude are already there for this check. The plant page already has the PIN box.

## Climate data

Cache it. Do not call a weather API while someone is typing a PIN.

A PIN maps to a district (a local copy of the India Post directory). Each district stores the hottest typical maximum, the coldest typical minimum, and whether the air runs dry or humid. The table is small and only needs refreshing every few years. District normals are enough to start, especially for the southern states that already have the faster delivery window. Finer grids matter later in the hills and on the coast.

NASA's POWER climate API allows commercial use at no charge. Open-Meteo's free tier does not. Confirm that before wiring a weather source in. The earlier note in the accounts plan that assumed a free Open-Meteo key is the thing to recheck.

## After delivery

About six weeks later, one WhatsApp question: is this plant doing well? Three replies — thriving, struggling, died. Silence is stored as unknown, not as success.

Log, per order line: the plant, the PIN, the band, the reasons shown, the two answers if they were given, and whether they ordered past a warning. Those replies are the labels a later model would need. They are also ordinary care.

## When a model is worth training

A small logistic model, one for the whole catalogue, using the plant's traits. Consider it only after on the order of 500 six-week replies, including a good number of failures, spread across seasons and cities. A separate model per plant will not have enough deaths to learn from.

Until those labels exist, the weighted match above is the whole system. Skip neural nets, and skip maps built from where a species grows in the wild. Wild occurrence is not "this pot survived a balcony."

Show a customer-facing probability only once a later period of orders shows the number is calibrated: among plants scored near 60, about 60 in 100 actually lived. Until then the customer sees the band.

## First version, and what waits

First version:

- The tolerance card on each plant.
- District climate: hottest maximum, coldest minimum, dry or humid.
- The plant-page PIN box returns the delivery window and the band together.
- The two optional questions.
- The band, the reasons, and any "I understand" tap written into the WhatsApp order.
- The six-week question, logged against the order.

Later, and only if the replies show the bands are too blunt:

- A borewell warning for plants that brown from fluoride or salts.
- The thirsty-plant question about gaps between waterings.
- The same check again at the cart, against the saved shipping address.
- The logistic model, once the replies exist.

A long numeric record per plant (foot-candles, fluoride limits, vapour-pressure deficit, evapotranspiration) can wait. Eight fields change the advice. The rest is worth adding only when a six-week reply shows the band was wrong.
