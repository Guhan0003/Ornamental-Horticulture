/**
 * The shop's own pages: About, Lifetime Support and the four policies, plus the
 * footer's links and the three promises above them.
 *
 * All of it is words, kept in one place so the owner can change a policy without
 * going near a component. `pages/InfoPage.jsx` draws whatever is here, and
 * `components/SiteFooter.jsx` links to it, so adding a page is: write it below,
 * add it to FOOTER_LINKS, and add its address to RESERVED_SLUGS on the server
 * (backend/app/schemas/common.py) so no plant can take it.
 *
 * A section is a heading with paragraphs, a list, or both. Nothing here is HTML:
 * every string is drawn as text, so an apostrophe or an ampersand is safe.
 *
 * The delivery windows are not typed out. They are built from lib/delivery.js,
 * which is what the pincode check on each plant page uses, so the policy and the
 * promise on the page can never drift apart.
 */
import { FAR, NEAR, NEAR_STATES } from '../lib/delivery.js'

/** ['a', 'b', 'c'] → 'a, b and c' */
function sentenceList(items) {
  if (items.length < 2) return items.join('')
  return `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`
}

const nearStates = sentenceList(NEAR_STATES.map((state) => state.name))

/** The day the wording below was last changed. Shown at the top of every page. */
export const UPDATED = '4 December 2026'

/** Written out on the Lifetime Support page. */
export const SUPPORT_HOURS = '24/7'

/** The two lines under the shop's name in the footer. */
export const BLURB =
  'An online plant shop in India. Live indoor and outdoor plants, chosen and ' +
  'packed by hand and delivered across the country — with care advice for as ' +
  'long as you keep them.'

/**
 * The three promises across the top of the footer. Each is a short line and an
 * icon from components/Icon.jsx; `to` is the page that explains it.
 */
export const PROMISES = [
  {
    key: 'support',
    icon: 'sparkle',
    title: 'Lifetime plant care support',
    note: 'Ask us anything about your plant, for as long as you have it.',
    to: '/support/',
  },
  {
    key: 'packing',
    icon: 'pot',
    title: 'Packed to travel',
    note: 'Soil held in place, pot secured, box marked the right way up.',
    to: '/shipping/',
  },
  {
    key: 'replace',
    icon: 'truck',
    title: 'Damaged on arrival? Replaced or refunded',
    note: 'Tell us within 48 hours with photos and we put it right.',
    to: '/returns/',
  },
]

/** The Useful Links column, in the order it is read. */
export const FOOTER_LINKS = [
  { to: '/about/', label: 'About Us' },
  { to: '/privacy/', label: 'Privacy Policy' },
  { to: '/returns/', label: 'Return Policy' },
  { to: '/shipping/', label: 'Shipping Policy' },
  { to: '/terms/', label: 'Terms & Conditions' },
]

/**
 * Every page the footer links to, by its address.
 *
 * `lede` is the sentence under the title, and doubles as the page's description
 * for a link preview. `sections` are drawn in order.
 */
