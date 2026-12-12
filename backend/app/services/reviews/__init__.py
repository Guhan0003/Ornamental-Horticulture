"""
Reviews: what customers say about the plants they were sent.

    rules.py        the words and the limits: statuses, lengths, file types
    eligibility.py  which plants a customer may review: the ones delivered to them
    writing.py      the customer posts a review, or changes theirs
    media.py        its photos and video: uploading, attaching, cleaning up
    storage.py      where those files are kept: a private S3 bucket, or this disk
    moderation.py   the shop reads them, and publishes or hides each one
    reminders.py    the email, some hours after delivery, that asks for one
    emails.py       what that email says
    records.py      a customer's own data: the export, and deleting the account
    customer.py     what the customer's own pages ask: their plants, the form
    views.py        what the API says about a review
    upkeep.py       the minute's housekeeping, called by scripts/tick.py

Reviews read orders; orders know nothing of reviews. To show reviews on a plant
page later, add a module here that reads the `published` ones. To add WhatsApp
reviews, add one that writes them with source "whatsapp".

The whole design is in REVIEWS.md at the top of the repository.
"""
