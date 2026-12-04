"""
Orders: placing them, paying for them, moving them along, cancelling them.

The routes stay thin; the rules live here, one module each:

- numbering.py  SW-YYMMDD-NNNN, by the IST day, one counter row per day
- statuses.py   the allowed moves, and the one function that makes a move
- stock.py      taking counted stock at placement, giving it back on cancel
- checkout.py   the review page's preview, and placing the order
- payments.py   paying (PayU; a simulated provider for development) and marking paid by hand
- cancelling.py customer and admin cancels, and unpaid orders that waited too long
- queries.py    finding orders: one customer's, and the dashboard's lists and counts
- views.py      what the API returns for an order
- emails.py     "Order received"
- records.py    what the data export holds, and what account deletion keeps

Nothing is imported here, so the accounts services can import records.py
without pulling in the rest.
"""
