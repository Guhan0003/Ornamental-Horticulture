import { Suspense, lazy, useEffect } from 'react'
import { Routes, Route } from 'react-router-dom'
import Home from './pages/Home.jsx'
import SiteMark from './components/SiteMark.jsx'
import OrderPage from './pages/OrderPage.jsx'
import PlantPage from './pages/PlantPage.jsx'
import NotFound from './pages/NotFound.jsx'
import InfoPage from './pages/InfoPage.jsx'
import ContactButton from './components/ContactButton.jsx'
import ErrorBoundary from './components/ErrorBoundary.jsx'
import CartSheet from './cart/CartSheet.jsx'
import SiteFooter from './components/SiteFooter.jsx'
import { getSettings } from './lib/api.js'
import { setSavedContact, useContact } from './lib/contactStore.js'

// Loaded only when an admin route is opened. A customer in a shop is on a
// phone and a weak connection; the dashboard has no business in that download.
const AdminRoutes = lazy(() => import('./admin/AdminRoutes.jsx'))

// Customer accounts, the same way: their own chunks, fetched only when needed,
// so a plant page's first load carries none of them.
const AccountShell = lazy(() => import('./account/AccountShell.jsx'))
const AccountRoutes = lazy(() => import('./account/AccountRoutes.jsx'))
const LoginPage = lazy(() => import('./account/signin/LoginPage.jsx'))
// Saved plants, for guests and customers alike, opened from the ♡ pill or the cart.
const SavedPage = lazy(() => import('./cart/SavedPage.jsx'))
// Checkout and the customer's orders.
const OrdersRoutes = lazy(() => import('./orders/OrdersRoutes.jsx'))

const accountFallback = <div className="account-loading">Loading…</div>

export default function App() {
  // The phone and WhatsApp numbers, the email and the Instagram handle come from the
  // dashboard's Settings. Until they arrive the site uses the ones built into it, and
  // asking costs almost nothing because the answer is kept at the CDN. Subscribing
  // here redraws every button built from a number when the real ones land.
  useContact()
  useEffect(() => {
    getSettings()
      .then(setSavedContact)
      .catch(() => {
        /* the built-in details are already on the page */
      })
  }, [])

  return (
    <ErrorBoundary>
      <Routes>
        {/* public */}
        <Route path="/" element={<Home />} />

        {/* admin — not linked from anywhere public */}
        <Route
          path="/admin/*"
          element={
            <Suspense fallback={<div className="admin-loading">Loading…</div>}>
              <AdminRoutes />
            </Suspense>
          }
        />

        {/* a customer's whole order with its photos, linked from their WhatsApp message */}
        <Route path="/order" element={<OrderPage />} />

        {/* customer accounts. Their addresses are reserved on the server
            (RESERVED_SLUGS), so no plant can be given one. */}
        <Route
          path="/login"
          element={
            <Suspense fallback={accountFallback}>
              <LoginPage />
            </Suspense>
          }
        />
        <Route
          path="/account/*"
          element={
            <Suspense fallback={accountFallback}>
              <AccountRoutes />
            </Suspense>
          }
        />

        {/* checkout and the customer's orders; reserved on the server too */}
        <Route
          path="/checkout"
          element={
            <Suspense fallback={accountFallback}>
              <OrdersRoutes area="checkout" />
            </Suspense>
          }
        />
        <Route
          path="/orders/*"
          element={
            <Suspense fallback={accountFallback}>
              <OrdersRoutes area="orders" />
            </Suspense>
          }
        />

        {/* the plants a shopper saved; reserved on the server like the account pages */}
        <Route
          path="/saved"
          element={
            <Suspense fallback={accountFallback}>
              <SavedPage />
            </Suspense>
          }
        />

        {/* the shop's own pages, linked from the footer. Their words are in
            data/pages.js, and their addresses are reserved on the server so no
            plant can be given one. */}
        <Route path="/about" element={<InfoPage name="about" />} />
        <Route path="/support" element={<InfoPage name="support" />} />
        <Route path="/privacy" element={<InfoPage name="privacy" />} />
        <Route path="/returns" element={<InfoPage name="returns" />} />
        <Route path="/shipping" element={<InfoPage name="shipping" />} />
        <Route path="/terms" element={<InfoPage name="terms" />} />

        {/* one plant, one permanent URL: /peace-lily. Static routes above win. */}
        <Route path="/:slug" element={<PlantPage />} />

        <Route path="*" element={<NotFound />} />
      </Routes>

      {/* the shop's own footer under every public page; hidden in the admin */}
      <SiteFooter />

      <SiteMark />

      {/* bottom-left contact button on every public page; hidden in the admin */}
      <ContactButton />

      {/* bottom-centre cart pill and its sheet on every public page; hidden in the admin */}
      <CartSheet />

      {/* the account button, the sign-in sheet, and restoring the session on load */}
      <Suspense fallback={null}>
        <AccountShell />
      </Suspense>
    </ErrorBoundary>
  )
}