export const INFO_PAGES = {
  about: {
    title: 'About Us',
    lede: 'A small plant shop that sells live plants, one page at a time.',
    sections: [
      {
        paragraphs: [
          'StomatalWorld is an online plant shop in India. We sell live indoor and outdoor plants, and we deliver them across the country.',
          'Every plant we sell has its own page here, with what it costs, the light it wants, how often it needs water and whether it is safe around pets. We would rather you knew all of that before the plant arrives than after it.',
        ],
      },
      {
        heading: 'How ordering works',
        paragraphs: [
          'There is no basket and no card form on this site. When you find a plant you want, the order button opens WhatsApp with a message already written — the plant, the price and your pincode. You send it, and a person reads it.',
          'We answer with the total, how it will be packed and when it will reach you. Delivery is free anywhere in India, so the total is the price of the plants. Nothing is charged until you have agreed to all three.',
        ],
      },
      {
        heading: 'What we care about',
        list: [
          'Plants that are actually ready to leave: rooted, settled and growing, not just potted up last week.',
          'Honest photographs. A living thing varies, so the plant that arrives will not be an exact copy of the picture, but it will be the same plant in the same condition.',
          'Telling you when something is not suitable for your light, your pets or your pincode, even when that loses us the sale.',
          'Staying reachable after the plant arrives. That is what the Lifetime Support page is about.',
        ],
      },
      {
        heading: 'Talk to us',
        paragraphs: [
          'The contact button at the bottom of every page has our number, our WhatsApp and our email. We answer the same way whether you have bought something or not.',
        ],
      },
    ],
  },

  support: {
    title: 'Lifetime Support',
    lede: 'Buy a plant from us once and you can ask us about it for as long as you keep it.',
    sections: [
      {
        paragraphs: [
          'Most plants that die do not die in the box. They die three weeks later, in a corner that turned out to be darker than it looked, or from one watering too many. That is the part nobody is around for, so we decided to be.',
          `Message us on WhatsApp and ask. There is nothing to sign up for and no time limit, and support hours are ${SUPPORT_HOURS}.`,
        ],
      },
      {
        heading: 'What we will help with',
        list: [
          'Where to put it: how much light the spot really gets, and what to do if the answer is “not enough”.',
          'Watering: how often, how much, and how to tell before the plant tells you.',
          'Yellow leaves, brown tips, droop, leaf drop — send a photo and we will tell you what we think it is.',
          'Pests: what it is, whether it is spreading and what to use on it.',
          'Repotting: when, what size pot and what to put in it.',
          'Feeding, pruning, propagating, and what the plant needs when the season turns.',
        ],
      },
      {
        heading: 'How to ask',
        paragraphs: [
          'Send a photo of the whole plant, a close-up of whatever is bothering you, and one line about where it lives and when you last watered it. Those three things answer most questions on the spot.',
        ],
      },
      {
        heading: 'What it is not',
        paragraphs: [
          'Lifetime support is advice, freely and genuinely given. It is not a guarantee that a plant will survive, and it does not extend the 48-hour window for a replacement or refund on the Return Policy page.',
          'A plant is a living thing in your home, not a product with a warranty. What happens to it after it arrives depends on light, water and time, and those are yours. We will tell you everything we know; we cannot replace a plant that was kept in the dark for a month.',
        ],
      },
    ],
  },

  returns: {
    title: 'Return Policy',
    lede: 'Live plants cannot be returned. If one arrives damaged, we replace it or refund you.',
    sections: [
      {
        heading: 'If a plant arrives damaged or dead',
        paragraphs: [
          'Tell us within 48 hours of delivery. Message the same WhatsApp number you ordered from, with photographs of the plant and of the box it came in. If you filmed yourself opening it, send that too — it is not required, but it settles most cases in one message.',
          'If we agree it did not survive the journey, we will either send a replacement or refund you in full, whichever you prefer. You do not need to send the plant back, and we pay the courier for any replacement. If we have no replacement — some plants we have only one of — we refund it.',
        ],
      },
      {
        heading: 'If we sent the wrong plant',
        paragraphs: [
          'That is our mistake. We send the right one, or refund you if you would rather, and we arrange collection of the wrong one at our cost. Please do not repot it in the meantime.',
        ],
      },
      {
        heading: 'What is not covered',
        list: [
          'A few yellow or dropped leaves. Almost every plant sheds something after a journey in the dark; it is not damage, and the Lifetime Support page says how to settle a plant in.',
          'Damage after delivery — a knocked-over pot, a pet, a cold windowsill, a fortnight without water.',
          'A plant that declines because of the light, watering or conditions it was given. Ask us first and we will tell you honestly whether a plant suits your spot.',
          'Parcels left with a neighbour, a guard or a desk and collected days later. A box with a living thing in it cannot wait; tell us if nobody will be home.',
          'A change of mind about a live plant. Plants are not returnable for a change of mind: we cannot put one back on the shelf and sell it as new.',
        ],
      },
      {
        heading: 'Cancelling an order',
        paragraphs: [
          'Any time before it is dispatched, just send us a message. Once a plant is boxed and with the courier it cannot be called back, and the section above is what applies instead.',
        ],
      },
      {
        heading: 'Refunds',
        paragraphs: [
          'Refunds are for a plant that arrives damaged or wrong; they are not returns. A refund goes back the same way you paid, within 5 to 7 working days of us agreeing to it. We will tell you the day we send it.',
        ],
      },
    ],
  },

  shipping: {
    title: 'Shipping Policy',
    lede: 'How a plant gets from us to you, and how long it should take.',
    sections: [
      {
        heading: 'Where we deliver',
        paragraphs: [
          'Anywhere in India that our courier reaches. Tell us your pincode when you order — every plant page has a box that checks it — and we will say straight away whether we can get there.',
        ],
      },
      {
        heading: 'How long it takes',
        paragraphs: [
          'Once an order is confirmed we dispatch within 2 working days. Plants are packed the morning they leave, not days in advance.',
          `From dispatch, delivery usually takes ${NEAR.min} to ${NEAR.max} working days to ${nearStates}, and ${FAR.min} to ${FAR.max} working days everywhere else in India. Sundays are not counted.`,
          'Those windows are our estimate from experience, not a promise from the courier. Weather, festivals and strikes add a day now and then, and we will tell you if we know about one.',
        ],
      },
      {
        heading: 'What it costs',
        paragraphs: [
          'Delivery is free, anywhere in India that our courier reaches, whatever the size of the plant. The price on a plant’s page is the whole price: nothing is added for delivery, and you will see the full amount before you agree to it.',
        ],
      },
      {
        heading: 'How a plant is packed',
        list: [
          'The soil is held in place so it does not empty into the box.',
          'The pot is secured, and the leaves are given room rather than crushed flat.',
          'The box is marked as a live plant and which way up it goes.',
          'Nothing is sealed airtight. Plants travel in the dark, and they need to breathe.',
        ],
      },
      {
        heading: 'When the parcel arrives',
        paragraphs: [
          'Open it the day it arrives, even if you cannot deal with the plant until later. A plant that sits boxed for two days in a stairwell is a plant in trouble, and the 48-hour window on the Return Policy page starts from delivery, not from when you got round to it.',
          'If nobody will be home, tell us before we dispatch and we will hold it back a day rather than send it into a week of waiting.',
        ],
      },
      {
        heading: 'Wrong or incomplete addresses',
        paragraphs: [
          'If the courier cannot find the address, we will message you to fix it. Delivery is free the first time; if a parcel comes back to us because the address was wrong or nobody accepted it, sending it out again carries the cost of sending it again.',
        ],
      },
    ],
  },

  privacy: {
    title: 'Privacy Policy',
    lede: 'What we collect about you, why, who else sees it, and how to have it removed.',
    sections: [
      {
        paragraphs: [
          'You can read every page of this site without telling us anything. We only hold details about you when you create an account, sign in, order a plant, or write to us. This page lists all of it.',
          'Last updated 30 November 2026.',
        ],
      },
      {
        heading: 'Signing in with Google',
        paragraphs: [
          'When you choose “Continue with Google”, Google shares four things with us: your name, your email address, your profile photo and an ID number for your Google account. We ask Google for nothing else — not your contacts, your files, your calendar or your Google activity.',
          'We use these only to create your account, to sign you in, and to email you about your account and your orders. We do not use them for advertising, we do not sell them, and we do not use them to train AI models. They are shared only with the companies listed under “Who else sees your details”, and only so that the shop works.',
          'StomatalWorld’s use and transfer of information received from Google APIs adheres to the Google API Services User Data Policy, including the Limited Use requirements.',
          'You can stop Google sign-in for this shop at any time from your Google Account, under Security → Your connections to third-party apps and services. To remove what we already hold, delete your account as described below.',
        ],
      },
      {
        heading: 'What your account holds',
        list: [
          'Your name, email address and profile photo, from Google.',
          'Your mobile number, when you give it to us to order. We check it is yours by sending a one-time code to it.',
          'The delivery addresses you save: who will receive the plant and their phone number, the door number and street, a landmark, the city, district, state and pincode, and its position on a map if you mark one.',
          'A record of when you agreed to our Terms and this Privacy Policy, and the internet address you agreed from.',
          'The devices you are signed in on: the browser’s name, the internet address it used and when it was last used, so that a sign-in can be ended.',
          'Your orders, once ordering on the site opens.',
        ],
        paragraphs: [
          'One-time codes are never stored as they are, only in a scrambled form, and each stops working after 10 minutes.',
        ],
      },
      {
        heading: 'Cookies, and what stays on your device',
        paragraphs: [
          'We set one cookie, and only after you sign in: it keeps you signed in for up to 30 days. Scripts on the page cannot read it, and it is used for nothing else. We use no advertising or tracking cookies.',
        ],
        list: [
          'Your list: the plants you have added with the + button. It lives in your browser until you send it to us.',
          'The pincode you typed into the delivery check, so you do not have to type it again.',
          'A note that someone has signed in on this browser, so the site knows to check for your sign-in when it opens.',
        ],
      },
      {
        heading: 'What we receive when you write to us',
        list: [
          'The WhatsApp message you send us, and whatever is in it. WhatsApp shows us the phone number you send it from, as it would for any message.',
          'Your name, delivery address and phone number, when you give them to us so that we can send you a plant.',
          'Anything you choose to tell us in an email or a call.',
        ],
      },
      {
        heading: 'What the site counts',
        paragraphs: [
          'We count how many times each plant’s page was opened and how many times its order button was pressed, as a number per plant per day. That is how we learn which plants people are actually looking at.',
          'It is a count and nothing else. No name, phone number, address, location or profile of you is stored with it, and it is not shared with anyone.',
        ],
      },
      {
        heading: 'Who else sees your details',
        list: [
          'The courier who brings your plant: your name, address and phone number, because a parcel cannot be delivered without them.',
          'Amazon Web Services, whose servers and database in Mumbai, India run this shop and store your account.',
          'Resend, which sends our emails, including sign-in codes: your email address and the email itself.',
          'Meta (WhatsApp), which delivers one-time codes to your mobile: your mobile number and the code.',
          'Google, when you sign in with it.',
        ],
        paragraphs: [
          'Each of them gets only what it needs to do that job. We do not sell, rent or trade anyone’s details, and we do not pass them to advertisers. We will share details with the authorities only when the law requires us to.',
        ],
      },
      {
        heading: 'How long we keep things',
        paragraphs: [
          'Your account details stay for as long as you have an account. Sign-ins end after 30 days without use, and used one-time codes are cleared within a day.',
          'When you delete your account, your name, email address, mobile number, photo, saved addresses and sign-ins are erased straight away. Records the law requires us to keep, such as invoices for tax, are kept only for as long as it requires, with nothing more about you than they need.',
          'Order messages stay in our WhatsApp while they are useful, for support afterwards and for our own records. Ask us to delete your details and we will, except for anything we are required to keep.',
        ],
      },
      {
        heading: 'Your rights',
        paragraphs: [
          'From your account page you can see and correct your details, download everything we hold about you as a file, sign out every device, and delete your account. You can also ask us to do any of these by email.',
          'Under India’s Digital Personal Data Protection Act, 2023 you can ask what we hold about you, have it corrected or erased, withdraw your consent, and name someone to act for you. If we do not resolve a complaint, you can take it to the Data Protection Board of India.',
        ],
      },
      {
        heading: 'Children',
        paragraphs: [
          'This shop is meant for adults. You must be 18 or older to create an account, and we do not knowingly collect anything from children.',
        ],
      },
      {
        heading: 'Asking us about any of this',
        paragraphs: [
          'Write to contact@stomatalworld.app, which is also in the footer of every page. A question about your own details will be answered by a person, not a form.',
          'If this policy changes in a way that matters, we will say so on this page and, if you have an account, by email.',
        ],
      },
    ],
  },

  terms: {
    title: 'Terms & Conditions',
    lede: 'The plain terms you are agreeing to when you order from us.',
    sections: [
      {
        heading: 'What this site is',
        paragraphs: [
          'This site shows what we have and what it costs. Nothing is bought here. An order exists once you have messaged us and we have confirmed it, with the price and the delivery window in writing. Delivery within India is free.',
          'Until we confirm, a plant is not reserved. We sell one of some things, and if it goes before we answer we will say so and offer you something else or your money back.',
        ],
      },
      {
        heading: 'Prices and availability',
        paragraphs: [
          'Prices and stock can change without notice. If a price on the site was wrong, we will tell you before anything is dispatched and you are free to cancel.',
        ],
      },
      {
        heading: 'What a plant will look like',
        paragraphs: [
          'The photographs show the kind of plant you are buying, in the condition we send it. A living thing is not identical to its photograph: height, spread, leaf count and colour vary from one plant to the next and with the season.',
          'Any size we quote is approximate and measured with the pot unless we say otherwise.',
        ],
      },
      {
        heading: 'Living things',
        paragraphs: [
          'We take responsibility for a plant being healthy when it leaves us and packed well enough to survive the journey. We cannot guarantee what happens to it afterwards, because that depends on light, water and care in your home.',
          'The Return Policy sets out when we replace or refund a plant that arrives damaged. The Lifetime Support page sets out the help we give for everything after that.',
        ],
      },
      {
        heading: 'Using this site',
        list: [
          'You should be 18 or older to place an order.',
          'The photographs and the writing on these pages are ours. Please do not copy them for another shop or listing.',
          'Do not use the site or our numbers to send us anything unlawful, and do not attempt to interfere with the site.',
          'We may decline an order. If we do, we will say so and nothing will be charged.',
        ],
      },
      {
        heading: 'Changes to these terms',
        paragraphs: [
          'We may update this page. The terms that apply to your order are the ones on the site when we confirmed it. The date at the top of the page says when the wording last changed.',
        ],
      },
      {
        heading: 'Law',
        paragraphs: ['These terms are governed by the law of India.'],
      },
    ],
  },
}
