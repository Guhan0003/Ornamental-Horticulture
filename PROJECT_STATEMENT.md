# Project Statement — StomatalWorld

**Live plants, ready to take home**

## The idea

A Wikipedia-style reference page for ornamental plants.

## The problem

A customer standing in a plant store in front of a plant they like has no easy way to
find out what it actually is. What is this plant called? How much light does it need?
How often do I water it? Is it safe around pets? Will it survive in my flat?

That information exists, but it is scattered across the internet, written for gardeners
rather than buyers, and useless at the exact moment it is needed — while the customer is
standing in the store deciding whether to buy.

## The solution

Every plant in the store carries a **QR code** on or below it. The customer scans it with
their phone and lands directly on that plant's page: name, description, care instructions,
and the details that matter.

```
https://www.stomatalworld.app/peace-lily
```

## Update, 2026-11-09: it is also a shop

The site now sells the plants. Every plant has a price, the home page lists them all
with prices, and each plant page has an **Order on WhatsApp** button. The QR code is
still the way most people arrive and the plant page still has to stand on its own;
the home page just stopped being a bare search box. See [COMMERCE.md](COMMERCE.md).

## What this is NOT (as first written)

This is deliberately **not** a browse-first website. Nobody is expected to visit the
homepage and search through a catalogue. The entry point is physical — a plant in a store,
a QR code, a phone.

That single decision drives everything:

- **One QR → one plant page.** Each page must stand completely on its own, because it is
  almost always the first and only page a visitor sees.
- **Mobile-first, always.** Every real visit comes from a phone camera in a store.
- **Fast on bad networks.** Store Wi-Fi is poor and the customer will not wait.
- **No login, no app install.** Scan and read. Any friction loses the customer.

## Current status

**Live at [www.stomatalworld.app](https://www.stomatalworld.app)**, with the catalogue
priced and orders arriving on WhatsApp. The site answered at `stomatalworld.vercel.app`
first and still does, because that is the address on the QR labels printed before the
domain moved — and a printed label can never be changed.

Phase 2, QR codes for every plant and printable labels from the dashboard, is the work
in front of us.

## Roadmap

The build plan now lives in the [README](README.md#phases): Phase 1 is the plant pages and
the admin dashboard, Phase 2 is QR codes and printable labels.
